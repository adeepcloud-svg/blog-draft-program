"""드라이브 가져오기 + 로그인 버튼 로직 오프라인 테스트.

실행: python tests/run_drive_import_tests.py
네트워크·실제 크롬 없이 합성 드라이브 폴더/zip/docx로 검증한다.
"""
from __future__ import annotations

import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from draft_program.drive_import import (DriveImportError, import_source,
                                        login_command, parse_drive_link,
                                        parse_guide, split_title_lines)
from draft_program.package import load_package

PASS = FAIL = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {extra}")


def make_docx(path: Path, paragraphs: list[tuple[str, str]],
              table: list[list[str]] | None = None) -> None:
    """최소 docx 생성. paragraphs: (스타일, 텍스트)."""
    body = ""
    for style, text in paragraphs:
        pstyle = (f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
                  if style else "")
        body += (f"<w:p>{pstyle}<w:r><w:t xml:space=\"preserve\">"
                 f"{text}</w:t></w:r></w:p>")
    if table:
        body += "<w:tbl>"
        for row in table:
            body += "<w:tr>" + "".join(
                f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>"
                for c in row) + "</w:tr>"
        body += "</w:tbl>"
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        'wordprocessingml/2006/main"><w:body>' + body +
        "</w:body></w:document>")
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        'content-types"><Default Extension="xml" ContentType="application/'
        'xml"/><Override PartName="/word/document.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.wordprocessingml.'
        'document.main+xml"/></Types>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("word/document.xml", document)


