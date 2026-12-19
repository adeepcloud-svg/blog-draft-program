"""썸네일 문구 합성 (Pillow).

입력: 문구 없는 원본 + meta.thumbnail.lines
출력: thumb_final.png (원본은 건드리지 않음)

블로그별 톤 (SPEC 3절):
- 부의 캔버스: 흰색 #F8FAFC + 강조 노랑 #FACC15, 외곽선 #0B1220
- 원더코드: 흰색 + 노랑, 외곽선 다크 네이비 (다크 네이비 배경 전제)
- 낙찰해적단: 흰색 + 골드, 외곽선 다크 네이비
- 바디 리바이브: 다크 틸 + 틸 강조, 흰 외곽선 (밝은 배경 전제)

문구가 여백 폭을 넘으면 자동 줄바꿈하고 폰트를 단계적으로 축소한다.
그래도 안 들어가면 사용 폭을 넓히고, 마지막에는 줄 수를 줄여서라도
썸네일을 만든다 (긴 멘트 때문에 중단하지 않음).

겹침 방지 (2026-12-19 실사용 스크린샷): 원본이 세로형 완성 썸네일
(글자가 이미 디자인돼 있음)인데 멘트가 제목에서 자동 생성된 경우,
그 위에 제목을 또 얹으면 글자가 겹친다. 이때는 원본을 그대로
thumb_final.png로 쓴다. meta.thumbnail.overlay=false면 항상 그대로
쓰고, overlay=true면 세로형이어도 강제로 문구를 얹는다.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .markdown_parse import split_title_lines, thumb_lines_broken

TONES = {
    "buyi-canvas": {"base": "#F8FAFC", "highlight": "#FACC15", "stroke": "#0B1220"},
    "wondercode": {"base": "#FFFFFF", "highlight": "#FACC15", "stroke": "#0B1B33"},
    "nakchal": {"base": "#FFFFFF", "highlight": "#E3B341", "stroke": "#0A1428"},
    "body-revive": {"base": "#0B2E35", "highlight": "#0E7C86", "stroke": "#FFFFFF"},
}

# 굵은 한글 폰트 후보 (윈도우 노트북 우선, 없으면 리눅스)
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\malgunbd.ttf",                      # 맑은 고딕 Bold (윈도우 기본)
    r"C:\Windows\Fonts\malgun.ttf",                        # 맑은 고딕 (Bold 없을 때)
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",  # 리눅스 검증용
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
]

MAX_WIDTH_RATIO = {"left": 0.58, "center": 0.88, "bottom": 0.88}
START_SIZE_RATIO = 0.12    # 이미지 높이 대비 시작 글자 크기
MIN_SIZE_RATIO = 0.02      # 절대 최소 (이 아래로는 줄이지 않고 줄 수를 줄임)
PREFERRED_MIN_RATIO = 0.045  # 이 크기까지는 원래 여백 폭 안에서 해결 시도
MAX_LINES = 6              # 자동 줄바꿈 후 허용 줄 수
LINE_SPACING = 1.18


class ThumbnailError(Exception):
    pass


def find_font() -> str:
    env = os.environ.get("DRAFT_FONT")
    if env and Path(env).is_file():
        return env
    for cand in FONT_CANDIDATES:
        if Path(cand).is_file():
            return cand
    raise ThumbnailError(
        "굵은 한글 폰트를 찾지 못했습니다. DRAFT_FONT 환경변수로 폰트 파일 경로를 지정하세요."
    )


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    # TTC는 한국어 인덱스를 시도하고, 실패하면 기본값
    if path.lower().endswith(".ttc"):
        for index in (1, 0):
            try:
                return ImageFont.truetype(path, size, index=index)
            except OSError:
                continue
    return ImageFont.truetype(path, size)


def _dedupe_lines(lines: list[str]) -> list[str]:
    """중복·포함 관계인 멘트 줄을 제거한다 (제목 중복 얹기 방지).

    - 같은 줄 반복, 다른 줄에 통째로 포함되는 줄은 뺀다.
    - 한 줄 안에서 같은 구가 반복되면 한 번만 남긴다.
    """
    def key(text: str) -> str:
        return re.sub(r"[^0-9A-Za-z가-힣]", "", text)

    cleaned: list[str] = []
    for line in lines or []:
        text = " ".join(str(line).split()).strip(" ,")
        words = text.split()
        # "12월에 넣고 12월에 넣고"처럼 구 전체가 반복되면 절반만
        half = len(words) // 2
        if half and len(words) % 2 == 0 and words[:half] == words[half:]:
            words = words[:half]
        # 연속 중복 단어 제거
        words = [w for i, w in enumerate(words)
                 if i == 0 or w != words[i - 1]]
        text = " ".join(words)
        if text and key(text):
            cleaned.append(text)
    out: list[str] = []
    for text in cleaned:
        k = key(text)
        if any(k == key(kept) or k in key(kept) for kept in out):
            continue
        # 새 줄이 기존 줄을 포함하면 기존(짧은) 줄을 빼고 새 줄을 쓴다
        out = [kept for kept in out if key(kept) not in k]
        out.append(text)
    return out


def make_thumbnail(pkg, out_name: str = "thumb_final.png") -> Path:
    """패키지 썸네일 편집본 생성. 검증 통과한 패키지만 호출할 것.

    문구가 없으면 제목에서 나누고, 원본 이미지가 없으면 블로그 톤
    단색 배경으로 만든다 (티스토리 마크다운 원고처럼 thumbnail
    항목 없이 오는 경우).
    """
    thumb = pkg.thumbnail
    raw_lines = [str(x) for x in thumb.get("lines") or []]
    lines = _dedupe_lines(raw_lines)
    title_lines = split_title_lines(pkg.title) if pkg.title else []
    # 멘트가 제목에서 자동 생성된 것인지 (안내 문서에서 준 멘트와 구분)
    from_title = not lines or thumb_lines_broken(lines) or \
        _dedupe_lines(lines) == _dedupe_lines(title_lines)
    if lines and thumb_lines_broken(lines):
        # "5년 5 / 000만 원과 3년"처럼 숫자를 자른 문구는 제목에서
        # 의미 단위로 다시 나눈다 (실사용 스크린샷 반영).
        lines = title_lines
    if not lines:
        lines = title_lines
    lines = _dedupe_lines(lines)

    src = pkg.root / str(thumb.get("image", "thumb.png"))
    if src.is_file():
        img = Image.open(src).convert("RGB")
    else:
        # 원본이 없으면 블로그 톤 단색 배경 (drive_import와 같은 색)
        colors = {"buyi-canvas": (20, 33, 61), "wondercode": (24, 24, 32),
                  "nakchal": (10, 25, 47), "body-revive": (240, 244, 240)}
        img = Image.new("RGB", (1200, 630),
                        colors.get(pkg.blog, (20, 33, 61)))
    W, H = img.size

    # 완성 썸네일 겹침 방지: 세로형 원본은 글자가 이미 디자인된
    # 완성본인 경우가 많다 (2026-12-19 연말정산 스크린샷 — 제목
    # 자동 멘트를 또 얹어 글자가 겹쳤다). 제목 자동 멘트일 때만
    # 원본을 그대로 쓰고, 안내 문서 멘트면 기존대로 얹는다.
    # overlay=false면 항상 그대로, overlay=true면 강제 합성.
    overlay = thumb.get("overlay")
    if src.is_file() and (overlay is False or
                          (overlay is not True and H > W and from_title)):
        out = pkg.root / out_name
        img.save(out, "PNG")
        return out

    if not lines:
        raise ThumbnailError("썸네일 멘트(lines)와 제목이 모두 없어 중단합니다.")
    highlight = thumb.get("highlight")
    if highlight not in lines:
        highlight = next((ln for ln in lines if any(c.isdigit() for c in ln)),
                         lines[len(lines) // 2])
    position = thumb.get("position", "left")
    tone = TONES.get(pkg.blog, TONES["buyi-canvas"])
    draw = ImageDraw.Draw(img)
    font_path = find_font()

    base_ratio = MAX_WIDTH_RATIO.get(position, 0.58)
    if H > W:
        # 세로형은 폭이 좁아 58%면 줄바꿈이 폭발해 줄이 겹쳐 보인다.
        base_ratio = max(base_ratio, 0.88)
    # 세로로 긴 이미지에서 높이만 기준으로 잡으면 글자가 과하게 커진다
    start_size = max(20, int(min(H * START_SIZE_RATIO, W * 0.13)))
    preferred_min = max(20, int(min(H * PREFERRED_MIN_RATIO, W * 0.05)))
    abs_min = max(18, int(min(H * MIN_SIZE_RATIO, W * 0.028)))
    stroke_w = lambda s: max(2, round(s * 0.09))

    def text_w(text, font, size):
        return draw.textbbox((0, 0), text, font=font,
                             stroke_width=stroke_w(size))[2]

    def wrap_line(line, font, size, max_w):
        """단어 경계에서 줄바꿈. 한 단어가 폭보다 길면 글자 단위로 자른다."""
        chunks, cur = [], ""
        for word in line.split():
            cand = f"{cur} {word}".strip()
            if text_w(cand, font, size) <= max_w:
                cur = cand
                continue
            if cur:
                chunks.append(cur)
                cur = ""
            while word and text_w(word, font, size) > max_w:
                cut = max(1, int(len(word) * max_w
                                 / max(1, text_w(word, font, size))))
                while cut > 1 and text_w(word[:cut], font, size) > max_w:
                    cut -= 1
                chunks.append(word[:cut])
                word = word[cut:]
            cur = word
        if cur:
            chunks.append(cur)
        return chunks or [line]

    def line_height(size):
        font = _load_font(font_path, size)
        bbox = draw.textbbox((0, 0), "가나다", font=font,
                             stroke_width=stroke_w(size))
        return max(int(size * LINE_SPACING), bbox[3] - bbox[1] + 4)

    def layout(size, max_w):
        font = _load_font(font_path, size)
        rendered = []
        for line in lines:
            for chunk in wrap_line(line, font, size, max_w):
                rendered.append((chunk, line == highlight))
        block_h = line_height(size) * len(rendered)
        return rendered, block_h

    def fits(size, max_w):
        rendered, block_h = layout(size, max_w)
        if len(rendered) <= MAX_LINES and block_h <= H * 0.85:
            return rendered
        return None

    def search(max_w, floor):
        size = start_size
        while size >= floor:
            rendered = fits(size, max_w)
            if rendered is not None:
                return size, rendered
            size = int(size * 0.92)
        return None

    # 1) 원래 여백 폭 안에서 줄바꿈+축소 (선호 최소 크기까지)
    # 2) 폭을 넓혀서 다시, 3) 절대 최소 크기까지 축소
    found = search(int(W * base_ratio), preferred_min)
    if found is None and base_ratio < 0.88:
        found = search(int(W * 0.88), preferred_min)
    if found is None:
        found = search(int(W * 0.88), abs_min)
    if found is not None:
        size, rendered = found
    else:
        # 최후 수단: 절대 최소 크기 + 들어가는 줄 수까지만 (말줄임)
        size = abs_min
        max_w = int(W * 0.88)
        rendered, _ = layout(size, max_w)
        max_fit = max(1, int(H * 0.85 / (size * LINE_SPACING)))
        if len(rendered) > max_fit:
            rendered = rendered[:max_fit]
            text, hl = rendered[-1]
            font = _load_font(font_path, size)
            while text and text_w(text + "…", font, size) > max_w:
                text = text[:-1]
            rendered[-1] = (text + "…", hl)

    font = _load_font(font_path, size)
    line_h = line_height(size)
    block_h = line_h * len(rendered)
    margin_x = int(W * 0.055)

    if position == "left":
        x, y = margin_x, (H - block_h) // 2
        align = "left"
    elif position == "center":
        x, y = W // 2, (H - block_h) // 2
        align = "center"
    else:  # bottom
        x, y = W // 2, H - block_h - int(H * 0.07)
        align = "center"

    y = max(0, min(y, H - block_h))
    for idx, (line, is_highlight) in enumerate(rendered):
        color = tone["highlight"] if is_highlight else tone["base"]
        draw.text(
            (x, y + idx * line_h),
            line,
            font=font,
            fill=color,
            stroke_width=stroke_w(size),
            stroke_fill=tone["stroke"],
            anchor="la" if align == "left" else "ma",
        )

    out = pkg.root / out_name
    img.save(out, "PNG")
    return out
