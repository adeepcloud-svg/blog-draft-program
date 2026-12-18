"""post.md 블록 → 티스토리 본문 HTML 변환 (순수 함수, 브라우저 없음).

markdown_parse.Block 리스트를 에디터 본문에 삽입할 HTML 문자열로 바꾼다.
이미지 블록은 파일 첨부로만 들어가므로, 여기서는 콜백이 돌려주는
플레이스홀더 문자열로 자리만 표시한다 (기본값: HTML 주석).
티스토리 드라이버(tistory_editor.py)는 이미지 블록을 경계로 본문을
나눠 이 함수로 구간별 HTML을 만들어 삽입한다.

안전 규칙:
- 모든 텍스트는 html.escape 후에만 인라인 변환(**굵게**, 링크)을 적용한다.
  원고에 <script> 등이 있어도 그대로 실행되는 HTML이 되지 않는다.
- 링크 URL은 http/https/mailto/상대경로(/, #)만 허용한다.
  javascript: 등 그 외 스킴은 링크를 만들지 않고 텍스트만 남긴다.
- preset(presets.load_preset 결과)을 넘기면 문단 글자 크기·줄간격·정렬,
  소제목·부제·인용구·구분선 모양, 표 서식을 인라인 style로 반영한다.
  preset이 None이면 기존 출력과 완전히 같다. preset 값도 검증한 것만
  style에 넣으므로, 프리셋 파일에 이상한 문자열이 있어도 HTML이 깨지지
  않는다 (검증 실패 항목은 그냥 생략). preset에 없는 항목은 건드리지
  않는다. 이미지 캡션은 여기서 그리지 않는다 (이미지는 첨부로 들어가므로
  캡션은 에디터 쪽에서 presets.format_caption으로 만든다).
"""
from __future__ import annotations

import html
import re
from typing import Callable, Iterable

from .markdown_parse import Block

_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
# 이스케이프 후에도 [ ] ( ) 는 그대로 남는다. URL 안 괄호 한 쌍까지 허용.
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^()\s]+(?:\([^)]*\)[^()\s]*)?)\)")
_ALLOWED_URL_RE = re.compile(r"^(https?://|mailto:|/|#)", re.IGNORECASE)


def _bold(escaped: str) -> str:
    return _BOLD_RE.sub(r"<strong>\1</strong>", escaped)


def inline_html(text: str) -> str:
    """인라인 마크다운(**굵게**, [텍스트](url)) → HTML. 이스케이프 먼저."""
    escaped = html.escape(text or "")

    def _link(m: re.Match) -> str:
        label, url = m.group(1), m.group(2)
        # 스킴 검사는 이스케이프를 되돌린 값으로 (예: &#x6a;avascript: 차단).
        if not _ALLOWED_URL_RE.match(html.unescape(url).strip()):
            return _bold(label)
        # url은 이미 따옴표까지 이스케이프된 상태라 속성값으로 안전하다.
        return f'<a href="{url}">{_bold(label)}</a>'

    return _bold(_LINK_RE.sub(_link, escaped))


def _default_placeholder(filename: str) -> str:
    # 주석 안에 파일명이 들어가므로 주석 종료(-->)를 만들 수 없게 막는다.
    safe = html.escape(filename).replace("--", "- -")
    return f"<!-- image: {safe} -->"


# ------------------------------------------------------------ 프리셋 서식
# preset dict에서 검증된 값만 style 문자열로 만든다. 값이 없거나
# 검증에 실패하면 그 항목만 생략한다 (기본 동작 유지).

_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PADDING_RE = re.compile(r"^\d+(?:\.\d+)?px(?: \d+(?:\.\d+)?px){0,3}$")
_ALIGNS = {"left", "center", "right", "justify"}


def _preset_dict(preset) -> dict | None:
    return preset if isinstance(preset, dict) else None


def _num(value, lo: float, hi: float) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip().rstrip("px").strip())
        except ValueError:
            return None
    if not isinstance(value, (int, float)):
        return None
    return float(value) if lo <= value <= hi else None


def _fmt_num(value: float) -> str:
    return f"{value:g}"


def _color(value, fallback: str) -> str:
    if isinstance(value, str):
        text = value.strip()
        if text.lower() == "transparent" or _COLOR_RE.match(text):
            return text
    return fallback


def _padding(value, fallback: str) -> str:
    number = _num(value, 0, 64)
    if number is not None:
        return f"{_fmt_num(number)}px"
    if isinstance(value, str):
        text = re.sub(r"\s+", " ", value.strip())
        if _PADDING_RE.match(text):
            return text
    return fallback


