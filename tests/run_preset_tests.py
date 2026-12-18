"""프리셋 테스트. 실행: python tests/run_preset_tests.py"""
import copy
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import yaml  # noqa: E402

from draft_program.html_render import block_to_html, blocks_to_html  # noqa: E402
from draft_program.markdown_parse import Block  # noqa: E402
from draft_program.presets import (  # noqa: E402
    BUILTIN_PRESETS, apply_preset_defaults, format_caption, load_preset)

ROOT = Path(__file__).parent.parent
PRESET_DIR = ROOT / "presets"
BLOGS = ["buyi-canvas", "wondercode", "nakchal", "body-revive"]
passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


def core(preset):
    return {k: v for k, v in preset.items() if not k.startswith("_")}


# ---------- YAML 파일 ↔ 내장 기본값 일치 (단일 출처 대신 전 항목 비교) ----------
for blog in BLOGS:
    path = PRESET_DIR / f"{blog}.yaml"
    check(f"{blog}: presets/{blog}.yaml 존재", path.is_file())
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    check(f"{blog}: YAML 내용이 내장 기본값과 전 항목 일치",
          raw == BUILTIN_PRESETS[blog])
    loaded = load_preset(blog, PRESET_DIR)
    check(f"{blog}: load_preset가 파일에서 읽음",
          loaded["_source"] == str(path) and loaded["_warnings"] == [])
    check(f"{blog}: 로드 결과가 내장 기본값과 일치",
          core(loaded) == BUILTIN_PRESETS[blog])

# 필수 키가 전부 있는지 (요구 스키마)
required = {"blog", "category", "tags_count", "font_size_px", "line_height",
            "align", "heading_style", "subtitle_style", "image_caption",
            "table", "quote_style", "divider_style", "related", "checklist"}
for blog in BLOGS:
    preset = BUILTIN_PRESETS[blog]
    check(f"{blog}: 필수 키 전부 있음", required <= set(preset))
    check(f"{blog}: table 하위 키", set(preset["table"]) ==
          {"font_size_px", "header_bg", "border_color", "cell_padding"})
    check(f"{blog}: image_caption/related 하위 키",
          set(preset["image_caption"]) == {"show", "format"}
          and set(preset["related"]) == {"count", "heading"})
    check(f"{blog}: checklist 비어 있지 않음", len(preset["checklist"]) >= 5)
check("네이버만 topic 있음",
      "topic" in BUILTIN_PRESETS["buyi-canvas"]
      and "topic" in BUILTIN_PRESETS["wondercode"]
      and "topic" not in BUILTIN_PRESETS["nakchal"]
      and "topic" not in BUILTIN_PRESETS["body-revive"])

# 근거 있는 핵심 값
check("부의 캔버스: 카테고리/주제/태그/관련글 (스타일 가이드)",
      BUILTIN_PRESETS["buyi-canvas"]["category"] == "생활 경제 팔렛트"
      and BUILTIN_PRESETS["buyi-canvas"]["topic"] == "비즈니스·경제"
      and BUILTIN_PRESETS["buyi-canvas"]["tags_count"] == 10
      and BUILTIN_PRESETS["buyi-canvas"]["related"]["count"] == 2
      and BUILTIN_PRESETS["buyi-canvas"]["heading_style"] == "numbered")
check("BLOG_DEFAULTS와 카테고리/주제 일치",
      BUILTIN_PRESETS["wondercode"]["category"] == "AI"
      and BUILTIN_PRESETS["wondercode"]["topic"] == "IT·컴퓨터"
      and BUILTIN_PRESETS["nakchal"]["category"] == "부동산"
      and BUILTIN_PRESETS["body-revive"]["category"] == "해부학")
# drive_import.BLOG_DEFAULTS가 남아 있는 동안은 두 곳이 어긋나면 안 된다
# (부모 통합에서 BLOG_DEFAULTS를 프리셋으로 대체하면 이 검사는 저절로 빠진다)
from draft_program import drive_import  # noqa: E402
_blog_defaults = getattr(drive_import, "BLOG_DEFAULTS", None)
if _blog_defaults:
    check("drive_import.BLOG_DEFAULTS와 프리셋 값 동일",
          all(BUILTIN_PRESETS[b]["category"] == d["category"]
              and BUILTIN_PRESETS[b].get("topic") == d.get("topic")
              for b, d in _blog_defaults.items()))

