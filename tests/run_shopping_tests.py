"""쇼핑커넥트 링크 자동 배치 테스트 (오프라인).

검증: 꺼짐 기본값, 키워드 매칭/점수, 안 맞으면 안 넣음, 수수료 표시
강제, https만, 최대 2개, 블로그 제한, 카탈로그 파일, 계획/HTML/네이버
입력 반영, 발행 클릭 없음.
실행: python tests/run_shopping_tests.py
"""
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
time.sleep = lambda *_: None

from fake_page import FakePage  # noqa: E402
from draft_program.browser_common import RunLog  # noqa: E402
from draft_program.html_render import blocks_to_html  # noqa: E402
from draft_program.markdown_parse import parse_post  # noqa: E402
from draft_program.package import load_package  # noqa: E402
from draft_program.plan import build_full_plan  # noqa: E402
from draft_program.shopping import (DEFAULT_DISCLOSURE, apply_insertions,  # noqa: E402
                                    select_products)

ROOT = Path(__file__).parent.parent
passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


POST = """장요근이 짧아지면 허리가 아파요.

서론 문단입니다.

## 1. 장요근 스트레칭 방법

폼롤러로 먼저 풀어주면 스트레칭이 쉬워집니다.

## 2. 자세교정 방석 고르기

오래 앉는 분은 방석도 도움이 됩니다.
"""
META = {"blog": "body-revive", "title": "장요근 스트레칭 — 폼롤러 활용법",
        "tags": ["장요근", "폼롤러", "스트레칭"]}

# 꺼짐 기본값
sel = select_products(META, ROOT, POST)
check("shopping 없으면 꺼짐·링크 없음", not sel.enabled and not sel.insertions)

# 인라인 제품 매칭
meta = {**META, "shopping": {"enabled": True, "products": [
    {"name": "폼롤러", "url": "https://naver.me/abc",
     "keywords": ["폼롤러", "근막 이완"]},
    {"name": "경매 책", "url": "https://naver.me/book",
     "keywords": ["부동산 경매", "낙찰"]},
]}}
sel = select_products(meta, ROOT, POST)
check("맞는 제품만 배치(폼롤러)", len(sel.insertions) == 1
      and sel.insertions[0].product.name == "폼롤러")
check("점수: 제목+태그+본문 반영", sel.insertions[0].score >= 9)
blocks, _ = parse_post(POST)
out = apply_insertions(blocks, sel)
kinds = [b.kind for b in out]
check("수수료 표시가 링크 앞에 1회",
      kinds.count("shopping_disclosure") == 1
      and kinds.index("shopping_disclosure") < kinds.index("shopping_link"))
check("기본 표시 문구에 수수료 취지", "수수료" in DEFAULT_DISCLOSURE)

# 안 맞으면 안 넣음
meta2 = {**META, "shopping": {"enabled": True, "products": [
    {"name": "경매 책", "url": "https://naver.me/book",
     "keywords": ["부동산 경매"]}]}}
sel = select_products(meta2, ROOT, POST)
check("안 맞는 제품은 억지로 안 넣음+경고",
      not sel.insertions and any("넣지 않습니다" in w for w in sel.warnings))

# enabled인데 목록 없음 = 오류
sel = select_products({**META, "shopping": {"enabled": True}}, ROOT, POST)
check("enabled+목록 없음은 오류", bool(sel.errors))

# https만, 과장 표현, 표시 문구 강제
sel = select_products({**META, "shopping": {"products": [
    {"name": "폼롤러", "url": "http://naver.me/abc", "keywords": ["폼롤러"]}]}},
    ROOT, POST)
check("http 링크 거부", bool(sel.errors) and not sel.insertions)
sel = select_products({**META, "shopping": {
    "disclosure": "추천 제품입니다", "products": [
        {"name": "폼롤러", "url": "https://naver.me/abc",
         "keywords": ["폼롤러"]}]}}, ROOT, POST)
check("수수료 취지 없는 표시 문구 거부", bool(sel.errors))
sel = select_products({**META, "shopping": {"products": [
    {"name": "완치 폼롤러", "url": "https://naver.me/abc",
     "keywords": ["폼롤러"]}]}}, ROOT, POST)
check("과장 표현 제품 거부", bool(sel.errors))

# 최대 2개 캡 + 블로그 제한
products = [{"name": f"폼롤러{i}", "url": f"https://naver.me/{i}",
             "keywords": ["폼롤러"]} for i in range(4)]
products.append({"name": "타블로그용", "url": "https://naver.me/x",
                 "keywords": ["폼롤러"], "blogs": ["nakchal"]})