def _font_px(preset: dict) -> float | None:
    return _num(preset.get("font_size_px"), 8, 40)


def _text_style(preset: dict) -> str:
    """문단 공통 서식: 글자 크기·줄간격·정렬 (있는 항목만)."""
    parts = []
    font = _font_px(preset)
    if font is not None:
        parts.append(f"font-size:{_fmt_num(font)}px")
    line = _num(preset.get("line_height"), 1.0, 300)
    if line is not None:
        if line > 3:  # 180(%) 표기 허용
            line = line / 100
        if 1.0 <= line <= 3.0:
            parts.append(f"line-height:{_fmt_num(round(line, 3))}")
    align = preset.get("align")
    if isinstance(align, str) and align.strip() in _ALIGNS:
        parts.append(f"text-align:{align.strip()}")
    return ";".join(parts) + (";" if parts else "")


def _style_attr(style: str) -> str:
    return f' style="{style}"' if style else ""


def _accent(preset: dict) -> str:
    return _color(preset.get("accent_color"), "#0B1220")


def _heading_style(preset: dict) -> str:
    parts = []
    font = _font_px(preset)
    if font is not None:
        parts.append(f"font-size:{_fmt_num(font + 4)}px")
    align = preset.get("align")
    if isinstance(align, str) and align.strip() in _ALIGNS:
        parts.append(f"text-align:{align.strip()}")
    style = preset.get("heading_style")
    if style == "numbered":
        parts += ["margin:32px 0 12px", "padding-bottom:8px",
                  f"border-bottom:2px solid {_accent(preset)}"]
    elif style == "bar":
        parts += [f"border-left:4px solid {_accent(preset)}",
                  "padding-left:12px"]
    elif style == "underline":
        table = preset.get("table") if isinstance(
            preset.get("table"), dict) else {}
        parts += ["padding-bottom:6px",
                  f"border-bottom:1px solid "
                  f"{_color(table.get('border_color'), '#d9d9d9')}"]
    # plain/모르는 값: 추가 장식 없음
    return ";".join(parts) + (";" if parts else "")


def _quote_style(preset: dict) -> str:
    style = _text_style(preset)
    kind = preset.get("quote_style")
    if kind == "bar":
        style += (f"border-left:3px solid {_accent(preset)};"
                  "padding-left:12px;margin-left:0;")
    elif kind == "box":
        table = preset.get("table") if isinstance(
            preset.get("table"), dict) else {}
        style += (f"border:1px solid "
                  f"{_color(table.get('border_color'), '#d9d9d9')};"
                  f"background-color:"
                  f"{_color(table.get('header_bg'), '#f5f6f7')};"
                  "padding:12px 16px;margin-left:0;margin-right:0;")
    return style


def _divider_html(preset: dict) -> str:
    table = preset.get("table") if isinstance(
        preset.get("table"), dict) else {}
    border = _color(table.get("border_color"), "#d9d9d9")
    kind = preset.get("divider_style")
    if kind == "line":
        style = f"border:none;border-top:1px solid {border};"
    elif kind == "short-line":
        style = (f"border:none;border-top:2px solid {_accent(preset)};"
                 "width:64px;margin:24px auto;")
    elif kind == "dots":
        style = f"border:none;border-top:2px dotted {border};"
    elif kind == "space":
        style = "border:none;height:24px;margin:0;"
    else:
        return "<hr>"
    return f'<hr style="{style}">'


def _table_html(rows: list[list[str]], preset: dict | None = None) -> str:
    if not rows:
        return "<table></table>"
    table_preset = {}
    if preset is not None and isinstance(preset.get("table"), dict):
        table_preset = preset["table"]
    border = _color(table_preset.get("border_color"), "#d9d9d9")
    padding = _padding(table_preset.get("cell_padding"), "8px 10px")
    header_bg = _color(table_preset.get("header_bg"), "#f5f6f7")
    cell = f"border:1px solid {border};padding:{padding};vertical-align:top;"
    head_style = cell + f"background-color:{header_bg};"
    head = "".join(
        f'<th style="{head_style}">{inline_html(c)}</th>' for c in rows[0])
    body_rows = []
    for row in rows[1:]:
        cells = "".join(
            f'<td style="{cell}">{inline_html(c)}</td>' for c in row)
        body_rows.append(f"<tr>{cells}</tr>")
    table_style = "border-collapse:collapse;width:100%;"
    if preset is not None:
        font = _num(table_preset.get("font_size_px"), 8, 32)
        if font is not None:
            table_style += f"font-size:{_fmt_num(font)}px;"
    # 티스토리 에디터가 표로 인식·유지하는 형태 (border + ke 정렬 속성)
    return (f'<table style="{table_style}" '
            'border="1" data-ke-align="alignLeft">'
            "<thead><tr>" + head + "</tr></thead>"
            "<tbody>" + "".join(body_rows) + "</tbody></table>")


