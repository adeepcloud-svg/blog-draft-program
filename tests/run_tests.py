"""중단 규칙 테스트. 실행: python tests/run_tests.py"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.markdown_parse import parse_post
from draft_program.package import load_package
from draft_program.thumbnail import ThumbnailError, make_thumbnail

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

blocks, warnings = parse_post("| a | b |\n|---|---|\n| 1 |  |\n")
check("표 빈 셀 자동수정(경고 없음)", warnings == [])
check("표 구조 보존+빈 셀 채움", blocks[0].rows == [["a", "b"], ["1", "—"]])

print(f"전부 통과 ({passed}건)")
