"""노을이 원고 형식 변환 테스트. 실행: python tests/run_convert_tests.py

노을이는 지금 쓰던 형식 그대로 쓰면 된다 (2026-12-18 결정).
어떤 형식으로 와도 프로그램이 마크다운으로 변환해 처리하는지 검증:
txt 머리말/자리표시/탭 표, docx+meta, html, 안내 문서, 하위 폴더,
큐 스캔 변환, meta.json.
"""
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from PIL import Image

from draft_program.convert import (normalize_image_placeholders,
                                   parse_inline_meta, text_to_markdown)
from draft_program.draft_queue import scan_sync_folder
from draft_program.drive_import import import_source
from draft_program.package import load_package

passed = 0


def check(name, cond, extra=""):
    global passed
    assert cond, f"실패: {name} {extra}"
    passed += 1
    print(f"  ✓ {name}")


def make_image(path: Path, color=(20, 33, 61), size=(1200, 630)):
    Image.new("RGB", size, color).save(path)


def make_docx(path: Path, paragraphs):
    body = ""
    for style, text in paragraphs:
        pstyle = (f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                  if style else "")
        body += (f"<w:p>{pstyle}<w:r><w:t xml:space=\"preserve\">"
                 f"{text}</w:t></w:r></w:p>")
    document = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                'wordprocessingml/2006/main"><w:body>' + body +
                "</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", document)


# --- 변환 단위 ---
meta, body = parse_inline_meta(
    "블로그: 낙찰해적단\n제목: 테스트 제목\n태그: 경매, 명도\n"
    "썸네일 문구: 줄1 / 줄2\n\n본문입니다.\n")
check("머리말 파싱", meta["blog"] == "낙찰해적단"
      and meta["thumbnail"]["lines"] == ["줄1", "줄2"]
      and body.startswith("본문"))
check("본문 속 콜론 줄은 머리말 아님",
      parse_inline_meta("주의: 이건 본문입니다.\n\n다음 문단.\n")[0] == {})
check("탭 표 변환", "| 구분 | 값 |" in
      text_to_markdown("구분\t값\nA\t1\n"))
