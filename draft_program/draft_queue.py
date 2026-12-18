"""드라이브 동기화 폴더 스캔 -> 임시저장 큐.

대개편 2단계: GUI/CLI/session이 이 모듈만 보고 "오늘 올릴 원고 목록"을
얻을 수 있게 한다. 브라우저 실행은 여기서 하지 않는다.

흐름:
1. scan_sync_folder(sync_dir, out_root, state_path)
   - 동기화 폴더 하위를 훑어 원고 단위 폴더를 찾는다.
     (a) 이미 패키지(meta.yaml+post.md)인 폴더: 복사 없이 그대로 큐에.
     (b) 원본 원고 폴더(docx/md/txt + 이미지 + 안내 문서):
         drive_import.import_source(단위 폴더, out_root)로 변환해 큐에.
         변환 실패 폴더는 status="failed" 항목으로 남기고 나머지는 계속.
   - 이미 변환한 원본은 상태 파일의 지문(원본 경로 + 파일별 크기/수정시각)
     으로 추적해 다시 변환하지 않는다. 원본이 바뀌면 다시 변환한다.
   - 이미 임시저장 완료(done)로 기록된 원고는 status="done"으로 표시해
     재실행 대상에서 빠지게 한다.
2. filter_today(items)로 오늘 날짜 원고만 추린다.
3. 실행 쪽(session.execute_queue 등)이 한 편씩 실행한 뒤
   mark_done / mark_failed 로 상태 파일에 기록한다.
4. format_queue_report(results)로 블로그별 결과를 한 화면 텍스트로 정리.

상태 파일(JSON) 구조:
{
  "version": 1,
  "items":   {key: {blog, title, date, status, reason, root, source,
                    updated_at}},          # 중복 방지 (key=blog+제목+날짜 해시)
  "imports": {원본경로: {fingerprint, packages: [{root, blog, title,
                    warnings}], converted_at}}  # 중복 변환 방지
}
상태 파일이 깨져 있으면 백업(.corrupt-*.bak) 후 새로 시작한다 (크래시 금지).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .drive_import import DOC_EXTS, GUIDE_KEYWORDS, import_source
from .package import BLOGS, find_post_file, load_package

# 같은 날짜 안에서의 블로그 실행 순서 (부의 캔버스 -> 원더코드 -> 낙찰해적단
# -> 바디 리바이브). 계정 전환을 줄이려고 같은 블로그끼리 몰아서 실행된다.
BLOG_ORDER = ["buyi-canvas", "wondercode", "nakchal", "body-revive"]

STATUSES = ("pending", "done", "failed", "needs_login")

_DATE_RE = re.compile(r"(\d{4})[-._/](\d{1,2})[-._/](\d{1,2})")
# 폴더명 날짜는 YYYY-MM-DD 형태만 인정한다 (20261218 같은 8자리 숫자는
# 사건번호·전화번호와 헷갈릴 수 있어 받지 않는다).
_FOLDER_DATE_RE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


@dataclass
class QueueItem:
    """큐 한 편. root는 실행 대상 패키지 폴더, source는 원본 원고 폴더.

    변환 실패 항목은 패키지가 없으므로 root=source=원본 폴더이고
    status="failed", warnings에 실패 이유가 들어간다.
    """
    root: Path
    blog: str = ""
    title: str = ""
    date: str = ""                # YYYY-MM-DD 또는 "" (날짜 판별 실패)
    status: str = "pending"       # pending|done|failed|needs_login
    source: Path | None = None
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.root = Path(self.root)
        self.source = Path(self.source) if self.source else self.root
        if self.status not in STATUSES:
            self.status = "pending"
        self.date = _normalize_date(self.date) or ""

    @property
    def key(self) -> str:
        """중복 방지 키 (blog+제목+날짜 해시)."""
        return item_key(self.blog, self.title, self.date)

    def to_dict(self) -> dict:
        return {"root": str(self.root), "blog": self.blog,
                "title": self.title, "date": self.date,
                "status": self.status, "source": str(self.source),
                "warnings": list(self.warnings), "key": self.key}


# ---------------------------------------------------------------- 날짜 판별

def _normalize_date(value) -> str | None:
    """date/datetime/문자열 -> 'YYYY-MM-DD'. 못 읽으면 None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    m = _DATE_RE.search(text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)),
                    int(m.group(3))).isoformat()
    except ValueError:
        return None