sel = select_products({**META, "shopping": {"max_links": 5,
                                            "products": products}},
                      ROOT, POST)
check("최대 2개 캡", len(sel.insertions) == 2)
check("블로그 제한 제품 제외",
      all(i.product.name != "타블로그용" for i in sel.insertions))

# position end
sel = select_products({**META, "shopping": {"position": "end", "products": [
    {"name": "폼롤러", "url": "https://naver.me/abc",
     "keywords": ["폼롤러"]}]}}, ROOT, POST)
check("position=end는 글 끝 배치",
      sel.insertions[0].after_index == len(blocks) - 1)

# 공유 카탈로그 파일 (yaml/csv)
with tempfile.TemporaryDirectory() as tmp:
    cat = Path(tmp) / "catalog.yaml"
    cat.write_text("products:\n  - name: 폼롤러\n"
                   "    url: https://naver.me/abc\n"
                   "    keywords: [폼롤러]\n", encoding="utf-8")
    sel = select_products({**META, "shopping": {"catalog": str(cat)}},
                          Path(tmp), POST)
    check("공유 카탈로그 yaml 읽기", len(sel.insertions) == 1)
    cat_csv = Path(tmp) / "shopping_products.csv"
    cat_csv.write_text("name,url,keywords,blogs\n"
                       "폼롤러,https://naver.me/abc,폼롤러;근막 이완,body-revive\n",
                       encoding="utf-8")
    sel = select_products({**META, "shopping": {"enabled": True}},
                          Path(tmp), POST)
    check("원고 폴더 csv 읽기", len(sel.insertions) == 1)

# 패키지 검증·계획·HTML 반영
with tempfile.TemporaryDirectory() as tmp:
    dst = Path(tmp) / "pkg"
    shutil.copytree(ROOT / "samples" / "body-revive", dst)
    (dst / "post.md").write_text(POST, encoding="utf-8")
    meta_path = dst / "meta.yaml"
    meta_path.write_text(meta_path.read_text(encoding="utf-8") + """
shopping:
  enabled: true
  products:
    - {name: "폼롤러", url: "https://naver.me/abc", keywords: ["폼롤러", "장요근"]}
""", encoding="utf-8")
    pkg = load_package(dst)
    check("패키지 검증 통과+배치 경고", pkg.ok
          and any("쇼핑커넥트" in w for w in pkg.warnings))
    plan = build_full_plan(pkg)
    check("계획에 표시+링크 단계, 발행 단계 없음",
          "shopping_disclosure" in plan.kinds()
          and "shopping_link" in plan.kinds()
          and plan.kinds().index("shopping_disclosure")
          < plan.kinds().index("shopping_link")
          < plan.kinds().index("save_draft"))
    sel = select_products(pkg.meta, pkg.root, pkg.post_text)
    html_out = blocks_to_html(apply_insertions(blocks, sel))
    check("티스토리 HTML: sponsored 링크+표시",
          'rel="sponsored nofollow noopener"' in html_out
          and "수수료" in html_out and "https://naver.me/abc" in html_out)

# 네이버 입력 블록 (가짜 페이지)
from draft_program import naver_editor  # noqa: E402
from draft_program.markdown_parse import Block  # noqa: E402

pkg = load_package(ROOT / "samples" / "buyi-canvas")
page = FakePage(body="kyoungh010", elements=[
    {"text": "", "selectors": {"button[aria-label*='링크']"}},
    {"text": "", "selectors": {"input[type='url']"}},
    {"text": "확인", "selectors": set()},
    {"text": "발행", "selectors": set()},
])
log = RunLog(Path(tempfile.mkdtemp()), "test")
naver_editor._input_block(
    page, pkg,
    Block("shopping_link", text="폼롤러 보러 가기",
          items=["https://naver.me/abc", "폼롤러"]), log)
check("네이버: 링크 도구로 URL 입력, 발행 미클릭",
      any(v == "https://naver.me/abc" for _, v in page.filled)
      and "발행" not in page.clicks)

# 링크 도구 없으면 URL을 본문에 남기고 체크리스트
page = FakePage(body="kyoungh010", elements=[])
log = RunLog(Path(tempfile.mkdtemp()), "test")
naver_editor._input_block(
    page, pkg,
    Block("shopping_link", text="폼롤러 보러 가기",
          items=["https://naver.me/abc", "폼롤러"]), log)
check("네이버: 도구 실패 시 URL 본문+체크리스트",
      "https://naver.me/abc" in page.typed_text
      and bool(log.data["checklist"]))

print(f"전부 통과 ({passed}건)")
