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

import html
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
from xml.etree import ElementTree as ET

import yaml

from .markdown_parse import (clean_blocks, clean_title, extract_related,
                             is_internal_meta,
                             merge_related, parse_post, sanitize_tags,
                             split_title_lines)
from .package import BLOGS, IMAGE_EXTS, find_post_file, load_package

LOGIN_URLS = {
    "naver": "https://nid.naver.com/nidlogin.login",
    "tistory": "https://www.tistory.com/auth/login",
    "drive": "https://drive.google.com/drive/my-drive",
}
LOGIN_LABELS = {"naver": "네이버", "tistory": "티스토리(카카오)",
                "drive": "구글 드라이브"}

DOC_EXTS = {".docx", ".md", ".markdown", ".txt", ".html", ".htm"}
GUIDE_KEYWORDS = ("안내", "가이드", "guide", "발행안내", "썸네일문구",
                  "클립안내", "설명서", "readme")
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


# ---------------------------------------------------------------- 문서 변환

def read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def docx_to_markdown(path: Path, image_dir: Path | None = None,
                     ) -> tuple[str, list[Path]]:
    """docx -> 마크다운. 표·소제목 변환, 본문 이미지는 추출해 자리 표시.

    반환: (마크다운, 추출된 본문 이미지 경로 목록 — 자리표시 순서와 동일)
    """
    extracted: list[Path] = []
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        rels: dict[str, str] = {}
        if "word/_rels/document.xml.rels" in names:
            root = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
            for rel in root:
                rels[rel.get("Id", "")] = rel.get("Target", "")
        doc = ET.fromstring(zf.read("word/document.xml"))

        def para_text(p) -> str:
            # 하이퍼링크는 [제목](URL)로 보존한다. 예전에는 URL이
            # 사라져 관련글 링크를 가져올 수 없었다.
            parts = []

            def walk(node):
                if node.tag == f"{_W}hyperlink":
                    text = "".join(t.text or "" for t in node.iter(f"{_W}t"))
                    target = rels.get(node.get(f"{_R}id", ""), "")
                    if target.startswith(("http://", "https://")):
                        parts.append(f"[{text}]({target})"
                                     if text and text != target else target)
                    else:
                        parts.append(text)
                    return
                if node.tag == f"{_W}t":
                    parts.append(node.text or "")
                elif node.tag == f"{_W}tab":
                    parts.append(" ")
                elif node.tag == f"{_W}br":
                    parts.append("\n")
                else:
                    for child in node:
                        walk(child)

            walk(p)
            return "".join(parts).strip()

        def para_style(p) -> str:
            el = p.find(f"{_W}pPr/{_W}pStyle")
            return el.get(f"{_W}val", "") if el is not None else ""

        def para_images(p) -> list[str]:
            out = []
            for blip in p.iter(f"{_A}blip"):
                rid = blip.get(f"{_R}embed", "")
                target = rels.get(rid, "")
                if target:
                    out.append("word/" + target.lstrip("/") if
                               not target.startswith("word/") else target)
            return out

        lines: list[str] = []
        body = doc.find(f"{_W}body")
        for child in body if body is not None else []:
            if child.tag == f"{_W}p":
                for img in para_images(child):
                    if image_dir is not None and img in names:
                        ext = Path(img).suffix.lower() or ".png"
                        dest = image_dir / f"body_{len(extracted) + 1}{ext}"
                        image_dir.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(zf.read(img))
                        extracted.append(dest)
                        lines.append(f"![{dest.stem}]({dest.name})")
                        lines.append("")
                text = para_text(child)
                if not text:
                    continue
                style = para_style(child).lower()
                if "heading1" in style or style == "title":
                    lines += [f"# {text}", ""]
                elif "heading" in style:
                    lines += [f"## {text}", ""]
                elif style.startswith("list") or text.startswith(("•", "·")):
                    lines.append(f"- {text.lstrip('•· ')}")
                else:
                    lines += [text, ""]
            elif child.tag == f"{_W}tbl":
                rows = []
                for tr in child.findall(f"{_W}tr"):
                    cells = []
                    for tc in tr.findall(f"{_W}tc"):
                        # 셀 안 줄바꿈(<w:br>·문단 나눔)은 공백으로 접어
                        # 마크다운 표 행이 쪼개지지 않게 한다.
                        cell = " ".join(
                            para_text(p).replace("\n", " ")
                            for p in tc.findall(f"{_W}p"))
                        cell = re.sub(r"\s+", " ", cell).strip()
                        cells.append(cell.replace("|", "/"))
                        # 가로 병합 셀(gridSpan): 차지하는 열 수만큼 빈 셀 추가
                        span_el = tc.find(f"{_W}tcPr/{_W}gridSpan")
                        if span_el is not None:
                            try:
                                span = int(span_el.get(f"{_W}val", "1"))
                            except ValueError:
                                span = 1
                            cells.extend([""] * max(0, span - 1))
                    if any(cells):
                        rows.append(cells)
                if rows:
                    width = max(len(r) for r in rows)
                    rows = [r + [""] * (width - len(r)) for r in rows]
                    lines.append("| " + " | ".join(rows[0]) + " |")
                    lines.append("| " + " | ".join(["---"] * width) + " |")
                    for r in rows[1:]:
                        lines.append("| " + " | ".join(r) + " |")
                    lines.append("")
    md = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    return md, extracted


