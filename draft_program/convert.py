"""노을이 원고 형식 -> 내부 마크다운 변환.

노을이는 지금 쓰던 형식 그대로 쓰면 된다. 프로그램이 여기서
마크다운으로 바꿔 처리한다 (2026-12-18 영훈 결정: 티스토리 원고만
마크다운으로 달라고 하지 말고, 프로그램이 변환하게).

받아주는 원고 형태:
- 마크다운(.md/.markdown): post.md 아니어도 됨, front matter 가능
- 워드/구글문서 내려받기(.docx): 제목 스타일·표·본문 이미지 추출
- 일반 텍스트(.txt): 맨 위 "블로그:/제목:/카테고리:/태그:" 머리말,
  번호 소제목, • 불릿, 탭 표, [이미지1] 자리표시를 마크다운으로
- HTML(.html/.htm): 제목·문단·목록·표·링크·이미지 변환
- 발행 안내 문서(안내/가이드 등): 제목·썸네일 문구·태그·관련글 추출

이 모듈은 package/drive_import 양쪽이 쓴다 (순환 import 방지용 분리).
"""
from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .markdown_parse import extract_related

DOC_EXTS = {".docx", ".md", ".markdown", ".txt", ".html", ".htm"}
GUIDE_KEYWORDS = ("안내", "가이드", "guide", "발행안내", "썸네일문구",
                  "클립안내", "설명서", "readme", "발행정보", "메타정보")


def is_guide_name(path: str | Path) -> bool:
    name = Path(path).stem.lower().replace(" ", "").replace("_", "")
    return any(k in name for k in GUIDE_KEYWORDS)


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
    # 이미지: 로컬 파일/URL 모두 마크다운 이미지로
    def _img(m):
        tag = m.group(0)
        src = re.search(r'src=["\']([^"\']+)["\']', tag)
        if not src:
            return ""
        alt = re.search(r'alt=["\']([^"\']*)["\']', tag)
        name = src.group(1).strip()
        return f"\n![{(alt.group(1) if alt else Path(name).stem)}]({name})\n"
    text = re.sub(r"(?is)<img\b[^>]*>", _img, text)
    # 표: 행/셀을 탭 표로 바꿔 text_to_markdown이 마크다운 표로 만든다
    def _row(m):
        cells = re.findall(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>", m.group(1))
        return "\n" + "\t".join(
            re.sub(r"\s+", " ", _strip_tags(c)).strip() for c in cells) + "\n"
    text = re.sub(r"(?is)<tr[^>]*>(.*?)</tr>", _row, text)
    text = re.sub(r"(?i)<h1[^>]*>(.*?)</h1>",
                  lambda m: f"\n# {_strip_tags(m.group(1))}\n", text)
    text = re.sub(r"(?i)<h[2-6][^>]*>(.*?)</h[2-6]>",
                  lambda m: f"\n## {_strip_tags(m.group(1))}\n", text)
    text = re.sub(r"(?is)<(strong|b)>(.*?)</\1>",
                  lambda m: f"**{_strip_tags(m.group(2))}**", text)
    text = re.sub(r"(?i)<li[^>]*>(.*?)</li>",
                  lambda m: f"- {_strip_tags(m.group(1))}\n", text)
    text = re.sub(r"(?i)</(p|div|table)>", "\n\n", text)
    text = re.sub(r"(?i)<br[^>]*>", "\n", text)
    text = _strip_tags(text)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(text)).strip() + "\n"


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


# ---------------------------------------------------------------- 일반 텍스트

# 원고 맨 위 머리말 키 (한글/영문) -> meta 키
_INLINE_KEYS = {
    "블로그": "blog", "blog": "blog",
    "제목": "title", "최종제목": "title", "글제목": "title",
    "title": "title",
    "카테고리": "category", "category": "category",
    "주제": "topic", "topic": "topic",
    "태그": "tags", "해시태그": "tags", "tags": "tags", "tag": "tags",
    "썸네일문구": "thumbnail_lines", "썸네일멘트": "thumbnail_lines",
    "대표이미지문구": "thumbnail_lines",
    "발행일": "publish_date", "예정일": "publish_date",
    "date": "publish_date", "publish_date": "publish_date",
}
_INLINE_LINE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?([0-9A-Za-z가-힣_ ]{1,12}?)\s*[:：]\s*(.+?)\s*$")


