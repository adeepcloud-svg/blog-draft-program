"""실행기 — 원고 패키지를 플랫폼별 모듈로 임시저장까지만 실행한다.

기본은 dry-run(계획 출력, 브라우저 안 열림). --execute는 사용자
노트북에서만. 발행/공개는 어떤 경로로도 하지 않는다.
하루치 실행(run_day)은 글 1편씩 순차, 중단 시 그 자리에서 멈춘다
(다음 글로 넘어가지 않음 — 중복·계정 사고 방지, SPEC 8·9절).
"""
from __future__ import annotations

from pathlib import Path

from .browser_common import DraftAbort, RunLog, open_chrome, profile_from_env
from .package import load_package
from .plan import PlanError, build_full_plan
from .thumbnail import make_thumbnail


def _dispatch(page, pkg, log: RunLog, with_clip: bool) -> dict:
    platform = pkg.blog_info.get("platform")
    if platform == "naver":
        from .naver_editor import save_naver_draft
        result = save_naver_draft(page, pkg, log)
        if with_clip and pkg.meta.get("clip"):
            from .clip import save_clip_draft
            try:
                result["clip"] = save_clip_draft(page, pkg, log)
            except DraftAbort as e:
                # 클립 실패가 블로그 글 임시저장을 되돌리지는 않는다 (SPEC 7절)
                result["clip"] = {"status": "aborted", "reason": str(e)}
                log.warn(f"클립 임시저장 중단 (블로그 글 결과는 유지): {e}")
        return result
    if platform == "tistory":
        from .tistory_editor import save_tistory_draft
        return save_tistory_draft(page, pkg, log)
    raise DraftAbort(f"알 수 없는 플랫폼: {platform}")


def run_package(root: str, execute_flag: bool = False,
                with_clip: bool = True, page=None) -> int:
    """page를 넘기면 그 크롬 탭에서 실행하고 브라우저를 닫지 않는다.
    (GUI 세션: 로그인 창에서 그대로 임시저장이 이어지는 흐름)"""
    pkg = load_package(root)
    try:
        plan = build_full_plan(pkg)
    except PlanError as e:
        print(f"✗ {e}")
        return 1
    if not execute_flag:
        print(plan.to_text())
        print("\n[dry-run] 브라우저를 열지 않았습니다. 실제 임시저장은 "
              "사용자 노트북에서 --execute 명시 시에만 합니다. 발행 없음.")
        return 0

    make_thumbnail(pkg)  # thumb_final.png (원본 유지)
    log = RunLog(Path(root) / "_draft_logs", f"{pkg.blog}:{pkg.title}")
    pw = ctx = None
    own_browser = page is None
    try:
        if own_browser:
            import os
            if os.environ.get("DRAFT_CHROME_PROFILE"):
                profile = profile_from_env()
            else:
                # 블로그별 계정 폴더 (처음 한 번 로그인해 둔 세션 재사용)
                from .profiles import ensure_profile
                profile = str(ensure_profile(Path.cwd(), pkg.blog))
            pw, ctx, page = open_chrome(profile)
        result = _dispatch(page, pkg, log, with_clip)
        log.data["result"] = result
        status = "done" if result.get("verified") else "done_unverified"
        data = log.finish(status)
        print(f"임시저장 완료: {pkg.title}")
        if not result.get("verified"):
            print("⚠ 저장 후 목록 검증을 확인하지 못했습니다. "
                  "임시저장 목록에서 직접 확인하세요 (성공으로 단정하지 않음).")
        for c in data["checklist"]:
            print(f"  □ {c}")
        print(f"로그: {data['log_file']}")
        print("발행은 하지 않았습니다. 확인 후 직접 발행하세요.")
        return 0
    except DraftAbort as e:
        data = log.finish("aborted", page=page, reason=str(e))
        print(f"✗ 중단: {e}")
        print(f"로그: {data['log_file']}")
        print("자동 재시도하지 않습니다. 임시저장 목록에서 중복을 확인한 뒤 "
              "수동으로 다시 실행하세요.")
        return 1
    finally:
        if own_browser:
            if ctx is not None:
                ctx.close()
            if pw is not None:
                pw.stop()