# preset_dir 없이도 프로그램 폴더의 presets/를 찾음 (개발 실행)
auto = load_preset("buyi-canvas")
check("preset_dir 생략 시 presets/ 자동 탐색",
      auto["_source"].endswith("buyi-canvas.yaml") and auto["_warnings"] == [])

# ---------- 파일 없음/깨짐/부분 수정: 크래시 없이 기본값 ----------
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    missing = load_preset("buyi-canvas", tmp)
    check("파일 없으면 내장 기본값 + 경고",
          core(missing) == BUILTIN_PRESETS["buyi-canvas"]
          and missing["_source"] == "builtin" and missing["_warnings"])

    (tmp / "buyi-canvas.yaml").write_text("category: [닫히지 않음\n",
                                         encoding="utf-8")
    broken = load_preset("buyi-canvas", tmp)
    check("깨진 YAML이면 내장 기본값 + 경고",
          core(broken) == BUILTIN_PRESETS["buyi-canvas"]
          and broken["_warnings"])

    (tmp / "buyi-canvas.yaml").write_text("- 리스트는 표가 아님\n",
                                         encoding="utf-8")
    not_dict = load_preset("buyi-canvas", tmp)
    check("표가 아닌 YAML이면 내장 기본값 + 경고",
          core(not_dict) == BUILTIN_PRESETS["buyi-canvas"]
          and not_dict["_warnings"])

    (tmp / "buyi-canvas.yaml").write_text("", encoding="utf-8")
    empty = load_preset("buyi-canvas", tmp)
    check("빈 파일이면 기본값 그대로, 경고 없음",
          core(empty) == BUILTIN_PRESETS["buyi-canvas"]
          and empty["_warnings"] == [])

    # 부분 수정: 적은 항목만 바뀌고 나머지는 기본값 유지
    (tmp / "buyi-canvas.yaml").write_text(
        "font_size_px: 18\nalign: 가운데\nline_height: 190%\n"
        "table:\n  header_bg: '#112233'\n", encoding="utf-8")
    partial = load_preset("buyi-canvas", tmp)
    check("부분 수정 병합 (숫자/한글 정렬/% 줄간격/표 일부)",
          partial["font_size_px"] == 18 and partial["align"] == "center"
          and partial["line_height"] == 1.9
          and partial["table"]["header_bg"] == "#112233"
          and partial["table"]["border_color"] == "#d9d9d9"
          and partial["category"] == "생활 경제 팔렛트"
          and partial["_warnings"] == [])

    # 잘못된 값: 그 항목만 기본값 유지 + 경고, 나머지는 적용
    (tmp / "buyi-canvas.yaml").write_text(
        "font_size_px: 엄청큼\nalign: 대각선\nheading_style: 반짝이\n"
        "accent_color: 빨강\ntags_count: 99\ncategory: 새 카테고리\n",
        encoding="utf-8")
    invalid = load_preset("buyi-canvas", tmp)
    check("잘못된 값은 기본값 유지 + 경고, 올바른 값은 적용",
          invalid["font_size_px"] == 16 and invalid["align"] == "left"
          and invalid["heading_style"] == "numbered"
          and invalid["accent_color"] == "#0B1220"
          and invalid["tags_count"] == 10
          and invalid["category"] == "새 카테고리"
          and len(invalid["_warnings"]) == 5)

    # 빈 값은 '안 바꿈'
    (tmp / "buyi-canvas.yaml").write_text("category: ''\ntopic:\n",
                                         encoding="utf-8")
    blanked = load_preset("buyi-canvas", tmp)
    check("빈 값은 기본값 유지",
          blanked["category"] == "생활 경제 팔렛트"
          and blanked["topic"] == "비즈니스·경제")

unknown = load_preset("no-such-blog", PRESET_DIR)
check("모르는 블로그도 크래시 없이 일반 기본값 + 경고",
      unknown["blog"] == "no-such-blog" and unknown["category"] == ""
      and unknown["_warnings"])