def _meta_date(meta: dict) -> str | None:
    for key in ("date", "publish_date", "scheduled_date"):
        found = _normalize_date(meta.get(key))
        if found:
            return found
    return None


def _folder_date(source: Path, sync_dir: Path) -> str | None:
    """원본 폴더명 -> 상위 폴더명 순으로 YYYY-MM-DD 패턴을 찾는다.

    동기화 폴더 자체 이름까지만 본다 (그 위 경로의 날짜는 무관하므로).
    예: sync/2026-12-18/부의캔버스/제목/원고.docx -> 2026-12-18
    """
    try:
        parts = [source, *source.parents]
        stop = sync_dir.resolve()
    except OSError:
        parts, stop = [source], None
    for folder in parts:
        m = _FOLDER_DATE_RE.search(folder.name)
        if m:
            found = _normalize_date("-".join(m.groups()))
            if found:
                return found
        if stop is not None:
            try:
                if folder.resolve() == stop:
                    break
            except OSError:
                break
    return None


def _mtime_date(folder: Path, prefer_package: bool) -> str | None:
    """파일 수정일 폴백: 원고 문서(패키지면 meta/post)의 최신 수정일."""
    candidates: list[Path] = []
    try:
        files = [p for p in folder.iterdir() if p.is_file()]
    except OSError:
        files = []
    if prefer_package:
        candidates = [p for p in files
                      if p.name in ("meta.yaml", "post.md")]
    if not candidates:
        candidates = [p for p in files
                      if p.suffix.lower() in DOC_EXTS and not _is_guide(p)]
    if not candidates:
        candidates = files
    stamps = []
    for p in candidates:
        try:
            stamps.append(p.stat().st_mtime)
        except OSError:
            continue
    if not stamps:
        try:
            stamps.append(folder.stat().st_mtime)
        except OSError:
            return None
    return datetime.fromtimestamp(max(stamps)).date().isoformat()


def _resolve_date(meta: dict, source: Path, sync_dir: Path,
                  prefer_package: bool) -> str:
    """meta 날짜 -> 폴더명 날짜 -> 파일 수정일 순. 다 실패하면 ''."""
    return (_meta_date(meta) or _folder_date(source, sync_dir)
            or _mtime_date(source, prefer_package) or "")


# ---------------------------------------------------------------- 정렬/필터

def _blog_rank(blog: str) -> int:
    return BLOG_ORDER.index(blog) if blog in BLOG_ORDER else len(BLOG_ORDER)


def sort_queue(items: list[QueueItem]) -> list[QueueItem]:
    """날짜 오름차순(날짜 없는 건 뒤), 같은 날짜면 블로그 순서, 그다음 제목."""
    return sorted(items, key=lambda it: (
        0 if it.date else 1, it.date, _blog_rank(it.blog), it.blog,
        it.title, str(it.root)))


def filter_today(items: list[QueueItem], today=None, *,
                 include_undated: bool = False,
                 only_pending: bool = False) -> list[QueueItem]:
    """오늘 날짜 원고만 추린다 (순서는 입력 순서 유지).

    today: None이면 오늘, date/datetime/'YYYY-MM-DD' 문자열 가능.
    날짜 없는 원고는 기본 제외, include_undated=True면 포함한다.
    done/failed도 기본 포함하므로 실행 대상만 원하면 only_pending=True.
    """
    target = _normalize_date(today) if today is not None \
        else date.today().isoformat()
    if target is None:
        raise ValueError(f"today 값을 날짜로 읽지 못했습니다: {today!r}")
    out = []
    for it in items:
        if only_pending and it.status != "pending":
            continue
        if it.date == target or (include_undated and not it.date):
            out.append(it)
    return out


# ---------------------------------------------------------------- 상태 파일

