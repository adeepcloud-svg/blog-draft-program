"""브라우저 세션 테스트 — 로그인 창과 임시저장이 같은 크롬을 쓰는지.

실제 크롬은 띄우지 않는다. launcher를 가짜로 주입해
- 로그인 후 임시저장이 같은 페이지에서 실행되는지
- 프로필이 바뀌면 새로 여는지
- 창이 닫힌 뒤에는 다시 여는지
를 확인한다.
실행: python tests/run_session_tests.py
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
time.sleep = lambda *_: None

from fake_page import FakePage  # noqa: E402
from draft_program.session import BrowserSession  # noqa: E402

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


class FakeContext:
    def __init__(self, page):
        self.pages = [page]
        self.closed = False

    def new_page(self):
        page = FakePage()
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


profile = tempfile.mkdtemp()
session = BrowserSession(launcher=launcher)

# 로그인 창 열기 -> 크롬 1회 실행, 로그인 URL로 이동
session.open_site(profile, "naver")
check("로그인: 크롬 1회 실행", len(launches) == 1)
check("로그인: 네이버 로그인 URL 열림",
      "nid.naver.com" in launches[0][2].goto_urls[-1])

# 로그인 버튼 반복 클릭 -> 새로고침(goto) 없이 창만 앞으로
# (비밀번호 입력 중 다시 누르면 입력이 지워지던 문제)
before = len(launches[0][2].goto_urls)
session.open_site(profile, "naver")
session.open_site(profile, "naver")
check("로그인 반복 클릭: 새로고침 없음",
      len(launches[0][2].goto_urls) == before)

# 드라이브 열기 -> 같은 크롬 재사용 (새 실행 없음)
session.open_site(profile, "drive")
check("드라이브: 같은 크롬 재사용", len(launches) == 1)

# 임시저장 실행 -> 같은 페이지에서 runner가 돈다.
# (원고 검증에서 중단되더라도 브라우저를 새로 열지 않아야 한다)
root = Path(__file__).parent.parent
code = session.execute_package(str(root / "samples" / "buyi-canvas"), profile)
check("임시저장: 같은 크롬 재사용 (재실행 없음)", len(launches) == 1)
check("임시저장: 로그인 페이지라 중단 코드 1 (새 창 안 뜸)", code == 1)

# 프로필 변경 -> 새 창을 열되 옛 창은 닫지 않는다
# (닫으면 로그인 유지 미체크 세션 쿠키가 사라져 로그인이 풀리던 버그)
profile2 = tempfile.mkdtemp()
session.open_site(profile2, "naver")
check("프로필 변경: 새로 실행", len(launches) == 2)
check("프로필 변경: 옛 크롬 창 유지 (로그인 안 풀림)",
      not launches[0][1].closed)
# 원래 프로필로 돌아오면 재실행 없이 기존 창 재사용
session.open_site(profile, "naver")
check("프로필 복귀: 기존 창 재사용 (재실행 없음)", len(launches) == 2)
session.open_site(profile2, "naver")
check("프로필 재전환: 기존 창 재사용", len(launches) == 2)

# 창이 죽은 뒤 -> 다시 연다
launches[1][1].pages = property(lambda self: (_ for _ in ()).throw(
    RuntimeError("closed")))
# FakeContext.pages를 깨뜨리는 대신 _alive 경로를 직접 확인:
session._ctx = None
session.open_site(profile2, "naver")
check("창 종료 후: 다시 실행", len(launches) == 3)

session.close()

# 창을 닫은 직후 클릭 -> TargetClosedError를 복구하고 새 창을 연다
closed_launches = []

def flaky_launcher(profile):
    page = FakePage()
    page.bring_to_front = lambda: None
    page.is_closed = lambda: False
    if not closed_launches:
        def dead_goto(url):
            raise RuntimeError(
                "Target page, context or browser has been closed")
        page.goto = dead_goto
    ctx = FakeContext(page)
    closed_launches.append((profile, ctx, page))
    return FakePW(), ctx, page

session2 = BrowserSession(launcher=flaky_launcher)
session2.open_site(profile, "naver")
check("닫힌 창 클릭: 새 크롬으로 복구", len(closed_launches) == 2)
check("닫힌 창 클릭: 로그인 URL 열림",
      "nid.naver.com" in closed_launches[1][2].goto_urls[-1])
session2.close()


# --- 계정 전환: 크롬 창만 닫고 다른 아이디로 다시 로그인 ---
# 2026-12-17 실사용: 부의 캔버스(kyoungh010) 작업 후 원더코드
# (adeepcloud)로 바꾸려는데 오류가 나고 프로그램 재시작으로만 됐다.
from draft_program.browser_common import DraftAbort  # noqa: E402


class ClosableContext(FakeContext):
    """사용자가 창을 닫는 상황 흉내: pages가 비고 close 이벤트 발생."""

    def __init__(self, page):
        super().__init__(page)
        self.handlers = {}
        self.close_calls = 0

    def on(self, event, handler):
        self.handlers[event] = handler

    def close(self):
        self.close_calls += 1
        self.closed = True

    def user_closes_window(self, page):
        page.is_closed = lambda: True
        self.pages = []
        if "close" in self.handlers:
            self.handlers["close"](self)


switch_launches = []


def switch_launcher(profile):
    page = FakePage()
    page.bring_to_front = lambda: None
    page.is_closed = lambda: False
    ctx = ClosableContext(page)
    switch_launches.append((profile, ctx, page))
    return FakePW(), ctx, page


session3 = BrowserSession(launcher=switch_launcher)
session3.open_site(profile, "naver")
# kyoungh010 로그인 후 네이버 메인에 있는 상태 흉내
switch_launches[0][2].url = "https://www.naver.com/"
# 작업 끝 -> 사용자가 크롬 창만 닫음 (프로그램은 계속 켜 둠)
switch_launches[0][1].user_closes_window(switch_launches[0][2])
session3.open_site(profile, "naver")
check("계정 전환: 창 닫은 뒤 새 크롬 실행 (재시작 불필요)",
      len(switch_launches) == 2)
check("계정 전환: 새 창에 네이버 로그인 화면 열림",
      "nid.naver.com" in switch_launches[1][2].goto_urls[-1])
check("계정 전환: 이미 닫힌 컨텍스트를 또 닫지 않음",
      switch_launches[0][1].close_calls == 0)

# 창을 닫은 뒤 ④ 임시저장을 바로 눌러도 새 창으로 복구된다
switch_launches[1][1].user_closes_window(switch_launches[1][2])
code = session3.execute_package(str(root / "samples" / "buyi-canvas"), profile)
check("창 닫은 뒤 임시저장: 새 크롬으로 복구", len(switch_launches) == 3)
check("창 닫은 뒤 임시저장: 로그인 전이라 중단 코드 1", code == 1)

# 작업 끝난 메인 화면에서 [네이버 로그인] 재클릭 -> 로그인 화면으로 이동
page3 = switch_launches[2][2]
page3.url = "https://www.naver.com/"
before = len(page3.goto_urls)
session3.open_site(profile, "naver")
check("메인 화면에서 로그인 재클릭: 로그인 화면으로 이동",
      len(page3.goto_urls) == before + 1
      and "nid.naver.com" in page3.goto_urls[-1])
# 에디터 화면에서는 잘못 눌러도 이동하지 않는다 (작성 중 글 보호)
page3.url = "https://blog.naver.com/bbanghoon2/postwrite"
before = len(page3.goto_urls)
session3.open_site(profile, "naver")
check("에디터 화면에서 로그인 재클릭: 이동 없음",
      len(page3.goto_urls) == before)
session3.close()

# 창 닫은 직후 프로필 잠금이 남아 첫 실행이 실패해도 재시도해 연다
lock_attempts = []


def lock_launcher(profile):
    lock_attempts.append(profile)
    if len(lock_attempts) < 3:
        raise DraftAbort(
            "크롬을 열지 못했습니다: Failed to create a ProcessSingleton "
            "for your profile directory")
    page = FakePage()
    page.bring_to_front = lambda: None
    page.is_closed = lambda: False
    return FakePW(), ClosableContext(page), page


session4 = BrowserSession(launcher=lock_launcher)
session4.open_site(profile, "naver")
check("프로필 잠금: 기다렸다 재시도해 로그인 창 열림",
      len(lock_attempts) == 3)
session4.close()

# 탭만 닫혀 new_page가 TargetClosedError를 내도 새 크롬으로 복구
dead_launches = []


def dead_new_page_launcher(profile):
    page = FakePage()
    page.bring_to_front = lambda: None
    page.is_closed = lambda: False
    ctx = ClosableContext(page)
    if not dead_launches:
        page.is_closed = lambda: True

        def dead_new_page():
            raise RuntimeError(
                "Target page, context or browser has been closed")
        ctx.new_page = dead_new_page
    dead_launches.append((profile, ctx, page))
    return FakePW(), ctx, page


session5 = BrowserSession(launcher=dead_new_page_launcher)
session5.open_site(profile, "naver")
check("닫힌 탭에서 new_page 실패: 새 크롬으로 복구",
      len(dead_launches) == 2)
session5.close()

print(f"\n세션 테스트 {passed}건 통과")