# 반환값을 고쳐도 내장 기본값/다음 로드에 영향 없음
mutated = load_preset("nakchal", PRESET_DIR)
mutated["table"]["header_bg"] = "#000000"
mutated["checklist"].append("오염")
check("반환 dict 수정이 내장 기본값을 오염시키지 않음",
      BUILTIN_PRESETS["nakchal"]["table"]["header_bg"] == "#f5f6f7"
      and "오염" not in load_preset("nakchal", PRESET_DIR)["checklist"])

# ---------- apply_preset_defaults ----------
preset = load_preset("buyi-canvas", PRESET_DIR)
meta = {"blog": "buyi-canvas", "title": "제목", "tags": ["a", "b"],
        "related": [{"title": "글", "url": "https://example.com"}]}
items = apply_preset_defaults(meta, preset)
check("빈 category/topic을 프리셋으로 채움",
      meta["category"] == "생활 경제 팔렛트"
      and meta["topic"] == "비즈니스·경제")
check("채운 사실·태그 부족·관련글 부족이 체크 항목에 있음",
      any("카테고리" in i and "채웠" in i for i in items)
      and any("태그가 2개" in i for i in items)
      and any("관련글이 1개" in i for i in items))
check("프리셋 checklist가 뒤에 붙음",
      all(c in items for c in preset["checklist"])
      and items[-1] == preset["checklist"][-1])

meta2 = {"blog": "buyi-canvas", "category": "내 카테고리",
         "topic": "내 주제", "tags": [f"t{i}" for i in range(10)],
         "related": [{"title": "a", "url": "u"}, {"title": "b", "url": "u"}]}
items2 = apply_preset_defaults(meta2, preset)
check("이미 있는 값은 덮지 않음",
      meta2["category"] == "내 카테고리" and meta2["topic"] == "내 주제")
check("태그/관련글 충분하면 부족 항목 없음",
      not any("태그가" in i or "관련글이" in i for i in items2))

tistory_preset = load_preset("nakchal", PRESET_DIR)
meta3 = {"blog": "nakchal", "tags": ["a"] * 5, "related": [1, 2]}
apply_preset_defaults(meta3, tistory_preset)
check("티스토리는 category만 채우고 topic은 만들지 않음",
      meta3["category"] == "부동산" and "topic" not in meta3)

meta4 = {"blog": "wondercode", "tags": [], "related": []}
mismatch = apply_preset_defaults(meta4, preset)
check("블로그 불일치 경고", any("다릅니다" in i for i in mismatch))

check("preset=None이어도 크래시 없음",
      isinstance(apply_preset_defaults({"blog": "x"}, None), list))

# ---------- format_caption ----------
check("캡션 꺼져 있으면 빈 문자열",
      format_caption(preset, alt="설명", filename="body_1.png") == "")
caption_preset = copy.deepcopy(preset)
caption_preset["image_caption"] = {"show": True, "format": "{alt} ({filename})"}
check("캡션 형식 치환",
      format_caption(caption_preset, alt="설명", filename="body_1.png")
      == "설명 (body_1.png)")

# ---------- html_render: preset 없음 = 기존 출력 그대로 ----------
blocks = [
    Block("subtitle", text="부제"),
    Block("heading", text="1. 소제목"),
    Block("paragraph", text="본문 **굵게**"),
    Block("bullets", items=["하나", "둘"]),
    Block("quote", text="인용"),
    Block("hr"),
    Block("table", rows=[["구분", "내용"], ["항목", "값"]]),
    Block("image", image="body_1.png"),
]
expected_none = (
    "<p><strong>부제</strong></p>\n"
    "<h2>1. 소제목</h2>\n"
    "<p>본문 <strong>굵게</strong></p>\n"
    "<ul><li>하나</li><li>둘</li></ul>\n"
    "<blockquote>인용</blockquote>\n"
    "<hr>\n"
    '<table style="border-collapse:collapse;width:100%;" border="1" '
    'data-ke-align="alignLeft"><thead><tr>'
    '<th style="border:1px solid #d9d9d9;padding:8px 10px;'
    'vertical-align:top;background-color:#f5f6f7;">구분</th>'
    '<th style="border:1px solid #d9d9d9;padding:8px 10px;'
    'vertical-align:top;background-color:#f5f6f7;">내용</th>'
    "</tr></thead><tbody><tr>"
    '<td style="border:1px solid #d9d9d9;padding:8px 10px;'
    'vertical-align:top;">항목</td>'
    '<td style="border:1px solid #d9d9d9;padding:8px 10px;'
    'vertical-align:top;">값</td>'
    "</tr></tbody></table>\n"
    "<!-- image: body_1.png -->"
)
check("preset=None 출력이 기존과 동일", blocks_to_html(blocks) == expected_none)
check("preset={} (빈 dict)도 기존 출력과 동일",
      blocks_to_html(blocks, preset={}) == expected_none)