def item_key(blog: str, title: str, date_str: str) -> str:
    """중복 방지 키: blog+제목+날짜 해시 (제목 공백 차이는 무시)."""
    norm_title = re.sub(r"\s+", " ", str(title or "")).strip()
    raw = f"{blog or ''}\n{norm_title}\n{date_str or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _fresh_state() -> dict:
    return {"version": 1, "items": {}, "imports": {}}


def _backup_corrupt(path: Path) -> Path | None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.corrupt-{stamp}.bak")
    n = 2
    while dest.exists():
        dest = path.with_name(f"{path.name}.corrupt-{stamp}-{n}.bak")
        n += 1
    try:
        path.replace(dest)
        return dest
    except OSError:
        try:
            shutil.copy2(path, dest)
            return dest
        except OSError:
            return None


def load_state(state_path: str | Path) -> dict:
    """상태 파일 로드. 없거나 비어 있으면 새 상태, 깨져 있으면 백업 후 새 상태.

    백업 파일명은 <상태파일명>.corrupt-YYYYmmdd-HHMMSS.bak 이다.
    """
    path = Path(state_path).expanduser()
    if not path.is_file():
        return _fresh_state()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _backup_corrupt(path)
        return _fresh_state()
    if not text.strip():
        return _fresh_state()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        _backup_corrupt(path)
        return _fresh_state()
    if not isinstance(data, dict) \
            or not isinstance(data.get("items", {}), dict) \
            or not isinstance(data.get("imports", {}), dict):
        _backup_corrupt(path)
        return _fresh_state()
    state = _fresh_state()
    state.update(data)
    state.setdefault("items", {})
    state.setdefault("imports", {})
    return state