def _inline_key(raw: str) -> str | None:
    return _INLINE_KEYS.get(re.sub(r"\s+", "", raw).lower())


def parse_inline_meta(text: str) -> tuple[dict, str]:
    """원고 맨 위 머리말(블로그:/제목:/태그: …)을 meta로 분리한다.

    노을이가 안내 문서를 따로 안 만들고 원고 첫머리에 적어 보내는
    형태를 받는다. 머리말로 인정하는 조건: 처음 15줄 안에서
    인식되는 키가 2개 이상 연속(빈 줄 허용)으로 나오고, 그 뒤에
    본문이 남는다. 본문 속 "주의: …" 같은 줄을 머리말로 오인하지
    않게, 첫 인식 줄이 5줄 안에 있어야 한다.
    썸네일 문구는 "줄1 / 줄2 / 줄3" 형태를 thumbnail.lines로 바꾼다.
    """
    lines = text.splitlines()
    meta: dict = {}
    consumed = 0
    started_at = None
    for i, ln in enumerate(lines[:15]):
        s = ln.strip()
        if not s:
            if meta:
                consumed = i + 1
            continue
        if s in ("---", "***", "==="):
            if meta:
                consumed = i + 1
                break
            continue
        # 표 형태 머리말: | 제목 | … |
        cells = None
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            cells = [c for c in cells
                     if c and not re.fullmatch(r"[-: ]+", c)]
        m = _INLINE_LINE_RE.match(s)
        key = val = None
        if cells and len(cells) >= 2 and _inline_key(cells[0]):
            key, val = _inline_key(cells[0]), cells[1]
        elif m and _inline_key(m.group(1)):
            key, val = _inline_key(m.group(1)), m.group(2).strip()
        if key is None:
            break
        if started_at is None:
            started_at = i
            if i > 4:
                return {}, text
        if key == "thumbnail_lines":
            parts = [p.strip().strip('"“”\'') for p in
                     re.split(r"/|<br\s*/?>", val) if p.strip()]
            if len(parts) >= 2:
                meta["thumbnail"] = {"lines": parts[:3]}
        elif key == "tags":
            meta["tags"] = [t.strip().lstrip("#") for t in
                            re.split(r"[,/]", val) if t.strip()]
        else:
            meta[key] = val.strip().strip('"“”\'')
        consumed = i + 1
    if len(meta) < 2:
        return {}, text
    body = "\n".join(lines[consumed:]).lstrip("\n")
    if not body.strip():
        return {}, text
    return meta, body


_IMAGE_PLACEHOLDER_RE = re.compile(
    r"^\s*[\[(【]\s*(?:이미지|사진|image|img|photo)\s*"
    r"(?:[:：]?\s*([0-9A-Za-z가-힣_.\- ]+?))?\s*[\])】]\s*$", re.I)
_IMAGE_FILE_RE = re.compile(
    r"^[\w가-힣.\- ]+\.(?:png|jpe?g|webp|gif)$", re.I)


