"""썸네일 문구 합성 (Pillow).

입력: 문구 없는 원본 + meta.thumbnail.lines
출력: thumb_final.png (원본은 건드리지 않음)

블로그별 톤 (SPEC 3절):
- 부의 캔버스: 흰색 #F8FAFC + 강조 노랑 #FACC15, 외곽선 #0B1220
- 원더코드: 흰색 + 노랑, 외곽선 다크 네이비 (다크 네이비 배경 전제)
- 낙찰해적단: 흰색 + 골드, 외곽선 다크 네이비
- 바디 리바이브: 다크 틸 + 틸 강조, 흰 외곽선 (밝은 배경 전제)

문구가 여백 폭을 넘으면 자동 축소하고, 최소 크기 아래로 내려가면
ThumbnailError로 중단한다 (읽을 수 없는 썸네일을 만들지 않음).
"""
from __future__ import annotations

import os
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
MIN_SIZE_RATIO = 0.045     # 이 아래로 축소해야 하면 중단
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


def make_thumbnail(pkg, out_name: str = "thumb_final.png") -> Path:
    """패키지 썸네일 편집본 생성. 검증 통과한 패키지만 호출할 것.

    문구가 없으면 제목에서 나누고, 원본 이미지가 없으면 블로그 톤
    단색 배경으로 만든다 (티스토리 마크다운 원고처럼 thumbnail
    항목 없이 오는 경우).
    """
    thumb = pkg.thumbnail
    lines = [str(x) for x in thumb.get("lines") or []]
    if lines and thumb_lines_broken(lines):
        # "5년 5 / 000만 원과 3년"처럼 숫자를 자른 문구는 제목에서
        # 의미 단위로 다시 나눈다 (실사용 스크린샷 반영).
        lines = split_title_lines(pkg.title)
    if not lines:
        lines = split_title_lines(pkg.title) if pkg.title else []
    if not lines:
        raise ThumbnailError("썸네일 멘트(lines)와 제목이 모두 없어 중단합니다.")
    highlight = thumb.get("highlight")
    if highlight not in lines:
        highlight = next((ln for ln in lines if any(c.isdigit() for c in ln)),
                         lines[len(lines) // 2])
    position = thumb.get("position", "left")
    tone = TONES.get(pkg.blog, TONES["buyi-canvas"])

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
    draw = ImageDraw.Draw(img)
    font_path = find_font()

    max_w = int(W * MAX_WIDTH_RATIO.get(position, 0.58))
    size = int(H * START_SIZE_RATIO)
    min_size = int(H * MIN_SIZE_RATIO)
    stroke_w = lambda s: max(2, round(s * 0.09))

    while size >= min_size:
        font = _load_font(font_path, size)
        widths = [
            draw.textbbox((0, 0), line, font=font, stroke_width=stroke_w(size))[2]
            for line in lines
        ]
        block_h = int(size * LINE_SPACING) * len(lines)
        if max(widths) <= max_w and block_h <= H * 0.8:
            break
        size = int(size * 0.92)
    else:
        raise ThumbnailError(
            f"멘트가 여백에 들어가지 않습니다 (최소 크기 {min_size}px에서도 폭 초과). "
            "멘트를 줄이거나 position을 바꾸세요."
        )

    font = _load_font(font_path, size)
    line_h = int(size * LINE_SPACING)
    block_h = line_h * len(lines)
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

    for idx, line in enumerate(lines):
        color = tone["highlight"] if line == highlight else tone["base"]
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
