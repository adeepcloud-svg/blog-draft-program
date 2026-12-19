"""표를 이미지(PNG)로 렌더링 — 네이버 표 입력 최후 폴백.

네이버 스마트에디터에서 HTML 표 붙여넣기가 텍스트로 박히거나
표 버튼 크기 조정이 실패하면, 예전에는 임시저장 전체가 중단됐다
(2026-12-19 원더코드 표 6개 중 일부 실패가 반복). 표를 이미지로
만들어 첨부하면 이미지 첨부 경로는 실사용에서 안정적이므로
임시저장 자체는 끝낼 수 있다.

단점도 분명하다: 표 안 텍스트가 검색·AI 인용에 안 읽히고,
모바일에서 확대해야 읽힐 수 있다. 그래서 1순위가 아니라
붙여넣기·표 버튼이 모두 실패했을 때만 쓰는 최후 폴백이며,
호출 쪽이 로그 경고와 발행 전 체크리스트를 남긴다.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .thumbnail import _load_font, find_font

WIDTH = 1200
PAD_X = 18
PAD_Y = 12
FONT_SIZE = 30
HEADER_BG = "#0B2A4A"
HEADER_FG = "#FFFFFF"
BODY_BG = "#FFFFFF"
ALT_BG = "#F1F5F9"
BORDER = "#94A3B8"
TEXT = "#0F172A"
LINE_SPACING = 1.25


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in str(text).split("\n"):
        para = para.strip()
        if not para:
            lines.append("")
            continue
        cur = ""
        for ch in para:
            cand = cur + ch
            if cur and draw.textlength(cand, font=font) > max_w:
                # 단어 경계가 있으면 거기서 끊고, 없으면 글자 단위
                cut = cur.rfind(" ")
                if cut > len(cur) // 2:
                    lines.append(cur[:cut])
                    cur = cur[cut + 1:] + ch
                else:
                    lines.append(cur)
                    cur = ch
            else:
                cur = cand
        if cur:
            lines.append(cur)
    return lines or [""]


def render_table_image(rows: list[list[str]], out_path: Path) -> Path:
    """rows를 표 이미지로 그려 out_path(PNG)에 저장한다."""
    if not rows or not rows[0]:
        raise ValueError("빈 표는 이미지로 만들 수 없습니다")
    n_cols = len(rows[0])
    rows = [[str(c) for c in (row + [""] * n_cols)[:n_cols]]
            for row in rows]
    font = _load_font(find_font(), FONT_SIZE)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    # 열 너비: 내용 길이에 비례하되 한 열이 전체를 먹지 않게 상한
    weights = []
    for c in range(n_cols):
        longest = max(probe.textlength(rows[r][c], font=font)
                      for r in range(len(rows)))
        weights.append(min(max(longest, 90), WIDTH * 0.55))
    total_w = sum(weights)
    col_ws = [max(110, int(WIDTH * w / total_w)) for w in weights]
    col_ws[-1] += WIDTH - sum(col_ws)

    wrapped = [[_wrap(probe, rows[r][c], font, col_ws[c] - PAD_X * 2)
                for c in range(n_cols)] for r in range(len(rows))]
    line_h = int(FONT_SIZE * LINE_SPACING)
    row_hs = [max(len(cell) for cell in row) * line_h + PAD_Y * 2
              for row in wrapped]
    img = Image.new("RGB", (WIDTH, sum(row_hs)), BODY_BG)
    draw = ImageDraw.Draw(img)
    y = 0
    for r, row in enumerate(wrapped):
        bg = HEADER_BG if r == 0 else (ALT_BG if r % 2 == 0 else BODY_BG)
        fg = HEADER_FG if r == 0 else TEXT
        draw.rectangle([0, y, WIDTH, y + row_hs[r]], fill=bg)
        x = 0
        for c, lines in enumerate(row):
            ty = y + PAD_Y
            for line in lines:
                if line:
                    draw.text((x + PAD_X, ty), line, font=font, fill=fg)
                ty += line_h
            draw.rectangle([x, y, x + col_ws[c], y + row_hs[r]],
                           outline=BORDER, width=2)
            x += col_ws[c]
        y += row_hs[r]
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG")
    return out_path
