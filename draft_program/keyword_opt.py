"""업리카(Uplika) 키워드 판정 데이터를 제목·태그 점검에 반영한다.

데이터 출처와 경계
------------------
- 업리카 네이버 키워드 도구에서 측정한 값(월간 검색량·문서수·비율·판정)을
  사람이 원고 패키지에 옮겨 적는 방식이다. 프로그램이 업리카에 자동 로그인하거나
  키워드를 대량 조회하지 않는다 (계정 제재·쿼터 보호, 오프라인 동작).
- 입력 위치 (둘 중 하나, 둘 다 있으면 meta.yaml 우선):
  1) meta.yaml 의 ``keywords:`` 항목
  2) 패키지 폴더의 ``keywords.json`` 또는 ``keywords.csv`` (업리카 측정 기록 옮김)
- 최적화 점검은 **경고**다. 제목·태그를 프로그램이 임의로 바꾸지 않고,
  임시저장을 막지도 않는다. 다만 데이터 형식이 깨졌으면 오류로 보고한다
  (잘못 옮긴 숫자로 판정하는 것 방지).

meta.yaml 예시::

    keywords:
      source: uplika
      measured_at: 2026-12-16
      primary: "청년 월세 지원"          # 이 글의 대표 키워드
      candidates:
        - {keyword: "청년 월세 지원", search_volume: 58800,
           document_count: 268497, ratio: 0.22}
        - {keyword: "청년지원금", search_volume: 25390,
           document_count: 1464579, ratio: 0.02, verdict: wall}

비율(ratio) = 검색량 / 문서수. 높을수록 검색자 대비 글쓴이가 적다.
ratio를 안 적으면 검색량·문서수로 계산한다. 적어 둔 ratio와 계산값이
크게 다르면(상대 오차 20% 초과) 옮겨 적기 오류로 경고한다.

등급 기준 (2026-12-16 실측 분포 기준):
  ratio >= 0.10  좋음   (청년 월세 지원 0.22, 도수치료 실비 0.13)
  ratio >= 0.03  보통   (청년 적금 0.07, 국내 배당주 순위 0.07, 장요근 스트레칭 0.05)
  ratio >= 0.01  어려움 (청년지원금 0.02)
  ratio <  0.01  포화   (부동산경매 0.01 미만, 어깨통증·스트레칭 등 대표 키워드)
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

# 등급 경계 (위 docstring 근거)
RATIO_GOOD = 0.10
RATIO_OK = 0.03
RATIO_HARD = 0.01
# 대표 키워드를 제목 앞부분에 두는 기준: 정규화 제목 앞 15자 안에 시작
TITLE_FRONT_CHARS = 15
# 대안 제안: 후보 비율이 대표의 3배 이상이고 검색량이 이 이상이면 제안
ALT_RATIO_MULTIPLE = 3.0
ALT_MIN_VOLUME = 300

_VERDICT_ALIASES = {
    "candidate": "candidate", "후보": "candidate", "추천": "candidate",
    "wall": "wall", "포화": "wall", "벽": "wall",
    "saturated": "saturated", "saturated?": "saturated",
}


def normalize(text: object) -> str:
    """공백·구두점을 지운 비교용 문자열 (한글/영숫자만)."""
    return re.sub(r"[^0-9a-z가-힣]", "", str(text).lower())


def grade_for_ratio(ratio: float | None) -> str:
    if ratio is None:
        return "미측정"
    if ratio >= RATIO_GOOD:
        return "좋음"
    if ratio >= RATIO_OK:
        return "보통"
    if ratio >= RATIO_HARD:
        return "어려움"
    return "포화"


@dataclass
class KeywordMetric:
    keyword: str
    search_volume: int | None = None      # 월간 검색량
    document_count: int | None = None     # 경쟁 문서수
    ratio: float | None = None            # 검색량 / 문서수
    verdict: str = ""                     # 업리카 판정 (candidate|wall|saturated)

    @property
    def grade(self) -> str:
        return grade_for_ratio(self.ratio)

    @property
    def saturated(self) -> bool:
        return self.verdict in ("wall", "saturated") or (
            self.ratio is not None and self.ratio < RATIO_HARD)

    def label(self) -> str:
        bits = [self.keyword]
        if self.search_volume is not None:
            bits.append(f"검색량 {self.search_volume:,}")
        if self.document_count is not None:
            bits.append(f"문서 {self.document_count:,}")
        if self.ratio is not None:
            bits.append(f"비율 {self.ratio:.2f}")
        bits.append(f"등급 {self.grade}")
        if self.verdict:
            bits.append(f"판정 {self.verdict}")
        return " · ".join(bits)


@dataclass
class KeywordReport:
    primary: KeywordMetric | None = None
    candidates: list[KeywordMetric] = field(default_factory=list)
    source: str = ""
    measured_at: str = ""
    warnings: list[str] = field(default_factory=list)   # 최적화 제안 (비차단)
    errors: list[str] = field(default_factory=list)     # 데이터 형식 오류
    suggestions: list[str] = field(default_factory=list)
    has_data: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors

    def ranked(self) -> list[KeywordMetric]:
        """비율 높은 순, 같으면 검색량 높은 순."""
        return sorted(
            self.candidates,
            key=lambda m: (m.ratio if m.ratio is not None else -1,
                           m.search_volume or 0),
            reverse=True)

    def to_text(self) -> str:
        if not self.has_data:
            return ("키워드 판정 데이터 없음 — meta.yaml keywords: 또는 "
                    "keywords.json/csv에 업리카 측정값을 넣으면 제목·태그를 점검합니다.")
        lines = []
        head = "키워드 최적화 점검"
        if self.source:
            head += f" (출처 {self.source}"
            head += f", 측정 {self.measured_at})" if self.measured_at else ")"
        lines.append(head)
        if self.primary:
            lines.append(f"대표 키워드: {self.primary.label()}")
        if self.candidates:
            lines.append("후보 순위 (비율순):")
            for i, m in enumerate(self.ranked(), 1):
                lines.append(f"  {i}. {m.label()}")
        for s in self.suggestions:
            lines.append(f"  → {s}")
        for w in self.warnings:
            lines.append(f"  ⚠ {w}")
        for e in self.errors:
            lines.append(f"  ✗ {e}")
        if not self.warnings and not self.errors:
            lines.append("  ✓ 제목·태그가 판정 데이터와 어긋나지 않습니다.")
        return "\n".join(lines)


def _to_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("숫자가 아닙니다")
    if isinstance(value, (int, float)):
        return int(value)
    cleaned = str(value).replace(",", "").replace(" ", "").strip()
    return int(float(cleaned)) if cleaned else None


def _to_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("숫자가 아닙니다")
    return float(str(value).replace(",", "").strip())


def _metric_from(raw: object, report: KeywordReport) -> KeywordMetric | None:
    if isinstance(raw, str):
        return KeywordMetric(keyword=raw.strip()) if raw.strip() else None
    if not isinstance(raw, dict):
        report.errors.append(f"keywords.candidates 항목 형식이 잘못됐습니다: {raw!r}")
        return None
    keyword = str(raw.get("keyword") or raw.get("키워드") or "").strip()
    if not keyword:
        report.errors.append(f"keywords.candidates에 keyword가 없습니다: {raw!r}")
        return None
    try:
        volume = _to_int(raw.get("search_volume", raw.get("검색량")))
        docs = _to_int(raw.get("document_count", raw.get("문서수")))
        ratio = _to_float(raw.get("ratio", raw.get("비율")))
    except (ValueError, TypeError):
        report.errors.append(f"키워드 {keyword!r}의 숫자 형식이 잘못됐습니다: {raw!r}")
        return None
    if (volume is not None and volume < 0) or (docs is not None and docs < 0):
        report.errors.append(f"키워드 {keyword!r}의 검색량·문서수는 음수일 수 없습니다.")
        return None
    computed = (volume / docs) if (volume is not None and docs) else None
    if ratio is None:
        ratio = computed
    elif computed is not None and computed > 0:
        # 옮겨 적기 오류 점검: 적힌 비율과 계산값이 크게 다르면 경고
        if abs(ratio - computed) / computed > 0.20:
            report.warnings.append(
                f"키워드 {keyword!r}의 ratio({ratio:.2f})가 검색량÷문서수"
                f"({computed:.3f})와 다릅니다. 업리카 측정값을 다시 확인하세요.")
    verdict_raw = str(raw.get("verdict") or raw.get("판정") or "").strip().lower()
    verdict = _VERDICT_ALIASES.get(verdict_raw, verdict_raw)
    return KeywordMetric(keyword=keyword, search_volume=volume,
                         document_count=docs, ratio=ratio, verdict=verdict)


def _load_sidecar(root: Path, report: KeywordReport) -> dict | None:
    """keywords.json / keywords.csv 가 있으면 dict 형태로 읽는다."""
    json_path = root / "keywords.json"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            report.errors.append(f"keywords.json 읽기 실패: {e}")
            return None
        if isinstance(data, list):
            return {"candidates": data}
        if isinstance(data, dict):
            return data
        report.errors.append("keywords.json 형식이 잘못됐습니다 (목록 또는 매핑이어야 함).")
        return None
    csv_path = root / "keywords.csv"
    if csv_path.is_file():
        try:
            with csv_path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        except OSError as e:
            report.errors.append(f"keywords.csv 읽기 실패: {e}")
            return None
        return {"candidates": rows}
    return None


def analyze_keywords(meta: dict, root: str | Path) -> KeywordReport:
    """meta(제목·태그 포함)와 패키지 폴더로 키워드 최적화 점검을 한다."""
    report = KeywordReport()
    root = Path(root)

    raw = meta.get("keywords")
    if raw is None:
        raw = _load_sidecar(root, report)
    if raw is None:
        return report  # 데이터 없음: 점검 생략 (기존 패키지 그대로 통과)
    if isinstance(raw, list):
        raw = {"candidates": raw}
    if not isinstance(raw, dict):
        report.errors.append("keywords 형식이 잘못됐습니다 (매핑이어야 함).")
        report.has_data = True
        return report

    report.has_data = True
    report.source = str(raw.get("source") or "").strip()
    report.measured_at = str(raw.get("measured_at") or "").strip()
    if not report.measured_at:
        report.warnings.append(
            "keywords.measured_at(측정일)이 없습니다. 오래된 판정인지 알 수 없으니 적어 두세요.")

    candidates_raw = raw.get("candidates") or []
    if not isinstance(candidates_raw, list):
        report.errors.append("keywords.candidates는 목록이어야 합니다.")
        candidates_raw = []
    seen: dict[str, KeywordMetric] = {}
    for item in candidates_raw:
        metric = _metric_from(item, report)
        if metric is None:
            continue
        key = normalize(metric.keyword)
        if key in seen:
            report.warnings.append(f"후보 키워드가 중복됩니다: {metric.keyword!r}")
            continue
        seen[key] = metric
        report.candidates.append(metric)

    primary_name = str(raw.get("primary") or "").strip()
    if primary_name:
        report.primary = seen.get(normalize(primary_name))
        if report.primary is None:
            # 후보에 없는 대표 키워드: 측정값 없이 이름만으로 점검
            report.primary = KeywordMetric(keyword=primary_name)
            report.warnings.append(
                f"대표 키워드 {primary_name!r}의 측정값이 candidates에 없습니다. "
                "업리카에서 측정해 검색량·문서수를 넣어 주세요.")
    elif report.candidates:
        report.primary = report.ranked()[0]
        report.suggestions.append(
            f"primary가 없어 비율 1위 {report.primary.keyword!r}를 대표로 보고 점검했습니다. "
            "meta.yaml keywords.primary에 확정해 두세요.")
    else:
        report.warnings.append("keywords에 후보가 비어 있습니다. 측정값을 넣어 주세요.")
        return report

    _check_title(meta, report)
    _check_tags(meta, report)
    _check_alternatives(report)
    return report


def _check_title(meta: dict, report: KeywordReport) -> None:
    primary = report.primary
    if primary is None:
        return
    title = str(meta.get("title") or "").strip()
    if not title:
        return  # 제목 누락은 package 검증이 이미 잡는다
    norm_title, norm_kw = normalize(title), normalize(primary.keyword)
    pos = norm_title.find(norm_kw) if norm_kw else -1
    if pos < 0:
        # 핵심 토큰(2자 이상)이 제목에 일부라도 있는지
        tokens = [t for t in re.split(r"\s+", primary.keyword) if len(t) >= 2]
        present = [t for t in tokens if normalize(t) in norm_title]
        if present:
            report.warnings.append(
                f"제목에 대표 키워드 {primary.keyword!r}가 그대로 없습니다 "
                f"(일부만 있음: {', '.join(present)}). 검색 의도가 갈리니 "
                "대표 키워드 표현을 제목에 그대로 넣는 쪽을 검토하세요.")
        else:
            report.warnings.append(
                f"제목에 대표 키워드 {primary.keyword!r}가 없습니다. "
                f"비율 {primary.ratio:.2f}({primary.grade})인 키워드라 제목 앞부분에 "
                "넣어야 판정 데이터가 살아납니다." if primary.ratio is not None else
                f"제목에 대표 키워드 {primary.keyword!r}가 없습니다.")
        report.suggestions.append(
            f"제목안: \"{primary.keyword} — {title}\" (앞배치 후 사람이 다듬을 것)")
    elif pos > TITLE_FRONT_CHARS:
        report.warnings.append(
            f"대표 키워드 {primary.keyword!r}가 제목 뒤쪽(정규화 {pos}자째)에 있습니다. "
            "앞부분으로 옮기는 쪽이 검색 노출에 유리합니다.")
    if primary.saturated:
        report.warnings.append(
            f"대표 키워드 {primary.keyword!r}는 포화 판정입니다"
            f"({primary.label()}). 대표 키워드 정면 경쟁 대신 절차·비용·부위처럼 "
            "의도를 좁힌 롱테일을 대표로 바꾸는 것을 검토하세요.")


def _check_tags(meta: dict, report: KeywordReport) -> None:
    tags = meta.get("tags") or []
    if not isinstance(tags, list):
        return
    norm_tags = {normalize(t) for t in tags}
    primary = report.primary
    if primary and normalize(primary.keyword) not in norm_tags:
        report.warnings.append(
            f"태그에 대표 키워드 {primary.keyword!r}가 없습니다. 태그 1개를 대표 키워드로 교체하세요.")
    # 포화 키워드가 태그 자리를 차지하고 있으면 알린다
    for m in report.candidates:
        if m.saturated and normalize(m.keyword) in norm_tags and m is not primary:
            report.warnings.append(
                f"태그 {m.keyword!r}는 포화 판정({m.label()})이라 태그 자리를 "
                "비율 높은 후보에 양보하는 쪽이 낫습니다.")
    # 태그에 없는 상위 후보 제안 (네이버 태그 10개 기준, 교체 후보로)
    missing = [m for m in report.ranked()
               if normalize(m.keyword) not in norm_tags
               and m.ratio is not None and m.ratio >= RATIO_OK]
    if missing:
        names = ", ".join(f"{m.keyword}(비율 {m.ratio:.2f})" for m in missing[:3])
        report.suggestions.append(f"태그 교체 후보: {names}")


def _check_alternatives(report: KeywordReport) -> None:
    primary = report.primary
    if primary is None or primary.ratio is None:
        return
    better = [m for m in report.candidates
              if m is not primary and m.ratio is not None
              and m.ratio >= max(primary.ratio * ALT_RATIO_MULTIPLE, RATIO_OK)
              and (m.search_volume or 0) >= ALT_MIN_VOLUME]
    if better:
        best = max(better, key=lambda m: m.ratio or 0)
        report.suggestions.append(
            f"후보 {best.keyword!r}(비율 {best.ratio:.2f}, 검색량 "
            f"{best.search_volume:,})가 대표 {primary.keyword!r}"
            f"(비율 {primary.ratio:.2f})보다 진입이 쉽습니다. "
            "글 주제가 맞으면 대표 키워드 교체를 검토하세요.")
