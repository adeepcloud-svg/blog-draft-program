"""post.md 파싱 → 블록 리스트.

에디터 입력 단계(다음 마일스톤)가 블록 단위로 순차 입력할 수 있게 나눈다.
표는 셀 단위 입력을 위해 행·열 구조를 그대로 보존한다.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Block:
    kind: str  # subtitle|heading|paragraph|bullets|table|image|quote|hr
    text: str = ""
    items: list[str] = field(default_factory=list)      # bullets
    rows: list[list[str]] = field(default_factory=list)  # table (첫 행=머리글)
    image: str = ""                                       # image 파일명


def _is_table_sep(line: str) -> bool:
    return bool(re.match(r"^\s*\|?[\s:|-]+\|?\s*$", line)) and "-" in line


def _clean_cell(text: str) -> str:
    """셀 안 줄바꿈(<br>·실제 개행)·연속 공백을 한 줄로 접는다."""
    text = re.sub(r"(?i)<br\s*/?>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _split_row(line: str) -> list[str]:
    # 이스케이프된 파이프(\|)는 셀 구분자가 아니다
    placeholder = "\ue000"
    raw = line.strip().replace("\\|", placeholder)
    if raw.startswith("|"):
        raw = raw[1:]
    if raw.endswith("|"):
        raw = raw[:-1]
    return [_clean_cell(c).replace(placeholder, "|") for c in raw.split("|")]


def _repair_table(rows: list[list[str]], repairs: list[str]) -> list[list[str]]:
    """열 수 불일치·빈 셀을 자동 수정한다 (중단 사유로 만들지 않음).

    - 셀이 모자란 행(병합 셀·줄바꿈으로 잘린 행): 뒤를 '—'로 채움
    - 셀이 많은 행(셀 안 파이프): 넘친 셀을 마지막 셀에 합침
    - 빈 셀: '—'로 채움 (에디터 표 검증의 빈 셀 중단 방지)
    """
    if not rows:
        return rows
    width = len(rows[0])
    fixed: list[list[str]] = []
    for r, row in enumerate(rows):
        row = [_clean_cell(c) for c in row]
        if len(row) > width:
            repairs.append(f"표 {r + 1}행 셀 {len(row)}개 → 머리글 {width}열에 맞춰 "
                           "넘친 셀을 마지막 셀에 합쳤습니다.")
            row = row[:width - 1] + [" / ".join(c for c in row[width - 1:] if c)]
        elif len(row) < width:
            repairs.append(f"표 {r + 1}행 셀 {len(row)}개 → 머리글 {width}열에 맞춰 "
                           "빈 칸을 '—'로 채웠습니다.")
            row = row + [""] * (width - len(row))
        if any(c == "" for c in row):
            if r > 0:
                repairs.append(f"표 {r + 1}행 빈 셀을 '—'로 채웠습니다.")
            row = [c or "—" for c in row]
        fixed.append(row)
    return fixed


def parse_post(text: str) -> tuple[list[Block], list[str]]:
    """(블록, 경고) 반환. 표 깨짐은 자동 수정하고 경고로 남기지 않는다."""
    blocks, warnings, _repairs = parse_post_detailed(text)
    return blocks, warnings


def parse_post_detailed(text: str) -> tuple[list[Block], list[str], list[str]]:
    """(블록, 경고, 자동수정 내역) 반환.

    표 셀 안 줄바꿈으로 행이 여러 줄로 쪼개진 경우, 이어지는 줄을
    마지막 셀에 붙여 한 행으로 복원한다.
    """
    blocks: list[Block] = []
    warnings: list[str] = []
    repairs: list[str] = []
    lines = text.splitlines()
    i = 0
    first_paragraph = True

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # 이미지 단독 줄
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if m:
            blocks.append(Block("image", text=m.group(1), image=m.group(2)))
            i += 1
            continue

        # 소제목
        if stripped.startswith("## "):
            blocks.append(Block("heading", text=stripped[3:].strip()))
            i += 1
            continue
        if stripped.startswith("# "):
            blocks.append(Block("heading", text=stripped[2:].strip()))
            i += 1
            continue

        if stripped in ("---", "***"):
            blocks.append(Block("hr"))
            i += 1
            continue

        if stripped.startswith("> "):
            blocks.append(Block("quote", text=stripped[2:].strip()))
            i += 1
            continue

        # 표: | ... | 다음 줄이 구분선
        if stripped.startswith("|") and i + 1 < len(lines) and _is_table_sep(lines[i + 1]):
            rows = [_split_row(stripped)]
            width = len(rows[0])
            i += 2
            while i < len(lines):
                cur = lines[i].strip()
                if not cur:
                    break
                if cur.startswith("|"):
                    rows.append(_split_row(cur))
                    i += 1
                    continue
                # 셀 안 줄바꿈으로 쪼개진 행의 이어지는 줄:
                # 소제목·이미지·불릿 등 새 블록이 아니면 마지막 셀에 붙인다.
                if cur.startswith(("## ", "# ", "- ", "> ", "![", "---", "***")):
                    break
                parts = _split_row(cur)
                last = rows[-1]
                last[-1] = _clean_cell(f"{last[-1]} {parts[0]}")
                last.extend(parts[1:])
                repairs.append("표 셀 안 줄바꿈으로 쪼개진 행을 한 행으로 합쳤습니다: "
                               f"{cur[:40]}")
                i += 1
            blocks.append(Block("table", rows=_repair_table(rows, repairs)))
            continue

        # 번호 소제목: docx에서 제목 스타일이 아니라 일반 문단으로 온
        # "1. 한 표로 보는 두 상품" 같은 줄. 그대로 타이핑하면 에디터가
        # 자동 번호 목록으로 바꿔 다음 문단까지 "2."로 이어진다(실사용
        # 스크린샷). 짧은 단독 줄만 소제목으로 승격하고, 연속 번호
        # 목록(1.→2.)은 불릿으로 묶는다.
        mh = re.match(r"^(\d{1,2})[.)]\s+(\S.{1,44})$", stripped)
        if mh and not re.search(r"[.!?。]\s+\S", mh.group(2)):
            nxt = ""
            for j in range(i + 1, len(lines)):
                if lines[j].strip():
                    nxt = lines[j].strip()
                    break
            mn = re.match(r"^(\d{1,2})[.)]\s+", nxt)
            if mn and int(mn.group(1)) == int(mh.group(1)) + 1:
                items = []
                while i < len(lines):
                    mm = re.match(r"^(\d{1,2})[.)]\s+(.+)$",
                                  lines[i].strip())
                    if not mm:
                        break
                    items.append(mm.group(2).strip())
                    i += 1
                blocks.append(Block("bullets", items=items))
                continue
            blocks.append(Block("heading", text=stripped))
            first_paragraph = False
            i += 1
            continue

        # 불릿 묶음
        if stripped.startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            blocks.append(Block("bullets", items=items))
            continue

        # 문단: 빈 줄 전까지 이어 붙임
        para = [stripped]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(
            ("## ", "# ", "- ", "|", "> ", "![")
        ):
            para.append(lines[i].strip())
            i += 1
        kind = "subtitle" if first_paragraph else "paragraph"
        first_paragraph = False
        blocks.append(Block(kind, text=" ".join(para)))

    return blocks, warnings, list(dict.fromkeys(repairs))


def plain(text: str) -> str:
    """인라인 마크다운(**굵게**, 링크) 제거한 표시용 텍스트."""
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text


# ---------------------------------------------------------------- 관련글
# 실사용 사고: 원고 끝 "관련 글" 섹션(제목 불릿 + URL 문단)이 meta의
# related로 옮겨지지 않아, 본문에 날 URL 문단으로만 입력되고 링크 카드가
# 되지 않았다 ("관련글도 못 가져와"). 가져오기 단계와 실행 단계 양쪽에서
# 이 함수로 뽑아내, 이미 가져온 원고 폴더를 다시 실행해도 동작하게 한다.
_RELATED_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s*)?(?:관련\s*글|함께\s*(?:보면|읽으면)\s*좋은\s*글|"
    r"추천\s*글)\s*[:：]?\s*$")
_URL_RE = re.compile(r"https?://[^\s<>\]\)\"']+")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def _related_entry(title: str, url: str) -> dict:
    url = url.strip().rstrip(".,;")
    title = plain(title or "").strip(" -*•·:：")
    if not title or title == url:
        title = url
    return {"title": title, "url": url}


def extract_related(text: str) -> tuple[str, list[dict]]:
    """본문 끝 관련글 섹션을 뽑아 (섹션 제거한 본문, [{title,url}]) 반환.

    인식 형태: 마크다운 링크, "- 제목" 다음 줄 URL, "제목 - URL",
    URL만 있는 줄. 섹션 뒤 이미지/소제목/표가 나오면 거기서 멈추고
    그 내용은 본문에 그대로 남긴다. 뽑을 게 없으면 원본 그대로 반환.
    """
    lines = (text or "").splitlines()
    start = None
    for i, ln in enumerate(lines):
        if _RELATED_HEADING_RE.match(ln.strip()):
            start = i
            break
    if start is None:
        return text, []

    related: list[dict] = []
    seen: set[str] = set()
    pending_title = ""
    end = start + 1  # 섹션으로 소비한 마지막 줄 다음 인덱스
    i = start + 1
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        # 섹션 종료 경계: 이미지·소제목·표·구분선은 본문으로 남긴다
        if s.startswith(("![", "## ", "# ", "|", "---", "***")):
            break
        links = _MD_LINK_RE.findall(s)
        urls = _URL_RE.findall(s)
        bullet = re.match(r"^[-*•·]\s*(.+)$", s)
        body = bullet.group(1).strip() if bullet else s
        if links:
            for title, url in links:
                if url not in seen:
                    seen.add(url)
                    related.append(_related_entry(title, url))
            pending_title = ""
        elif urls and len(urls) == 1 and _URL_RE.sub("", body).strip(
                " -*•·:：()[]") == "":
            # URL만 있는 줄 — 앞 불릿/문단 제목과 짝짓는다
            url = urls[0]
            if url not in seen:
                seen.add(url)
                related.append(_related_entry(pending_title, url))
            pending_title = ""
        elif urls:
            # "제목 - https://…" 한 줄 형태
            url = urls[0]
            title = _URL_RE.sub("", body).strip(" -*•·:：()[]")
            if url not in seen:
                seen.add(url)
                related.append(_related_entry(title or pending_title, url))
            pending_title = ""
        elif bullet or len(body) <= 90:
            # 제목 후보 — 다음 비어 있지 않은 줄이 URL/링크일 때만 소비.
            # 아니면 일반 문단이 시작된 것이므로 섹션을 끝낸다.
            nxt = ""
            for j in range(i + 1, len(lines)):
                if lines[j].strip():
                    nxt = lines[j].strip()
                    break
            if _URL_RE.search(nxt) or _MD_LINK_RE.search(nxt):
                pending_title = body
            else:
                break
        else:
            break
        i += 1
        end = i
    if not related:
        return text, []
    cleaned = "\n".join(lines[:start] + lines[end:]).strip() + "\n"
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, related


def merge_related(*groups) -> list[dict]:
    """여러 출처(meta/본문/안내문서)의 관련글을 URL 기준 중복 제거해 합친다."""
    out: list[dict] = []
    seen: set[str] = set()
    for group in groups:
        for item in group or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url", "")).strip()
            if not url or url in seen:
                continue
            seen.add(url)
            out.append(_related_entry(str(item.get("title", "")), url))
    return out


# ---------------------------------------------------------------- 발행용 정리
# 실사용 스크린샷(2026-12-17 부의 캔버스 청년도약계좌 글)에서 확인된
# 부족한 점: 제목에 [블로그명]·날짜가 그대로 붙고, 본문 첫 줄에
# "부의캔버스 · 네이버 블로그 발행 원고 · 2026-12-20 (일) · 1편" 같은
# 내부 메타가 들어가고, 제목 반복 문단·대표 이미지 캡션·같은 이미지
# 중복·깨진 태그([부의캔버스], vs, 000만, (2026)가 그대로 나갔다.
# 가져오기 단계뿐 아니라 실행 단계에서도 이 정리로 걸러, 이미 가져온
# 원고 폴더를 다시 실행해도 같은 결과가 되게 한다.

_BLOG_NAMES = ("부의 캔버스", "부의캔버스", "원더코드", "낙찰해적단",
               "바디 리바이브", "바디리바이브")
_DATE_SUFFIX_RE = re.compile(
    r"[\s\-–—·|]*\(?\d{4}[-./]\d{1,2}[-./]\d{1,2}\)?\s*$")
_INTERNAL_META_RE = re.compile(
    r"(발행\s*원고|발행\s*안내|네이버\s*블로그\s*발행|티스토리\s*발행|"
    r"썸네일\s*(?:문구|멘트)|대표\s*이미지\s*(?:문구|멘트)|"
    r"^\s*(?:작성일|발행일|예정일|카테고리|주제|태그)\s*[:：])")


def clean_title(title: str) -> str:
    """발행용 제목: [블로그명] 접두사와 끝 날짜를 떼어낸다.

    본문 내용인 연도(예: "2027년 최저임금")는 건드리지 않는다.
    끝의 (2026-12-17) 같은 전체 날짜만 제거한다.
    """
    t = plain(str(title or "")).strip()
    t = re.sub(r"^\[[^\]]{1,20}\]\s*", "", t)
    for name in _BLOG_NAMES:
        t = re.sub(rf"^{re.escape(name)}\s*[·|:\-–—]\s*", "", t)
        # 파일명형 제목: "부의캔버스 2026-12-17 청년도약계좌…" /
        # "원더코드 2026-12-22 1 N배송…" — 블로그명+날짜(+편수) 제거
        t = re.sub(rf"^{re.escape(name)}\s+\d{{4}}-\d{{1,2}}-\d{{1,2}}"
                   rf"(?:\s+\d{{1,2}})?\s+", "", t)
    t = re.sub(r"^\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2})?\s+", "", t)
    t = _DATE_SUFFIX_RE.sub("", t).strip(" -–—·|")
    return re.sub(r"\s+", " ", t).strip()


def _norm_key(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", plain(text).lower())


def is_internal_meta(text: str) -> bool:
    t = plain(text).strip()
    if _INTERNAL_META_RE.search(t):
        return True
    # "블로그명 · … · 2026-12-20 (일) · 1편" 형태의 내부 표기
    if ("·" in t and re.search(r"\d{4}-\d{2}-\d{2}", t)
            and len(t) <= 80):
        return True
    return False


def _file_hash(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def clean_blocks(blocks: list[Block], title: str = "",
                 root: str | Path | None = None,
                 thumb_image: str = "") -> tuple[list[Block], list[str]]:
    """발행 전 블록 정리. (정리된 블록, 제거/변경 내역) 반환.

    - 내부 메타 문단(발행 원고·날짜·편수) 제거
    - 제목을 그대로 반복하는 도입 문단 제거
    - "▲ 대표 이미지 (썸네일)" 캡션 제거 (대표 이미지는 따로 붙음)
    - 썸네일 원본과 같은 본문 이미지, 이미 나온 이미지의 중복 제거
      (뒤따르는 ▲ 캡션도 함께 제거)
    - 연속 중복 문단 제거, 부제는 일반 문단으로
    """
    notes: list[str] = []
    title_key = _norm_key(clean_title(title))
    title_core = _norm_key(re.split(r"[—–-]", clean_title(title))[0])
    seen_hashes: set[str] = set()
    if root and thumb_image:
        h = _file_hash(Path(root) / thumb_image)
        if h:
            seen_hashes.add(h)
    out: list[Block] = []
    skip_caption = False
    for idx, b in enumerate(blocks):
        if b.kind in ("subtitle", "paragraph"):
            text = plain(b.text).strip()
            if is_internal_meta(text):
                notes.append(f"내부 메타 문단 제거: {text[:40]}")
                continue
            if skip_caption and text.startswith("▲"):
                notes.append(f"중복 이미지 캡션 제거: {text[:40]}")
                skip_caption = False
                continue
            skip_caption = False
            if re.match(r"^▲\s*(대표\s*이미지|썸네일)", text):
                notes.append(f"대표 이미지 캡션 제거: {text[:40]}")
                continue
            key = _norm_key(text)
            # 제목 반복 도입부: 제목 핵심부를 그대로 되풀이하는 짧은 문단
            if idx <= 3 and title_core and len(key) <= len(title_key) + 24 \
                    and (key.startswith(title_core)
                         or title_key.startswith(key[:20])):
                notes.append(f"제목 반복 문단 제거: {text[:40]}")
                continue
            if out and out[-1].kind in ("subtitle", "paragraph") \
                    and _norm_key(out[-1].text) == key:
                notes.append(f"중복 문단 제거: {text[:40]}")
                continue
            out.append(Block("paragraph", text=b.text))
            continue
        skip_caption = False
        if b.kind == "image":
            h = _file_hash(Path(root) / b.image) if root else None
            key = h or f"name:{b.image}"
            if key in seen_hashes:
                notes.append(f"중복 이미지 제거: {b.image}")
                skip_caption = True
                continue
            seen_hashes.add(key)
        out.append(b)
    return out, notes


_TAG_STOP = {"vs", "부의캔버스", "원더코드", "낙찰해적단", "바디리바이브", "그리고", "대한", "위한", "있는", "없는", "이렇게",
             "저렇게", "어떻게", "무엇을", "지금", "오늘", "정리", "총정리"}


def _tag_ok(tag: str) -> bool:
    t = str(tag).strip().strip("#[]()")
    if len(t) < 2 or len(t) > 20:
        return False
    if t.lower() in _TAG_STOP:
        return False
    if re.fullmatch(r"\(?\d{4}\)?", t):          # (2026 같은 날짜 조각
        return False
    if re.fullmatch(r"\d+(만|원|년|월|일|개|명|%)?", t):  # 000만 조각
        return False
    if re.search(r"[\[\](){}<>|/\\]", t):
        return False
    # 조사로 끝나는 제목 조각 (원과의 '과' 등)은 태그로 부적합
    if len(t) <= 3 and re.search(r"(과|와|을|를|은|는|이|가|에|의)$", t):
        return False
    return True


def derive_tags(title: str, blocks: list[Block] | None = None,
                limit: int = 10) -> list[str]:
    """제목·소제목에서 의미 단위 태그를 만든다 (단어 조각 금지).

    "청년도약계좌 vs 청년미래적금 — 5년 5,000만 원과 3년 갈아타기"
    → 청년도약계좌, 청년미래적금, 갈아타기 … 처럼 구 단위로 뽑는다.
    """
    clean = clean_title(title)
    cands: list[str] = []

    def add(tag: str) -> None:
        t = re.sub(r"\s+", "", str(tag).strip(" -–—·,/|()[]"))
        if _tag_ok(t) and t not in cands:
            cands.append(t)

    main = re.split(r"[—–]", clean)[0]
    for part in re.split(r"\bvs\b|대결|비교", main, flags=re.I):
        add(part)
    for part in re.split(r"[—–\-·,/|]+", clean):
        part = part.strip()
        # 숫자+단위 덩어리(5년 5,000만 원과)는 태그가 아니다
        part = re.sub(r"\d[\d,]*\s*(?:년|개월|만\s*원|원|%|명|개)?\s*"
                      r"(?:과|와|의|에)?", " ", part).strip()
        for word in part.split():
            add(word)
        if 2 <= len(part.replace(" ", "")) <= 12:
            add(part)
    for b in blocks or []:
        if b.kind == "heading":
            head = re.sub(r"^\d+[.)]\s*", "", plain(b.text))
            for word in re.split(r"[\s—–\-·,/|]+", head):
                if len(word) >= 4:
                    add(word)
    # 본문에서 자주 나오는 핵심 명사구(…계좌/…적금/…지원금 등) 보충
    body = " ".join(plain(b.text) for b in blocks or []
                    if b.kind in ("paragraph", "heading", "subtitle"))
    for m in re.finditer(
            r"[가-힣]{2,8}(?:계좌|적금|지원금|기여금|금리|수당|대출|보험|"
            r"연금|세금|공제|한도|만기|해지|가입|신청|조건|방법|계산)", body):
        add(m.group(0))
    return cands[:limit]


def sanitize_tags(tags, title: str = "",
                  blocks: list[Block] | None = None,
                  limit: int = 10) -> list[str]:
    """깨진 태그를 걸러내고, 모자라면 제목·소제목에서 보충한다."""
    out: list[str] = []
    for tag in tags or []:
        t = re.sub(r"\s+", "", str(tag).strip().strip("#[]()"))
        if _tag_ok(t) and t not in out:
            out.append(t)
    if len(out) < 5:
        for t in derive_tags(title, blocks, limit=limit):
            if t not in out:
                out.append(t)
            if len(out) >= limit:
                break
    return out[:limit]


def split_title_lines(title: str) -> list[str]:
    """제목을 썸네일 2~3줄로 분할 (숫자+단위를 쪼개지 않음).

    예전 방식은 "5년 5 / 000만 원과 3년"처럼 숫자 중간을 잘랐다.
    vs/대시 구 단위를 먼저 나누고, 줄은 의미 단위에서만 끊는다.
    """
    clean = clean_title(title)
    # 제목 구분자 | 도 썸네일 줄 경계로 쓴다 (줄에 |가 남으면 검증 오류)
    clean = re.sub(r"\s*\|\s*", " — ", clean)
    main, _, sub = clean.partition("—")
    main, sub = main.strip(), sub.strip()
    lines: list[str] = []
    if re.search(r"\bvs\b", main, re.I):
        left, right = re.split(r"\bvs\b", main, flags=re.I, maxsplit=1)
        lines = [f"{left.strip()} vs", right.strip()]
    elif main:
        lines = [main]
    if sub:
        # 부제는 숫자 덩어리를 빼고 핵심 구만 (예: 3년 갈아타기)
        sub_core = re.sub(r"\d[\d,]*\s*만\s*원과?\s*", "", sub).strip()
        lines.append(sub_core or sub)
    # 12자 넘는 줄은 단어 경계에서만 나눈다
    out: list[str] = []
    for line in lines:
        while len(line) > 12 and " " in line:
            cut = line.rfind(" ", 0, 13)
            if cut <= 0:
                break
            out.append(line[:cut].strip())
            line = line[cut + 1:].strip()
        if line:
            out.append(line[:14])
    out = [ln for ln in out if ln][:3]
    if len(out) < 2:
        out = [clean[:12], clean[12:24] or clean[:12]]
    return out


def thumb_lines_broken(lines) -> bool:
    """썸네일 문구가 제목을 기계로 자른 조각인지 판정."""
    for line in lines or []:
        t = str(line).strip()
        if re.match(r"^\d{3,}", t):            # 000만 원과 …
            return True
        if re.search(r"\d\s*$", t) and len(t) >= 6 \
                and re.search(r"\d\s+\d$", t):  # … 5년 5
            return True
        if "|" in t or t.startswith("#"):
            return True
    return False