# ---------- html_render: preset 반영 ----------
styled = blocks_to_html(blocks, preset=preset)
check("문단 글자 크기·줄간격·정렬 반영",
      '<p style="font-size:16px;line-height:1.8;text-align:left;">본문'
      in styled)
check("소제목 numbered 반영 (크기+강조색 밑줄)",
      "font-size:20px" in styled and "border-bottom:2px solid #0B1220"
      in styled)
check("인용구 bar 반영", "border-left:3px solid #0B1220" in styled)
check("구분선 line 반영",
      '<hr style="border:none;border-top:1px solid #d9d9d9;">' in styled)
check("표 글자 크기 반영", "width:100%;font-size:14px;" in styled)
check("이미지 플레이스홀더는 프리셋과 무관하게 유지",
      "<!-- image: body_1.png -->" in styled)

custom = copy.deepcopy(preset)
custom.update({"font_size_px": 18, "line_height": 2.0, "align": "center",
               "heading_style": "bar", "subtitle_style": "muted",
               "quote_style": "box", "divider_style": "short-line",
               "accent_color": "#E3B341"})
custom["table"] = {"font_size_px": 13, "header_bg": "#112233",
                   "border_color": "#445566", "cell_padding": "4px 6px"}
custom_html = blocks_to_html(blocks, preset=custom)
check("커스텀 문단 서식", "font-size:18px;line-height:2;text-align:center;"
      in custom_html)
check("커스텀 소제목 bar + 강조색",
      "border-left:4px solid #E3B341" in custom_html)
check("커스텀 부제 muted (굵게 없음)",
      "color:#666666" in custom_html
      and "<p style=\"font-size:18px;line-height:2;text-align:center;"
          "color:#666666;\">부제</p>" in custom_html)
check("커스텀 인용구 box", "background-color:#112233" in custom_html)
check("커스텀 구분선 short-line", "width:64px" in custom_html)
check("커스텀 표 (크기/머리글/테두리/패딩)",
      "font-size:13px" in custom_html
      and "border:1px solid #445566;padding:4px 6px" in custom_html
      and "background-color:#112233" in custom_html)

# 검증 안 된 값은 style에 들어가지 않음 (프리셋 파일 오염 방어)
evil = {"font_size_px": "16px;}<script>alert(1)</script>",
        "align": "left;}</style><script>",
        "accent_color": "red;}<script>",
        "heading_style": "bar", "quote_style": "bar",
        "table": {"header_bg": "#fff;}<script>", "border_color": "x",
                  "cell_padding": "8px;}<script>", "font_size_px": "큼"}}
evil_html = blocks_to_html(blocks, preset=evil)
check("오염된 프리셋 값이 HTML에 새지 않음",
      "<script>" not in evil_html and "alert" not in evil_html)
check("오염된 표 값은 기존 기본값으로 대체",
      "background-color:#f5f6f7" in evil_html
      and "border:1px solid #d9d9d9;padding:8px 10px" in evil_html)

check("block_to_html 단건 preset 인자",
      block_to_html(Block("paragraph", text="x"), preset=preset)
      == '<p style="font-size:16px;line-height:1.8;text-align:left;">x</p>')
check("image_placeholder와 preset 동시 사용",
      blocks_to_html([Block("image", image="a.png")],
                     image_placeholder=lambda name: f"[{name}]",
                     preset=preset) == "[a.png]")

print(f"전부 통과 ({passed}건)")
