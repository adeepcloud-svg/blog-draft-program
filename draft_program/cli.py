"""명령줄 진입점.

사용법 (원고 폴더 = 글 1편 패키지):
  python -m draft_program login [naver|tistory|drive] [--profile <폴더>]
                                             # 전용 프로필로 로그인 창 열기
  python -m draft_program login --blog <블로그>  # 블로그별 계정 폴더로 로그인
  python -m draft_program queue <동기화폴더> [--today] [--execute]
                                             # 동기화 폴더 원고 큐 확인/전부 실행
  python -m draft_program import-drive <폴더|zip|공유링크> [--blog <블로그>]
                                             # 드라이브 원고 가져와 패키지 변환
  python -m draft_program validate <폴더>   # meta/post 검증만
  python -m draft_program inspect  <폴더>   # 블록 구성 요약 (표·이미지 장수)
  python -m draft_program thumb    <폴더>   # 검증 후 thumb_final.png 생성
  python -m draft_program plan     <폴더>   # 부의 캔버스 파일럿 실행 계획 (dry-run)
  python -m draft_program keyword  <폴더>   # 업리카 판정 데이터로 제목·태그 점검
  python -m draft_program shopping <폴더>   # 쇼핑커넥트 링크 매칭·배치 미리보기
  python -m draft_program pilot    <폴더> [--execute]   # 부의 캔버스 파일럿
  python -m draft_program run      <폴더> [--execute]   # 블로그 4곳+클립 임시저장
  python -m draft_program doc-paste <Doc링크> --blog <블로그> [--execute]
                                             # Google Docs 복사·붙여넣기 임시저장
                                             # [--title 제목] [--category 카테고리]
                                             # [--topic 주제] [--tags 태그1,태그2]
                                             # [--profile 폴더] [--drive-profile 폴더]
  python -m draft_program run-day  <날짜폴더> [--execute] # 하루치 순차
  python -m draft_program probe    <블로그> [write|clip|stats|drafts]
                                             # 화면 덤프(읽기만, 셀렉터 확정용)
  python -m draft_program stats    collect <블로그>     # 통계 화면 읽어 저장
  python -m draft_program stats    dashboard            # dashboard.html 생성
  python -m draft_program stats    demo                 # 데모 데이터 미리보기
  python -m draft_program stats    import <파일>        # CSV/JSON 통계 가져오기
  python -m draft_program update                       # 새 버전 확인·자동 교체

종료 코드: 0 정상, 1 검증 오류/중단, 2 사용법 오류.
발행 기능은 없다. 기본은 dry-run, --execute는 사용자 노트북에서만.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .markdown_parse import parse_post_detailed, plain
from .package import load_package
from .naver_pilot import run as pilot_run
from .plan import PlanError, build_plan
from .thumbnail import ThumbnailError, make_thumbnail


def _report(pkg) -> None:
    info = pkg.blog_info
    print(f"블로그: {info.get('name', pkg.blog)} ({pkg.blog})")
    print(f"제목: {pkg.title or '(없음)'}")
    for w in pkg.warnings:
        print(f"  ⚠ {w}")
    for e in pkg.errors:
        print(f"  ✗ {e}")


def cmd_validate(root: str) -> int:
    pkg = load_package(root)
    _report(pkg)
    print("검증 통과" if pkg.ok else f"검증 실패 {len(pkg.errors)}건 — 중단")
    return 0 if pkg.ok else 1


def cmd_inspect(root: str) -> int:
    pkg = load_package(root)
    _report(pkg)
    if not pkg.post_text:
        return 1
    blocks, warnings, repairs = parse_post_detailed(pkg.post_text)
    for r in repairs:
        print(f"  🔧 자동수정: {r}")
    for w in warnings:
        print(f"  ⚠ {w}")
    tables = [b for b in blocks if b.kind == "table"]
    images = [b for b in blocks if b.kind == "image"]
    print(f"블록 {len(blocks)}개 / 소제목 {sum(b.kind == 'heading' for b in blocks)}개 / "
          f"표 {len(tables)}개 / 본문 이미지 {len(images)}장 (대표 1장 별도)")
    for b in blocks:
        if b.kind == "table":
            print(f"  [표] {len(b.rows)}행×{len(b.rows[0])}열 머리글={b.rows[0]}")
        elif b.kind == "image":
            print(f"  [이미지] {b.image}")
        elif b.kind in ("subtitle", "heading"):
            print(f"  [{b.kind}] {plain(b.text)[:60]}")
    return 0 if pkg.ok and not warnings else 1


def cmd_thumb(root: str) -> int:
    pkg = load_package(root)
    _report(pkg)
    if not pkg.ok:
        print("검증 실패 — 썸네일을 만들지 않고 중단")
        return 1
    try:
        out = make_thumbnail(pkg)
    except ThumbnailError as e:
        print(f"  ✗ {e}")
        return 1
    print(f"생성: {out} (원본 유지, 발행 전 눈으로 확인)")
    return 0


def cmd_keyword(root: str) -> int:
    pkg = load_package(root)
    print(f"블로그: {pkg.blog_info.get('name', pkg.blog)} ({pkg.blog})")
    print(f"제목: {pkg.title or '(없음)'}")
    report = pkg.keyword_report
    if report is None:
        print("meta.yaml을 읽지 못해 키워드 점검을 할 수 없습니다.")
        return 1
    print(report.to_text())
    # 데이터 없음/최적화 경고는 실패가 아니다. 형식 오류만 종료 코드 1.
    return 0 if report.ok else 1


def cmd_shopping(root: str) -> int:
    from .shopping import select_products
    pkg = load_package(root)
    print(f"블로그: {pkg.blog_info.get('name', pkg.blog)} ({pkg.blog})")
    print(f"제목: {pkg.title or '(없음)'}")
    sel = select_products(pkg.meta, pkg.root, pkg.post_text)
    print(sel.to_text())
    print("[미리보기] 브라우저를 열지 않았고 링크를 클릭하지 않았습니다.")
    return 1 if sel.errors else 0


def cmd_plan(root: str) -> int:
    pkg = load_package(root)
    _report(pkg)
    try:
        plan = build_plan(pkg)
    except PlanError as e:
        print(f"  ✗ {e}")
        return 1
    print(plan.to_text())
    return 0


COMMANDS = {"validate": cmd_validate, "inspect": cmd_inspect,
            "thumb": cmd_thumb, "plan": cmd_plan, "keyword": cmd_keyword,
            "shopping": cmd_shopping}


def _cmd_login(args: list[str]) -> int:
    from .drive_import import (LOGIN_LABELS, DriveImportError,
                               default_profile_dir, open_login_window)
    if "--blog" in args:
        i = args.index("--blog")
        if i + 1 >= len(args):
            print(__doc__)
            return 2
        blog = args[i + 1]
        from .profiles import (BLOG_PROFILES, blog_login_site,
                               ensure_profile)
        if blog not in BLOG_PROFILES:
            print("블로그 값: " + ", ".join(BLOG_PROFILES))
            return 2
        profile = ensure_profile(Path.cwd(), blog)
        site = blog_login_site(blog)
        try:
            opened = open_login_window(profile, site)
        except DriveImportError as e:
            print(f"✗ {e}")
            return 1
        info = BLOG_PROFILES[blog]
        print(f"{info.name} 로그인 창을 열었습니다. (계정 폴더: {opened})")
        print(f"{info.account} 계정으로 직접 로그인하고 창을 닫으세요. "
              "처음 한 번만 하면 다음부터 자동 진행됩니다.")
        return 0
    site = "naver"
    profile = ""
    rest = list(args)
    if "--profile" in rest:
        i = rest.index("--profile")
        if i + 1 >= len(rest):
            print(__doc__)
            return 2
        profile = rest[i + 1]
        rest = rest[:i] + rest[i + 2:]
    if rest:
        site = rest[0]
    if site not in LOGIN_LABELS or len(rest) > 1:
        print("사용법: login [naver|tistory|drive] [--profile <폴더>]")
        return 2
    if not profile:
        import os
        profile = os.environ.get("DRAFT_CHROME_PROFILE", "") or str(
            default_profile_dir(Path.cwd()))
    try:
        opened = open_login_window(profile, site)
    except DriveImportError as e:
        print(f"✗ {e}")
        return 1
    print(f"{LOGIN_LABELS[site]} 로그인 창을 열었습니다. (프로필: {opened})")
    print("열린 크롬 창에서 직접 로그인하고 창을 닫으세요. "
          "로그인 상태가 이 프로필에 남습니다.")
    return 0


def _cmd_import_drive(args: list[str]) -> int:
    from .drive_import import DriveImportError, import_source
    blog = None
    out = Path.cwd() / "원고_가져옴"
    rest = list(args)
    for flag in ("--blog", "--out"):
        if flag in rest:
            i = rest.index(flag)
            if i + 1 >= len(rest):
                print(__doc__)
                return 2
            if flag == "--blog":
                blog = rest[i + 1]
            else:
                out = Path(rest[i + 1])
            rest = rest[:i] + rest[i + 2:]
    if len(rest) != 1:
        print("사용법: import-drive <폴더|zip|공유링크> "
              "[--blog buyi-canvas|wondercode|nakchal|body-revive] [--out <폴더>]")
        return 2
    try:
        results = import_source(rest[0], out, blog_hint=blog)
    except DriveImportError as e:
        print(f"✗ {e}")
        return 1
    for r in results:
        print(f"✓ {r.title}  [{r.blog}]")
        print(f"  폴더: {r.path}")
        for w in r.warnings:
            print(f"  ⚠ {w}")
    print(f"가져온 원고 {len(results)}편 → {out}")
    return 0


def _cmd_queue(args: list[str]) -> int:
    """동기화 폴더 원고 큐: 확인만 하거나 전부 임시저장까지 실행."""
    from .draft_queue import (filter_today, format_queue_report, mark_done,
                              mark_failed, scan_sync_folder)
    today_only = "--today" in args
    execute_flag = "--execute" in args
    rest = [a for a in args if a not in ("--today", "--execute")]
    if len(rest) != 1 or not Path(rest[0]).is_dir():
        print("사용법: queue <동기화폴더> [--today] [--execute]")
        return 2
    base = Path.cwd()
    out_root = base / "원고_가져옴"
    state_path = base / "queue-state.json"
    try:
        items = scan_sync_folder(rest[0], out_root, state_path)
    except (FileNotFoundError, OSError) as e:
        print(f"✗ {e}")
        return 1
    marks = {"pending": "대기", "done": "완료", "failed": "실패",
             "needs_login": "로그인 필요"}
    for it in items:
        print(f"[{marks.get(it.status, it.status)}] {it.date or '날짜없음'} "
              f"{it.blog} — {it.title}")
        for w in it.warnings:
            print(f"  ⚠ {w}")
    targets = [i for i in items if i.status == "pending"]
    if today_only:
        targets = filter_today(targets, only_pending=True)
    print(f"원고 {len(items)}편, 실행 대상 {len(targets)}편")
    if not execute_flag:
        print("[dry-run] 브라우저를 열지 않았습니다. 실제 임시저장은 "
              "--execute 명시 시에만 합니다. 발행 없음.")
        return 0
    if not targets:
        return 0
    from .profiles import ensure_profile
    from .session import BrowserSession
    session = BrowserSession()
    by_root = {str(i.root): i for i in targets}
    payload = [{"root": str(i.root),
                "profile": str(ensure_profile(base, i.blog)),
                "blog": i.blog} for i in targets]

    def on_result(result) -> None:
        item = by_root.get(str(result.get("root")))
        if item is None:
            return
        try:
            if result.get("status") == "done":
                mark_done(state_path, item)
            elif result.get("status") == "needs_login":
                mark_failed(state_path, item, "needs_login",
                            result.get("reason", ""))
            else:
                mark_failed(state_path, item, "failed",
                            result.get("reason", ""))
        except Exception as e:
            print(f"⚠ 상태 기록 실패 ({item.title}): {e}")

    try:
        results = session.execute_queue(payload, on_result=on_result)
    finally:
        session.close()
    print(format_queue_report(results))
    return 0 if all(r.get("status") == "done" for r in results) else 1


def _cmd_doc_paste(args: list[str]) -> int:
    """Google Docs 복사·붙여넣기 모드. 기본 dry-run, 발행 없음."""
    from .runner import run_doc_paste
    options: dict[str, str] = {}
    execute_flag = "--execute" in args
    rest = [a for a in args if a != "--execute"]
    value_flags = ("--blog", "--title", "--category", "--topic",
                   "--tags", "--profile", "--drive-profile")
    positional: list[str] = []
    i = 0
    while i < len(rest):
        if rest[i] in value_flags:
            if i + 1 >= len(rest):
                print(__doc__)
                return 2
            options[rest[i]] = rest[i + 1]
            i += 2
        elif rest[i].startswith("--"):
            print(f"알 수 없는 옵션: {rest[i]}")
            print(__doc__)
            return 2
        else:
            positional.append(rest[i])
            i += 1
    if len(positional) != 1 or "--blog" not in options:
        print("사용법: doc-paste <Google Docs 링크> "
              "--blog buyi-canvas|wondercode [--execute] "
              "[--title 제목] [--category 카테고리] [--topic 주제] "
              "[--tags 태그1,태그2] [--profile 폴더] [--drive-profile 폴더]")
        return 2
    tags = [t.strip() for t in options.get("--tags", "").split(",")
            if t.strip()]
    return run_doc_paste(
        options["--blog"], positional[0], execute_flag=execute_flag,
        title=options.get("--title", ""),
        category=options.get("--category", ""),
        topic=options.get("--topic", ""), tags=tags,
        profile=options.get("--profile", ""),
        drive_profile=options.get("--drive-profile", ""))


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if argv[:1] == ["update"]:
        from .updater import run_update_check
        code = run_update_check()  # exe 폴더에 받는다 (cwd 아님)
        return 0 if code == 2 else code
    if argv[:1] == ["login"]:
        return _cmd_login(argv[1:])
    if argv[:1] == ["queue"]:
        return _cmd_queue(argv[1:])
    if argv[:1] == ["import-drive"]:
        return _cmd_import_drive(argv[1:])
    if argv[:1] == ["doc-paste"]:
        return _cmd_doc_paste(argv[1:])
    if argv[:1] in (["run"], ["run-day"]):
        from .runner import run_day, run_package
        rest = argv[1:]
        execute_flag = "--execute" in rest
        rest = [a for a in rest if a != "--execute"]
        if len(rest) != 1 or not Path(rest[0]).is_dir():
            print(__doc__)
            return 2
        fn = run_package if argv[0] == "run" else run_day
        return fn(rest[0], execute_flag=execute_flag)
    if argv[:1] == ["probe"]:
        from .blogs import BLOGS_INFO
        from .probe import probe
        if len(argv) not in (2, 3) or argv[1] not in BLOGS_INFO:
            print("사용법: probe <buyi-canvas|wondercode|nakchal|body-revive> "
                  "[write|clip|stats|drafts]")
            return 2
        return probe(argv[1], argv[2] if len(argv) == 3 else "write")
    if argv[:1] == ["stats"]:
        return _cmd_stats(argv[1:])
    if argv[:1] == ["pilot"]:
        rest = argv[1:]
        execute_flag = "--execute" in rest
        rest = [a for a in rest if a != "--execute"]
        if len(rest) != 1:
            print(__doc__)
            return 2
        if not Path(rest[0]).is_dir():
            print(f"폴더가 없습니다: {rest[0]}")
            return 2
        return pilot_run(rest[0], execute_flag=execute_flag)
    if len(argv) != 2 or argv[0] not in COMMANDS:
        print(__doc__)
        return 2
    if not Path(argv[1]).is_dir():
        print(f"폴더가 없습니다: {argv[1]}")
        return 2
    return COMMANDS[argv[0]](argv[1])


if __name__ == "__main__":
    raise SystemExit(main())


def _cmd_stats(args: list[str]) -> int:
    from . import stats as stats_mod
    from .dashboard import write_dashboard
    if args[:1] == ["dashboard"]:
        out = write_dashboard(stats_mod.DEFAULT_STORE_PATH,
                              Path("dashboard.html"))
        print(f"생성: {out} (브라우저로 열어 확인)")
        return 0
    if args[:1] == ["demo"]:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "demo.json"
            for rec in stats_mod.demo_records():
                stats_mod.save_record(store, rec)
            out = write_dashboard(store, Path("dashboard-demo.html"))
        print(f"데모 대시보드 생성: {out} (실제 숫자가 아닙니다)")
        return 0
    if args[:1] == ["import"] and len(args) == 2:
        n = stats_mod.import_records(stats_mod.DEFAULT_STORE_PATH, args[1])
        print(f"가져옴: {n}건 → {stats_mod.DEFAULT_STORE_PATH}")
        return 0
    if args[:1] == ["collect"] and len(args) == 2:
        from .blogs import BLOGS_INFO
        from .browser_common import DraftAbort, open_chrome, profile_from_env
        if args[1] not in BLOGS_INFO:
            print("블로그 값: " + ", ".join(BLOGS_INFO))
            return 2
        pw = ctx = page = None
        try:
            pw, ctx, page = open_chrome(profile_from_env())
            rec = stats_mod.collect_stats(page, args[1])
        except DraftAbort as e:
            print(f"✗ {e}")
            return 1
        finally:
            if ctx is not None:
                ctx.close()
            if pw is not None:
                pw.stop()
        stats_mod.save_record(stats_mod.DEFAULT_STORE_PATH, rec)
        print(f"통계 수집 {rec['status']}: {args[1]} 조회수={rec.get('views')} "
              f"방문자={rec.get('visitors')} (수집 시각 {rec.get('collected_at')})")
        if rec["status"] != "ok":
            print(f"  사유: {rec.get('error', '')}")
            return 1
        return 0
    print(__doc__)
    return 2
