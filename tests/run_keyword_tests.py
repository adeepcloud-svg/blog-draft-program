"""업리카 키워드 최적화 점검 테스트. 실행: python tests/run_keyword_tests.py

측정값은 2026-12-16 업리카 실측(청년 월세 지원 등)을 쓴다.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.keyword_opt import analyze_keywords, grade_for_ratio
from draft_program.package import load_package

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


# 2026-12-16 업리카 실측값
CANDIDATES = [
    {"keyword": "청년 월세 지원", "search_volume": 58800,
     "document_count": 268497, "ratio": 0.22},
    {"keyword": "청년 적금", "search_volume": 21870,
     "document_count": 292754, "ratio": 0.07},
    {"keyword": "청년지원금", "search_volume": 25390,
     "document_count": 1464579, "ratio": 0.02, "verdict": "wall"},
    {"keyword": "청년취업지원금 1유형", "search_volume": 330,
     "verdict": "candidate"},
]

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    # 1. 데이터 없으면 점검 생략 (기존 패키지 통과 유지)
    r = analyze_keywords({"title": "제목", "tags": []}, root)
    check("데이터 없으면 has_data=False", not r.has_data and r.ok)

    # 2. 등급 경계 (실측 분포)
    check("비율 0.22 좋음", grade_for_ratio(0.22) == "좋음")
    check("비율 0.07 보통", grade_for_ratio(0.07) == "보통")
    check("비율 0.02 어려움", grade_for_ratio(0.02) == "어려움")
    check("비율 0.005 포화", grade_for_ratio(0.005) == "포화")

    # 3. 제목 앞배치 + 태그 포함이면 경고 없음
    meta = {
        "title": "청년 월세 지원 대상과 신청 방법 정리",
        "tags": ["청년월세지원", "청년월세", "청년적금"],
        "keywords": {"source": "uplika", "measured_at": "2026-12-16",
                     "primary": "청년 월세 지원", "candidates": CANDIDATES},
    }
    r = analyze_keywords(meta, root)
    check("대표 키워드 인식", r.primary.keyword == "청년 월세 지원")
    check("제목·태그 맞으면 경고 없음", not r.warnings and not r.errors)
    check("후보 순위 1위 청년 월세 지원",
          r.ranked()[0].keyword == "청년 월세 지원")

    # 4. 제목에 대표 키워드 없으면 경고 + 제목안 제안
    meta2 = dict(meta, title="월세 부담 줄이는 방법 총정리")
    r = analyze_keywords(meta2, root)
    check("제목에 대표 키워드 없으면 경고",
          any("제목에 대표 키워드" in w for w in r.warnings))
    check("제목안 제안", any("제목안" in s for s in r.suggestions))

    # 5. 대표 키워드가 제목 뒤쪽이면 앞배치 경고
    meta3 = dict(meta, title="2026년에 꼭 챙겨야 할 주거 혜택 총정리 청년 월세 지원 안내")
    r = analyze_keywords(meta3, root)
    check("제목 뒤쪽이면 앞배치 경고", any("뒤쪽" in w for w in r.warnings))

    # 6. 태그에 대표 키워드 없으면 경고, 포화 태그는 양보 경고
    meta4 = dict(meta, tags=["청년지원금", "주거지원"])
    r = analyze_keywords(meta4, root)
    check("태그에 대표 키워드 없으면 경고",
          any("태그에 대표 키워드" in w for w in r.warnings))
    check("포화 태그 양보 경고", any("포화 판정" in w for w in r.warnings))
    check("태그 교체 후보 제안", any("태그 교체 후보" in s for s in r.suggestions))

    # 7. 포화 키워드를 대표로 잡으면 경고 + 더 쉬운 후보 제안
    meta5 = {
        "title": "청년지원금 종류와 신청 방법",
        "tags": ["청년지원금"],
        "keywords": {"source": "uplika", "measured_at": "2026-12-16",
                     "primary": "청년지원금", "candidates": CANDIDATES},
    }
    r = analyze_keywords(meta5, root)
    check("포화 대표 키워드 경고", any("포화 판정입니다" in w for w in r.warnings))
    check("더 쉬운 후보 제안",
          any("청년 월세 지원" in s and "교체" in s for s in r.suggestions))

    # 8. ratio 생략 시 검색량÷문서수로 계산
    meta6 = {
        "title": "도수치료 실비 청구 방법",
        "tags": ["도수치료실비"],
        "keywords": {"measured_at": "2026-12-16", "primary": "도수치료 실비",
                     "candidates": [{"keyword": "도수치료 실비",
                                     "search_volume": 9760,
                                     "document_count": 75617}]},
    }
    r = analyze_keywords(meta6, root)
    check("ratio 자동 계산", abs(r.primary.ratio - 9760 / 75617) < 1e-9)
    check("도수치료 실비 등급 좋음", r.primary.grade == "좋음")

    # 9. 옮겨 적기 오류: ratio와 계산값 불일치 경고
    meta7 = {
        "title": "청년 월세 지원 안내", "tags": ["청년월세지원"],
        "keywords": {"measured_at": "2026-12-16", "primary": "청년 월세 지원",
                     "candidates": [{"keyword": "청년 월세 지원",
                                     "search_volume": 58800,
                                     "document_count": 268497, "ratio": 0.02}]},
    }
    r = analyze_keywords(meta7, root)
    check("ratio 불일치 경고", any("다시 확인" in w for w in r.warnings))

    # 10. 형식 오류는 errors (숫자 깨짐, 후보 중복은 경고)
    meta8 = {
        "title": "제목", "tags": [],
        "keywords": {"measured_at": "2026-12-16", "primary": "가",
                     "candidates": [{"keyword": "가", "search_volume": "많음"}]},
    }
    r = analyze_keywords(meta8, root)
    check("숫자 형식 오류는 errors", bool(r.errors) and not r.ok)

    # 11. keywords.json 사이드카 입력
    (root / "keywords.json").write_text(json.dumps(
        {"source": "uplika", "measured_at": "2026-12-16",
         "primary": "장요근 스트레칭",
         "candidates": [{"keyword": "장요근 스트레칭", "search_volume": 4210,
                         "document_count": 79233, "ratio": 0.05}]},
        ensure_ascii=False), encoding="utf-8")
    r = analyze_keywords(
        {"title": "장요근 스트레칭 방법", "tags": ["장요근스트레칭"]}, root)
    check("keywords.json 사이드카", r.has_data and r.primary.grade == "보통")

    # 12. keywords.csv 사이드카 (한글 헤더)
    (root / "keywords.json").unlink()
    (root / "keywords.csv").write_text(
        "키워드,검색량,문서수,비율,판정\n"
        "국내 배당주 순위,8240,117968,0.07,\n", encoding="utf-8")
    r = analyze_keywords(
        {"title": "국내 배당주 순위 정리", "tags": ["국내배당주순위"]}, root)
    check("keywords.csv 사이드카", r.has_data and r.primary.keyword == "국내 배당주 순위")

    # 13. 패키지 검증 연동: 경고는 통과, 형식 오류는 중단
    sample = Path(__file__).parent.parent / "samples" / "buyi-canvas"
    check("키워드 데이터 없는 샘플 그대로 통과", load_package(sample).ok)

print(f"전부 통과 ({passed}건)")
