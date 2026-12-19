"""네이버 로그인 창 열기 + 구글 드라이브 원고 가져오기.

사용 흐름 (GUI 버튼이 이 모듈을 쓴다):
1. [네이버 로그인] — 전용 크롬 프로필 폴더를 자동으로 만들고, 그 프로필로
   크롬을 열어 네이버 로그인 화면을 띄운다. 로그인은 사용자가 직접 한다.
   비밀번호는 프로그램이 받지도 저장하지도 않는다. 로그인 후 창을 닫으면
   그 프로필에 로그인 상태가 남아 ④ 임시저장이 같은 프로필을 쓴다.
2. [드라이브에서 원고 가져오기] — 원고가 구글 드라이브에 있는 경우:
   - 드라이브 데스크톱 동기화 폴더 / 드라이브에서 내려받은 폴더·zip 선택, 또는
   - 공유 링크(파일/폴더/구글 문서) 붙여넣기 (링크 공유가 켜진 경우만 자동 다운로드.
     비공개면 [구글 드라이브 열기]로 직접 내려받아 폴더/zip으로 가져온다)
   가져온 원고(docx/md/txt + 이미지 + 안내 문서)는 원고 패키지 형식
   (post.md + meta.yaml + thumb/body 이미지)으로 변환해 저장하고,
   변환에서 추정한 항목은 경고로 남긴다 (발행 전 눈으로 확인).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .convert import (DOC_EXTS, GUIDE_KEYWORDS, document_to_markdown,
                      docx_to_markdown, html_to_markdown, insert_images,
                      is_guide_name, parse_guide, parse_inline_meta,
                      read_text_file)
from .markdown_parse import (clean_blocks, clean_title, extract_related,
                             is_internal_meta,
                             merge_related, parse_post, sanitize_tags,
                             split_title_lines)
from .package import (BLOGS, IMAGE_EXTS, find_manuscript_file,
                      find_post_file, image_size, is_clip_image_name,
                      load_package, normalize_blog, pick_thumb_image,
                      thumb_name_rank)

# 변환 함수들은 convert.py로 옮겼다. 기존 import 경로 유지용 재노출.
__all__ = ["DOC_EXTS", "GUIDE_KEYWORDS", "document_to_markdown",
           "docx_to_markdown", "html_to_markdown", "parse_guide",
           "read_text_file", "split_title_lines"]

LOGIN_URLS = {
    "naver": "https://nid.naver.com/nidlogin.login",
    "tistory": "https://www.tistory.com/auth/login",
    "drive": "https://drive.google.com/drive/my-drive",
}
LOGIN_LABELS = {"naver": "네이버", "tistory": "티스토리(카카오)",
                "drive": "구글 드라이브"}

BLOG_KEYWORDS = {
    "nakchal": ("낙찰해적단", "해적단", "낙찰", "nakchal", "0bbang2",
                "bidpirates"),
    "body-revive": ("바디리바이브", "리바이브", "bodyrevive", "1jjanggu",
                    "jjanggu"),
    "buyi-canvas": ("부의캔버스", "buyi", "bbanghoon2"),
    "wondercode": ("원더코드", "wondercode", "adeepcloud"),
}
# 기본 카테고리는 실제 블로그 카테고리 이름 그대로여야 한다 (SPEC 6절).
# '생활 경제'로 잘라 넣으면 패널에 그 이름이 없어 못 찾는다 (실사용 사고).
BLOG_DEFAULTS = {
    "buyi-canvas": {"category": "생활 경제 팔렛트", "topic": "비즈니스·경제"},
    "wondercode": {"category": "AI", "topic": "IT·컴퓨터"},
    "nakchal": {"category": "부동산"},
    "body-revive": {"category": "해부학"},
}


class DriveImportError(Exception):
    pass


@dataclass
class ImportedPackage:
    path: Path
    title: str
    blog: str
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 로그인 창

def default_profile_dir(base_dir: Path) -> Path:
    """전용 크롬 프로필 기본 위치 (exe 옆 chrome-profile 폴더)."""
    return Path(base_dir) / "chrome-profile"


def find_chrome() -> str | None:
    """설치된 크롬 실행 파일 경로. 없으면 None."""
    for name in ("chrome", "chrome.exe", "google-chrome",
                 "google-chrome-stable", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(
            r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome", "/usr/bin/chromium",
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return c
    return None


def login_command(profile_dir: str | Path, site: str,
                  chrome: str | None = None) -> list[str]:
    """로그인 창을 여는 크롬 명령 (테스트 가능하도록 분리)."""
    if site not in LOGIN_URLS:
        raise DriveImportError(f"알 수 없는 로그인 대상: {site}")
    chrome = chrome or find_chrome()
    if not chrome:
        raise DriveImportError(
            "크롬을 찾지 못했습니다. 크롬이 설치돼 있는지 확인하세요.")
    return [chrome, f"--user-data-dir={profile_dir}",
            "--no-first-run", "--no-default-browser-check",
            LOGIN_URLS[site]]


def open_login_window(profile_dir: str | Path, site: str = "naver") -> Path:
    """전용 프로필 폴더를 만들고 그 프로필로 로그인 창을 연다.

    창은 열어 둔 채 반환한다. 사용자가 직접 로그인하고 창을 닫으면
    로그인 상태가 프로필에 남는다. (④ 실행 전에는 크롬 창을 모두 닫아야 함)
    """
    profile = Path(profile_dir).expanduser()
    profile.mkdir(parents=True, exist_ok=True)
    cmd = login_command(profile, site)
    kwargs: dict = {"stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, **kwargs)
    return profile


# ---------------------------------------------------------------- 드라이브 링크

_ID_RE = re.compile(r"[-\w]{20,}")


def parse_drive_link(url: str) -> tuple[str, str]:
    """드라이브 링크 -> (종류, id). 종류: file|folder|document."""
    url = (url or "").strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.netloc not in ("drive.google.com", "docs.google.com"):
        raise DriveImportError(
            "구글 드라이브 링크가 아닙니다 (drive.google.com 주소여야 합니다).")
    path = parsed.path
    m = re.search(r"/folders/([-\w]+)", path)
    if m:
        return "folder", m.group(1)
    m = re.search(r"/document/d/([-\w]+)", path)
    if m:
        return "document", m.group(1)
    m = re.search(r"/file/d/([-\w]+)", path)
    if m:
        return "file", m.group(1)
    qs = urllib.parse.parse_qs(parsed.query)
    if qs.get("id"):
        return "file", qs["id"][0]
    raise DriveImportError("링크에서 파일/폴더 id를 찾지 못했습니다.")


def _download(url: str, dest: Path, timeout: int = 60) -> Path:
    """공개 다운로드 (바이러스 검사 확인 페이지의 confirm 토큰 처리 포함)."""
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor())
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with opener.open(req, timeout=timeout) as resp:
        ctype = resp.headers.get_content_type()
        data = resp.read()
        filename = None
        cd = resp.headers.get("Content-Disposition", "")
        m = re.search(r"filename\*=UTF-8''([^;]+)", cd) or \
            re.search(r'filename="([^"]+)"', cd)
        if m:
            filename = urllib.parse.unquote(m.group(1))
        if ctype == "text/html":
            text = data.decode("utf-8", "replace")
            token = re.search(r'name="confirm" value="([^"]+)"', text) or \
                re.search(r"confirm=([0-9A-Za-z_-]+)", text)
            uuid = re.search(r'name="uuid" value="([^"]+)"', text)
            if token and "download" in url:
                sep = "&" if "?" in url else "?"
                retry = f"{url}{sep}confirm={token.group(1)}"
                if uuid:
                    retry += f"&uuid={uuid.group(1)}"
                return _download(retry, dest, timeout)
            raise DriveImportError(
                "다운로드가 막혔습니다. 링크 공유가 '링크가 있는 모든 사용자'로 "
                "켜져 있는지 확인하거나, [구글 드라이브 열기]에서 직접 내려받아 "
                "폴더/zip으로 가져오세요.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    out = dest
    if filename and dest.is_dir():
        out = dest / Path(filename).name
    out.write_bytes(data)
    return out


def download_drive_link(url: str, dest_dir: Path) -> Path:
    """공유 링크에서 파일/폴더를 내려받아 로컬 경로를 반환한다."""
    kind, fid = parse_drive_link(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    if kind == "document":
        out = dest_dir / "원고.docx"
        return _download(
            f"https://docs.google.com/document/d/{fid}/export?format=docx",
            out)
    if kind == "file":
        return _download(
            f"https://drive.google.com/uc?export=download&id={fid}", dest_dir)
    # 폴더: 공개 폴더 목록(embeddedfolderview)에서 파일들을 하나씩 받는다.
    list_url = f"https://drive.google.com/embeddedfolderview?id={fid}#grid"
    req = urllib.request.Request(list_url,
                                 headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            page = resp.read().decode("utf-8", "replace")
    except Exception as e:
        raise DriveImportError(f"폴더 목록을 읽지 못했습니다: {e}") from e
    entries = re.findall(
        r'href="https://drive\.google\.com/file/d/([-\w]+)[^"]*"[^>]*>'
        r'(?:.*?)<div class="flip-entry-title">([^<]+)</div>',
        page, re.S)
    if not entries:
        # 제목 구조가 다르면 id만이라도 수집
        ids = sorted(set(re.findall(r"/file/d/([-\w]{20,})", page)))
        entries = [(i, "") for i in ids]
    if not entries:
        raise DriveImportError(
            "폴더에서 파일을 찾지 못했습니다. 비공개 폴더면 [구글 드라이브 열기]에서 "
            "폴더를 zip으로 내려받아 가져오세요.")
    folder = dest_dir / "drive-folder"
    folder.mkdir(parents=True, exist_ok=True)
    got = 0
    for file_id, name in entries:
        try:
            _download(
                f"https://drive.google.com/uc?export=download&id={file_id}",
                folder)
            got += 1
        except DriveImportError:
            continue
    if not got:
        raise DriveImportError(
            "폴더 파일을 내려받지 못했습니다 (공유 설정 확인 필요). "
            "[구글 드라이브 열기]에서 zip으로 내려받아 가져오세요.")
    return folder


def _norm_blog_text(text: str) -> str:
    return re.sub(r"[\s_\-./\\]+", "", str(text).lower())


def infer_blog(*texts: str) -> str | None:
    """앞 텍스트(폴더 경로)부터 차례로 판별한다.

    공백·밑줄·하이픈 차이는 무시한다 (바디 리바이브/바디리바이브/
    body-revive/body_revive 모두 같은 블로그). 경로에 블로그명이
    있으면 제목·본문에 다른 블로그명이 나와도 경로가 이긴다.
    """
    for text in texts:
        joined = _norm_blog_text(text)
        if not joined:
            continue
        for blog, keywords in BLOG_KEYWORDS.items():
            if any(_norm_blog_text(k) in joined for k in keywords):
                return blog
    return None



def _sanitize(name: str, limit: int = 40) -> str:
    name = re.sub(r'[\\/:*?"<>|]', "", name).strip()
    name = re.sub(r"\s+", "_", name)
    return name[:limit].strip("_") or "원고"


def _unique_dir(parent: Path, name: str) -> Path:
    cand = parent / name
    n = 2
    while cand.exists():
        cand = parent / f"{name}_{n}"
        n += 1
    try:
        cand.mkdir(parents=True)
    except OSError:
        cand = parent / "imported-post"
        n = 2
        while cand.exists():
            cand = parent / f"imported-post_{n}"
            n += 1
        cand.mkdir(parents=True)
    return cand


# ---------------------------------------------------------------- 가져오기 본체

def _is_package(folder: Path) -> bool:
    # meta 파일 + 본문 마크다운(post.md 아니어도 됨)이면 패키지다.
    # meta + docx/txt 원고는 패키지가 아니라 변환 대상이다
    # (변환할 때 기존 meta 값을 그대로 존중한다).
    return any((folder / n).is_file()
               for n in ("meta.yaml", "meta.yml", "meta.json")) \
        and find_post_file(folder) is not None


def _read_existing_meta(unit: Path) -> dict:
    """원본 폴더에 이미 있는 meta.yaml/yml/json (없으면 {})."""
    import json as _json
    for name in ("meta.yaml", "meta.yml", "meta.json"):
        path = unit / name
        if not path.is_file():
            continue
        try:
            text = read_text_file(path)
            data = _json.loads(text) if name.endswith(".json") \
                else yaml.safe_load(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def _is_guide(path: Path) -> bool:
    return is_guide_name(path)


def _extract_zip(zip_path: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            target = (dest / member.filename).resolve()
            if not str(target).startswith(str(dest.resolve())):
                continue  # zip-slip 방지
            zf.extract(member, dest)
    return dest


def _find_units(root: Path) -> list[Path]:
    """원고 단위 폴더 목록: 패키지 폴더 또는 원고 문서가 있는 폴더."""
    packages, doc_dirs = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith((".", "_draft"))]
        folder = Path(dirpath)
        if _is_package(folder):
            packages.append(folder)
            dirnames[:] = []
            continue
        docs = [f for f in filenames
                if Path(f).suffix.lower() in DOC_EXTS
                and not _is_guide(Path(f))]
        if docs:
            doc_dirs.append(folder)
    return packages + doc_dirs


def _convert_unit(unit: Path, out_root: Path,
                  blog_hint: str | None) -> ImportedPackage:
    warnings: list[str] = []
    if _is_package(unit):
        pkg = load_package(unit)
        dest = _unique_dir(out_root, _sanitize(unit.name))
        for item in unit.iterdir():
            if item.is_file() and item.name != "thumb_final.png":
                shutil.copy2(item, dest / item.name)
        warnings.append("이미 원고 패키지 형식이라 그대로 복사했습니다.")
        return ImportedPackage(dest, pkg.title or unit.name,
                               pkg.blog or blog_hint or "", warnings)

    files = [p for p in unit.iterdir() if p.is_file()]
    docs = [p for p in files if p.suffix.lower() in DOC_EXTS
            and not _is_guide(p)]
    guides = [p for p in files if p.suffix.lower() in DOC_EXTS and _is_guide(p)]
    manuscript = find_manuscript_file(unit)
    if manuscript is None:
        raise DriveImportError(f"원고 문서를 찾지 못했습니다: {unit}")
    if len(docs) > 1:
        warnings.append(
            f"문서가 {len(docs)}개라 '{manuscript.name}'을 원고로 썼습니다. "
            f"나머지: {', '.join(p.name for p in docs if p != manuscript)}")
    # 원본에 meta가 이미 있으면 그 값을 존중한다 (예전에는 meta.yaml +
    # docx 원고에서 meta를 버리고 기본값으로 다시 만들었다).
    existing_meta = _read_existing_meta(unit)
    if existing_meta:
        warnings.append("원본 meta 파일 값을 그대로 존중했습니다.")

    guide_info = {"title": "", "thumb_lines": [], "tags": [],
                  "clip_title": "", "clip_hashtags": [], "related": []}
    guide_texts = []
    for g in guides:
        try:
            gtext, _ = document_to_markdown(g, normalize=False)
        except Exception:
            continue
        guide_texts.append(gtext[:2000])
        parsed = parse_guide(gtext)
        for key, val in parsed.items():
            if val and not guide_info[key]:
                guide_info[key] = val

    dest = _unique_dir(out_root, "importing")
    md, embedded = document_to_markdown(manuscript, image_dir=dest)
    inline_meta, md = parse_inline_meta(md)
    if inline_meta:
        warnings.append("원고 머리말에서 원고 정보를 읽었습니다.")

    # 제목: 기존 meta > 머리말 > 안내 문서 > 본문 첫 제목 > 파일명
    title = str(existing_meta.get("title") or
                inline_meta.get("title") or guide_info["title"])
    if not title:
        m = re.search(r"^#\s+(.+)$", md, re.M)
        if m:
            title = m.group(1).strip()
            md = md.replace(m.group(0), "", 1).lstrip()
    if not title:
        # 실제 원고 구조: 내부 메타 문단 다음 문단이 최종 제목이다
        # (docx 제목 스타일이 없어 # 제목으로 안 잡히는 경우가 많다).
        paras = [ln.strip() for ln in md.splitlines() if ln.strip()]
        for para in paras[:4]:
            if is_internal_meta(para) or para.startswith(("▲", "!", "|", "#")):
                continue
            if len(para) <= 100 and not para.endswith(("다.", "요.", "니다.")):
                title = para
                warnings.append("제목을 원고 첫 문단에서 가져왔습니다. "
                                "안내 문서 최종 제목과 같은지 확인하세요.")
            break
    if not title:
        title = manuscript.stem.replace("_", " ").strip()
        warnings.append(f"제목을 파일명에서 가져왔습니다: {title}")

    title = clean_title(title)
    blog = blog_hint or normalize_blog(
        str(existing_meta.get("blog") or inline_meta.get("blog") or "")) \
        or infer_blog(str(unit), title, *guide_texts,
                      md[:1000]) or "buyi-canvas"
    if not blog_hint and not normalize_blog(
            str(existing_meta.get("blog") or
                inline_meta.get("blog") or "")) \
            and not infer_blog(str(unit), title, *guide_texts, md[:1000]):
        warnings.append("블로그를 자동 감지하지 못해 부의 캔버스로 정했습니다. "
                        "meta.yaml의 blog 값을 확인하세요.")

    # 이미지: 클립 커버(세로형)를 먼저 가려내고, 대표 이미지는
    # 가로형 블로그 썸네일만 고른다. 예전에는 clip_cover가 이름의
    # "cover"에 걸리고 이름순으로도 앞서 대표 이미지가 됐다
    # (2026-12-19 부의 캔버스 연말정산).
    images = sorted([p for p in files if p.suffix.lower() in IMAGE_EXTS],
                    key=lambda p: p.name)
    clip_mp4_src = next((p for p in files
                         if p.suffix.lower() == ".mp4"), None)
    clip_named = [p for p in images if is_clip_image_name(p.name)]
    clip_cover_src = None
    if clip_named:
        # 클립 이름 이미지 중 세로형·큰 것을 커버로 본다
        clip_cover_src = max(
            clip_named,
            key=lambda p: (bool(image_size(p)
                                and image_size(p)[1] > image_size(p)[0]),
                           p.stat().st_size))
    elif clip_mp4_src is not None:
        # 이름에 clip이 없어도, 클립 영상이 있고 썸네일 이름이 아닌
        # 세로로 긴 이미지는 클립 커버로 본다
        vertical = []
        for p in images:
            size = image_size(p)
            if size and size[0] and size[1] / size[0] >= 1.5 \
                    and thumb_name_rank(p) > 2:
                vertical.append(p)
        if vertical:
            clip_cover_src = max(vertical,
                                 key=lambda p: p.stat().st_size)
    if clip_cover_src is not None:
        warnings.append(
            f"클립 커버로 보이는 이미지 '{clip_cover_src.name}'은 "
            "대표/본문 이미지에서 제외했습니다.")
    thumb_candidates = [p for p in images if p is not clip_cover_src]
    thumb_src = pick_thumb_image(thumb_candidates, require_named=True)
    if thumb_src is None:
        # 이름 있는 썸네일이 없으면 가로형 중 가장 큰 것으로 추정.
        # 세로형·클립 이미지만 있으면 단색 배경으로 간다 (클립 커버를
        # 대표 이미지로 쓰지 않는다).
        horizontal = [p for p in thumb_candidates
                      if not is_clip_image_name(p.name)
                      and image_size(p)
                      and image_size(p)[0] >= image_size(p)[1]]
        if horizontal:
            thumb_src = max(horizontal, key=lambda p: p.stat().st_size)
            warnings.append(
                f"썸네일 원본을 '{thumb_src.name}'으로 추정했습니다.")
    import hashlib as _hl
    def _h(p):
        try:
            return _hl.sha256(p.read_bytes()).hexdigest()
        except OSError:
            return str(p)
    _seen = {_h(thumb_src)} if thumb_src is not None else set()
    if clip_cover_src is not None:
        _seen.add(_h(clip_cover_src))
    body_srcs = []
    for p in images:
        if p is thumb_src or p is clip_cover_src \
                or is_clip_image_name(p.name):
            continue
        if _h(p) in _seen:
            warnings.append(f"중복 이미지를 제외했습니다: {p.name}")
            continue
        _seen.add(_h(p))
        body_srcs.append(p)

    if thumb_src is not None:
        thumb_name = f"thumb{thumb_src.suffix.lower()}"
        shutil.copy2(thumb_src, dest / thumb_name)
    else:
        thumb_name = "thumb.png"
        _make_blank_thumb(dest / thumb_name, blog)
        warnings.append("썸네일 원본 이미지가 없어 단색 배경을 만들었습니다. "
                        "실제 이미지로 교체하세요.")

    # 본문 이미지 자리표시: 문서에 이미 있으면 유지, 없으면 소제목 사이/끝에 배치
    body_names = [p.name for p in embedded]
    for i, src in enumerate(body_srcs, start=len(embedded) + 1):
        name = f"body_{i}{src.suffix.lower()}"
        shutil.copy2(src, dest / name)
        body_names.append(name)
    from .convert import normalize_image_placeholders
    md = normalize_image_placeholders(md, body_names)
    referenced = set(re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md))
    missing = [n for n in body_names if n not in referenced]
    if missing:
        md = insert_images(md, missing)
        warnings.append(f"본문 이미지 {len(missing)}장을 본문에 배치했습니다. "
                        "위치를 확인하세요.")

    # 부제: 첫 문단이 없으면 제목 기반 한 줄 (검증 통과용, 확인 필요)
    if not md.strip():
        raise DriveImportError(f"원고 본문이 비어 있습니다: {manuscript.name}")

    _existing_thumb = existing_meta.get("thumbnail") or {}
    _inline_thumb = inline_meta.get("thumbnail") or {}
    lines = (_existing_thumb.get("lines") if isinstance(
        _existing_thumb, dict) else None) or _inline_thumb.get("lines") \
        or guide_info["thumb_lines"]
    if not lines:
        lines = split_title_lines(title)
        warnings.append("썸네일 문구를 찾지 못해 제목을 나눠 "
                        f"넣었습니다: {lines} — 꼭 확인/수정하세요.")
    highlight = next((ln for ln in lines if re.search(r"\d", ln)),
                     lines[len(lines) // 2])

    _blocks_for_tags, _ = parse_post(md)
    _raw_tags = existing_meta.get("tags") or inline_meta.get("tags") \
        or guide_info["tags"]
    if isinstance(_raw_tags, str):
        _raw_tags = [t.strip() for t in re.split(r"[,\s]+", _raw_tags)
                     if t.strip()]
    tags = sanitize_tags(_raw_tags, title, _blocks_for_tags)
    if not _raw_tags:
        warnings.append("태그를 제목·본문 핵심어에서 만들었습니다. 확인하세요.")

    # 관련글: 본문 끝 섹션 + 안내 문서에서 뽑아 meta로 옮기고,
    # 본문에서는 섹션을 제거한다 (날 URL 문단으로 입력되는 사고 방지).
    md, body_related = extract_related(md)
    related = merge_related(existing_meta.get("related"), body_related,
                            guide_info.get("related"))
    if related:
        warnings.append(f"관련글 {len(related)}개를 링크로 가져왔습니다: "
                        + ", ".join(r["title"] for r in related))

    # 내부 메타·제목 반복·대표 캡션·중복 이미지는 post.md에 남기지 않는다
    _cb, _notes = clean_blocks(parse_post(md)[0], title, dest, thumb_name)
    if _notes:
        warnings.extend(f"발행 정리: {n}" for n in _notes)
        def _render(b):
            if b.kind == "heading":
                return f"## {b.text}"
            if b.kind == "bullets":
                return "\n".join(f"- {i}" for i in b.items)
            if b.kind == "table":
                rows = ["| " + " | ".join(b.rows[0]) + " |",
                        "|" + "---|" * len(b.rows[0])]
                rows += ["| " + " | ".join(r) + " |" for r in b.rows[1:]]
                return "\n".join(rows)
            if b.kind == "image":
                return f"![{b.text}]({b.image})"
            if b.kind == "quote":
                return f"> {b.text}"
            if b.kind == "hr":
                return "---"
            return b.text
        md = "\n\n".join(_render(b) for b in _cb) + "\n"

    meta: dict = {
        "blog": blog,
        "title": title,
        **BLOG_DEFAULTS.get(blog, {}),
        "tags": tags,
        **({"related": related} if related else {}),
        "thumbnail": {"image": thumb_name, "lines": lines,
                      "highlight": highlight, "position": "left"},
    }
    # 기존 meta의 나머지 항목(category/topic/publish_date/keywords/
    # shopping 등)은 그대로 살린다. blog/title/tags/thumbnail은
    # 위에서 정한 최종값이 이긴다 (썸네일 이미지는 복사본 이름).
    for _k, _v in existing_meta.items():
        if _v in (None, "", [], {}):
            continue
        # category/topic은 기본값보다 기존 meta가 이긴다
        if _k not in meta or _k in ("category", "topic"):
            meta[_k] = _v
    for _k in ("category", "topic", "publish_date"):
        if inline_meta.get(_k):
            meta[_k] = inline_meta[_k]
    if isinstance(_existing_thumb, dict):
        for _k in ("highlight", "position"):
            if _existing_thumb.get(_k):
                meta["thumbnail"][_k] = _existing_thumb[_k]
    clip_src = clip_mp4_src
    if clip_src is not None and BLOGS.get(blog, {}).get("platform") == "naver":
        shutil.copy2(clip_src, dest / "clip.mp4")
        cover = clip_cover_src
        clip_meta = {
            "file": "clip.mp4",
            "title": guide_info["clip_title"] or title,
            "description": title,
            "hashtags": guide_info["clip_hashtags"] or tags[:5],
            "ai_generated": True,
        }
        if cover is not None:
            cover_name = f"clip_cover{cover.suffix.lower()}"
            shutil.copy2(cover, dest / cover_name)
            clip_meta["cover"] = cover_name
        meta["clip"] = clip_meta
        warnings.append("클립(clip.mp4)을 함께 가져왔습니다. "
                        "클립 제목·해시태그를 확인하세요.")

    (dest / "post.md").write_text(md, encoding="utf-8")
    (dest / "meta.yaml").write_text(
        yaml.safe_dump(meta, allow_unicode=True, sort_keys=False),
        encoding="utf-8")
    final = out_root / _sanitize(f"{blog}_{title}")
    try:
        if final.exists():
            final = _unique_dir(out_root, final.name)
            for item in dest.iterdir():
                shutil.move(str(item), final / item.name)
            dest.rmdir()
        else:
            dest.rename(final)
    except OSError:
        # 한글 폴더명을 못 만드는 환경이면 영문 이름으로 (제목은 meta에 있음)
        final = _unique_dir(out_root, f"{blog}-post")
        for item in dest.iterdir():
            shutil.move(str(item), final / item.name)
        dest.rmdir()

    pkg = load_package(final)
    warnings.extend(f"검증: {e}" for e in pkg.errors)
    warnings.extend(f"검증 경고: {w}" for w in pkg.warnings)
    (final / "_import_report.txt").write_text(
        f"원본: {unit}\n블로그: {blog}\n제목: {title}\n\n"
        + "\n".join(f"- {w}" for w in warnings) + "\n", encoding="utf-8")
    return ImportedPackage(final, title, blog, warnings)


def _make_blank_thumb(path: Path, blog: str) -> None:
    from PIL import Image
    colors = {"buyi-canvas": (20, 33, 61), "wondercode": (24, 24, 32),
              "nakchal": (10, 25, 47), "body-revive": (240, 244, 240)}
    Image.new("RGB", (1200, 630), colors.get(blog, (20, 33, 61))).save(path)


def import_source(source: str | Path, out_root: str | Path,
                  blog_hint: str | None = None) -> list[ImportedPackage]:
    """폴더/zip/드라이브 링크에서 원고를 가져와 패키지로 변환한다."""
    out_root = Path(out_root)
    try:
        out_root.mkdir(parents=True, exist_ok=True)
    except OSError:
        out_root = out_root.parent / "imported-posts"
        out_root.mkdir(parents=True, exist_ok=True)
    source_str = str(source).strip()
    tmp: tempfile.TemporaryDirectory | None = None
    try:
        if source_str.startswith(("http://", "https://")):
            tmp = tempfile.TemporaryDirectory(prefix="drive-import-")
            local = download_drive_link(source_str, Path(tmp.name))
        else:
            local = Path(source_str).expanduser()
            if not local.exists():
                raise DriveImportError(f"경로가 없습니다: {local}")
            if local.is_file() and local.suffix.lower() == ".zip":
                tmp = tempfile.TemporaryDirectory(prefix="drive-import-")
                local = _extract_zip(local, Path(tmp.name))
            elif local.is_file():
                # 문서 파일 하나만 선택한 경우: 그 폴더를 단위로 본다
                local = local.parent
        units = _find_units(local)
        if not units:
            raise DriveImportError(
                "원고 문서를 찾지 못했습니다. docx/md/txt 원고가 들어 있는 "
                "폴더(또는 zip)를 선택하세요.")
        results, errors = [], []
        for unit in units:
            try:
                results.append(_convert_unit(unit, out_root, blog_hint))
            except Exception as e:
                errors.append(f"{unit}: {e}")
        if not results:
            raise DriveImportError("가져오기에 실패했습니다.\n" +
                                   "\n".join(errors))
        for r in results:
            if errors:
                r.warnings.append("일부 폴더 실패: " + "; ".join(errors))
        return results
    finally:
        if tmp is not None:
            tmp.cleanup()