def run_doc_paste(blog: str, doc_url: str, execute_flag: bool = False,
                  title: str = "", category: str = "", topic: str = "",
                  tags: list[str] | None = None, doc_page=None,
                  naver_page=None, profile: str = "",
                  drive_profile: str = "") -> int:
    """Google Docs 복사-붙여넣기 모드 (네이버 블로그만).

    기본은 dry-run(계획 출력, 브라우저 안 열림). doc_page/naver_page를
    넘기면 그 크롬 탭들에서 실행하고 브라우저를 닫지 않는다
    (GUI 세션: 드라이브 프로필 창 + 블로그 프로필 창).
    프로필을 직접 열 때는 profile=네이버 계정 폴더,
    drive_profile=구글 계정 폴더 (생략하면 profile과 같은 폴더에서
    탭 2개로 진행 — 그 프로필에 구글·네이버 둘 다 로그인해 둔 경우).
    로그인은 사용자가 직접 한다. 발행은 하지 않는다.
    """
    from .blogs import BLOGS_INFO
    from .doc_paste import parse_doc_url, save_doc_paste_draft

    info = BLOGS_INFO.get(blog)
    if info is None or info.platform != "naver":
        print(f"✗ Doc 복사·붙여넣기 모드는 네이버 블로그만 가능합니다: "
              f"{blog!r} (buyi-canvas|wondercode)")
        return 2
    try:
        normalized_url = parse_doc_url(doc_url)
    except DraftAbort as e:
        print(f"✗ {e}")
        return 2
    if not execute_flag:
        print(f"[계획] {info.name}({blog}) ← Google Docs 복사·붙여넣기")
        print(f"  Doc: {normalized_url}")
        print(f"  제목: {title or '(Doc 문서 제목 사용)'}")
        print(f"  카테고리: {category or '(지정 안 함 — 직접 설정)'} / "
              f"주제: {topic or '(지정 안 함)'} / "
              f"태그: {', '.join(tags or []) or '(지정 안 함)'}")
        print("  1. Doc 열기 (로그인은 직접 해 둔 상태 사용)")
        print("  2. 전체 선택·복사 (본문 타이핑 없음)")
        print("  3. 네이버 글쓰기 → 제목 입력 → 본문 붙여넣기")
        print("  4. 번호 소제목 → 인용구(왼쪽 세로 바) 자동 변환 시도")
        print("  5. 카테고리·주제·태그 설정 (지정한 경우만) → 패널 닫기")
        print("  6. 임시저장만 클릭, 개수/목록으로 저장 확인")
        print("\n[dry-run] 브라우저를 열지 않았습니다. 실제 임시저장은 "
              "사용자 노트북에서 --execute 명시 시에만 합니다. 발행 없음.")
        return 0

    log = RunLog(Path.cwd() / "_draft_logs", f"doc-paste:{blog}")
    pw = None
    contexts = []
    own_browser = doc_page is None and naver_page is None
    try:
        if own_browser:
            from .browser_common import open_chrome_context, start_playwright
            if not profile:
                from .profiles import ensure_profile
                profile = str(ensure_profile(Path.cwd(), blog))
            drive_profile = drive_profile or profile
            pw = start_playwright()
            blog_ctx, naver_page = open_chrome_context(pw, profile)
            contexts.append(blog_ctx)
            if drive_profile == profile:
                doc_page = blog_ctx.new_page()
            else:
                drive_ctx, doc_page = open_chrome_context(pw, drive_profile)
                contexts.append(drive_ctx)
        result = save_doc_paste_draft(
            doc_page, naver_page, blog, normalized_url, log,
            title=title, category=category, topic=topic, tags=tags)
        log.data["result"] = result
        status = "done" if result.get("verified") else "done_unverified"
        data = log.finish(status)
        headings = result.get("headings") or {}
        print(f"임시저장 완료: {result['title']}")
        print(f"  붙여넣은 본문 약 {result['pasted_chars']}자 / "
              f"이미지 {result['image_count']}개 / 표 {result['table_count']}개")
        print(f"  소제목 {headings.get('found', 0)}개 중 "
              f"{len(headings.get('converted') or [])}개 변환, "
              f"{len(headings.get('failed') or [])}개 실패(원문 유지)")
        if not result.get("verified"):
            print("⚠ 저장 후 검증을 확인하지 못했습니다. "
                  "임시저장 목록에서 직접 확인하세요 (성공으로 단정하지 않음).")
        for c in data["checklist"]:
            print(f"  □ {c}")
        print(f"로그: {data['log_file']}")
        print("발행은 하지 않았습니다. 확인 후 직접 발행하세요.")
        return 0
    except DraftAbort as e:
        data = log.finish("aborted", page=naver_page, reason=str(e))
        print(f"✗ 중단: {e}")
        print(f"로그: {data['log_file']}")
        print("자동 재시도하지 않습니다. 임시저장 목록에서 중복을 확인한 뒤 "
              "수동으로 다시 실행하세요.")
        return 1
    finally:
        if own_browser:
            for ctx in contexts:
                try:
                    ctx.close()
                except Exception:
                    pass
            if pw is not None:
                pw.stop()


def run_day(parent: str, execute_flag: bool = False) -> int:
    """날짜 폴더 안 원고 패키지들을 순차 실행. 중단 시 전체 멈춤."""
    parent_path = Path(parent)
    packages = sorted(p for p in parent_path.iterdir()
                      if p.is_dir() and (p / "meta.yaml").is_file())
    if not packages:
        print(f"원고 패키지가 없습니다: {parent} (meta.yaml 있는 폴더 기준)")
        return 2
    print(f"하루치 {len(packages)}편: " + ", ".join(p.name for p in packages))
    for p in packages:
        print(f"\n=== {p.name} ===")
        code = run_package(str(p), execute_flag=execute_flag)
        if code != 0:
            print("중단 — 다음 글로 넘어가지 않습니다.")
            return code
    if execute_flag:
        print("\n전부 임시저장 완료. 발행·클립 공개는 직접 확인 후 누르세요.")
    else:
        print("\n[dry-run] 계획만 확인했습니다. 실제 임시저장은 --execute로.")
    return 0