def block_to_html(block: Block,
                  image_placeholder: Callable[[str], str] | None = None,
                  preset: dict | None = None) -> str:
    """블록 1개를 HTML로. 모르는 kind는 조용히 버리지 않고 오류를 낸다.

    preset: presets.load_preset 결과 dict (선택). 넘기면 문단·소제목·
    부제·인용구·구분선·표 서식을 반영하고, None이면 기존 출력과 같다.
    """
    preset = _preset_dict(preset)
    kind = block.kind
    if kind == "subtitle":
        if preset is None:
            return f"<p><strong>{inline_html(block.text)}</strong></p>"
        style = _text_style(preset)
        subtitle_style = preset.get("subtitle_style")
        if subtitle_style == "muted":
            return (f'<p{_style_attr(style + "color:#666666;")}>'
                    f"{inline_html(block.text)}</p>")
        if subtitle_style == "plain":
            return f"<p{_style_attr(style)}>{inline_html(block.text)}</p>"
        if subtitle_style == "centered":
            style += "text-align:center;"
        return (f"<p{_style_attr(style)}><strong>"
                f"{inline_html(block.text)}</strong></p>")
    if kind == "heading":
        if preset is None:
            return f"<h2>{inline_html(block.text)}</h2>"
        return (f"<h2{_style_attr(_heading_style(preset))}>"
                f"{inline_html(block.text)}</h2>")
    if kind == "paragraph":
        if preset is None:
            return f"<p>{inline_html(block.text)}</p>"
        return (f"<p{_style_attr(_text_style(preset))}>"
                f"{inline_html(block.text)}</p>")
    if kind == "bullets":
        items = "".join(f"<li>{inline_html(i)}</li>" for i in block.items)
        if preset is None:
            return f"<ul>{items}</ul>"
        return f"<ul{_style_attr(_text_style(preset))}>{items}</ul>"
    if kind == "quote":
        if preset is None:
            return f"<blockquote>{inline_html(block.text)}</blockquote>"
        return (f"<blockquote{_style_attr(_quote_style(preset))}>"
                f"{inline_html(block.text)}</blockquote>")
    if kind == "hr":
        return "<hr>" if preset is None else _divider_html(preset)
    if kind == "table":
        return _table_html(block.rows, preset)
    if kind == "shopping_disclosure":
        return (f'<p class="shopping-disclosure"><small>'
                f'{inline_html(block.text)}</small></p>')
    if kind == "shopping_link":
        url = block.items[0] if block.items else ""
        if not _ALLOWED_URL_RE.match(url.strip()):
            raise ValueError(f"쇼핑 링크 URL이 허용되지 않음: {url!r}")
        style = _style_attr(_text_style(preset)) if preset is not None else ""
        return (f'<p class="shopping-link"{style}>'
                f'<a href="{html.escape(url, quote=True)}" '
                f'rel="sponsored nofollow noopener" target="_blank">'
                f'{inline_html(block.text)}</a></p>')
    if kind == "image":
        placeholder = image_placeholder or _default_placeholder
        return placeholder(block.image)
    raise ValueError(f"알 수 없는 블록 kind: {kind!r} — HTML로 바꾸지 않고 중단")


def blocks_to_html(blocks: Iterable[Block],
                   image_placeholder: Callable[[str], str] | None = None,
                   preset: dict | None = None) -> str:
    """블록 리스트 → 본문 HTML 문자열 (블록 사이 개행).

    image_placeholder: 이미지 파일명을 받아 그 자리에 넣을 문자열을
    돌려주는 콜백. 생략하면 `<!-- image: 파일명 -->` 주석을 넣는다.
    실제 이미지 삽입은 첨부로 하므로, 드라이버는 보통 이미지 블록을
    경계로 구간을 나눠 호출하고 플레이스홀더는 쓰지 않는다.
    preset: presets.load_preset 결과 dict (선택, block_to_html 참고).
    """
    return "\n".join(block_to_html(b, image_placeholder, preset)
                     for b in blocks)