def make_image(path: Path, color=(20, 33, 61), size=(1200, 630)) -> None:
    Image.new("RGB", size, color).save(path)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    print("[로그인 명령]")
    cmd = login_command(root / "chrome-profile", "naver",
                        chrome="chrome.exe")
    check("네이버 로그인 URL", cmd[-1] == "https://nid.naver.com/nidlogin.login")
    check("전용 프로필 지정",
          any(a.startswith("--user-data-dir=") for a in cmd))
    try:
        login_command(root, "unknown", chrome="chrome.exe")
        check("알 수 없는 사이트 거부", False)
    except DriveImportError:
        check("알 수 없는 사이트 거부", True)

    print("[드라이브 링크 파싱]")
    check("폴더 링크", parse_drive_link(
        "https://drive.google.com/drive/folders/1AbC_dEfGhIjKlMnOpQrStUv"
        "?usp=sharing")[0] == "folder")
    check("파일 링크", parse_drive_link(
        "https://drive.google.com/file/d/1AbC_dEfGhIjKlMnOpQrStUv/view"
    )[0] == "file")
    check("구글 문서 링크", parse_drive_link(
        "https://docs.google.com/document/d/1AbC_dEfGhIjKlMnOpQrStUv/edit"
    )[0] == "document")
    try:
        parse_drive_link("https://example.com/file/d/abc")
        check("드라이브 아닌 링크 거부", False)
    except DriveImportError:
        check("드라이브 아닌 링크 거부", True)

    print("[안내 문서 파싱]")
    guide = parse_guide(
        "제목: 2027년 최저임금 정리\n"
        "썸네일 문구:\n2027 최저임금\n시급 10,700원\n1월 1일부터\n"
        "태그: 최저임금, 주휴수당, 알바시급\n")
    check("제목 추출", guide["title"] == "2027년 최저임금 정리")
    check("썸네일 문구 3줄", guide["thumb_lines"] ==
          ["2027 최저임금", "시급 10,700원", "1월 1일부터"], str(guide))
    check("태그 추출", guide["tags"][:2] == ["최저임금", "주휴수당"])
    check("제목 분할 2~3줄", 2 <= len(split_title_lines(
        "2027년 최저임금 10,700원 알바 주휴수당 월급 정리")) <= 3)

    # 실사용 사고 회귀: 썸네일 문구 언급 뒤 다음 섹션 제목·표 머리글이
    # 그대로 썸네일에 찍혔다 ("2-5 저장하고 적용하는 순서" 등).
    bad = parse_guide(
        "썸네일 문구를 확인하고 저장하세요.\n"
        "2-5 저장하고 적용하는 순서\n"
        "네이버 클립\n"
        "| 항목 | 내용 |\n"
        "| --- | --- |\n"
        "| 제목 | 클립 제목 |\n")
    check("섹션 제목/표 머리글은 썸네일 문구로 안 뽑음",
          bad["thumb_lines"] == [], str(bad))
    headed = parse_guide(
        "2-3. 썸네일 문구\n청년도약계좌\n5년 5,000만 원\n갈아타기 순서\n"
        "2-4. 네이버 클립\n| 항목 | 내용 |\n")
    check("번호 섹션 아래 썸네일 문구는 정상 추출",
          headed["thumb_lines"] == ["청년도약계좌", "5년 5,000만 원",
                                    "갈아타기 순서"], str(headed))
    tabled = parse_guide(
        "| 항목 | 내용 |\n| --- | --- |\n"
        "| 썸네일 문구 | 청년도약계좌 / 5년 5,000만 원 / 갈아타기 순서 |\n")
    check("표 안 썸네일 문구 추출",
          tabled["thumb_lines"] == ["청년도약계좌", "5년 5,000만 원",
                                    "갈아타기 순서"], str(tabled))
    split = split_title_lines(
        "[부의캔버스] 청년도약계좌 vs 청년미래적금 — 5년 5,000만 원과 "
        "3년 갈아타기 (2026-12-17)")
    check("제목 분할: 블로그 접두사·날짜 제외",
          all("부의캔버스" not in ln and "2026" not in ln for ln in split)
          and 2 <= len(split) <= 3, str(split))

    print("[드라이브 폴더 가져오기: docx+안내+이미지]")
    drive = root / "drive" / "2026-12-17_부의캔버스"
    drive.mkdir(parents=True)
    make_docx(drive / "청년미래적금.docx", [
        ("", "청년미래적금 조건을 한 번에 정리합니다."),
        ("Heading2", "1. 가입 조건"),
        ("", "만 19세부터 34세까지 가입할 수 있습니다."),
        ("Heading2", "2. 금리 비교"),
    ], table=[["구분", "금리"], ["기본", "연 5%"], ["우대", "연 7%"]])
    (drive / "발행안내.txt").write_text(
        "제목: 청년미래적금 조건 총정리 — 가입 전 꼭 확인하세요\n"
        "썸네일 문구:\n청년미래적금\n조건 총정리\n가입 전 확인\n"
        "태그: 청년미래적금, 청년적금, 청년지원금\n", encoding="utf-8")
    make_image(drive / "썸네일.png")
    make_image(drive / "본문1.png", color=(200, 200, 200), size=(800, 600))
    out = root / "out"
    results = import_source(root / "drive", out)
    check("1편 가져옴", len(results) == 1, str(results))
    r = results[0]
    check("블로그 자동 감지", r.blog == "buyi-canvas", r.blog)
    check("제목은 안내 문서 기준", "청년미래적금 조건 총정리" in r.title)
    pkg = load_package(r.path)
    check("패키지 검증 통과", pkg.ok, str(pkg.errors))
    check("표 변환", "| 구분 | 금리 |" in pkg.post_text)
    check("소제목 변환", "## 1. 가입 조건" in pkg.post_text)
    check("썸네일 원본 복사", (r.path / "thumb.png").is_file())
    check("본문 이미지 배치", "body_1.png" in pkg.post_text
          and (r.path / "body_1.png").is_file())
    check("썸네일 문구 안내 문서 기준",
          pkg.thumbnail.get("lines") == ["청년미래적금", "조건 총정리",
                                         "가입 전 확인"])
    check("가져오기 리포트", (r.path / "_import_report.txt").is_file())

    print("[zip 가져오기 + 블로그 지정]")
    zip_path = root / "drive-download.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for p in drive.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(root / "drive"))
    results2 = import_source(zip_path, root / "out2", blog_hint="wondercode")
    check("zip에서 1편", len(results2) == 1)
    check("블로그 지정 적용", results2[0].blog == "wondercode")

    print("[클립 커버는 대표/본문 이미지에서 제외]")
    # 실사용 회귀 (2026-12-19 부의 캔버스 연말정산): clip_cover.png가
    # 이름의 "cover"에 걸리고 이름순으로도 앞서 대표 이미지가 됐다.
    clip_dir = root / "clip-post"
    clip_dir.mkdir()
    (clip_dir / "원고.md").write_text(
        "연말정산 정리입니다.\n\n## 1. 12월에 할 일\n\n본문 문단.\n",
        encoding="utf-8")
    (clip_dir / "발행안내.txt").write_text(
        "제목: 연말정산, 12월에 넣고 1월에 확인한다\n"
        "썸네일 문구:\n12월에 넣고\n1월에 확인한다\n"
        "태그: 연말정산, 연금계좌\n", encoding="utf-8")
    make_image(clip_dir / "썸네일.png", color=(20, 33, 61),
               size=(1200, 630))
    make_image(clip_dir / "본문1.png", color=(200, 200, 200),
               size=(800, 600))
    make_image(clip_dir / "clip_cover.png", color=(0, 0, 0),
               size=(1080, 1920))
    (clip_dir / "clip.mp4").write_bytes(b"fake-mp4")
    results_clip = import_source(clip_dir, root / "out-clip",
                                 blog_hint="buyi-canvas")
    check("클립 포함 1편 가져옴", len(results_clip) == 1)
    rc = results_clip[0]
    pkg_c = load_package(rc.path)
    check("대표 이미지는 가로형 썸네일",
          Image.open(rc.path / "thumb.png").size == (1200, 630))
    check("클립 커버는 clip_cover로 분리",
          (rc.path / "clip_cover.png").is_file()
          and Image.open(rc.path / "clip_cover.png").size == (1080, 1920)
          and pkg_c.meta.get("clip", {}).get("cover") == "clip_cover.png")
    check("클립 커버가 본문에 안 들어감",
          pkg_c.body_images == ["body_1.png"], str(pkg_c.body_images))
    check("클립 커버 제외 경고",
          any("클립 커버" in w for w in rc.warnings), str(rc.warnings))

    print("[이미 패키지인 폴더는 그대로 복사]")
    results3 = import_source(r.path, root / "out3")
    check("패키지 복사", len(results3) == 1
          and load_package(results3[0].path).ok)

    print("[이미지 없는 원고: 단색 썸네일 + 경고]")
    bare = root / "bare"
    bare.mkdir()
    (bare / "원고.md").write_text(
        "어깨 통증 스트레칭 정리입니다.\n\n## 1. 원인\n\n설명 문단.\n",
        encoding="utf-8")
    results4 = import_source(bare, root / "out4", blog_hint="body-revive")
    check("이미지 없어도 가져옴", len(results4) == 1)
    check("단색 썸네일 경고",
          any("단색" in w for w in results4[0].warnings))
    check("검증 통과", load_package(results4[0].path).ok,
          str(load_package(results4[0].path).errors))

    print("[빈 폴더는 오류]")
    empty = root / "empty"
    empty.mkdir()
    try:
        import_source(empty, root / "out5")
        check("빈 폴더 거부", False)
    except DriveImportError:
        check("빈 폴더 거부", True)

    print("[관련글 가져오기]")
    rel_dir = root / "related"
    rel_dir.mkdir()
    (rel_dir / "원고.md").write_text(
        "부제 한 줄입니다.\n\n본문 문단.\n\n관련 글\n"
        "- 청년미래적금 총정리\n"
        "https://blog.naver.com/bbanghoon2/224512604932\n"
        "- [청년도약계좌 만기](https://blog.naver.com/bbanghoon2/224514324987)\n",
        encoding="utf-8")
    (rel_dir / "발행안내.txt").write_text(
        "제목: 관련글 테스트 글\n썸네일 문구: 관련글 / 테스트 / 확인\n"
        "태그: 테스트, 관련글\n", encoding="utf-8")
    make_image(rel_dir / "썸네일.png")
    results5 = import_source(rel_dir, root / "out6",
                             blog_hint="buyi-canvas")
    pkg5 = load_package(results5[0].path)
    check("관련글 meta로 가져옴",
          len(pkg5.meta.get("related") or []) == 2
          and pkg5.meta["related"][0]["title"] == "청년미래적금 총정리",
          str(pkg5.meta.get("related")))
    check("본문에서 관련글 섹션 제거",
          "224512604932" not in pkg5.post_text
          and "관련 글" not in pkg5.post_text)
    guide_rel = parse_guide(
        "관련 글\n- 제목 A\nhttps://example.com/a\n")
    check("안내 문서 관련글 파싱",
          guide_rel["related"] == [{"title": "제목 A",
                                     "url": "https://example.com/a"}])

