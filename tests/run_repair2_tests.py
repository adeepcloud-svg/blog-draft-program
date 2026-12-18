"""v2.0.2 회귀 테스트: 다중 프로필 로그인/큐 새로고침 경량화/선택 유지.

실사용 버그 (2026-12-17):
1. 부의 캔버스 로그인 후 원더코드 로그인이
   "Playwright Sync API inside the asyncio loop"로 실패
   -> 프로필마다 sync_playwright().start()를 부른 게 원인.
      인스턴스 하나를 공유해야 한다.
2. 큐 자동 새로고침(1분 전체 스캔+경고 500줄)이 램 4GB에서 렉
   -> 5분 변경 감지 + 바뀔 때만 스캔 + 경고 중복 억제.
3. 새로고침이 큐 선택을 지워 검증이 이전 원고를 대상으로 감
   -> 선택 유지 + 검증 시 선택 원고로 동기화.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import draft_program.session as session_mod  # noqa: E402
from draft_program.draft_queue import sync_fingerprint  # noqa: E402
from draft_program.session import BrowserSession  # noqa: E402

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


class FakePage:
    url = "about:blank"

    def is_closed(self):
        return False

    def goto(self, url):
        self.url = url

    def bring_to_front(self):
        pass


class FakeCtx:
    def __init__(self):
        self.pages = [FakePage()]
        self.closed = False

    def on(self, event, cb):
        pass

    def new_page(self):
        page = FakePage()
        self.pages.append(page)
        return page

    def close(self):
        self.closed = True
        self.pages = []


class FakePW:
    def __init__(self):
        self.stopped = 0

    def stop(self):
        self.stopped += 1


starts = []
contexts = {}


def fake_start():
    pw = FakePW()
    starts.append(pw)
    return pw


def fake_open_context(pw, profile):
    ctx = FakeCtx()
    contexts[profile] = ctx
    return ctx, ctx.pages[0]


orig_start = session_mod.start_playwright
orig_open = session_mod.open_chrome_context
session_mod.start_playwright = fake_start
session_mod.open_chrome_context = fake_open_context
try:
    with tempfile.TemporaryDirectory() as tmp:
        p1 = str(Path(tmp) / "buyi-canvas")
        p2 = str(Path(tmp) / "wondercode")
        session = BrowserSession()  # 기본 경로 = 공유 인스턴스
        session.open_site(p1, "naver")
        session.open_site(p2, "naver")  # 두 번째 블로그 로그인
        check("프로필 2개 열어도 Playwright 시작은 1번", len(starts) == 1)
        check("두 프로필 창 동시 유지",
              not contexts[p1].closed and not contexts[p2].closed)
        # 한 프로필만 닫아도 다른 창과 공유 인스턴스는 유지
        session._submit(lambda: session._shutdown(p1))
        check("한 프로필 종료 시 다른 창 유지", not contexts[p2].closed)
        check("한 프로필 종료 시 공유 인스턴스 안 멈춤",
              starts[0].stopped == 0)
        session.close()
        check("전체 종료 시 공유 인스턴스 1번만 멈춤",
              starts[0].stopped == 1)
finally:
    session_mod.start_playwright = orig_start
    session_mod.open_chrome_context = orig_open

with tempfile.TemporaryDirectory() as tmp:
    sync = Path(tmp) / "sync"
    (sync / "원고1").mkdir(parents=True)
    doc = sync / "원고1" / "원고.docx"
    doc.write_bytes(b"hello")
    fp1 = sync_fingerprint(sync)
    check("지문 생성", bool(fp1))
    check("변경 없으면 지문 동일", sync_fingerprint(sync) == fp1)
    doc.write_bytes(b"hello world!")
    check("파일 바뀌면 지문 변경", sync_fingerprint(sync) != fp1)
    check("없는 폴더는 빈 지문", sync_fingerprint(Path(tmp) / "없음") == "")

gui_src = (Path(__file__).parent.parent / "draft_program" / "gui.py") \
    .read_text(encoding="utf-8")
check("자동 새로고침 5분 주기", "root.after(300000, _watch_sync)" in gui_src)
check("자동 새로고침 변경 감지 게이트", "sync_fingerprint" in gui_src)
check("경고 중복 억제", "seen_warnings" in gui_src)
check("새로고침 후 선택 유지", "selected_root" in gui_src
      and "queue_box.selection_set(idx)" in gui_src)
check("검증 시 선택 원고 동기화", "큐에서 고른 원고가 있으면" in gui_src)
check("로그 최근 것만 유지", "lines > 2000" in gui_src)

print(f"전부 통과 ({passed}건)")
