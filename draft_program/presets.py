"""블로그별 프리셋(카테고리·주제·태그 수·본문 서식·체크리스트) 로딩.

프리셋은 블로그마다 YAML 파일 하나로 둔다 (presets/<blog>.yaml).
사용자가 메모장으로 직접 고칠 수 있게 주석을 달아 배포하고, 파일이
없거나 깨져 있어도 프로그램이 죽지 않도록 이 모듈 안에 같은 내용의
내장 기본값(BUILTIN_PRESETS)을 둔다. YAML과 내장 기본값이 어긋나지
않는지는 tests/run_preset_tests.py가 전 항목 비교로 지킨다.

탐색 순서 (load_preset):
1. preset_dir 인자가 있으면 그 폴더의 <blog>.yaml
2. 없으면 exe 옆 presets/ (개발 실행 시에는 프로그램 폴더의 presets/,
   그다음 현재 작업 폴더의 presets/)
3. 파일이 없거나 읽을 수 없거나 형식이 깨졌으면 내장 기본값

어떤 경우에도 예외를 던지지 않는다. 문제는 반환 dict의 "_warnings"
(문자열 리스트)에 담고, 실제로 읽은 위치는 "_source"에 담는다
(파일 경로 문자열 또는 "builtin"). 부분적으로만 적힌 YAML은 내장
기본값 위에 덮어쓰는 방식으로 합쳐지므로, 바꾸고 싶은 항목만 적어도
된다. 빈 값(""·null)은 "안 바꿈"으로 보고 기본값을 유지한다.

apply_preset_defaults(meta, preset)는 meta dict를 제자리에서 고친다:
category/topic이 비어 있을 때만 프리셋 값으로 채우고(이미 있는 값은
절대 덮지 않음), 태그 수 부족 등 발행 전 확인할 항목 리스트를 반환한다.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

try:  # PyYAML은 requirements에 있지만, 없어도 내장 기본값으로 동작해야 한다
    import yaml
except Exception:  # pragma: no cover - 환경 문제 시 폴백
    yaml = None  # type: ignore[assignment]

# ---------------------------------------------------------------- 내장 기본값
# presets/*.yaml과 내용이 같아야 한다 (테스트가 강제).
# 근거가 있는 값과 그냥 기본값인 값의 구분은 YAML 주석에 적어 둔다.

_COMMON = {
    "font_size_px": 16,
    "line_height": 1.8,
    "align": "left",
    "subtitle_style": "bold",
    "image_caption": {"show": False, "format": "{alt}"},
    "table": {"font_size_px": 14, "header_bg": "#f5f6f7",
              "border_color": "#d9d9d9", "cell_padding": "8px 10px"},
    "quote_style": "bar",
    "divider_style": "line",
    "related": {"count": 2, "heading": "함께 보면 좋은 글"},
}


def _preset(blog: str, category: str, tags_count: int,
            heading_style: str, accent_color: str,
            checklist: list[str], topic: str | None = None) -> dict:
    preset: dict = {"blog": blog, "category": category}
    if topic is not None:  # topic은 네이버 블로그만 (티스토리는 키 자체가 없음)
        preset["topic"] = topic
    preset["tags_count"] = tags_count
    preset.update(copy.deepcopy(_COMMON))
    # _COMMON 순서 사이에 끼워 넣기 위해 heading_style/accent_color 위치 조정
    preset = {
        "blog": preset["blog"],
        "category": preset["category"],
        **({"topic": topic} if topic is not None else {}),
        "tags_count": tags_count,
        "font_size_px": preset["font_size_px"],
        "line_height": preset["line_height"],
        "align": preset["align"],
        "heading_style": heading_style,
        "subtitle_style": preset["subtitle_style"],
        "accent_color": accent_color,
        "image_caption": preset["image_caption"],
        "table": preset["table"],
        "quote_style": preset["quote_style"],
        "divider_style": preset["divider_style"],
        "related": preset["related"],
        "checklist": list(checklist),
    }
    return preset


BUILTIN_PRESETS: dict[str, dict] = {
    "buyi-canvas": _preset(
        "buyi-canvas", "생활 경제 팔렛트", 10, "numbered", "#0B1220",
        topic="비즈니스·경제",
        checklist=[
            "제목이 안내 문서 최종본과 같은지 확인 (파일명 제목과 다를 수 있음)",
            "대표이미지(썸네일 문구 편집본)가 본문 상단에 있고 대표로 지정됐는지, 문구가 잘리지 않는지 확인",
            "본문 이미지 2장이 body_1 → body_2 순서인지, 깨진 이미지가 없는지 확인",
            "한눈에 요약 불릿 5개와 번호 소제목 7~8개 구조인지 확인",
            "표마다 아래에 출처 한 줄이 있는지, 빈 열·빈 행·쪼개진 표·셀 오입력이 없는지 확인",
            "마무리에 ※ 출처·면책 문단(자료 기준일, 공식 안내 아님)이 있는지 확인",
            "관련글 링크 카드 2개가 새 창에서 열리는지 확인",
            "태그 10개, 카테고리 '생활 경제 팔렛트', 주제 '비즈니스·경제' 지정 확인",
        ],
    ),
    "wondercode": _preset(
        "wondercode", "AI", 10, "plain", "#0B1B33",
        topic="IT·컴퓨터",
        checklist=[
            "카테고리명이 실제 블로그 카테고리와 같은지 확인 (기본값 'AI', 샘플 원고에는 'AI 자동화'로 적혀 있음)",
            "주제 'IT·컴퓨터' 지정 확인",
            "대표이미지가 지정됐는지, 썸네일 문구가 잘리지 않는지 확인",
            "본문 이미지 순서와 깨진 이미지가 없는지 확인",
            "표가 있으면 빈 열·빈 행이 없고 모바일에서 잘리지 않는지 확인",
            "태그 10개 지정 확인",
            "관련글 링크가 새 창에서 열리는지 확인",
        ],
    ),
    "nakchal": _preset(
        "nakchal", "부동산", 5, "plain", "#E3B341",
        checklist=[
            "카테고리 '부동산' 지정 확인",
            "대표이미지가 지정됐는지, 썸네일 문구가 잘리지 않는지 확인",
            "본문 이미지가 빠지지 않았는지 확인 (티스토리 재저장 시 본문 이미지가 사라진 전례가 있어 저장 후 개수 확인)",
            "표가 있으면 빈 열·빈 행이 없고 모바일에서 잘리지 않는지 확인",
            "태그 개수가 적절한지 확인 (기본값 5개는 샘플 원고 기준)",
            "관련글 링크가 열리는지 확인",
        ],
    ),
    "body-revive": _preset(
        "body-revive", "해부학", 5, "plain", "#0E7C86",
        checklist=[
            "카테고리 '해부학' 지정 확인",
            "대표이미지가 지정됐는지, 썸네일 문구가 잘리지 않는지 확인",
            "본문 이미지가 빠지지 않았는지 확인 (티스토리 재저장 시 본문 이미지가 사라진 전례가 있어 저장 후 개수 확인)",
            "표가 있으면 빈 열·빈 행이 없고 모바일에서 잘리지 않는지 확인",
            "태그 개수가 적절한지 확인 (기본값 5개는 샘플 원고 기준)",
            "관련글 링크가 열리는지 확인",
        ],
    ),
}

# 모르는 블로그 키일 때 쓰는 일반 기본값 (카테고리 비움 → 체크리스트로 알림)
_GENERIC_PRESET = _preset(
    "", "", 10, "plain", "#0B1220",
    checklist=["프리셋이 없는 블로그입니다. 카테고리·태그·관련글을 직접 확인하세요."],
)

# ---------------------------------------------------------------- 값 검증 규칙

_ALIGN_ALIASES = {"left": "left", "center": "center", "right": "right",
                  "justify": "justify", "왼쪽": "left", "가운데": "center",
                  "중앙": "center", "오른쪽": "right", "양쪽": "justify"}
_HEADING_STYLES = {"numbered", "bar", "underline", "plain"}
_SUBTITLE_STYLES = {"bold", "muted", "centered", "plain"}
_QUOTE_STYLES = {"bar", "box", "plain"}
_DIVIDER_STYLES = {"line", "short-line", "dots", "space"}
_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PADDING_RE = re.compile(r"^\d+(?:\.\d+)?px(?: \d+(?:\.\d+)?px){0,3}$")


def _as_number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().rstrip("px").strip())
        except ValueError:
            return None
    return None


def _clean_color(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.lower() == "transparent":
        return "transparent"
    if re.fullmatch(r"[0-9a-fA-F]{6}", text):  # # 빠뜨린 경우 보정
        text = "#" + text
    return text if _COLOR_RE.match(text) else None


def _clean_padding(value) -> str | None:
    number = _as_number(value)
    if number is not None:
        return f"{number:g}px" if 0 <= number <= 64 else None
    if isinstance(value, str):
        text = re.sub(r"\s+", " ", value.strip())
        return text if _PADDING_RE.match(text) else None
    return None



def _sanitize(raw: dict, base: dict, warnings: list[str]) -> dict:
    """raw(YAML에서 읽은 값)를 base(내장 기본값) 위에 검증하며 합친다.

    잘못된 값은 버리고 기본값을 유지한 뒤 warnings에 이유를 남긴다.
    모르는 키는 그대로 통과시킨다 (나중에 항목이 늘어도 깨지지 않게).
    """
    out = copy.deepcopy(base)

    def warn(key, value, why):
        warnings.append(f"프리셋 값 {key}={value!r} 을(를) 쓰지 못해 "
                        f"기본값을 유지했습니다 ({why}).")

    for key, value in raw.items():
        if value is None or value == "":
            continue  # 빈 값 = 안 바꿈
        if key == "blog":
            continue  # 파일 안 blog 값은 참고용, 요청한 블로그가 기준
        if key in ("category", "topic"):
            if isinstance(value, str):
                out[key] = value.strip()
            else:
                warn(key, value, "문자열이어야 함")
        elif key == "tags_count":
            number = _as_number(value)
            if number is not None and 0 <= number <= 30:
                out[key] = int(number)
            else:
                warn(key, value, "0~30 사이 숫자여야 함")
        elif key == "font_size_px":
            number = _as_number(value)
            if number is not None and 10 <= number <= 32:
                out[key] = int(number)
            else:
                warn(key, value, "10~32 사이 숫자여야 함")
        elif key == "line_height":
            number = _as_number(
                value.rstrip("%") if isinstance(value, str) else value)
            if number is not None and number > 4:  # 180(%) 표기 허용
                number = number / 100
            if number is not None and 1.0 <= number <= 3.0:
                out[key] = round(number, 3)
            else:
                warn(key, value, "1.0~3.0 사이 숫자여야 함 (예: 1.8)")
        elif key == "align":
            align = _ALIGN_ALIASES.get(str(value).strip().lower())
            if align:
                out[key] = align
            else:
                warn(key, value, "left/center/right/justify 중 하나여야 함")
        elif key in ("heading_style", "subtitle_style",
                     "quote_style", "divider_style"):
            allowed = {"heading_style": _HEADING_STYLES,
                       "subtitle_style": _SUBTITLE_STYLES,
                       "quote_style": _QUOTE_STYLES,
                       "divider_style": _DIVIDER_STYLES}[key]
            if isinstance(value, str) and value.strip() in allowed:
                out[key] = value.strip()
            else:
                warn(key, value, "/".join(sorted(allowed)) + " 중 하나여야 함")
        elif key == "accent_color":
            color = _clean_color(value)
            if color and color != "transparent":
                out[key] = color
            else:
                warn(key, value, "#RRGGBB 형식이어야 함")
        elif key == "image_caption":
            if isinstance(value, dict):
                caption = dict(out["image_caption"])
                if "show" in value:
                    caption["show"] = bool(value["show"])
                if isinstance(value.get("format"), str) and value["format"]:
                    caption["format"] = value["format"]
                out[key] = caption
            elif isinstance(value, bool):  # image_caption: true 같은 축약 허용
                out[key] = {**out["image_caption"], "show": value}
            else:
                warn(key, value, "show/format 항목이 있는 표여야 함")
        elif key == "table":
            if not isinstance(value, dict):
                warn(key, value, "font_size_px/header_bg/border_color/"
                                 "cell_padding 항목이 있는 표여야 함")
                continue
            table = dict(out["table"])
            for sub, sub_value in value.items():
                if sub_value is None or sub_value == "":
                    continue
                if sub == "font_size_px":
                    number = _as_number(sub_value)
                    if number is not None and 10 <= number <= 24:
                        table[sub] = int(number)
                    else:
                        warn(f"table.{sub}", sub_value, "10~24 사이 숫자여야 함")
                elif sub in ("header_bg", "border_color"):
                    color = _clean_color(sub_value)
                    if color:
                        table[sub] = color
                    else:
                        warn(f"table.{sub}", sub_value, "#RRGGBB 형식이어야 함")
                elif sub == "cell_padding":
                    padding = _clean_padding(sub_value)
                    if padding:
                        table[sub] = padding
                    else:
                        warn(f"table.{sub}", sub_value,
                             "'8px 10px' 같은 형식이어야 함")
                else:
                    table[sub] = sub_value
            out[key] = table
        elif key == "related":
            if not isinstance(value, dict):
                warn(key, value, "count/heading 항목이 있는 표여야 함")
                continue
            related = dict(out["related"])
            if "count" in value:
                number = _as_number(value["count"])
                if number is not None and 0 <= number <= 10:
                    related["count"] = int(number)
                else:
                    warn("related.count", value["count"], "0~10 사이 숫자여야 함")
            if isinstance(value.get("heading"), str) and value["heading"]:
                related["heading"] = value["heading"]
            out[key] = related
        elif key == "checklist":
            if isinstance(value, str):
                out[key] = [value]
            elif isinstance(value, list):
                out[key] = [str(item) for item in value if str(item).strip()]
            else:
                warn(key, value, "문자열 목록이어야 함")
        else:
            out[key] = value  # 모르는 키는 통과 (확장 대비)
    return out


# ---------------------------------------------------------------- 로딩

def _candidate_dirs(preset_dir: str | Path | None) -> list[Path]:
    if preset_dir is not None:
        return [Path(preset_dir).expanduser()]
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):  # exe로 실행 중: exe 옆 presets/
        dirs.append(Path(sys.executable).resolve().parent / "presets")
    else:  # 개발 실행: 프로그램 폴더(draft_program의 부모)의 presets/
        dirs.append(Path(__file__).resolve().parent.parent / "presets")
    cwd_presets = Path.cwd() / "presets"
    if cwd_presets not in dirs:
        dirs.append(cwd_presets)
    return dirs


def load_preset(blog: str, preset_dir: str | Path | None = None) -> dict:
    """블로그 프리셋 dict를 돌려준다. 실패해도 예외 없이 내장 기본값.

    반환 dict에는 항상 "_warnings"(list[str])와 "_source"(읽은 파일 경로
    또는 "builtin")가 들어 있다. 호출 쪽에서 고쳐도 내장 기본값과
    다음 호출 결과에는 영향이 없다 (매번 복사본).
    """
    warnings: list[str] = []
    base = BUILTIN_PRESETS.get(blog)
    if base is None:
        warnings.append(f"모르는 블로그 '{blog}'이라 일반 기본 프리셋을 씁니다.")
        base = {**copy.deepcopy(_GENERIC_PRESET), "blog": blog}

    preset = None
    source = "builtin"
    for folder in _candidate_dirs(preset_dir):
        path = folder / f"{blog}.yaml"
        if not path.is_file():
            continue
        if yaml is None:
            warnings.append(f"{path} 를 읽을 수 없습니다 (PyYAML 없음). "
                            "내장 기본값을 씁니다.")
            break
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        except Exception as exc:  # 깨진 YAML·인코딩·권한 등 전부 폴백
            warnings.append(f"프리셋 파일 {path} 을(를) 읽지 못해 내장 "
                            f"기본값을 씁니다: {exc}")
            break
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            warnings.append(f"프리셋 파일 {path} 의 형식이 표(dict)가 아니라 "
                            "내장 기본값을 씁니다.")
            break
        file_blog = raw.get("blog")
        if file_blog and file_blog != blog:
            warnings.append(f"프리셋 파일 {path} 의 blog 값이 '{file_blog}'이라 "
                            f"'{blog}'와 다릅니다. 값은 그대로 적용했습니다.")
        preset = _sanitize(raw, base, warnings)
        source = str(path)
        break

    if preset is None:
        if preset_dir is not None:
            warnings.append(f"프리셋 파일 {Path(preset_dir) / (blog + '.yaml')} "
                            "이(가) 없어 내장 기본값을 씁니다.")
        preset = copy.deepcopy(base)
    preset["blog"] = blog
    preset["_warnings"] = warnings
    preset["_source"] = source
    return preset


# ---------------------------------------------------------------- meta 적용

def _is_empty(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) \
        or value == [] or value == {}


def apply_preset_defaults(meta: dict, preset: dict | None) -> list[str]:
    """meta의 빈 category/topic을 프리셋으로 채우고 확인할 항목을 반환.

    meta는 제자리에서 수정된다. 이미 들어 있는 값은 덮지 않는다.
    반환 리스트는 (1) 자동으로 채웠거나 부족해서 손봐야 하는 항목,
    (2) 프리셋 checklist 항목 순이며 중복은 제거된다.
    """
    if not isinstance(meta, dict):
        raise TypeError(f"meta는 dict여야 합니다: {type(meta).__name__}")
    preset = preset or {}
    items: list[str] = []

    meta_blog = meta.get("blog")
    preset_blog = preset.get("blog")
    if meta_blog and preset_blog and meta_blog != preset_blog:
        items.append(f"원고 블로그({meta_blog})와 프리셋 블로그"
                     f"({preset_blog})가 다릅니다. 프리셋 선택을 확인하세요.")

    for field, label in (("category", "카테고리"), ("topic", "주제")):
        preset_value = preset.get(field)
        if _is_empty(meta.get(field)):
            if isinstance(preset_value, str) and preset_value.strip():
                meta[field] = preset_value
                items.append(f"{label}가 비어 있어 프리셋 값 "
                             f"'{preset_value}'으로 채웠습니다. 발행 전 확인하세요.")
            elif field == "category":
                items.append("카테고리가 비어 있고 프리셋에도 값이 없습니다. "
                             "직접 지정하세요.")
        elif field == "topic" and "topic" not in preset:
            items.append("이 블로그 프리셋에는 주제가 없습니다(티스토리). "
                         "원고의 topic 값은 쓰이지 않을 수 있습니다.")

    tags = meta.get("tags")
    tag_count = len(tags) if isinstance(tags, (list, tuple)) else 0
    wanted_tags = preset.get("tags_count")
    if isinstance(wanted_tags, int) and wanted_tags > 0:
        if tag_count < wanted_tags:
            items.append(f"태그가 {tag_count}개입니다 (프리셋 기준 "
                         f"{wanted_tags}개). 부족한 태그를 채우세요.")
        elif tag_count > wanted_tags:
            items.append(f"태그가 {tag_count}개로 프리셋 기준"
                         f"({wanted_tags}개)보다 많습니다. 확인하세요.")

    related = meta.get("related")
    related_count = len(related) if isinstance(related, (list, tuple)) else 0
    wanted_related = (preset.get("related") or {}).get("count") \
        if isinstance(preset.get("related"), dict) else None
    if isinstance(wanted_related, int) and wanted_related > 0 \
            and related_count < wanted_related:
        items.append(f"관련글이 {related_count}개입니다 (프리셋 기준 "
                     f"{wanted_related}개). 링크를 확인하세요.")

    for item in preset.get("checklist") or []:
        text = str(item).strip()
        if text and text not in items:
            items.append(text)
    return items


def format_caption(preset: dict | None, alt: str = "",
                   filename: str = "") -> str:
    """이미지 캡션 문자열. 프리셋에서 캡션을 끄면 빈 문자열.

    format의 {alt}·{filename} 자리표시자를 바꿔 넣는다. 에디터 쪽에서
    이미지 아래에 캡션을 넣을 때 쓴다 (html_render는 이미지를 첨부로
    다루므로 캡션을 그리지 않는다).
    """
    caption = (preset or {}).get("image_caption") or {}
    if not isinstance(caption, dict) or not caption.get("show"):
        return ""
    template = caption.get("format") or "{alt}"
    text = str(template).replace("{alt}", alt or "") \
        .replace("{filename}", filename or "")
    return text.strip()