def html_to_markdown(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
    # 링크 URL 보존 (관련글 등) — 태그 제거 전에 마크다운 링크로 바꾼다
    text = re.sub(
        r'(?is)<a\s+[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>',
        lambda m: f"[{_strip_tags(m.group(2)) or m.group(1)}]({m.group(1)})",
        text)
    text = re.sub(r"(?i)<h[12][^>]*>(.*?)</h[12]>",
                  lambda m: f"\n## {_strip_tags(m.group(1))}\n", text)
    text = re.sub(r"(?i)<li[^>]*>(.*?)</li>",
                  lambda m: f"- {_strip_tags(m.group(1))}\n", text)
    text = re.sub(r"(?i)</(p|div|tr)>", "\n\n", text)
    text = re.sub(r"(?i)<br[^>]*>", "\n", text)
    text = _strip_tags(text)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(text)).strip() + "\n"


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def document_to_markdown(path: Path, image_dir: Path | None = None,
                         ) -> tuple[str, list[Path]]:
    ext = path.suffix.lower()
    if ext == ".docx":
        return docx_to_markdown(path, image_dir)
    text = read_text_file(path)
    if ext in (".html", ".htm"):
        return html_to_markdown(text), []
    return text.strip() + "\n", []


# ---------------------------------------------------------------- 안내 문서 파싱

def _clean_line(line: str) -> str:
    return line.strip().strip("-*•·#>:： ").strip().strip('"“”\'')


# 썸네일 문구로 절대 쓰면 안 되는 줄 (안내 문서의 제목·표·다른 섹션).
# 실사용 사고: "썸네일 문구"가 언급된 줄 뒤의 다음 섹션 제목
# ("2-5 저장하고 적용하는 순서"), "네이버 클립", 표 머리글
# ("| 항목 | 내용 |")이 그대로 썸네일에 찍혔다.
_THUMB_REJECT_EXACT = {
    "네이버 클립", "클립", "제목", "태그", "해시태그", "카테고리", "주제",
    "설명", "항목", "내용", "구분", "썸네일", "썸네일 문구", "썸네일 멘트",
    "발행 안내", "안내", "순서", "저장", "임시저장", "대표 이미지",
}
_SECTION_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s*)?(?:\d+(?:-\d+)+|\d+[.)])\s+\S")  # 2-5 제목 / 1. 제목


