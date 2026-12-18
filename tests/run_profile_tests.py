"""블로그별 프로필 분리 + 큐 실행 테스트 (대개편 1단계).

실제 크롬은 띄우지 않는다.
- profiles.py: 블로그 4곳 프로필 경로/생성, 기존 chrome-profile
  마이그레이션(원본 유지, 대상 내용물 있으면 거부, 복사 실패 시 정리)
- session.execute_queue: 한 건 실패해도 계속 진행, done/failed/
  needs_login 분류, 프로필이 바뀌면 창을 닫고 새 프로필로 여는지

실행: python tests/run_profile_tests.py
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
from draft_program import profiles  # noqa: E402
from draft_program.blogs import BLOGS_INFO  # noqa: E402
from draft_program.browser_common import DraftAbort  # noqa: E402
from draft_program.package import BLOGS as PACKAGE_BLOGS  # noqa: E402
from draft_program.profiles import (  # noqa: E402
    BLOG_PROFILES, BLOGS, blog_login_site, ensure_profile,
    has_legacy_profile, has_profile_content, legacy_profile_dir,
    migrate_legacy_profile, profile_dir_for, profiles_root)
from draft_program.session import BrowserSession, is_login_failure  # noqa: E402

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


def check_aborts(name, fn):
    try:
        fn()
    except DraftAbort:
        check(name, True)
        return
    check(name, False)


root = Path(__file__).parent.parent

print("[블로그 순서/로그인 사이트]")
check("BLOGS 순서", BLOGS == ("buyi-canvas", "wondercode",
                             "nakchal", "body-revive"))
check("package.BLOGS와 순서 일치", tuple(PACKAGE_BLOGS) == BLOGS)
check("blogs.BLOGS_INFO와 순서 일치", tuple(BLOGS_INFO) == BLOGS)
check("부의캔버스 로그인 사이트/계정",
      blog_login_site("buyi-canvas") == "naver"
      and BLOG_PROFILES["buyi-canvas"].account == "kyoungh010"
      and BLOG_PROFILES["buyi-canvas"].name == "부의 캔버스")
check("원더코드 로그인 사이트/계정",
      blog_login_site("wondercode") == "naver"
      and BLOG_PROFILES["wondercode"].account == "adeepcloud")
check("낙찰해적단/바디리바이브는 티스토리",
      blog_login_site("nakchal") == "tistory"
      and blog_login_site("body-revive") == "tistory")
check_aborts("알 수 없는 블로그 거부", lambda: blog_login_site("unknown"))
check("비밀번호 저장 금지 명시", "비밀번호 저장 금지" in profiles.__doc__)

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp) / "exe-옆"
    base.mkdir()

    print("[프로필 경로/생성]")
    check("프로필 경로 형식",
          profile_dir_for(base, "buyi-canvas")
          == base / "profiles" / "buyi-canvas")
    check("경로 계산만으로 폴더 안 만듦",
          not (base / "profiles").exists())
    for blog in BLOGS:
        made = ensure_profile(base, blog)
        check(f"{blog} 프로필 생성", made.is_dir()
              and made == profile_dir_for(base, blog))
    check("ensure_profile 재호출 멱등",
          ensure_profile(base, "nakchal").is_dir())
    check("빈 프로필은 내용물 없음",
          not has_profile_content(base, "nakchal"))
    (profile_dir_for(base, "nakchal") / "Cookies").write_text("x")
    check("내용물 있는 프로필 감지", has_profile_content(base, "nakchal"))
    check_aborts("알 수 없는 블로그 프로필 거부",
                 lambda: ensure_profile(base, "unknown"))

    conflict_base = Path(tmp) / "conflict"
    (conflict_base / "profiles").mkdir(parents=True)
    (conflict_base / "profiles" / "wondercode").write_text("파일")
    check_aborts("프로필 자리에 파일 있으면 거부(지우지 않음)",
                 lambda: ensure_profile(conflict_base, "wondercode"))
    check("충돌 파일 그대로", (conflict_base / "profiles"
                             / "wondercode").is_file())

    print("[기존 프로필 마이그레이션]")
    check("기존 프로필 경로",
          legacy_profile_dir(base) == base / "chrome-profile")
    check("기존 프로필 없음 감지", not has_legacy_profile(base))
    check_aborts("기존 프로필 없으면 마이그레이션 거부",
                 lambda: migrate_legacy_profile(base, "wondercode"))
    legacy = legacy_profile_dir(base)
    legacy.mkdir()
    check("빈 기존 폴더는 이전 대상 아님", not has_legacy_profile(base))
    check_aborts("빈 기존 폴더 마이그레이션 거부",
                 lambda: migrate_legacy_profile(base, "wondercode"))

    (legacy / "Default").mkdir()
    (legacy / "Default" / "Cookies").write_text("login-session")
    (legacy / "Local State").write_text("{}")
    check("내용물 있는 기존 프로필 감지", has_legacy_profile(base))

    # 대상이 빈 폴더로 이미 있어도(ensure_profile 선행) 복사된다.
    ensure_profile(base, "buyi-canvas")
    target = migrate_legacy_profile(base, "buyi-canvas")
    check("마이그레이션 대상 경로",
          target == profile_dir_for(base, "buyi-canvas"))
    check("중첩 파일까지 복사",
          (target / "Default" / "Cookies").read_text() == "login-session"
          and (target / "Local State").is_file())
    check("원본 프로필 유지",
          (legacy / "Default" / "Cookies").is_file()
          and has_legacy_profile(base))

    # 원본이 남아 있어 다른 블로그로도 또 복사할 수 있다.
    target2 = migrate_legacy_profile(base, "wondercode")
    check("다른 블로그로 재복사 가능",
          (target2 / "Default" / "Cookies").is_file())

    check_aborts("대상에 내용물 있으면 덮어쓰기 거부",
                 lambda: migrate_legacy_profile(base, "buyi-canvas"))
    check("거부 후 대상 내용 그대로",
          (target / "Default" / "Cookies").read_text() == "login-session")
    check_aborts("알 수 없는 블로그 마이그레이션 거부",
                 lambda: migrate_legacy_profile(base, "unknown"))

    print("[마이그레이션 복사 실패 시 정리]")
    fail_base = Path(tmp) / "fail-base"
    fail_legacy = legacy_profile_dir(fail_base)
    (fail_legacy / "Default").mkdir(parents=True)
    (fail_legacy / "Default" / "Cookies").write_text("login-session")
    real_copytree = shutil.copytree

    def failing_copytree(src, dst, dirs_exist_ok=False):
        Path(dst, "partial.tmp").write_text("부분 복사")
        raise OSError("파일이 잠겨 있음")

    profiles.shutil.copytree = failing_copytree
    try:
        # 대상 폴더가 아직 없는 경우
        check_aborts("복사 실패 시 DraftAbort",
                     lambda: migrate_legacy_profile(fail_base, "body-revive"))
        check("부분 복사 대상 남지 않음",
              not profile_dir_for(fail_base, "body-revive").exists())
        # 대상이 빈 폴더로 있던 경우
        ensure_profile(fail_base, "body-revive")
        check_aborts("빈 대상에서도 복사 실패 시 DraftAbort",
                     lambda: migrate_legacy_profile(fail_base, "body-revive"))
        check("빈 대상은 빈 폴더로 복원",
              profile_dir_for(fail_base, "body-revive").is_dir()
              and not has_profile_content(fail_base, "body-revive"))
    finally:
        profiles.shutil.copytree = real_copytree
    leftovers = [p.name for p in profiles_root(fail_base).iterdir()
                 if "migrate" in p.name]
    check("임시 복사 폴더 정리됨", leftovers == [])
    check("실패해도 원본 유지",
          (fail_legacy / "Default" / "Cookies").is_file())
    check("실패 후 재시도 성공",
          (migrate_legacy_profile(fail_base, "body-revive")
           / "Default" / "Cookies").is_file())

print("[로그인 필요 판정]")
check("로그인 풀림", is_login_failure("로그인이 풀렸습니다"))
check("캡차", is_login_failure("캡차가 떴습니다"))
check("캡챠", is_login_failure("캡챠가 떴습니다 — 중단합니다"))
check("환경 차단", is_login_failure("이 환경에서는 로그인할 수 없어요"))
check("계정 불일치", is_login_failure("로그인 계정 불일치로 중단"))
check("다른 계정", is_login_failure("다른 계정으로 로그인돼 있을 수 있어 중단"))
check("인증", is_login_failure("추가 인증이 필요합니다"))
check("크롬 실행 실패는 로그인 아님",
      not is_login_failure("크롬을 열지 못했습니다: 잠금 — "
                           "[네이버 로그인]을 다시 누르세요"))
check("버튼 없음은 로그인 아님",
      not is_login_failure("임시저장 버튼을 찾지 못해 중단"))

# ------------------------------------------------------------ 큐 실행
# 샘플 원고를 임시 폴더로 복사해 쓴다 (썸네일/로그가 샘플을 오염시키지 않게).
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = Path(tmp)
    packages = {}
    for blog in BLOGS:
        dest = tmp_path / "packages" / blog
        shutil.copytree(root / "samples" / blog, dest,
                        ignore=shutil.ignore_patterns(
                            "_draft_logs", "thumb_final.png"))
        packages[blog] = str(dest)
    queue_base = tmp_path / "queue-base"
    queue_profiles = {blog: str(ensure_profile(queue_base, blog))
                      for blog in BLOGS}

    print("[큐: 실패해도 계속 + 상태 분류 (스텁 실행)]")
    session = BrowserSession(launcher=lambda profile: (_ for _ in ()).throw(
        AssertionError("스텁 큐에서는 브라우저를 열면 안 됨")))

    def stub_execute(root_arg, profile_arg):
        blog = Path(root_arg).name
        if blog == "wondercode":
            raise DraftAbort("캡챠가 떴습니다 — 중단합니다")
        if blog == "nakchal":
            print("✗ 중단: 임시저장 버튼을 찾지 못해 중단")
            return 1
        if blog == "body-revive":
            print("⚠ 저장 후 목록 검증을 확인하지 못했습니다.")
            return 0
        print("임시저장 완료")
        return 0

    session._execute_package = stub_execute
    seen = []
    results = session.execute_queue(
        [{"root": packages["buyi-canvas"],
          "profile": queue_profiles["buyi-canvas"], "blog": "buyi-canvas"},
         (packages["wondercode"], queue_profiles["wondercode"]),
         (packages["nakchal"], queue_profiles["nakchal"]),
         {"root": packages["body-revive"],
          "profile": queue_profiles["body-revive"]}],
        on_result=seen.append)
    check("큐 결과 4건 입력 순서 유지",
          [r["blog"] for r in results] == list(BLOGS)
          and [r["index"] for r in results] == [1, 2, 3, 4])
    check("큐 상태 분류 done/needs_login/failed/done",
          [r["status"] for r in results]
          == ["done", "needs_login", "failed", "done"])
    check("큐 제목 채워짐", all(r["title"] for r in results))
    check("needs_login 사유 기록", "캡챠" in results[1]["reason"])
    check("failed 사유는 runner 출력에서 추출",
          "임시저장 버튼" in results[2]["reason"])
    check("done 경고 분리 기록",
          results[3]["reason"] == "" and "검증" in results[3]["warning"])
    check("on_result 건별 호출", len(seen) == 4
          and seen[-1]["status"] == "done")
    check("빈 큐는 빈 결과", session.execute_queue([]) == [])

    def exploding_callback(_result):
        raise RuntimeError("진행 표시 오류")

    results_cb = session.execute_queue(
        [(packages["buyi-canvas"], queue_profiles["buyi-canvas"])],
        on_result=exploding_callback)
    check("콜백 예외가 큐를 멈추지 않음",
          results_cb[0]["status"] == "done")

    print("[큐: 잘못된 항목은 그 건만 실패]")
    empty_pkg = tmp_path / "empty-package"
    empty_pkg.mkdir()
    results_bad = session.execute_queue([
        "형식이 잘못된 항목",
        (str(tmp_path / "없는폴더"), queue_profiles["buyi-canvas"]),
        {"root": packages["buyi-canvas"],
         "profile": queue_profiles["wondercode"], "blog": "wondercode"},
        (str(empty_pkg), queue_profiles["nakchal"]),
        (packages["buyi-canvas"], queue_profiles["buyi-canvas"]),
    ])
    check("잘못된 항목들만 failed, 마지막은 done",
          [r["status"] for r in results_bad]
          == ["failed", "failed", "failed", "failed", "done"])
    check("블로그 불일치 사유 기록",
          "다릅니다" in results_bad[2]["reason"]
          and results_bad[2]["blog"] == "buyi-canvas")
    check("검증 실패 사유 기록", bool(results_bad[3]["reason"]))
    session.close()

    print("[큐: 프로필 전환 통합 (가짜 크롬)]")

    class FakeContext:
        def __init__(self, page):
            self.pages = [page]
            self.closed = False

        def new_page(self):
            page = FakePage()
            page.bring_to_front = lambda: None
            page.is_closed = lambda: False
            self.pages.append(page)
            return page

        def close(self):
            self.closed = True

    class FakePW:
        def stop(self):
            pass

    launches = []

    def launcher(profile):
        page = FakePage()
        page.bring_to_front = lambda: None
        page.is_closed = lambda: False
        ctx = FakeContext(page)
        launches.append((profile, ctx, page))
        return FakePW(), ctx, page

    session2 = BrowserSession(launcher=launcher)
    # 로그인 안 된 가짜 화면이라 두 건 다 로그인 필요로 중단돼야 하고,
    # 프로필이 바뀌므로 크롬을 닫고 새 프로필로 다시 열어야 한다.
    results2 = session2.execute_queue([
        {"root": packages["buyi-canvas"],
         "profile": queue_profiles["buyi-canvas"], "blog": "buyi-canvas"},
        {"root": packages["wondercode"],
         "profile": queue_profiles["wondercode"], "blog": "wondercode"},
        {"root": packages["wondercode"],
         "profile": queue_profiles["wondercode"], "blog": "wondercode"},
    ])
    check("프로필별 크롬 실행 (같은 프로필 연속은 재사용)",
          [p for p, _, _ in launches]
          == [queue_profiles["buyi-canvas"], queue_profiles["wondercode"]])
    check("프로필 전환 시 옛 크롬 창 유지 (로그인 안 풀림)",
          not launches[0][1].closed)
    check("로그인 안 된 건은 needs_login으로 계속 진행",
          [r["status"] for r in results2] == ["needs_login"] * 3)
    check("통합 큐 블로그/제목 기록",
          [r["blog"] for r in results2]
          == ["buyi-canvas", "wondercode", "wondercode"]
          and all(r["title"] for r in results2))
    session2.close()

print(f"\n프로필/큐 테스트 {passed}건 통과")
