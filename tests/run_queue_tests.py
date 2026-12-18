"""draft_queue 오프라인 테스트 (브라우저 불필요).

실행: python tests/run_queue_tests.py
임시 폴더에 패키지/원본 원고 샘플을 만들어 스캔·정렬·중복 방지·
오늘 필터·결과 리포트를 검증한다.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yaml
from PIL import Image

from draft_program.draft_queue import (QueueItem, filter_today,
                                       format_queue_report, item_key,
                                       load_state, mark_done, mark_failed,
                                       save_state, scan_sync_folder,
                                       sort_queue)

PASS = FAIL = 0


def check(name: str, cond: bool, extra: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name} {extra}")


def make_image(path: Path, color=(20, 33, 61)) -> None:
    Image.new("RGB", (1200, 630), color).save(path)


def make_package(folder: Path, blog: str, title: str,
                 meta_extra: dict | None = None,
                 with_thumb: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    meta = {
        "blog": blog, "title": title,
        "category": "생활 경제 팔렛트" if blog == "buyi-canvas" else "AI",
        "topic": "비즈니스·경제",
        "tags": [f"태그{i}" for i in range(1, 11)],
        "thumbnail": {"image": "thumb.png",
                      "lines": ["첫째 줄", "둘째 줄"],
                      "highlight": "둘째 줄", "position": "left"},
    }
    meta.update(meta_extra or {})
    (folder / "meta.yaml").write_text(
        yaml.safe_dump(meta, allow_unicode=True, sort_keys=False),
        encoding="utf-8")
    (folder / "post.md").write_text(
        "부제 한 줄입니다.\n\n## 1. 본론\n\n본문 문단입니다.\n",
        encoding="utf-8")
    if with_thumb:
        make_image(folder / "thumb.png")
    return folder


def make_raw(folder: Path, title: str, blog_word: str = "부의캔버스") -> Path:
    """원본 원고 폴더: 원고 md + 발행안내 + 썸네일 이미지."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "원고.md").write_text(
        f"{title} 도입 문단입니다.\n\n## 1. 핵심 정리\n\n본문 내용입니다.\n",
        encoding="utf-8")
    (folder / "발행안내.txt").write_text(
        f"제목: {title}\n썸네일 문구:\n첫째 줄\n둘째 줄\n셋째 줄\n"
        "태그: 테스트, 원고, 큐\n", encoding="utf-8")
    make_image(folder / "썸네일.png")
    # 블로그 감지는 폴더명(blog_word 포함)으로 된다. 표시용 빈 txt를 두면
    # 그게 원고 문서로 잡혀 변환이 어긋나므로 파일은 만들지 않는다.
    assert blog_word in str(folder)
    return folder