def save_state(state_path: str | Path, state: dict) -> None:
    """상태 파일 저장 (임시 파일에 쓰고 교체 — 쓰다 죽어도 원본 유지)."""
    path = Path(state_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def _field(item, name: str, default=""):
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def _record(state_path, item, status: str, reason: str) -> dict:
    blog = str(_field(item, "blog") or "")
    title = str(_field(item, "title") or "")
    date_str = _normalize_date(_field(item, "date")) or ""
    key = item_key(blog, title, date_str)
    state = load_state(state_path)
    record = {
        "blog": blog, "title": title, "date": date_str,
        "status": status, "reason": reason or "",
        "root": str(_field(item, "root") or ""),
        "source": str(_field(item, "source") or ""),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    state["items"][key] = record
    save_state(state_path, state)
    if isinstance(item, QueueItem):
        item.status = status
    return record


def mark_done(state_path: str | Path, item) -> dict:
    """임시저장 완료 기록. 이후 스캔에서 같은 원고는 status=done이 된다."""
    return _record(state_path, item, "done", "")


def mark_failed(state_path: str | Path, item, status: str = "failed",
                reason: str = "") -> dict:
    """실패/로그인 필요 기록. status는 'failed' 또는 'needs_login'.

    실패 기록은 재실행을 막지 않는다 (다음 스캔에서 pending으로 다시
    나오고, 이전 실패 이유가 warnings에 붙는다).
    """
    if status not in ("failed", "needs_login"):
        raise ValueError(
            f"mark_failed의 status는 failed/needs_login만 됩니다: {status!r}")
    return _record(state_path, item, status, reason)


# ---------------------------------------------------------------- 스캔

def _is_package(folder: Path) -> bool:
    # meta.yaml + 본문 마크다운(post.md 아니어도 됨)이면 패키지다.
    # 티스토리 원고가 마크다운 파일 하나로 오는 경우(2026-12-18)를
    # 변환 없이 그대로 큐에 넣는다.
    return any((folder / n).is_file()
               for n in ("meta.yaml", "meta.yml", "meta.json")) \
        and find_post_file(folder) is not None


def _is_guide(path: Path) -> bool:
    name = path.stem.lower().replace(" ", "").replace("_", "")
    return any(k in name for k in GUIDE_KEYWORDS)


def _is_temp_file(name: str) -> bool:
    return name.startswith((".", "~$")) or name.lower() == "desktop.ini"


# 원고로 보이는 파일이지만 프로그램이 본문을 읽지 못하는 형식.
# 구글 드라이브 동기화 폴더에서 구글 문서는 .gdoc 바로가기로 보인다
# (2026-12-17: 낙찰해적단·바디 리바이브 원고가 큐에 안 들어온 원인 후보).
UNSUPPORTED_DOC_EXTS = {".gdoc", ".gslides", ".gsheet", ".pdf", ".hwp",
                        ".hwpx", ".odt", ".rtf", ".pages"}


def _discover_units(sync_dir: Path, out_root: Path) -> list[tuple[Path, str]]:
    """원고 단위 폴더 목록 [(폴더, 'package'|'raw')].

    패키지 폴더와 원고 문서가 직접 들어 있는 폴더가 단위다. 단위를 찾으면
    그 아래는 더 내려가지 않는다 (원고 폴더 안의 하위 폴더까지 따로 세면
    중복 변환이 된다. 하위에 원고가 더 있으면 import_source가 단위 폴더
    안에서 찾아 여러 패키지로 돌려준다).
    out_root가 동기화 폴더 안에 있으면 그 아래는 제외한다 (변환 결과가
    다시 원고로 잡히는 순환 방지).
    """
    try:
        out_resolved = out_root.resolve()
    except OSError:
        out_resolved = out_root
    units: list[tuple[Path, str]] = []
    unknown: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(sync_dir):
        folder = Path(dirpath)

        def excluded(name: str) -> bool:
            if name.startswith((".", "_draft")):
                return True
            try:
                return (folder / name).resolve() == out_resolved
            except OSError:
                return False

        dirnames[:] = sorted(d for d in dirnames if not excluded(d))
        if folder.resolve() == out_resolved and folder != sync_dir:
            dirnames[:] = []
            continue
        if _is_package(folder):
            units.append((folder, "package"))
            dirnames[:] = []
            continue
        docs = [f for f in filenames
                if Path(f).suffix.lower() in DOC_EXTS
                and not _is_guide(Path(f)) and not _is_temp_file(f)]
        if docs:
            units.append((folder, "raw"))
            dirnames[:] = []
            continue
        # 인식 못 한 폴더를 조용히 버리지 않는다: 읽을 수 없는 형식의
        # 원고 파일이나 안내 문서만 있는 폴더는 unknown으로 남겨
        # 스캔 로그에 "인식 못 함" 한 줄씩 찍힌다.
        unsupported = sorted({Path(f).suffix.lower() for f in filenames
                              if Path(f).suffix.lower()
                              in UNSUPPORTED_DOC_EXTS
                              and not _is_temp_file(f)})
        guides = [f for f in filenames
                  if Path(f).suffix.lower() in DOC_EXTS
                  and _is_guide(Path(f)) and not _is_temp_file(f)]
        if unsupported:
            exts = ", ".join(unsupported)
            hint = ("구글 문서 바로가기라 본문을 읽을 수 없습니다. "
                    "드라이브에서 docx로 내려받아 넣어주세요."
                    if ".gdoc" in unsupported else
                    "docx/md/txt 원고로 바꿔 넣어주세요.")
            unknown.append((folder, f"{exts} 파일만 있음 — {hint}"))
        elif guides:
            unknown.append((folder, "안내 문서만 있고 원고 본문이 없음"))
    # 인식된 단위 폴더의 하위/상위 unknown은 중복이라 뺀다.
    unit_paths = [u for u, _ in units]
    kept = []
    for folder, reason in unknown:
        if any(folder == u or u in folder.parents or folder in u.parents
               for u in unit_paths):
            continue
        kept.append((folder, reason))
    return units + [(f, f"unknown:{r}") for f, r in kept]


# 변환 로직이 바뀌면 올려서 옛 변환 캐시를 무효화한다
# (제목/썸네일 추출 개선이 이미 변환된 원고에도 반영되게).
CONVERTER_VERSION = 4


def _fingerprint(unit: Path) -> str:
    """원본 폴더 지문: 하위 파일 전체의 상대경로+크기+수정시각 해시."""
    lines = []
    for dirpath, dirnames, filenames in os.walk(unit):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in sorted(filenames):
            if _is_temp_file(name):
                continue
            p = Path(dirpath) / name
            try:
                st = p.stat()
                rel = p.relative_to(unit).as_posix()
                lines.append(f"{rel}\t{st.st_size}\t{st.st_mtime_ns}")
            except OSError:
                lines.append(f"{name}\t?\t?")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _source_key(unit: Path) -> str:
    try:
        return os.path.normcase(str(unit.resolve()))
    except OSError:
        return os.path.normcase(str(unit))


def _package_item(root: Path, source: Path, sync_dir: Path,
                  warnings: list[str]) -> QueueItem:
    """패키지 폴더 -> QueueItem (블로그/제목은 meta 기준, 검증 오류면 failed)."""
    pkg = load_package(root)
    warns = list(warnings)
    status = "pending"
    if pkg.errors:
        status = "failed"
        warns.extend(f"검증 오류: {e}" for e in pkg.errors)
    warns.extend(pkg.warnings)
    return QueueItem(
        root=root, blog=pkg.blog, title=pkg.title or root.name,
        date=_resolve_date(pkg.meta, source, sync_dir,
                           prefer_package=(source == root)),
        status=status, source=source, warnings=warns)


def _clean_new_dirs(out_root: Path, before: set[str], keep: set[str]) -> None:
    """이번 변환이 out_root에 새로 만든 폴더 중 결과 패키지가 아닌 것 제거."""
    if not out_root.is_dir():
        return
    for p in out_root.iterdir():
        if p.name not in before and p.name not in keep and p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


def _convert_raw(unit: Path, out_root: Path, sync_dir: Path, state: dict,
                 blog_hint: str | None) -> list[QueueItem]:
    """원본 원고 폴더 1개를 변환(또는 기존 변환 재사용)해 항목 목록 반환.

    import_source 호출 단위는 단위 폴더 1개다. 동기화 폴더 전체를 한 번에
    넘기면 실패 폴더를 분리할 수 없고 중복 변환 방지도 못 한다.
    단위 폴더 안에 원고가 여러 편이면 import_source가 여러 패키지를
    돌려주므로 항목도 그만큼 생긴다 (source는 모두 단위 폴더).
    """
    key = _source_key(unit)
    fingerprint = _fingerprint(unit)
    cached = state["imports"].get(key)
    if (isinstance(cached, dict)
            and cached.get("fingerprint") == fingerprint
            and cached.get("converter") == CONVERTER_VERSION):
        packages = cached.get("packages") or []
        roots = [Path(p.get("root", "")) for p in packages
                 if isinstance(p, dict)]
        if roots and all(_is_package(r) for r in roots):
            return [_package_item(r, unit, sync_dir,
                                  list(p.get("warnings") or []))
                    for r, p in zip(roots, packages)]
        # 변환 결과가 지워졌으면 아래에서 다시 변환한다.
    # 변환 실패 시 import_source가 out_root에 빈 작업 폴더(importing 등)를
    # 남긴다. 실패 폴더는 스캔마다 재시도되므로(원본을 고치면 반영되게)
    # 이번 호출이 새로 만든 잔여 폴더는 여기서 치운다.
    before = {p.name for p in out_root.iterdir()} if out_root.is_dir() \
        else set()
    try:
        imported = import_source(unit, out_root, blog_hint=blog_hint)
    except Exception:
        _clean_new_dirs(out_root, before, keep=set())
        raise
    if not imported:
        _clean_new_dirs(out_root, before, keep=set())
        raise ValueError("변환 결과가 없습니다.")
    _clean_new_dirs(out_root, before,
                    keep={r.path.name for r in imported})
    state["imports"][key] = {
        "fingerprint": fingerprint, "converter": CONVERTER_VERSION,
        "packages": [{"root": str(r.path), "blog": r.blog, "title": r.title,
                      "warnings": list(r.warnings)} for r in imported],
        "converted_at": datetime.now().isoformat(timespec="seconds"),
    }
    return [_package_item(r.path, unit, sync_dir, list(r.warnings))
            for r in imported]


def sync_fingerprint(sync_dir: str | Path,
                     out_root: str | Path | None = None) -> str:
    """동기화 폴더 변경 감지용 가벼운 지문 (파일 열지 않고 stat만).

    전체 스캔(scan_sync_folder)은 원고마다 변환 캐시 확인·패키지
    파싱을 해서 램 4GB 노트북에서 1분마다 돌리면 렉이 걸렸다
    (2026-12-17 실사용). 자동 새로고침은 이 지문이 바뀔 때만
    전체 스캔한다. 폴더가 없으면 빈 문자열.
    """
    sync = Path(sync_dir).expanduser()
    if not sync.is_dir():
        return ""
    try:
        out_resolved = Path(out_root).resolve() if out_root else None
    except OSError:
        out_resolved = None
    lines = []
    for dirpath, dirnames, filenames in os.walk(sync):
        folder = Path(dirpath)
        def excluded(name: str) -> bool:
            if name.startswith((".", "_draft")):
                return True
            if out_resolved is None:
                return False
            try:
                return (folder / name).resolve() == out_resolved
            except OSError:
                return False
        dirnames[:] = sorted(d for d in dirnames if not excluded(d))
        for name in sorted(filenames):
            if _is_temp_file(name):
                continue
            p = folder / name
            try:
                st = p.stat()
                rel = p.relative_to(sync).as_posix()
                lines.append(f"{rel}\t{st.st_size}\t{st.st_mtime_ns}")
            except OSError:
                lines.append(f"{name}\t?\t?")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def scan_sync_folder(sync_dir: str | Path, out_root: str | Path,
                     state_path: str | Path, *,
                     blog_hint: str | None = None) -> list[QueueItem]:
    """동기화 폴더를 스캔해 정렬된 큐를 반환한다.

    - 패키지 폴더는 그대로, 원본 원고 폴더는 out_root에 변환해 넣는다.
    - 변환 실패 폴더는 status="failed" 항목(warnings에 이유)으로 남기고
      전체 스캔은 계속한다.
    - 이미 변환한 원본(지문 동일 + 변환 결과 존재)은 다시 변환하지 않는다.
    - 상태 파일에 done으로 기록된 원고는 status="done"으로 표시한다.
      이전에 failed/needs_login이었던 원고는 pending으로 다시 나오되
      이유가 warnings에 붙는다.
    - blog_hint를 주면 원본 변환 시 블로그 자동 감지 대신 그 값을 쓴다
      (동기화 폴더가 블로그별로 나뉜 경우용). 패키지는 meta가 기준이다.

    동기화 폴더 자체가 없으면 FileNotFoundError (설정 오류라 조용히
    빈 큐로 넘기지 않는다). 상태 파일 저장 실패(OSError)는 그대로
    올린다 — 중복 방지가 안 되는 상태로 실행하면 안 되기 때문이다.
    """
    sync = Path(sync_dir).expanduser()
    if not sync.is_dir():
        raise FileNotFoundError(f"동기화 폴더가 없습니다: {sync}")
    out = Path(out_root).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    state = load_state(state_path)

    items: list[QueueItem] = []
    for unit, kind in _discover_units(sync, out):
        if kind.startswith("unknown:"):
            reason = kind.split(":", 1)[1]
            items.append(QueueItem(
                root=unit, blog="", title=unit.name,
                date=_resolve_date({}, unit, sync, prefer_package=False),
                status="failed", source=unit,
                warnings=[f"인식 못 함: {unit.name} — {reason}"]))
            continue
        if kind == "package":
            items.append(_package_item(unit, unit, sync, []))
            continue
        try:
            items.extend(_convert_raw(unit, out, sync, state, blog_hint))
        except Exception as e:  # 한 폴더 실패로 전체를 멈추지 않는다
            items.append(QueueItem(
                root=unit, blog="", title=unit.name,
                date=_resolve_date({}, unit, sync, prefer_package=False),
                status="failed", source=unit,
                warnings=[f"변환 실패: {e}"]))

    # 중복 방지 상태 반영
    for it in items:
        record = state["items"].get(it.key)
        if not isinstance(record, dict):
            continue
        prev = record.get("status")
        if prev == "done" and it.status != "failed":
            it.status = "done"
        elif prev in ("failed", "needs_login") and it.status == "pending":
            label = "로그인 필요" if prev == "needs_login" else "실패"
            reason = str(record.get("reason") or "").strip()
            it.warnings.append(
                f"이전 실행 {label}" + (f": {reason}" if reason else ""))

    save_state(state_path, state)
    return sort_queue(items)


# ---------------------------------------------------------------- 결과 리포트

_STATUS_ALIASES = {
    "done": "done", "success": "done", "ok": "done", "완료": "done",
    "성공": "done",
    "failed": "failed", "fail": "failed", "error": "failed", "실패": "failed",
    "needs_login": "needs_login", "login": "needs_login",
    "로그인 필요": "needs_login", "로그인필요": "needs_login",
    "pending": "pending", "대기": "pending",
    "skipped": "skipped", "skip": "skipped", "건너뜀": "skipped",
}
_STATUS_LABELS = {"done": "성공", "failed": "실패",
                  "needs_login": "로그인 필요", "pending": "대기",
                  "skipped": "건너뜀"}
_STATUS_MARKS = {"done": "✓", "failed": "✗", "needs_login": "!",
                 "pending": "○", "skipped": "-"}
_REPORT_ORDER = ("done", "failed", "needs_login", "pending", "skipped")


def _result_status(result) -> str:
    raw = str(_field(result, "status") or "pending").strip().lower()
    return _STATUS_ALIASES.get(raw, "pending")


def _result_checklist(result) -> list[str]:
    for name in ("checklist", "checks", "warnings"):
        value = _field(result, name, None)
        if value:
            if isinstance(value, (list, tuple)):
                return [str(v) for v in value if str(v).strip()]
            return [str(value)]
    return []


def format_queue_report(results) -> str:
    """실행 결과를 블로그별 한 화면 텍스트로 정리한다.

    results: dict 리스트 가정 (root/blog/title/status/reason/checklist).
    QueueItem 같은 객체, checklist가 문자열인 경우, status 동의어
    (success/error/login 등)도 받아준다. reason 대신 error/message,
    checklist 대신 checks/warnings 키도 인정한다.
    """
    results = list(results or [])
    if not results:
        return "임시저장 결과: 실행한 원고가 없습니다."

    counts = {s: 0 for s in _REPORT_ORDER}
    by_blog: dict[str, list] = {}
    for r in results:
        counts[_result_status(r)] += 1
        by_blog.setdefault(str(_field(r, "blog") or ""), []).append(r)

    summary = " · ".join(f"{_STATUS_LABELS[s]} {counts[s]}"
                         for s in _REPORT_ORDER if counts[s])
    lines = [f"임시저장 결과 — {summary} (전체 {len(results)}편)"]

    for blog in sorted(by_blog, key=lambda b: (_blog_rank(b), b)):
        group = by_blog[blog]
        name = BLOGS.get(blog, {}).get("name") or blog or "블로그 미정"
        group_counts = {s: 0 for s in _REPORT_ORDER}
        for r in group:
            group_counts[_result_status(r)] += 1
        group_summary = " · ".join(
            f"{_STATUS_LABELS[s]} {group_counts[s]}"
            for s in _REPORT_ORDER if group_counts[s])
        lines.append(f"\n[{name}] {group_summary}")
        for r in group:
            status = _result_status(r)
            title = str(_field(r, "title") or "").strip() \
                or Path(str(_field(r, "root") or "")).name or "(제목 없음)"
            date_str = _normalize_date(_field(r, "date"))
            head = f"  {_STATUS_MARKS[status]} [{_STATUS_LABELS[status]}] {title}"
            if date_str:
                head += f" ({date_str})"
            lines.append(head)
            reason = str(_field(r, "reason") or _field(r, "error")
                         or _field(r, "message") or "").strip()
            if reason:
                lines.append(f"    이유: {reason}")
            for check in _result_checklist(r):
                lines.append(f"    - 확인할 점: {check}")
    return "\n".join(lines)
