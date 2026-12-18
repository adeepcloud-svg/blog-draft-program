"""마크다운 원고(티스토리) 로딩 테스트. 실행: python tests/run_markdown_tests.py

2026-12-18 실사용 실패 재현: 2026-12-25_낙찰해적단_2 폴더가
post.md 없음 / blog 값 '낙찰해적단 (0bbang2.tistory.com)' /
thumbnail 항목 없음으로 검증 실패했다. 이제는 통과해야 한다.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.draft_queue import scan_sync_folder
from draft_program.package import load_package, normalize_blog
from draft_program.thumbnail import make_thumbnail

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


# blog 정규화
check("한글명+도메인 정규화",
      normalize_blog("낙찰해적단 (0bbang2.tistory.com)") == "nakchal")
check("바디 리바이브 정규화", normalize_blog("바디 리바이브") == "body-revive")
check("0bbang2와 bbanghoon2 구분",
      normalize_blog("0bbang2") == "nakchal"
      and normalize_blog("bbanghoon2") == "buyi-canvas")
check("모르는 blog는 None", normalize_blog("unknown") is None)

with tempfile.TemporaryDirectory() as tmp:
    # 스크린샷 재현: meta.yaml(한글 blog, thumbnail 없음) + 원고.md
    folder = Path(tmp) / "2026-12-25_낙찰해적단_2"
    folder.mkdir()
    (folder / "meta.yaml").write_text(
        "blog: 낙찰해적단 (0bbang2.tistory.com)\n"
        "title: 매각허가결정과 즉시항고 – 낙찰 후 1주, 대금 납부 전에 벌어지는 일\n"
        "category: 부동산\n"
        "tags: [경매, 매각허가결정, 즉시항고]\n",
        encoding="utf-8")
    (folder / "원고.md").write_text(
        "낙찰 후 1주 안에 벌어지는 일을 정리합니다.\n\n"
        "## 1. 매각허가결정이란\n\n본문입니다.\n",
        encoding="utf-8")
    pkg = load_package(folder)
    check("스크린샷 케이스 검증 통과", pkg.ok)
    check("blog nakchal로 정규화", pkg.blog == "nakchal")
    check("썸네일 문구 자동 생성", len(pkg.thumbnail.get("lines") or []) >= 2)
    out = make_thumbnail(pkg)
    check("원본 이미지 없어도 썸네일 생성", out.is_file())

    # front matter만 있는 마크다운 한 파일 (meta.yaml 없음)
    folder2 = Path(tmp) / "2026-12-26_바디리바이브_1"
    folder2.mkdir()
    (folder2 / "post.md").write_text(
        "---\n"
        "blog: 바디 리바이브\n"
        "title: 회전근개 파열, 수술 전에 확인할 것\n"
        "category: 해부학\n"
        "tags: 회전근개, 어깨통증\n"
        "---\n"
        "어깨가 아플 때 확인 순서를 정리합니다.\n\n## 1. 증상\n\n본문.\n",
        encoding="utf-8")
    pkg2 = load_package(folder2)
    check("front matter 원고 검증 통과", pkg2.ok)
    check("front matter blog 정규화", pkg2.blog == "body-revive")
    check("front matter 본문에서 제거", "blog:" not in pkg2.post_text)
    check("문자열 태그 목록화", pkg2.meta["tags"] == ["회전근개", "어깨통증"])

    # meta도 front matter도 없이 폴더명 + # 제목만
    folder3 = Path(tmp) / "2026-12-27_낙찰해적단_1"
    folder3.mkdir()
    (folder3 / "글.md").write_text(
        "# 유치권 신고, 낙찰자가 확인할 것\n\n본문입니다.\n",
        encoding="utf-8")
    pkg3 = load_package(folder3)
    check("폴더명+제목만으로 검증 통과", pkg3.ok)
    check("폴더명에서 blog 감지", pkg3.blog == "nakchal")
    check("본문 첫 제목 사용", pkg3.title.startswith("유치권"))

    # 큐 스캔: meta+원고.md 폴더가 변환 없이 패키지로 잡힌다
    sync = Path(tmp) / "sync"
    sync.mkdir()
    import shutil
    shutil.copytree(folder, sync / folder.name)
    items = scan_sync_folder(sync, Path(tmp) / "out",
                             Path(tmp) / "state.json")
    check("큐에 패키지로 인식", len(items) == 1
          and items[0].status == "pending" and items[0].blog == "nakchal")

    # 진짜 모르는 blog는 여전히 중단
    folder4 = Path(tmp) / "unknown-blog"
    folder4.mkdir()
    (folder4 / "meta.yaml").write_text(
        "blog: unknown\ntitle: 제목\ncategory: 부동산\n", encoding="utf-8")
    (folder4 / "post.md").write_text("본문.\n", encoding="utf-8")
    check("모르는 blog 중단 유지", not load_package(folder4).ok)

print(f"전부 통과 ({passed}건)")
