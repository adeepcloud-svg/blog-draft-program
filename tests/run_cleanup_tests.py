"""발행 정리 회귀 테스트 (2026-12-17 실사용 스크린샷).

제목 날짜·내부 메타 부제·번호 소제목 자동목록·썸네일 글자·중복
이미지·깨진 태그가 다시 나오지 않게 고정한다.
실행: python tests/run_cleanup_tests.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from draft_program.markdown_parse import (clean_blocks, clean_title,
                                          parse_post, sanitize_tags,
                                          split_title_lines,
                                          thumb_lines_broken)

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


TITLE = "[부의캔버스] 청년도약계좌 vs 청년미래적금 — 5년 5,000만 원과 3년 갈아타기 (2026-12-17)"
check("제목에서 블로그명·날짜 제거",
      clean_title(TITLE) == "청년도약계좌 vs 청년미래적금 — 5년 5,000만 원과 3년 갈아타기")
check("제목 본문 연도는 유지",
      clean_title("2027년 최저임금 10,700원") == "2027년 최저임금 10,700원")
check("썸네일 줄 숫자 안 자름",
      split_title_lines(TITLE) == ["청년도약계좌 vs", "청년미래적금",
                                   "5년 3년 갈아타기"])
check("깨진 썸네일 문구 판정",
      thumb_lines_broken(["청년도약계좌 vs", "청년미래적금 5년 5",
                          "000만 원과 3년"]))
check("깨진 태그 제거+보충",
      sanitize_tags(["[부의캔버스]", "청년도약계좌", "vs", "청년미래적금",
                     "5년", "000만", "원과", "3년", "갈아타기", "(2026"],
                    TITLE)
      == ["청년도약계좌", "청년미래적금", "갈아타기"])

md = (
    "부의캔버스 · 네이버 블로그 발행 원고 · 2026-12-20 (일) · 1편\n\n"
    "청년도약계좌 vs 청년미래적금 — 5년 5,000만 원과 3년 갈아타기, "
    "2027년에는 어느 쪽이 유리할까\n\n"
    "만기·납입한도·기여금·금리를 같은 표에 놓고 정리했습니다.\n\n"
    "![body_1](body_1.png)\n\n▲ 대표 이미지 (썸네일)\n\n"
    "1. 한 표로 보는 두 상품\n\n청년도약계좌는 2025년에 끝난 상품입니다.\n\n"
    "2. '5,000만 원'은 어떻게 만들어지나\n\n본문 문단.\n\n"
    "- 첫째 단계\n- 둘째 단계\n\n"
    "![body_2](body_2.png)\n\n▲ 기간이 다르면 결과가 달라집니다\n\n"
    "![body_3](body_3.png)\n")
blocks, _ = parse_post(md)
check("번호 줄은 소제목으로 승격",
      [b.kind for b in blocks].count("heading") == 2)
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    (root / "thumb.png").write_bytes(b"thumb-base")
    (root / "body_1.png").write_bytes(b"thumb-base")   # 썸네일 원본 중복
    (root / "body_2.png").write_bytes(b"hourglass")
    (root / "body_3.png").write_bytes(b"hourglass")    # 본문 이미지 중복
    cleaned, notes = clean_blocks(blocks, TITLE, root, "thumb.png")
    texts = [b.text for b in cleaned]
    check("내부 메타 부제 제거", not any("발행 원고" in t for t in texts))
    check("제목 반복 문단 제거",
          not any("어느 쪽이 유리할까" in t for t in texts))
    check("대표 캡션 제거", not any("대표 이미지" in t for t in texts))
    check("중복 이미지 2장 제거",
          [b.image for b in cleaned if b.kind == "image"] == ["body_2.png"])
    check("소제목·불릿 유지",
          [b.kind for b in cleaned].count("heading") == 2
          and any(b.kind == "bullets" for b in cleaned))
    check("정리 내역 기록", len(notes) >= 4)

print(f"\n발행 정리 테스트 {passed}건 통과")