# --- 2026-12-17 실사용: 파일명형 제목/날짜 썸네일 ---
from draft_program.markdown_parse import clean_title, split_title_lines
check("파일명형 제목에서 블로그명+날짜 제거",
      clean_title("부의캔버스 2026-12-17 청년도약계좌vs청년미래적금")
      == "청년도약계좌vs청년미래적금")
check("썸네일 줄에 날짜·블로그명 없음",
      all("2026" not in ln and "부의캔버스" not in ln
          for ln in split_title_lines(
              "부의캔버스 2026-12-17 청년도약계좌vs청년미래적금")))
check("제목 구분자 | 썸네일 줄 경계",
      all("|" not in ln for ln in split_title_lines(
          "2027년 청년미래적금 3차 모집 | 소득요건 폐지, 기여금 25% 받는 조건")))
guide_tbl = parse_guide(
    "| 최종 제목 | 2027년 청년미래적금 총정리 |\n"
    "| 썸네일 문구 A안 | 2027 청년미래적금 / 소득요건 폐지 / 기여금 25%까지 |\n"
    "| 태그 | #청년미래적금 #소득요건폐지 |")
check("안내 표 최종 제목 파싱", guide_tbl["title"] == "2027년 청년미래적금 총정리")
check("안내 표 썸네일 A안 파싱",
      guide_tbl["thumb_lines"] == ["2027 청년미래적금", "소득요건 폐지",
                                   "기여금 25%까지"])
guide_a = parse_guide('A안(임팩트형, 기본): "2027 최저임금 / 시급 10,700원 / 1월 1일부터"')
check("A안 한 줄 썸네일 파싱",
      guide_a["thumb_lines"] == ["2027 최저임금", "시급 10,700원", "1월 1일부터"])

print(f"\n결과: 통과 {PASS} / 실패 {FAIL}")
sys.exit(1 if FAIL else 0)
