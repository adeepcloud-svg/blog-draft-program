"""블로그 통계 저장·수집·가져오기 (SPEC 10절, 읽기 전용).

원칙 (SPEC 10절)
----------------
- 통계는 조회만 한다. 글·클립·계정 설정을 바꾸지 않는다.
- 수집은 **하루 1회 이하, 사용자가 버튼을 눌렀을 때만** 한다.
  이 모듈에는 자동 반복 조회(타이머·루프 재시도) 코드가 없다.
  ``collect_stats`` 한 번 호출 = 통계 페이지 한 번 열기다.
- 수집 실패(로그인 풀림·캡챠·화면 변경) 시 status="failed" 레코드를
  그대로 남긴다. 실패를 숨기고 옛 숫자를 새 숫자인 것처럼 보여주지
  않으며, ``collected_at`` 은 성공·실패 모두 항상 기록한다.
- 숫자는 로컬 JSON 파일에만 쌓는다. 외부 서버 전송 없음
  (Search Console 공식 API 조회만 예외이며, 토큰 파일이 있을 때만).

레코드 형식::

    {
      "date": "2026-12-16",            # 지표 날짜 (YYYY-MM-DD)
      "source": "naver-stats",         # 출처 (demo / import /
                                       #  naver-stats / tistory-stats /
                                       #  search-console 등)
      "blog": "buyi-canvas",           # blogs.BLOGS_INFO 키
      "views": 1234,                   # 조회수 (모르면 None)
      "visitors": 567,                 # 방문자 (모르면 None)
      "referrers": {"검색": 300, "직접": 100,
                    "외부링크": 50, "기타": 17},   # 모르면 값 None
      "top_posts": [{"title": "...", "views": 99, "url": "https://..."}],
      "collected_at": "2026-12-16T21:00:00",       # 수집 시각 (항상)
      "status": "ok",                  # "ok" | "failed"
      "error": "",                     # 실패 사유 / 부분 수집 안내
    }

데이터 파일 기본 위치는 프로그램 폴더(blog-draft-program/)의
``stats_data.json`` 이며, 모든 함수가 경로 인자로 바꿀 수 있다.
"""
from __future__ import annotations

import csv
import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from .blogs import BLOGS_INFO, get_blog
from .browser_common import CAPTCHA_TEXTS, LOGIN_TEXTS, body_text

# 프로그램 폴더(패키지의 부모) 기준 기본 데이터 파일
DEFAULT_STORE_PATH = Path(__file__).resolve().parents[1] / "stats_data.json"

REFERRER_KEYS = ("검색", "직접", "외부링크", "기타")
# CSV 헤더(영문) -> referrers 키
_CSV_REFERRER_COLUMNS = {
    "search": "검색", "direct": "직접",
    "external": "외부링크", "other": "기타",
}
# 블로그 한국어 이름 -> 키 (가져오기 파일에서 이름으로 적어도 되게)
_BLOG_NAME_TO_KEY = {info.name: key for key, info in BLOGS_INFO.items()}


# --------------------------------------------------------------------------
# 레코드 정규화
# --------------------------------------------------------------------------