def _is_thumb_candidate(line: str) -> bool:
    """썸네일 한 줄로 쓸 수 있는 줄인가 (표·제목·섹션명 제외)."""
    s = (line or "").strip()
    if not s or len(s) > 20:
        return False
    if "|" in s or s.startswith("#"):        # 마크다운 표/제목
        return False
    if re.fullmatch(r"[-:\s]+", s):          # 표 구분선
        return False
    if _SECTION_HEADING_RE.match(s):         # 2-5 저장하고… 같은 섹션 제목
        return False
    if s in _THUMB_REJECT_EXACT:
        return False
    if any(k in s for k in ("썸네일", "문구", "멘트")):
        return False
    if re.match(r"(?:제목|태그|해시태그|클립|설명|카테고리|주제)\s*[:：]", s):
        return False
    return True


def _is_section_boundary(line: str) -> bool:
    """썸네일 문구 수집 중단 경계 (다음 섹션/표가 시작된 줄)."""
    s = (line or "").strip()
    if not s:
        return False
    if s.startswith(("#", "|")) or _SECTION_HEADING_RE.match(s):
        return True
    if s in _THUMB_REJECT_EXACT:
        return True
    return bool(re.match(
        r"(?:제목|태그|해시태그|클립|설명|카테고리|주제)\s*[:：]", s))


def parse_guide(text: str) -> dict:
    """발행 안내 문서에서 제목·썸네일 문구·태그·클립 정보를 뽑는다."""
    info: dict = {"title": "", "thumb_lines": [], "tags": [],
                  "clip_title": "", "clip_hashtags": [], "related": []}
    lines = [ln.rstrip() for ln in text.splitlines()]
    for i, ln in enumerate(lines):
        s = ln.strip()
        # 표 형식 안내: | 최종 제목 | … | / | 썸네일 문구 A안 | 줄1 / 줄2 |
        if s.startswith("|"):
            cells = [_clean_line(c) for c in s.strip("|").split("|")]
            cells = [c for c in cells if c and not re.fullmatch(r"[-: ]+", c)]
            if len(cells) >= 2:
                key, val = cells[0], cells[1]
                if not info["title"] and re.search(
                        r"(최종\s*제목|글\s*제목|^제목$|title)", key, re.I):
                    info["title"] = val
                if not info["thumb_lines"] and "썸네일" in key and (
                        "A안" in key or "문구" in key or "멘트" in key):
                    cands = [_clean_line(c) for c in
                             re.split(r"/|<br\s*/?>", val) if c.strip()]
                    cands = [c for c in cands if _is_thumb_candidate(c)][:3]
                    if len(cands) >= 2:
                        info["thumb_lines"] = cands
                if not info["tags"] and re.search(r"(태그|해시태그)", key):
                    tags = re.findall(r"#?([0-9A-Za-z가-힣_]+)", val)
                    info["tags"] = [t for t in tags if len(t) > 1][:10]
        # A안: "줄1 / 줄2 / 줄3" 형태 (썸네일 섹션 안팎 모두)
        m = re.match(r"(?:[-*•]\s*)?A안(?:\([^)]*\))?\s*[:：]\s*(.+)", s)
        if m and not info["thumb_lines"]:
            cands = [_clean_line(c) for c in
                     re.split(r"/", m.group(1).strip('"“”')) if c.strip()]
            cands = [c for c in cands if _is_thumb_candidate(c)][:3]
            if len(cands) >= 2:
                info["thumb_lines"] = cands
        m = re.match(r"(?:최종\s*제목|제목|글\s*제목|title)\s*[:：]\s*(.+)", s, re.I)
        if m and not info["title"]:
            info["title"] = _clean_line(m.group(1))
        m = re.match(r"(?:태그|해시태그|tags?)\s*[:：]\s*(.+)", s, re.I)
        if m:
            tags = re.findall(r"#?([0-9A-Za-z가-힣_]+)", m.group(1))
            info["tags"] = [t for t in tags if len(t) > 1][:10]
        if "썸네일" in s and any(k in s for k in ("문구", "멘트", "텍스트")):
            # 표 안에 있는 경우: | 썸네일 문구 | 줄1 / 줄2 / 줄3 |
            cands: list[str] = []
            if s.startswith("|"):
                cells = [c.strip() for c in s.strip("|").split("|")]
                for cell in cells:
                    if "썸네일" in cell:
                        continue
                    cands += [_clean_line(c) for c in
                              re.split(r"/|<br\s*/?>", cell) if c.strip()]
            else:
                # 같은 줄 콜론 뒤, 또는 다음 줄들에서 2~3줄 수집.
                # 다음 섹션 제목·표가 나오면 그 자리에서 멈춘다
                # (건너뛰고 계속 모으면 엉뚱한 줄이 썸네일에 찍힌다).
                after = re.split(r"[:：]", s, maxsplit=1)[1] \
                    if re.search(r"[:：]", s) else ""
                cands = [_clean_line(c) for c in re.split(r"[/|]", after)
                         if c.strip()]
                j = i + 1
                while len(cands) < 3 and j < len(lines):
                    nxt = lines[j].strip()
                    if not nxt:
                        j += 1
                        continue
                    if _is_section_boundary(nxt):
                        break
                    cand = _clean_line(
                        re.sub(r"^[A-Ca-c]안\s*[:：]?\s*", "", nxt))
                    cand = re.sub(r"^\d+[.)]\s*", "", cand)
                    if _is_thumb_candidate(cand):
                        cands.append(cand)
                    j += 1
            cands = [c for c in cands if _is_thumb_candidate(c)][:3]
            if len(cands) >= 2 and not info["thumb_lines"]:
                info["thumb_lines"] = cands
        m = re.match(r"클립\s*제목\s*[:：]\s*(.+)", s)
        if m:
            info["clip_title"] = _clean_line(m.group(1))
    if not info["clip_hashtags"]:
        info["clip_hashtags"] = re.findall(r"#([0-9A-Za-z가-힣_]+)", text)[:10]
    # 안내 문서의 관련글 섹션도 가져온다 (제목+URL)
    _cleaned, info["related"] = extract_related(text)
    return info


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
    # meta.yaml + 본문 마크다운(post.md 아니어도 됨)이면 패키지다.
    return (folder / "meta.yaml").is_file() \
        and find_post_file(folder) is not None