def set_mtime(path: Path, y: int, m: int, d: int) -> None:
    stamp = time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
    os.utime(path, (stamp, stamp))


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    sync = root / "sync"
    out = root / "converted"
    state_path = root / "queue-state.json"

    print("[스캔: 패키지 그대로 + 원본 변환 + 날짜/정렬]")
    # 패키지 3편: meta 날짜 / 폴더명 날짜 / 수정일 폴백
    make_package(sync / "pkg-buyi", "buyi-canvas", "부의 글",
                 {"publish_date": date(2026, 12, 18)})  # yaml date 객체
    make_package(sync / "2026-12-18_원더글", "wondercode", "원더 글")
    nak = make_package(sync / "pkg-nakchal", "nakchal", "낙찰 글",
                       {"scheduled_date": "2026-12-17"})
    # 원본 2편: 날짜 폴더 아래(상위 폴더명 날짜) / 수정일 폴백
    make_raw(sync / "2026-12-18" / "바디리바이브_어깨글", "어깨 통증 정리",
             blog_word="바디리바이브")
    raw_old = make_raw(sync / "부의캔버스_옛글", "옛날 글")
    set_mtime(raw_old / "원고.md", 2026, 12, 16)
    set_mtime(raw_old / "발행안내.txt", 2026, 12, 16)
    # 변환 실패 폴더: 빈 원고 + 깨진 docx (전체 스캔은 계속돼야 함)
    bad = sync / "2026-12-19_깨진글"
    bad.mkdir(parents=True)
    (bad / "원고.docx").write_bytes(b"not a zip at all")
    # 검증 오류 패키지: 모르는 blog 값 -> failed
    # (썸네일 원본 없음은 이제 단색 배경 자동 생성으로 통과한다)
    make_package(sync / "pkg-broken", "unknown-blog", "깨진 패키지",
                 {"date": "2026-12-20"}, with_thumb=False)
    # 원고 아닌 폴더는 무시
    (sync / "사진모음").mkdir()
    make_image(sync / "사진모음" / "a.png")

    items = scan_sync_folder(sync, out, state_path)
    by_title = {it.title: it for it in items}
    check("원고 7편 (사진 폴더 제외)", len(items) == 7,
          str([(it.title, it.status) for it in items]))
    check("패키지는 복사 없이 그대로",
          by_title["부의 글"].root == sync / "pkg-buyi"
          and by_title["부의 글"].source == sync / "pkg-buyi")
    check("meta publish_date (yaml date 객체)",
          by_title["부의 글"].date == "2026-12-18")
    check("폴더명 날짜", by_title["원더 글"].date == "2026-12-18")
    check("meta scheduled_date", by_title["낙찰 글"].date == "2026-12-17")
    raw_item = by_title["어깨 통증 정리"]
    check("원본 변환돼 out_root에 패키지 생성",
          (raw_item.root / "meta.yaml").is_file()
          and raw_item.root.parent == out, str(raw_item.root))
    check("원본 블로그는 변환 meta 기준", raw_item.blog == "body-revive",
          raw_item.blog)
    check("상위 날짜 폴더명에서 날짜", raw_item.date == "2026-12-18",
          raw_item.date)
    check("source는 원본 폴더",
          raw_item.source == sync / "2026-12-18" / "바디리바이브_어깨글")
    check("수정일 폴백 날짜", by_title["옛날 글"].date == "2026-12-16",
          by_title["옛날 글"].date)
    failed = [it for it in items if it.status == "failed"]
    check("변환 실패+검증 오류는 failed로 남고 스캔 계속",
          len(failed) == 2
          and any("변환 실패" in w for it in failed for w in it.warnings)
          and any("검증 오류" in w for it in failed for w in it.warnings),
          str([(it.title, it.warnings) for it in failed]))
    order = [(it.date, it.blog) for it in items if it.status == "pending"]
    check("정렬: 날짜 -> 블로그 순서",
          order == [("2026-12-16", "buyi-canvas"),
                    ("2026-12-17", "nakchal"),
                    ("2026-12-18", "buyi-canvas"),
                    ("2026-12-18", "wondercode"),
                    ("2026-12-18", "body-revive")], str(order))

    print("[중복 변환 방지: 지문 추적]")
    converted_before = sorted(p.name for p in out.iterdir())
    items2 = scan_sync_folder(sync, out, state_path)
    check("재스캔 시 다시 변환 안 함 (폴더 수 동일)",
          sorted(p.name for p in out.iterdir()) == converted_before)
    check("재스캔 root 동일",
          {it.title: it.root for it in items2}
          == {it.title: it.root for it in items})
    # 원본 수정 -> 다시 변환
    with open(raw_old / "원고.md", "a", encoding="utf-8") as f:
        f.write("\n추가 문단입니다.\n")
    items3 = scan_sync_folder(sync, out, state_path)
    check("원본 바뀌면 다시 변환 (새 패키지)",
          len(list(out.iterdir())) == len(converted_before) + 1
          and {it.title: it.root for it in items3}["옛날 글"]
          != by_title["옛날 글"].root)
    # 변환 결과 삭제 -> 다시 변환
    import shutil
    shutil.rmtree({it.title: it.root for it in items3}["어깨 통증 정리"])
    items4 = scan_sync_folder(sync, out, state_path)
    check("변환 결과 지워지면 다시 변환",
          (by_title["어깨 통증 정리"].root.parent
           / {it.title: it.root for it in items4}["어깨 통증 정리"].name
           / "meta.yaml").is_file())

    print("[중복 방지 상태: done/failed 기록]")
    target = {it.title: it for it in items4}["부의 글"]
    mark_done(state_path, target)
    check("mark_done이 항목 상태도 갱신", target.status == "done")
    wonder = {it.title: it for it in items4}["원더 글"]
    mark_failed(state_path, wonder, "needs_login", "네이버 로그인 풀림")
    items5 = scan_sync_folder(sync, out, state_path)
    by5 = {it.title: it for it in items5}
    check("done 원고는 재스캔에서 done 표시",
          by5["부의 글"].status == "done")
    check("needs_login은 pending으로 재시도 + 이유 경고",
          by5["원더 글"].status == "pending"
          and any("로그인 필요" in w and "네이버 로그인 풀림" in w
                  for w in by5["원더 글"].warnings),
          str(by5["원더 글"].warnings))
    check("키 해시 안정적 (공백 차이 무시)",
          item_key("buyi-canvas", "부의  글", "2026-12-18")
          == item_key("buyi-canvas", "부의 글", "2026-12-18"))
    try:
        mark_failed(state_path, wonder, "done", "x")
        check("mark_failed 잘못된 status 거부", False)
    except ValueError:
        check("mark_failed 잘못된 status 거부", True)
    # dict 항목으로도 기록 가능 (부모 통합 유연성)
    mark_done(state_path, {"blog": "nakchal", "title": "낙찰 글",
                           "date": "2026-12-17", "root": str(nak)})
    items6 = scan_sync_folder(sync, out, state_path)
    check("dict로 mark_done 해도 반영",
          {it.title: it.status for it in items6}["낙찰 글"] == "done")

    print("[상태 파일 깨짐: 백업 후 새로 시작]")
    state_path.write_text("{깨진 json", encoding="utf-8")
    state = load_state(state_path)
    backups = list(root.glob("queue-state.json.corrupt-*.bak"))
    check("깨진 상태 백업 생성", len(backups) == 1, str(backups))
    check("새 상태로 시작", state == {"version": 1, "items": {},
                                      "imports": {}})
    items7 = scan_sync_folder(sync, out, state_path)
    check("깨진 상태 뒤에도 스캔 동작 (done 기록은 초기화)",
          len(items7) == 7
          and {it.title: it.status for it in items7}["부의 글"] == "pending")
    save_state(state_path, {"version": 1, "items": {}, "imports": {}})
    check("save/load 왕복", load_state(state_path)["version"] == 1)
    check("상태 파일이 유효한 JSON",
          isinstance(json.loads(state_path.read_text(encoding="utf-8")),
                     dict))

    print("[out_root가 동기화 폴더 안에 있어도 순환 없음]")
    sync2 = root / "sync2"
    make_raw(sync2 / "부의캔버스_글", "순환 테스트 글")
    out2 = sync2 / "_converted"
    first = scan_sync_folder(sync2, out2, root / "state2.json")
    second = scan_sync_folder(sync2, out2, root / "state2.json")
    check("변환 결과가 원고로 다시 안 잡힘",
          len(first) == 1 and len(second) == 1
          and first[0].root == second[0].root,
          str([(it.title, str(it.root)) for it in second]))

    print("[filter_today / sort_queue]")
    manual = [
        QueueItem(root=root / "a", blog="wondercode", title="오늘 원더",
                  date="2026-12-18"),
        QueueItem(root=root / "b", blog="buyi-canvas", title="오늘 부의",
                  date="2026-12-18", status="done"),
        QueueItem(root=root / "c", blog="nakchal", title="내일 낙찰",
                  date="2026-12-19"),
        QueueItem(root=root / "d", blog="body-revive", title="날짜 없음",
                  date=""),
    ]
    today_items = filter_today(manual, "2026-12-18")
    check("오늘 날짜만 (날짜 없음 제외)",
          [it.title for it in today_items] == ["오늘 원더", "오늘 부의"])
    check("include_undated로 날짜 없음 포함",
          len(filter_today(manual, date(2026, 12, 18),
                           include_undated=True)) == 3)
    check("only_pending으로 done 제외",
          [it.title for it in filter_today(manual, "2026-12-18",
                                           only_pending=True)]
          == ["오늘 원더"])
    sorted_manual = sort_queue(manual)
    check("날짜 없는 건 맨 뒤, 같은 날짜 블로그 순서",
          [it.title for it in sorted_manual]
          == ["오늘 부의", "오늘 원더", "내일 낙찰", "날짜 없음"],
          str([it.title for it in sorted_manual]))

    print("[format_queue_report]")
    report = format_queue_report([
        {"root": "/x/1", "blog": "wondercode", "title": "원더 성공 글",
         "status": "done", "date": "2026-12-18",
         "checklist": ["썸네일 문구 확인"]},
        {"root": "/x/2", "blog": "buyi-canvas", "title": "부의 실패 글",
         "status": "failed", "reason": "카테고리 못 찾음",
         "checklist": "주제 설정 확인"},
        {"root": "/x/3", "blog": "buyi-canvas", "title": "부의 로그인 글",
         "status": "needs_login", "reason": "네이버 로그인 필요"},
        {"root": "/x/4", "blog": "nakchal", "title": "낙찰 대기 글",
         "status": "pending"},
    ])
    print(report)
    check("요약 카운트", "성공 1 · 실패 1 · 로그인 필요 1 · 대기 1" in report)
    check("블로그 순서대로 그룹 (부의 -> 원더 -> 낙찰)",
          report.index("[부의 캔버스]") < report.index("[원더코드]")
          < report.index("[낙찰해적단]"))
    check("실패 이유 표시", "이유: 카테고리 못 찾음" in report)
    check("checklist 표시 (리스트/문자열 모두)",
          "확인할 점: 썸네일 문구 확인" in report
          and "확인할 점: 주제 설정 확인" in report)
    check("빈 결과 안내", "없습니다" in format_queue_report([]))
    check("QueueItem도 리포트 가능",
          "오늘 원더" in format_queue_report(manual[:1]))

    print("[동기화 폴더 없음]")
    try:
        scan_sync_folder(root / "없는폴더", out, state_path)
        check("없는 동기화 폴더는 오류", False)
    except FileNotFoundError:
        check("없는 동기화 폴더는 오류", True)

    print("[티스토리 원고 인식]")
    from draft_program.drive_import import infer_blog
    check("폴더명 낙찰해적단 판별", infer_blog("2026-12-18/낙찰해적단/경매 글") == "nakchal")
    check("폴더명 바디 리바이브 판별", infer_blog("바디 리바이브/회전근개") == "body-revive")
    check("body_revive 판별", infer_blog("body_revive/post") == "body-revive")
    check("경로가 제목보다 우선",
          infer_blog("낙찰해적단/글", "원더코드 이야기") == "nakchal")
    check("안내 문서 메타로 판별",
          infer_blog("2026-12-18/글", "제목", "바디리바이브 · 티스토리 발행 원고") == "body-revive")
    # 티스토리 원본 원고 폴더가 큐에 들어오는지 + .gdoc 폴더는 인식 못 함으로 남는지
    sync2 = root / "sync2"; out2 = root / "out2"; state2 = root / "state2.json"
    nak = sync2 / "2026-12-18" / "낙찰해적단" / "경매 글"
    nak.mkdir(parents=True)
    (nak / "원고.txt").write_text("경매 낙찰가 정하는 법\n\n본문 내용입니다. 충분히 길게 씁니다.\n", encoding="utf-8")
    body = sync2 / "2026-12-18" / "바디리바이브" / "회전근개 글"
    body.mkdir(parents=True)
    (body / "원고.txt").write_text("회전근개 통증 관리\n\n본문 내용입니다. 충분히 길게 씁니다.\n", encoding="utf-8")
    gdoc = sync2 / "2026-12-18" / "낙찰해적단" / "구글문서 글"
    gdoc.mkdir(parents=True)
    (gdoc / "원고.gdoc").write_text('{"url": "https://docs.google.com/x"}', encoding="utf-8")
    items2 = scan_sync_folder(sync2, out2, state2)
    blogs2 = {it.blog for it in items2 if it.status == "pending"}
    check("낙찰·바디 원고 큐 진입", {"nakchal", "body-revive"} <= blogs2, str(blogs2))
    unknown_items = [it for it in items2 if any("인식 못 함" in w for w in it.warnings)]
    check(".gdoc 폴더 인식 못 함으로 표시",
          len(unknown_items) == 1 and "구글문서 글" in unknown_items[0].warnings[0],
          str([it.warnings for it in items2]))


print(f"\n결과: 통과 {PASS} / 실패 {FAIL}")
sys.exit(1 if FAIL else 0)