def _to_int(value) -> int | None:
    """숫자/콤마 문자열을 int로. 비었거나 해석 불가면 None (0으로 위장 금지)."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    try:
        return int(float(text))
    except ValueError:
        return None


def _blog_key(value) -> str:
    text = str(value or "").strip()
    return _BLOG_NAME_TO_KEY.get(text, text)


def normalize_record(record: dict) -> dict:
    """레코드를 표준 형식으로 정리한다. 없는 값은 None/빈 값으로 둔다."""
    if not isinstance(record, dict):
        raise ValueError(f"레코드는 dict여야 합니다: {type(record).__name__}")
    raw_ref = record.get("referrers") or {}
    referrers = {key: _to_int(raw_ref.get(key)) for key in REFERRER_KEYS}
    top_posts = []
    for post in record.get("top_posts") or []:
        if not isinstance(post, dict):
            continue
        top_posts.append({
            "title": str(post.get("title") or ""),
            "views": _to_int(post.get("views")) or 0,
            "url": str(post.get("url") or ""),
        })
    status = str(record.get("status") or "ok").strip().lower()
    if status not in ("ok", "failed"):
        status = "failed"
    return {
        "date": str(record.get("date") or "").strip(),
        "source": str(record.get("source") or "").strip() or "unknown",
        "blog": _blog_key(record.get("blog")),
        "views": _to_int(record.get("views")),
        "visitors": _to_int(record.get("visitors")),
        "referrers": referrers,
        "top_posts": top_posts,
        "collected_at": str(record.get("collected_at") or "").strip(),
        "status": status,
        "error": str(record.get("error") or ""),
    }


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _failed_record(*, blog: str, source: str, error: str,
                   on_date: str | None = None) -> dict:
    """실패 레코드. 숫자는 None으로 비워 옛 숫자와 섞이지 않게 한다."""
    return normalize_record({
        "date": on_date or date.today().isoformat(),
        "source": source,
        "blog": blog,
        "views": None,
        "visitors": None,
        "referrers": {key: None for key in REFERRER_KEYS},
        "top_posts": [],
        "collected_at": _now_iso(),
        "status": "failed",
        "error": error,
    })


# --------------------------------------------------------------------------
# 저장소 (로컬 JSON)
# --------------------------------------------------------------------------

def _store_path(path) -> Path:
    return Path(path) if path else DEFAULT_STORE_PATH


def load_store(path=None) -> list[dict]:
    """저장 파일에서 레코드 목록을 읽는다. 파일이 없으면 빈 목록.

    파일이 깨졌으면 조용히 비우지 않고 ValueError를 낸다
    (쌓인 통계를 실수로 덮어쓰는 사고 방지).
    """
    store = _store_path(path)
    if not store.is_file():
        return []
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"통계 파일을 읽지 못했습니다: {store} ({e})") from e
    if isinstance(data, dict):
        data = data.get("records", [])
    if not isinstance(data, list):
        raise ValueError(f"통계 파일 형식이 올바르지 않습니다(목록 아님): {store}")
    return [normalize_record(r) for r in data]


def _write_store(path, records: list[dict]) -> None:
    store = _store_path(path)
    store.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(records,
                       key=lambda r: (r["date"], r["blog"], r["source"]))
    tmp = store.with_suffix(store.suffix + ".tmp")
    tmp.write_text(json.dumps(ordered, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    tmp.replace(store)  # 중간에 꺼져도 기존 파일이 깨지지 않게


def save_record(path, record: dict) -> dict:
    """레코드 1건을 저장한다. 같은 date+source+blog가 있으면 교체한다.

    반환값은 정규화된 저장 레코드.
    """
    normalized = normalize_record(record)
    if not normalized["date"]:
        raise ValueError("레코드에 date가 없습니다")
    if not normalized["collected_at"]:
        normalized["collected_at"] = _now_iso()
    records = load_store(path)
    key = (normalized["date"], normalized["source"], normalized["blog"])
    records = [r for r in records
               if (r["date"], r["source"], r["blog"]) != key]
    records.append(normalized)
    _write_store(path, records)
    return normalized


def import_records(path, file) -> int:
    """외부 파일(JSON 리스트 또는 CSV)에서 레코드를 가져와 저장한다.

    - JSON: 레코드 dict의 리스트 (또는 {"records": [...]})
    - CSV 헤더: date,blog,views,visitors,search,direct,external,other
      (source·collected_at 열이 있으면 함께 읽고, 없으면
       source="import", collected_at=가져온 시각)
    - blog 열은 키(buyi-canvas 등)나 한국어 이름(부의 캔버스) 모두 가능.
    - 같은 date+source+blog는 기존 레코드를 교체한다 (save_record와 동일).

    반환값은 가져온 레코드 수. 형식이 깨진 행은 건너뛰지 않고
    ValueError로 알린다 (잘못 옮긴 숫자를 조용히 버리지 않기 위해).
    """
    src = Path(file)
    if not src.is_file():
        raise ValueError(f"가져올 파일이 없습니다: {src}")
    suffix = src.suffix.lower()
    if suffix == ".csv":
        imported = _read_csv_records(src)
    elif suffix == ".json":
        imported = _read_json_records(src)
    else:
        # 확장자가 없으면 내용 첫 글자로 판별
        head = src.read_text(encoding="utf-8-sig").lstrip()[:1]
        imported = (_read_json_records(src) if head in "[{"
                    else _read_csv_records(src))

    records = load_store(path)
    by_key = {(r["date"], r["source"], r["blog"]): r for r in records}
    for record in imported:
        by_key[(record["date"], record["source"], record["blog"])] = record
    _write_store(path, list(by_key.values()))
    return len(imported)


def _read_json_records(src: Path) -> list[dict]:
    try:
        data = json.loads(src.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"JSON을 읽지 못했습니다: {src} ({e})") from e
    if isinstance(data, dict):
        data = data.get("records", [])
    if not isinstance(data, list):
        raise ValueError(f"JSON은 레코드 리스트여야 합니다: {src}")
    out = []
    for i, raw in enumerate(data, 1):
        record = normalize_record(raw)
        if not record["date"]:
            raise ValueError(f"{src} {i}번째 레코드에 date가 없습니다")
        if record["source"] == "unknown":
            record["source"] = "import"
        if not record["collected_at"]:
            record["collected_at"] = _now_iso()
        out.append(record)
    return out


def _read_csv_records(src: Path) -> list[dict]:
    out = []
    with src.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "date" not in reader.fieldnames:
            raise ValueError(
                f"CSV 헤더에 date가 필요합니다: {src} "
                "(date,blog,views,visitors,search,direct,external,other)")
        for i, row in enumerate(reader, 2):  # 헤더가 1행
            if not any((v or "").strip() for v in row.values()):
                continue  # 빈 줄
            if not (row.get("date") or "").strip():
                raise ValueError(f"{src} {i}행에 date가 없습니다")
            referrers = {key: None for key in REFERRER_KEYS}
            for column, key in _CSV_REFERRER_COLUMNS.items():
                referrers[key] = _to_int(row.get(column))
            out.append(normalize_record({
                "date": row.get("date"),
                "source": (row.get("source") or "").strip() or "import",
                "blog": row.get("blog"),
                "views": row.get("views"),
                "visitors": row.get("visitors"),
                "referrers": referrers,
                "top_posts": [],
                "collected_at": (row.get("collected_at") or "").strip()
                                or _now_iso(),
                "status": (row.get("status") or "ok").strip() or "ok",
                "error": row.get("error") or "",
            }))
    return out


# --------------------------------------------------------------------------
# 집계
# --------------------------------------------------------------------------

def _parse_date(text: str) -> date | None:
    try:
        return date.fromisoformat(str(text).strip()[:10])
    except ValueError:
        return None


def _change(current: int, previous: int) -> tuple[int, float | None]:
    """(증감 절대값, 증감률 %). 전기간이 0이면 비율은 None (신규/변화없음)."""
    diff = current - previous
    pct = (diff / previous * 100.0) if previous else None
    return diff, pct


def _summarize(records: list[dict], prev_records: list[dict],
               start: date, days: int) -> dict:
    """기간 레코드(성공분만) 합계·증감·유입 비율·인기 글·날짜별 추이."""
    views = sum(r["views"] or 0 for r in records)
    visitors = sum(r["visitors"] or 0 for r in records)
    prev_views = sum(r["views"] or 0 for r in prev_records)
    prev_visitors = sum(r["visitors"] or 0 for r in prev_records)
    views_diff, views_pct = _change(views, prev_views)
    visitors_diff, visitors_pct = _change(visitors, prev_visitors)

    referrers = {key: sum((r["referrers"].get(key) or 0) for r in records)
                 for key in REFERRER_KEYS}
    ref_total = sum(referrers.values())
    referrer_ratios = {
        key: (referrers[key] / ref_total if ref_total else 0.0)
        for key in REFERRER_KEYS
    }

    # 인기 글: (블로그, 제목, URL)별로 기간 조회수 합산.
    # 레코드의 top_posts는 그날의 조회수로 본다.
    post_totals: dict[tuple, dict] = {}
    for r in records:
        for post in r["top_posts"]:
            key = (r["blog"], post["title"], post["url"])
            entry = post_totals.setdefault(key, {
                "blog": r["blog"], "title": post["title"],
                "url": post["url"], "views": 0,
            })
            entry["views"] += post["views"]
    top_posts = sorted(post_totals.values(),
                       key=lambda p: (-p["views"], p["title"]))[:5]

    daily_map = {}
    for r in records:
        day = daily_map.setdefault(r["date"], {"date": r["date"],
                                               "views": 0, "visitors": 0})
        day["views"] += r["views"] or 0
        day["visitors"] += r["visitors"] or 0
    daily = []
    for offset in range(days):
        iso = (start + timedelta(days=offset)).isoformat()
        daily.append(daily_map.get(iso, {"date": iso, "views": 0,
                                         "visitors": 0}))

    collected = [r["collected_at"] for r in records if r["collected_at"]]
    return {
        "views": views,
        "visitors": visitors,
        "prev_views": prev_views,
        "prev_visitors": prev_visitors,
        "views_change": views_diff,
        "views_change_pct": views_pct,
        "visitors_change": visitors_diff,
        "visitors_change_pct": visitors_pct,
        "referrers": referrers,
        "referrer_ratios": referrer_ratios,
        "top_posts": top_posts,
        "daily": daily,
        "record_count": len(records),
        "sources": sorted({r["source"] for r in records}),
        "latest_collected_at": max(collected) if collected else "",
    }


def aggregate(records: list[dict], days: int = 7,
              end_date: str | date | None = None) -> dict:
    """최근 ``days``일 집계: 블로그별 합계·전기간 대비 증감·유입 비율·
    인기 글 상위 5·날짜별 추이.

    기간 기준일(end_date)은 기본값으로 레코드 중 가장 최근 날짜를 쓴다
    (가져온 과거 데이터도 그대로 볼 수 있게). 레코드가 없으면 오늘.
    전기간은 그 직전 ``days``일이다. 실패 레코드는 합계에서 빼고
    ``failed`` 목록에 따로 담는다 — 출처별 최신 레코드가 실패인 것만
    현재 실패로 센다(다음 수집에서 성공하면 실패 표시가 풀린다).
    """
    if days < 1:
        raise ValueError("days는 1 이상이어야 합니다")
    normalized = [normalize_record(r) for r in records]
    dated = [(d, r) for r in normalized if (d := _parse_date(r["date"]))]

    if isinstance(end_date, str):
        end = _parse_date(end_date) or date.today()
    elif isinstance(end_date, date):
        end = end_date
    elif dated:
        end = max(d for d, _ in dated)
    else:
        end = date.today()
    start = end - timedelta(days=days - 1)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)

    in_period = [r for d, r in dated if start <= d <= end]
    in_prev = [r for d, r in dated if prev_start <= d <= prev_end]
    ok = [r for r in in_period if r["status"] == "ok"]
    prev_ok = [r for r in in_prev if r["status"] == "ok"]

    # 출처(source+blog)별 최신 레코드가 실패면 현재 실패로 표시
    latest: dict[tuple, dict] = {}
    for r in in_period:
        key = (r["source"], r["blog"])
        stamp = (r["date"], r["collected_at"])
        if key not in latest or stamp >= (latest[key]["date"],
                                          latest[key]["collected_at"]):
            latest[key] = r
    failed = sorted((r for r in latest.values() if r["status"] == "failed"),
                    key=lambda r: (r["blog"], r["source"]))

    blogs = {}
    for key, info in BLOGS_INFO.items():
        summary = _summarize([r for r in ok if r["blog"] == key],
                             [r for r in prev_ok if r["blog"] == key],
                             start, days)
        summary["blog"] = key
        summary["name"] = info.name
        summary["failed"] = [r for r in failed if r["blog"] == key]
        blogs[key] = summary

    total = _summarize(ok, prev_ok, start, days)
    return {
        "days": days,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "prev_start_date": prev_start.isoformat(),
        "prev_end_date": prev_end.isoformat(),
        "total": total,
        "blogs": blogs,
        "failed": failed,
        "failed_source_count": len(failed),
        "is_demo": any(r["source"] == "demo"
                       or r["source"].startswith("demo-")
                       for r in in_period),
        "sources": total["sources"],
        "latest_collected_at": total["latest_collected_at"],
    }


# --------------------------------------------------------------------------
# 데모 데이터 (실제 숫자가 아님을 source와 제목으로 분명히 표시)
# --------------------------------------------------------------------------

_DEMO_BASE = {  # 블로그별 하루 조회수 대략치 (데모용 가상값)
    "buyi-canvas": 420, "wondercode": 260,
    "nakchal": 180, "body-revive": 140,
}
_DEMO_TITLES = {
    "buyi-canvas": ["[데모] 청년 월세 지원 신청 조건 정리",
                    "[데모] 연말정산 환급 미리 계산하기",
                    "[데모] 최저임금 월급 환산표"],
    "wondercode": ["[데모] AI 이미지 생성 무료 도구 비교",
                   "[데모] 스마트스토어 시작 체크리스트",
                   "[데모] 해외 구매대행 첫걸음"],
    "nakchal": ["[데모] 경매 입찰 전 보는 서류 3종",
                "[데모] 강남 아파트 유찰 사례 분석",
                "[데모] 명도 절차 한눈에 보기"],
    "body-revive": ["[데모] 회전근개 통증 스트레칭",
                    "[데모] 거북목 자세 교정 운동",
                    "[데모] 허리 통증 일상 관리법"],
}
_DEMO_REFERRER_SHARE = {"검색": 0.55, "직접": 0.20, "외부링크": 0.15,
                        "기타": 0.10}


def demo_records(days: int = 30) -> list[dict]:
    """데모용 샘플 레코드 생성. **실제 통계가 아니다.**

    오늘부터 거꾸로 ``days``일 × 블로그 4곳, source="demo",
    제목에도 [데모]를 붙인다. 수집 실패 표시 예시로
    source="demo-search-console" 실패 레코드 1건을 함께 넣는다.
    """
    today = date.today()
    records = []
    for key, info in BLOGS_INFO.items():
        base = _DEMO_BASE[key]
        for offset in range(days - 1, -1, -1):
            day = today - timedelta(days=offset)
            # 완만한 증가 + 주간 패턴 + 블로그별 위상 (결정적 가상값)
            trend = 1.0 + (days - 1 - offset) * 0.008
            weekly = 1.0 + 0.18 * math.sin(day.weekday() / 7 * 2 * math.pi)
            wave = 1.0 + 0.12 * math.sin(offset * 0.9 + len(key))
            views = max(1, round(base * trend * weekly * wave))
            visitors = max(1, round(views * 0.72))
            referrers = {k: round(visitors * share)
                         for k, share in _DEMO_REFERRER_SHARE.items()}
            referrers["검색"] += visitors - sum(referrers.values())
            top_posts = [
                {"title": title,
                 "views": max(1, round(views * share)),
                 "url": info.home_url}
                for title, share in zip(_DEMO_TITLES[key],
                                        (0.22, 0.14, 0.09))
            ]
            records.append(normalize_record({
                "date": day.isoformat(),
                "source": "demo",
                "blog": key,
                "views": views,
                "visitors": visitors,
                "referrers": referrers,
                "top_posts": top_posts,
                "collected_at": f"{day.isoformat()}T09:00:00",
                "status": "ok",
                "error": "",
            }))
    records.append(_failed_record(
        blog="body-revive", source="demo-search-console",
        error="데모: 수집 실패 표시 예시입니다 (실제 실패 아님)."))
    return records


# --------------------------------------------------------------------------
# 화면 읽기 수집 (로그인된 크롬 프로필, 읽기 전용)
# --------------------------------------------------------------------------

_NUMBER = r"([0-9][0-9,]*)"
_VIEWS_PATTERNS = [
    re.compile(r"(?:오늘\s*)?조회수\s*[:：]?\s*" + _NUMBER),
    re.compile(r"조회\s*[:：]\s*" + _NUMBER),
    re.compile(_NUMBER + r"\s*회\s*조회"),
]
_VISITORS_PATTERNS = [
    re.compile(r"(?:순\s*)?방문자(?:수)?\s*[:：]?\s*" + _NUMBER),
    re.compile(r"방문수\s*[:：]?\s*" + _NUMBER),
    re.compile(r"유입(?:량|수)?\s*[:：]\s*" + _NUMBER),
]


def _extract(patterns: list[re.Pattern], text: str) -> int | None:
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            return _to_int(match.group(1))
    return None


def collect_stats(page, blog_key: str) -> dict:
    """통계 페이지를 한 번 열어 조회수/방문자 숫자를 읽어 레코드로 반환.

    **하루 1회 이하, 사용자가 버튼을 눌렀을 때만 호출할 것.**
    자동 반복 조회·자동 재시도 코드는 넣지 않는다 (SPEC 10절 —
    짧은 시간에 통계 페이지를 계속 여는 행동은 계정 제재·차단 사유).

    blogs.get_blog(blog_key).stats_url 로 진입해 화면 텍스트에서
    정규식으로 숫자를 추출한다. 로그인 풀림·캡챠·숫자 미발견이면
    status="failed" 레코드를 반환한다 (옛 숫자로 숨기지 않음,
    collected_at은 항상 기록). 유입경로·인기 글은 화면 구조가
    확정되기 전이라 비워 둔다 (probe로 확정 후 확장).
    저장은 호출자가 save_record로 한다.
    """
    info = get_blog(blog_key)
    source = f"{info.platform}-stats"
    try:
        page.goto(info.stats_url)
        try:
            page.wait_for_timeout(1500)
        except Exception:
            pass
        text = body_text(page)
    except Exception as e:  # 이동 실패 등 — 실패로 기록하고 중단
        return _failed_record(
            blog=blog_key, source=source,
            error=f"통계 페이지를 열지 못했습니다: {e}")
    if any(t in text for t in CAPTCHA_TEXTS):
        return _failed_record(
            blog=blog_key, source=source,
            error="캡챠가 떴습니다 — 자동으로 풀지 않고 중단합니다.")
    if any(t in text for t in LOGIN_TEXTS) or "nid.naver.com" in (page.url or ""):
        return _failed_record(
            blog=blog_key, source=source,
            error="로그인이 풀린 것으로 보입니다 — 사용자가 직접 로그인한 뒤 "
                  "다시 눌러 주세요.")

    views = _extract(_VIEWS_PATTERNS, text)
    visitors = _extract(_VISITORS_PATTERNS, text)
    if views is None and visitors is None:
        return _failed_record(
            blog=blog_key, source=source,
            error="화면에서 조회수/방문자 숫자를 찾지 못했습니다 "
                  "(화면 구조 변경 가능 — probe 명령으로 덤프해 확인하세요).")
    missing = [name for name, value in (("조회수", views), ("방문자", visitors))
               if value is None]
    return normalize_record({
        "date": date.today().isoformat(),
        "source": source,
        "blog": blog_key,
        "views": views,
        "visitors": visitors,
        "referrers": {key: None for key in REFERRER_KEYS},
        "top_posts": [],
        "collected_at": _now_iso(),
        "status": "ok",
        "error": (f"부분 수집: {'·'.join(missing)} 숫자를 찾지 못했습니다."
                  if missing else ""),
    })


# --------------------------------------------------------------------------
# Google Search Console (공식 API, 토큰 파일이 있을 때만)
# --------------------------------------------------------------------------

_SEARCH_CONSOLE_API = ("https://www.googleapis.com/webmasters/v3/sites/"
                       "{site}/searchAnalytics/query")


def search_console_record(site_url: str, token_path,
                          blog: str = "",
                          on_date: str | None = None) -> dict:
    """Search Console에서 하루치 구글 검색 클릭을 읽어 레코드로 반환.

    토큰 파일이 있을 때만 REST 조회한다 (표준 라이브러리 urllib만 사용).
    토큰 파일 형식: ``{"access_token": "..."}`` JSON 또는 토큰 문자열만
    담은 텍스트. OAuth 인증·토큰 발급/갱신은 이 함수가 하지 않는다 —
    토큰이 없거나 만료됐으면 status="failed" 레코드와 안내를 반환한다.

    Search Console 데이터는 2~3일 지연되므로 기본 조회일은 3일 전이다.
    views에는 클릭수(실제 유입), referrers["검색"]에도 같은 값을 넣고,
    노출수는 레코드 형식에 자리가 없어 넣지 않는다(visitors=None).
    인기 글은 페이지별 클릭 상위 5편(제목 자리에 URL).
    """
    target = on_date or (date.today() - timedelta(days=3)).isoformat()
    token_file = Path(token_path) if token_path else None
    if token_file is None or not token_file.is_file():
        return _failed_record(
            blog=blog, source="search-console", on_date=target,
            error="Search Console 토큰 파일이 없습니다. 구글 계정 OAuth 인증 후 "
                  "access_token을 담은 JSON 파일을 지정하세요 "
                  "(비밀번호는 프로그램에 넣지 않습니다).")
    try:
        raw = token_file.read_text(encoding="utf-8").strip()
        token = ""
        if raw.startswith("{"):
            token = str(json.loads(raw).get("access_token") or "").strip()
        else:
            token = raw
    except (OSError, json.JSONDecodeError) as e:
        return _failed_record(
            blog=blog, source="search-console", on_date=target,
            error=f"토큰 파일을 읽지 못했습니다: {e}")
    if not token:
        return _failed_record(
            blog=blog, source="search-console", on_date=target,
            error="토큰 파일에 access_token이 없습니다. OAuth 인증 후 다시 "
                  "발급해 넣어 주세요.")

    url = _SEARCH_CONSOLE_API.format(
        site=urllib.parse.quote(site_url, safe=""))
    body = json.dumps({
        "startDate": target, "endDate": target,
        "dimensions": ["page"], "rowLimit": 25,
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        hint = ("토큰이 만료됐을 수 있습니다 — 다시 발급하세요."
                if e.code in (401, 403) else "")
        return _failed_record(
            blog=blog, source="search-console", on_date=target,
            error=f"Search Console 조회 실패 (HTTP {e.code}). {hint}".strip())
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        return _failed_record(
            blog=blog, source="search-console", on_date=target,
            error=f"Search Console 조회 실패: {e}")

    rows = payload.get("rows") or []
    clicks = sum(int(row.get("clicks") or 0) for row in rows)
    top_posts = sorted(
        ({"title": (row.get("keys") or [""])[0],
          "views": int(row.get("clicks") or 0),
          "url": (row.get("keys") or [""])[0]} for row in rows),
        key=lambda p: -p["views"])[:5]
    return normalize_record({
        "date": target,
        "source": "search-console",
        "blog": blog,
        "views": clicks,
        "visitors": None,
        "referrers": {"검색": clicks, "직접": None,
                      "외부링크": None, "기타": None},
        "top_posts": top_posts,
        "collected_at": _now_iso(),
        "status": "ok",
        "error": "",
    })