def normalize_image_placeholders(text: str,
                                 available: list[str]) -> str:
    """[이미지1]·(사진: body_1.png) 자리표시를 마크다운 이미지로.

    파일명이 적혀 있으면 그대로, 번호만 있으면 available(본문 이미지
    후보 파일명 목록, 순서대로)의 그 번호 파일을 쓴다. 맞는 파일이
    없으면 줄을 그대로 둔다 (검증에서 눈에 보이게).
    """
    out = []
    for ln in text.splitlines():
        m = _IMAGE_PLACEHOLDER_RE.match(ln)
        if not m:
            out.append(ln)
            continue
        arg = (m.group(1) or "").strip()
        name = None
        if arg and _IMAGE_FILE_RE.match(arg):
            name = arg
            for cand in available:
                if cand.lower() == name.lower() or \
                        cand.replace(" ", "_").lower() == \
                        name.replace(" ", "_").lower():
                    name = cand
                    break
        elif arg.isdigit():
            idx = int(arg) - 1
            if 0 <= idx < len(available):
                name = available[idx]
        elif not arg and available:
            name = available[0]
        out.append(f"![{Path(name).stem}]({name})" if name else ln)
    result = "\n".join(out)
    return result + "\n" if text.endswith("\n") else result


def text_to_markdown(text: str) -> str:
    """일반 텍스트 원고를 마크다운으로 정규화한다.

    이미 마크다운인 글에 적용해도 깨지지 않게 보수적으로:
    - •·▪ 불릿 -> "- "
    - 탭으로 나뉜 연속 행 -> 마크다운 표
    - ■/【…】 줄 -> 소제목(##). 번호 소제목 판정은
      markdown_parse가 이미 하므로 여기서는 건드리지 않는다.
    - [이미지1] 자리표시는 파일 목록을 모르는 단계라 그대로 두고
      normalize_image_placeholders가 따로 처리한다.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # HTML 표에서 온 탭 행 사이의 빈 줄 제거 (표가 쪼개지지 않게)
    text = re.sub(r"(?m)(\t[^\n]*)\n\n(?=[^\n]*\t)", r"\1\n", text)
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        s = ln.strip()
        # 탭 표: 탭이 있는 줄이 2줄 이상 연속
        if "\t" in ln and s:
            rows = []
            while i < len(lines) and "\t" in lines[i] \
                    and lines[i].strip():
                cells = [c.strip().replace("|", "/")
                         for c in lines[i].strip().split("\t")]
                rows.append(cells)
                i += 1
            if len(rows) >= 2:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                out.append("| " + " | ".join(rows[0]) + " |")
                out.append("| " + " | ".join(["---"] * width) + " |")
                for r in rows[1:]:
                    out.append("| " + " | ".join(r) + " |")
                out.append("")
                continue
            out.extend("\t".join(r) for r in rows)
            continue
        m = re.match(r"^\s*[•·▪◦]\s+(.+)$", ln)
        if m:
            out.append(f"- {m.group(1).strip()}")
            i += 1
            continue
        m = re.match(r"^\s*(?:■|▶|◆)\s*(.{1,60})$", ln) or \
            re.match(r"^\s*【(.{1,60})】\s*$", ln)
        if m and not s.endswith(("다.", "요.", "니다.")):
            out.append(f"## {m.group(1).strip()}")
            i += 1
            continue
        out.append(ln)
        i += 1
    md = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return md + "\n" if md else ""


def document_to_markdown(path: Path, image_dir: Path | None = None,
                         *, normalize: bool = True,
                         ) -> tuple[str, list[Path]]:
    """원고 파일 하나를 마크다운으로. (마크다운, 추출 이미지 목록)

    normalize=False면 안내 문서 파싱용으로 원문 그대로 돌려준다
    (docx/html은 그래도 변환한다 — 안내가 docx로 올 수 있다).
    """
    ext = path.suffix.lower()
    if ext == ".docx":
        md, extracted = docx_to_markdown(path, image_dir)
        return (text_to_markdown(md) if normalize else md), extracted
    text = read_text_file(path)
    if ext in (".html", ".htm"):
        md = html_to_markdown(text)
        return (text_to_markdown(md) if normalize else md), []
    if ext in (".md", ".markdown"):
        # 마크다운은 그대로 (자리표시만 호출 쪽에서 처리)
        return text.strip() + "\n", []
    # .txt 등 일반 텍스트
    return (text_to_markdown(text) if normalize
            else text.strip() + "\n"), []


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


def insert_images(md: str, names: list[str]) -> str:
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