check("불릿 변환", "- 항목" in text_to_markdown("• 항목\n"))
check("자리표시 번호 변환",
      "![body_2](body_2.png)" in normalize_image_placeholders(
          "[이미지2]", ["body_1.png", "body_2.png"]))

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    # 1) 스크린샷 변형: meta.yaml(한글 blog, thumbnail 없음) + 원고.txt
    f1 = root / "2026-12-25_낙찰해적단_2"
    f1.mkdir()
    (f1 / "meta.yaml").write_text(
        "blog: 낙찰해적단 (0bbang2.tistory.com)\n"
        "title: 매각허가결정과 즉시항고 – 낙찰 후 1주\n"
        "category: 부동산\ntags: [경매, 즉시항고]\n", encoding="utf-8")
    (f1 / "원고.txt").write_text(
        "낙찰 후 1주 안에 벌어지는 일을 정리합니다.\n\n"
        "■ 매각허가결정이란\n\n본문입니다.\n\n[이미지1]\n\n"
        "구분\t내용\n결정\t매각허가\n", encoding="utf-8")
    make_image(f1 / "body_1.png", size=(800, 600))
    pkg = load_package(f1)
    check("txt 원고 직접 검증 통과", pkg.ok, str(pkg.errors))
    check("txt 소제목 변환", "## 매각허가결정이란" in pkg.post_text)
    check("txt 자리표시 변환", "![body_1](body_1.png)" in pkg.post_text)
    check("txt 탭 표 변환", "| 구분 | 내용 |" in pkg.post_text)

    # 2) 머리말만 있는 txt (meta 없음) + 안내 문서 없음
    f2 = root / "2026-12-26_바디리바이브_1"
    f2.mkdir()
    (f2 / "글.txt").write_text(
        "블로그: 바디 리바이브\n제목: 회전근개 파열, 수술 전에 확인할 것\n"
        "카테고리: 해부학\n태그: 회전근개, 어깨통증\n"
        "썸네일 문구: 회전근개 파열 / 수술 전 확인\n\n"
        "어깨가 아플 때 확인 순서를 정리합니다.\n\n1. 증상 확인\n\n본문.\n",
        encoding="utf-8")
    pkg2 = load_package(f2)
    check("머리말 txt 검증 통과", pkg2.ok, str(pkg2.errors))
    check("머리말 blog 정규화", pkg2.blog == "body-revive")
    check("머리말 본문에서 제거", "블로그:" not in pkg2.post_text)
    check("머리말 썸네일 문구", pkg2.thumbnail["lines"][0] == "회전근개 파열")

    # 3) docx + meta.yaml: 직접 로딩 + 가져오기에서 meta 존중
    f3 = root / "2026-12-27_낙찰해적단_1"
    f3.mkdir()
    (f3 / "meta.yaml").write_text(
        "blog: 낙찰해적단\ntitle: 유치권 신고 총정리\n"
        "category: 경매실전\ntags: [유치권, 경매]\n", encoding="utf-8")
    make_docx(f3 / "원고.docx", [
        ("", "유치권 신고를 정리합니다."),
        ("Heading2", "1. 신고 요건"),
        ("", "본문 문단입니다."),
    ])
    pkg3 = load_package(f3)
    check("docx 직접 검증 통과", pkg3.ok, str(pkg3.errors))
    check("docx 소제목 변환", "## 1. 신고 요건" in pkg3.post_text)
    check("docx meta 카테고리 유지", pkg3.meta["category"] == "경매실전")
    imported = import_source(f3, root / "out3")
    pkg3b = load_package(imported[0].path)
    check("가져오기에서도 meta 존중",
          pkg3b.ok and pkg3b.meta["category"] == "경매실전"
          and pkg3b.title == "유치권 신고 총정리", str(pkg3b.errors))

    # 4) html 원고
    f4 = root / "2026-12-28_원더코드_1"
    f4.mkdir()
    (f4 / "원고.html").write_text(
        "<h1>AI 도구 비교 총정리</h1><p>비교 결과를 정리합니다.</p>"
        "<h2>1. 가격 비교</h2><table><tr><th>도구</th><th>가격</th></tr>"
        "<tr><td>A</td><td>무료</td></tr></table>"
        "<ul><li>요약 항목</li></ul>", encoding="utf-8")
    pkg4 = load_package(f4)
    check("html 검증 통과", pkg4.ok, str(pkg4.errors))
    check("html 제목 추출", pkg4.title == "AI 도구 비교 총정리")
    check("html 표 변환", "| 도구 | 가격 |" in pkg4.post_text)
    check("html 카테고리 프리셋", bool(pkg4.meta.get("category")))

    # 5) 안내 문서 + txt 원고 (meta 없음)
    f5 = root / "2026-12-29_부의캔버스_1"
    f5.mkdir()
    (f5 / "원고.txt").write_text(
        "청년 월세 지원 조건을 정리합니다.\n\n1. 소득 기준\n\n본문.\n",
        encoding="utf-8")
    (f5 / "발행안내.txt").write_text(
        "제목: 청년 월세 지원 총정리 — 소득 기준 확인\n"
        "썸네일 문구:\n청년 월세 지원\n소득 기준\n신청 전 확인\n"
        "태그: 청년월세, 월세지원\n", encoding="utf-8")
    make_image(f5 / "썸네일.png")
    pkg5 = load_package(f5)
    check("안내 문서 txt 검증 통과", pkg5.ok, str(pkg5.errors))
    check("안내 문서 제목 사용", "청년 월세 지원 총정리" in pkg5.title)
    check("안내 문서 썸네일 문구",
          pkg5.thumbnail["lines"][0] == "청년 월세 지원")

    # 6) 하위 폴더에 원고+이미지
    f6 = root / "2026-12-30_낙찰해적단_1"
    sub = f6 / "원고폴더"
    sub.mkdir(parents=True)
    (sub / "글.txt").write_text(
        "블로그: 낙찰해적단\n제목: 명도 절차 총정리\n\n"
        "명도 순서를 정리합니다.\n\n[이미지1]\n", encoding="utf-8")
    make_image(sub / "body_1.png", size=(800, 600))
    pkg6 = load_package(f6)
    check("하위 폴더 원고 검증 통과", pkg6.ok, str(pkg6.errors))
    check("하위 폴더 이미지 경로",
          "원고폴더/body_1.png" in pkg6.post_text, pkg6.post_text)

    # 7) meta.json
    f7 = root / "2026-12-31_낙찰해적단_1"
    f7.mkdir()
    (f7 / "meta.json").write_text(
        '{"blog": "낙찰해적단", "title": "잔금 납부 총정리",'
        ' "category": "부동산", "tags": ["잔금", "경매"]}',
        encoding="utf-8")
    (f7 / "원고.txt").write_text("잔금 납부 순서를 정리합니다.\n",
                                 encoding="utf-8")
    check("meta.json 검증 통과", load_package(f7).ok)

    # 8) 큐 스캔: txt 원고 폴더가 변환돼 pending으로
    sync = root / "sync"
    sync.mkdir()
    import shutil
    shutil.copytree(f2, sync / f2.name)
    shutil.copytree(f3, sync / f3.name)
    items = scan_sync_folder(sync, root / "qout", root / "state.json")
    check("큐 txt/docx 변환 pending",
          len(items) == 2
          and all(i.status == "pending" for i in items),
          str([(i.blog, i.status, i.warnings) for i in items]))
    check("큐 docx meta 카테고리 유지",
          any(load_package(i.root).meta.get("category") == "경매실전"
              for i in items))

    # 9) 블로그를 알 수 없으면 여전히 중단
    f9 = root / "unknown-folder"
    f9.mkdir()
    (f9 / "글.txt").write_text("제목 없는 본문입니다.\n\n본문.\n",
                               encoding="utf-8")
    check("모르는 블로그 중단 유지", not load_package(f9).ok)

print(f"전부 통과 ({passed}건)")
