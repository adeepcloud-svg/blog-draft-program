"""중단 규칙 테스트. 실행: python tests/run_tests.py"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.markdown_parse import parse_post
from draft_program.package import load_package
from draft_program.thumbnail import ThumbnailError, _dedupe_lines, make_thumbnail

SAMPLE = Path(__file__).parent.parent / "samples" / "buyi-canvas"
passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


def variant(tmp, meta_edit=None, extra_file=None):
    dst = Path(tmp) / "pkg"
    shutil.copytree(SAMPLE, dst)
    if meta_edit:
        p = dst / "meta.yaml"
        p.write_text(meta_edit(p.read_text(encoding="utf-8")), encoding="utf-8")
    if extra_file:
        (dst / extra_file).write_bytes(b"x")
    return dst


with tempfile.TemporaryDirectory() as tmp:
    check("정상 패키지 통과", load_package(SAMPLE).ok)

    d = variant(tmp + "a", lambda s: s.replace(
        'lines: ["2027 최저임금", "시급 10,700원", "1월 1일부터"]', "lines: []"))
    pkg_a = load_package(d)
    check("멘트 없으면 제목에서 자동 생성(통과)",
          pkg_a.ok and len(pkg_a.thumbnail.get("lines") or []) >= 2)

    d = variant(tmp + "b", extra_file="clip.mp4")
    check("clip.mp4만 있고 meta.clip 없으면 중단", not load_package(d).ok)

    d = variant(tmp + "c", lambda s: s.replace("blog: buyi-canvas", "blog: unknown"))
    check("잘못된 blog 값 중단", not load_package(d).ok)

    d = variant(tmp + "d", lambda s: s.replace(
        'highlight: "시급 10,700원"', 'highlight: "없는 줄"'))
    check("highlight가 lines에 없으면 중단", not load_package(d).ok)

    # 너무 긴 멘트도 중단하지 않고 줄바꿈+폰트 축소로 썸네일을 만든다
    d = variant(tmp + "e", lambda s: s.replace(
        'lines: ["2027 최저임금", "시급 10,700원", "1월 1일부터"]',
        'lines: ["이것은 여백에 절대 들어가지 않는 아주아주 긴 썸네일 멘트입니다", "둘째 줄"]'
    ).replace('highlight: "시급 10,700원"', 'highlight: "둘째 줄"'))
    pkg = load_package(d)
    out = make_thumbnail(pkg)
    check("긴 멘트도 자동 축소로 썸네일 생성", out.is_file())

    # 실사용 사례: 긴 제목에서 자동 생성된 멘트 (2026-12-18 스크린샷)
    d = variant(tmp + "f", lambda s: s.replace(
        'lines: ["2027 최저임금", "시급 10,700원", "1월 1일부터"]',
        'lines: ["연말정산, 12월에 넣고 1월에 확인한다", '
        '"연금계좌 900만 원과 1월 15일 간소화 개통"]'
    ).replace('highlight: "시급 10,700원"',
              'highlight: "연금계좌 900만 원과 1월 15일 간소화 개통"'))
    pkg = load_package(d)
    out = make_thumbnail(pkg)
    check("긴 제목 멘트 썸네일 생성", out.is_file())

# 썸네일 중복 제거 + 완성본 겹침 방지 (2026-12-19 연말정산 스크린샷:
# 세로형 완성 썸네일 위에 제목 자동 멘트를 또 얹어 글자가 겹쳤다)
check("썸네일 멘트 중복·포함 줄 제거",
      _dedupe_lines(["12월에 넣고", "12월에 넣고 1월에 확인한다",
                     "12월에 넣고", "연금계좌 1월 15일"])
      == ["12월에 넣고 1월에 확인한다", "연금계좌 1월 15일"])
check("썸네일 멘트 반복 구 제거",
      _dedupe_lines(["12월에 넣고 12월에 넣고"]) == ["12월에 넣고"])

import types as _types
from PIL import Image as _Image

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    # 글자가 이미 디자인된 세로형 완성 썸네일 흉내 (단색+흰 띠)
    cover = _Image.new("RGB", (600, 900), (10, 18, 32))
    for x in range(600):
        for y in range(200, 260):
            cover.putpixel((x, y), (250, 204, 21))
    cover.save(root / "thumb.png")
    title = ("연말정산, 12월에 넣고 1월에 확인한다 — "
             "연금계좌 900만 원과 1월 15일 간소화 개통")
    from draft_program.markdown_parse import split_title_lines
    pkg_stub = _types.SimpleNamespace(
        root=root, blog="buyi-canvas", title=title,
        thumbnail={"image": "thumb.png",
                   "lines": split_title_lines(title),
                   "position": "left"})
    out = make_thumbnail(pkg_stub)
    check("세로형 완성 썸네일+제목 자동 멘트면 원본 그대로 사용",
          _Image.open(out).tobytes() == cover.tobytes())
    # 안내 문서 멘트(제목과 다름)면 세로형에도 기존대로 합성한다
    pkg_stub.thumbnail = {"image": "thumb.png",
                          "lines": ["핵심만", "짧게 정리"],
                          "position": "left"}
    out = make_thumbnail(pkg_stub)
    check("세로형+안내 멘트면 문구 합성",
          _Image.open(out).tobytes() != cover.tobytes())
    # overlay=false면 가로형이어도 원본 그대로
    cover.resize((900, 600)).save(root / "thumb.png")
    pkg_stub.thumbnail = {"image": "thumb.png", "lines": ["핵심만"],
                          "overlay": False, "position": "left"}
    out = make_thumbnail(pkg_stub)
    check("overlay=false면 원본 그대로",
          _Image.open(out).size == (900, 600)
          and _Image.open(out).tobytes()
          == cover.resize((900, 600)).tobytes())

# 실사용 회귀 (2026-12-19 부의 캔버스): 이미 가져온 패키지의
# thumb.png가 클립 커버(세로형)와 같은 이미지면, 다시 가져오지
# 않아도 검증 단계에서 가로형 이미지로 교체해야 한다.
with tempfile.TemporaryDirectory() as tmp:
    d = variant(tmp + "clip")
    from PIL import Image as _Img
    _Img.new("RGB", (1080, 1920), (0, 0, 0)).save(d / "thumb.png")
    shutil.copy2(d / "thumb.png", d / "clip_cover.png")
    (d / "clip.mp4").write_bytes(b"fake-mp4")
    meta = (d / "meta.yaml").read_text(encoding="utf-8")
    (d / "meta.yaml").write_text(
        meta + "clip:\n  file: clip.mp4\n  title: 클립 제목\n"
               "  cover: clip_cover.png\n  ai_generated: true\n",
        encoding="utf-8")
    pkg_clip = load_package(d)
    check("썸네일이 클립 커버와 같으면 가로형으로 교체",
          pkg_clip.thumbnail.get("image") == "body_1.png"
          and any("클립 커버" in w for w in pkg_clip.warnings))

blocks, warnings = parse_post("| a | b |\n|---|---|\n| 1 |  |\n")
check("표 빈 셀 자동수정(경고 없음)", warnings == [])
check("표 구조 보존+빈 셀 채움", blocks[0].rows == [["a", "b"], ["1", "—"]])

print(f"전부 통과 ({passed}건)")