def _is_guide(path: Path) -> bool:
    name = path.stem.lower().replace(" ", "").replace("_", "")
    return any(k in name for k in GUIDE_KEYWORDS)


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
    docs = sorted([p for p in files if p.suffix.lower() in DOC_EXTS
                   and not _is_guide(p)],
                  key=lambda p: (p.suffix.lower() != ".docx", p.name))
    guides = [p for p in files if p.suffix.lower() in DOC_EXTS and _is_guide(p)]
    if not docs:
        raise DriveImportError(f"원고 문서를 찾지 못했습니다: {unit}")
    manuscript = docs[0]
    if len(docs) > 1:
        warnings.append(
            f"문서가 {len(docs)}개라 '{manuscript.name}'을 원고로 썼습니다. "
            f"나머지: {', '.join(p.name for p in docs[1:])}")

    guide_info = {"title": "", "thumb_lines": [], "tags": [],
                  "clip_title": "", "clip_hashtags": [], "related": []}
    guide_texts = []
    for g in guides:
        try:
            gtext, _ = document_to_markdown(g)
        except Exception:
            continue
        guide_texts.append(gtext[:2000])
        parsed = parse_guide(gtext)
        for key, val in parsed.items():
            if val and not guide_info[key]:
                guide_info[key] = val

    dest = _unique_dir(out_root, "importing")
    md, embedded = document_to_markdown(manuscript, image_dir=dest)

    # 제목: 안내 문서 > 본문 첫 제목 > 파일명
    title = guide_info["title"]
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
    blog = blog_hint or infer_blog(str(unit), title, *guide_texts,
                                   md[:1000]) or "buyi-canvas"
    if not blog_hint and not infer_blog(str(unit), title, *guide_texts,
                                        md[:1000]):
        warnings.append("블로그를 자동 감지하지 못해 부의 캔버스로 정했습니다. "
                        "meta.yaml의 blog 값을 확인하세요.")

    # 이미지: 썸네일 후보 + 본문 이미지
    images = sorted([p for p in files if p.suffix.lower() in IMAGE_EXTS],
                    key=lambda p: p.name)
    thumb_src = next((p for p in images if any(
        k in p.stem.lower() for k in
        ("thumb", "썸네일", "대표", "cover", "thumbnail"))), None)
    if thumb_src is None and images:
        thumb_src = max(images, key=lambda p: p.stat().st_size)
        warnings.append(f"썸네일 원본을 '{thumb_src.name}'으로 추정했습니다.")
    import hashlib as _hl
    def _h(p):
        try:
            return _hl.sha256(p.read_bytes()).hexdigest()
        except OSError:
            return str(p)
    _seen = {_h(thumb_src)} if thumb_src is not None else set()
    body_srcs = []
    for p in images:
        if p is thumb_src or _h(p) in _seen:
            if p is not thumb_src:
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
    referenced = set(re.findall(r"!\[[^\]]*\]\(([^)]+)\)", md))
    missing = [n for n in body_names if n not in referenced]
    if missing:
        md = _insert_images(md, missing)
        warnings.append(f"본문 이미지 {len(missing)}장을 본문에 배치했습니다. "
                        "위치를 확인하세요.")

    # 부제: 첫 문단이 없으면 제목 기반 한 줄 (검증 통과용, 확인 필요)
    if not md.strip():
        raise DriveImportError(f"원고 본문이 비어 있습니다: {manuscript.name}")

    lines = guide_info["thumb_lines"]
    if not lines:
        lines = split_title_lines(title)
        warnings.append("안내 문서에서 썸네일 문구를 찾지 못해 제목을 나눠 "
                        f"넣었습니다: {lines} — 꼭 확인/수정하세요.")
    highlight = next((ln for ln in lines if re.search(r"\d", ln)),
                     lines[len(lines) // 2])

    _blocks_for_tags, _ = parse_post(md)
    tags = sanitize_tags(guide_info["tags"], title, _blocks_for_tags)
    if not guide_info["tags"]:
        warnings.append("태그를 제목·본문 핵심어에서 만들었습니다. 확인하세요.")

    # 관련글: 본문 끝 섹션 + 안내 문서에서 뽑아 meta로 옮기고,
    # 본문에서는 섹션을 제거한다 (날 URL 문단으로 입력되는 사고 방지).
    md, body_related = extract_related(md)
    related = merge_related(body_related, guide_info.get("related"))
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
    clip_src = next((p for p in files if p.suffix.lower() == ".mp4"), None)
    if clip_src is not None and BLOGS.get(blog, {}).get("platform") == "naver":
        shutil.copy2(clip_src, dest / "clip.mp4")
        cover = next((p for p in files if "clip" in p.stem.lower()
                      and p.suffix.lower() in IMAGE_EXTS), None)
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


def _insert_images(md: str, names: list[str]) -> str:
    """이미지를 소제목 뒤에 나눠 배치 (소제목이 없으면 글 끝에)."""
    blocks = re.split(r"\n(?=## )", md.strip())
    if len(blocks) <= 1:
        tail = "\n\n".join(f"![{Path(n).stem}]({n})" for n in names)
        return md.strip() + "\n\n" + tail + "\n"
    out = [blocks[0]]
    per = max(1, len(names) // max(1, len(blocks) - 1))
    idx = 0
    for block in blocks[1:]:
        out.append(block)
        for name in names[idx:idx + per]:
            out.append(f"![{Path(name).stem}]({name})")
        idx += per
    for name in names[idx:]:
        out.append(f"![{Path(name).stem}]({name})")
    return "\n\n".join(b.strip() for b in out if b.strip()) + "\n"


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
