"""브라우저 세션 — 크롬 창 하나를 프로그램이 계속 붙잡고 재사용한다.

왜 필요한가 (2026-12-17 실사용 문제):
예전 흐름은 [네이버 로그인]이 별도 chrome.exe를 같은 프로필로 띄우고,
④ 임시저장은 Playwright가 같은 프로필로 크롬을 또 열려 했다.
- 로그인 창이 떠 있으면 프로필 잠금으로 ④가 실패하고,
- 창을 닫으면 로그인 상태가 안 남아(?) 새 로그인 창이 떴다.
그래서 로그인 버튼이든 임시저장이든 **같은 크롬 창(같은 세션)**에서
진행한다. 창을 닫을 필요가 없고, 로그인 후 그대로 ④를 누르면
그 창에서 임시저장이 이어진다.

Playwright sync API는 만든 스레드에서만 써야 하므로, 전용 스레드
하나가 브라우저를 소유하고 명령을 큐로 받아 순서대로 실행한다.

계정 전환 (2026-12-17 실사용): 네이버 계정이 2개(부의 캔버스
kyoungh010 / 원더코드 adeepcloud)라 한쪽 작업을 끝내고 다른 아이디로
로그인해야 한다. 사용자가 크롬 창을 닫으면 그걸 "계정 전환 신호"로
보고, 다음 [네이버 로그인] 클릭 때 프로그램 재시작 없이 새 크롬 창을
열어 로그인 화면을 띄운다. 닫힌 컨텍스트 참조·프로필 잠금이 남아
재로그인이 실패하던 문제를 여기서 막는다.

블로그별 프로필 + 큐 실행 (2026-12-17 대개편 1단계):
profiles.py가 블로그마다 전용 프로필 폴더(profiles/<blog>/)를 나눠
주면, execute_queue가 여러 원고를 각자 프로필로 순차 임시저장한다.
한 건이 실패해도 나머지는 계속 진행하고, 건별 결과(done/failed/
needs_login)를 리스트로 돌려준다. 발행 클릭 차단 등 기존 안전장치는
runner/에디터 경로를 그대로 타므로 변하지 않는다.

프로필별 창 동시 유지 (2026-12-17 실사용 버그):
예전에는 세션이 크롬 창 1개만 붙잡아, 원더코드 로그인을 열면
부의 캔버스 창을 프로그램이 닫았다. 네이버에서 "로그인 상태 유지"를
체크하지 않으면 세션 쿠키가 창 닫힘과 함께 사라져, 프로필 폴더가
분리돼 있어도 부의 캔버스 로그인이 바로 풀렸다. 그래서 프로필마다
창·컨텍스트·탭 상태를 따로 보관해 동시에 열어 두고, 다른 블로그
로그인/실행이 기존 창을 닫지 않게 한다.
"""
from __future__ import annotations

import contextlib
import queue
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from .browser_common import (DraftAbort, open_chrome_context,
                             start_playwright)
from .drive_import import LOGIN_LABELS, LOGIN_URLS


class BrowserSession:
    """프로필별 크롬 창 재사용 세션. launcher는 테스트용 주입 지점.

    launcher(profile_dir) -> (playwright, context, page) — 테스트 주입용.
    기본값(launcher=None)은 Playwright 인스턴스 하나를 공유해 프로필마다
    context만 따로 연다. 프로필마다 sync_playwright().start()를 다시
    부르면 "Sync API inside the asyncio loop" 오류로 두 번째 블로그
    로그인이 실패한다 (2026-12-17 실사용).
    """

    def __init__(self, launcher=None):
        self._launcher = launcher
        self._shared_pw = None
        self._queue: "queue.Queue" = queue.Queue()
        self._thread: threading.Thread | None = None
        # 아래 상태는 세션 스레드 안에서만 만진다.
        # 프로필 경로 -> {pw, ctx, pages, closed}. 다른 프로필을 열어도
        # 기존 프로필 창을 닫지 않는다 (로그인 세션 쿠키 소실 방지).
        self._browsers: dict[str, dict] = {}
        self._current_profile = ""

    # 기존 코드/테스트 호환용 현재 프로필 뷰
    @property
    def _profile(self):
        return self._current_profile

    @_profile.setter
    def _profile(self, value):
        self._current_profile = value or ""

    def _state(self, profile=None):
        return self._browsers.get(profile or self._current_profile)

    @property
    def _pw(self):
        st = self._state()
        return st.get("pw") if st else None

    @_pw.setter
    def _pw(self, value):
        st = self._state()
        if st is not None:
            st["pw"] = value

    @property
    def _ctx(self):
        st = self._state()
        return st.get("ctx") if st else None

    @_ctx.setter
    def _ctx(self, value):
        st = self._state()
        if st is not None:
            st["ctx"] = value

    @property
    def _ctx_closed(self):
        st = self._state()
        return bool(st and st.get("closed"))

    @_ctx_closed.setter
    def _ctx_closed(self, value):
        st = self._state()
        if st is not None:
            st["closed"] = bool(value)

    @property
    def _pages(self):
        st = self._state()
        return st.setdefault("pages", {}) if st else {}

    @_pages.setter
    def _pages(self, value):
        st = self._state()
        if st is not None:
            st["pages"] = value or {}

    # ------------------------------------------------------------ 공개 API
    def open_site(self, profile: str, site: str) -> str:
        """로그인/드라이브 창을 세션 크롬의 탭으로 연다. 창은 열어 둔다."""
        if site not in LOGIN_URLS:
            raise DraftAbort(f"알 수 없는 로그인 대상: {site}")
        return self._submit(lambda: self._open_site(profile, site))

    def execute_package(self, root: str, profile: str) -> int:
        """임시저장을 세션 크롬에서 실행한다 (창을 닫지 않는다)."""
        return self._submit(lambda: self._execute_package(root, profile))

    def execute_doc_paste(self, doc_url: str, blog: str,
                          drive_profile: str, blog_profile: str,
                          title: str = "", category: str = "",
                          topic: str = "",
                          tags: list[str] | None = None) -> int:
        """Google Docs 복사·붙여넣기 임시저장 (창을 닫지 않는다).

        드라이브 프로필 창에서 Doc을 복사하고 블로그 프로필 창에
        붙여넣는다. 두 창을 동시에 열어 둔 채 쓰므로 구글/네이버
        로그인 세션이 서로를 풀지 않는다. 로그인은 사용자가 직접
        해 둔 상태를 쓰며 비밀번호는 받지 않는다. 발행 없음.
        """
        return self._submit(lambda: self._execute_doc_paste(
            doc_url, blog, drive_profile, blog_profile,
            title, category, topic, tags))

    def execute_queue(self, items, on_result=None) -> list[dict]:
        """여러 원고를 각자 프로필로 순차 임시저장한다.

        items 형식 (둘 다 가능, 섞어도 됨):
          - dict: {"root": 원고폴더, "profile": 프로필폴더,
                   "blog": 블로그키(선택 — 원고 meta와 다르면 그 건만
                   실패로 처리해 프로필 오배정을 막는다)}
            root 대신 folder/path, profile 대신 profile_dir 별칭도 받는다.
          - 튜플/리스트: (root, profile) 또는 (root, profile, blog)

        profile은 profiles.ensure_profile(base, blog) 경로를 넘기는
        것을 권장한다. 프로필마다 창을 따로 열어 둔 채 재사용하므로, 프로필이 바뀌어도
        기존 블로그 창을 닫지 않는다 (로그인 세션 유지).

        전체 큐가 세션 스레드의 한 작업으로 실행되므로 중간에 다른
        세션 명령이 끼어들지 않는다. 한 건이 실패(DraftAbort 등)해도
        나머지는 계속 진행한다. 원고 검증 실패 건은 브라우저를 열지
        않고 바로 failed로 기록한다 (프로필 전환도 일어나지 않음).

        반환: 입력 순서와 같은 결과 dict 리스트. 각 항목:
          {"index": 1부터, "root": str, "profile": str,
           "blog": 원고 meta의 블로그키(모르면 ""), "title": 제목(모르면 ""),
           "status": "done" | "failed" | "needs_login",
           "reason": 실패/로그인 필요 사유 (done이면 ""),
           "warning": done이지만 확인할 경고 (예: 저장 검증 미확인),
           "code": runner 종료 코드 (0=완료, 그 외 실패)}
        needs_login은 사유에 로그인/캡차/인증/환경 차단/계정 불일치
        등이 들어간 경우다 — 사용자가 해당 프로필 창에서 직접
        로그인한 뒤 그 건만 다시 실행하면 된다. 비밀번호는 받지 않는다.

        on_result(result_dict)를 주면 건이 끝날 때마다 세션 스레드에서
        호출한다 (진행 표시용). Tk 위젯을 직접 만지면 안 되고,
        GUI 큐에 넣어 메인 스레드에서 처리해야 한다. 콜백이 예외를
        던져도 큐는 계속 진행한다.
        """
        if isinstance(items, (str, bytes)) or items is None:
            raise DraftAbort(
                "execute_queue items는 (root, profile) 튜플이나 "
                "{'root': ..., 'profile': ...} dict의 리스트여야 합니다.")
        normalized = [_normalize_queue_item(item) for item in items]
        return self._submit(
            lambda: self._execute_queue(normalized, on_result))

    def close(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            return
        try:
            self._submit(lambda: self._shutdown(), timeout=15)
        except Exception:
            pass

    # ------------------------------------------------------------ 스레드
    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(
                target=self._loop, name="browser-session", daemon=True)
            self._thread.start()

    def _submit(self, fn, timeout=None):
        self._ensure_thread()
        box: dict = {}
        done = threading.Event()
        self._queue.put((fn, box, done))
        if not done.wait(timeout):
            raise DraftAbort("브라우저 세션 응답이 없습니다 — 프로그램을 "
                             "다시 켜서 시도하세요.")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _loop(self) -> None:
        while True:
            fn, box, done = self._queue.get()
            try:
                box["value"] = fn()
            except BaseException as e:  # GUI로 그대로 전달
                box["error"] = e
            finally:
                done.set()

    # ------------------------------------------------------------ 세션 내부
    def _alive(self, profile=None) -> bool:
        # 사용자가 크롬 창을 닫으면 컨텍스트는 죽지만 ctx.pages 접근은
        # 예외 없이 빈 목록을 돌려준다. close 플래그와 페이지 존재를 함께 본다.
        st = self._state(profile)
        if not st or st.get("ctx") is None or st.get("closed"):
            return False
        try:
            pages = st["ctx"].pages
        except Exception:
            return False
        return bool(pages)

    def _shutdown(self, profile=None) -> None:
        """지정 프로필 창만 닫는다. profile=None이면 전부 (프로그램 종료)."""
        profiles = [profile] if profile else list(self._browsers)
        for prof in profiles:
            st = self._browsers.pop(prof, None)
            if not st:
                continue
            if st.get("ctx") is not None and not st.get("closed"):
                try:
                    st["ctx"].close()
                except Exception:
                    pass
            try:
                if st.get("pw") is not None:
                    st["pw"].stop()
            except Exception:
                pass
        if profile is None:
            self._current_profile = ""
            if self._shared_pw is not None:
                try:
                    self._shared_pw.stop()
                except Exception:
                    pass
                self._shared_pw = None

    def _ensure_browser(self, profile: str):
        profile = str(Path(profile).expanduser())
        Path(profile).mkdir(parents=True, exist_ok=True)
        self._current_profile = profile
        if self._alive(profile):
            return self._browsers[profile]["ctx"]
        # 이 프로필 창만 정리한다. 다른 블로그 창은 열어 둔 채 둔다 —
        # 닫으면 로그인 유지 미체크 세션 쿠키가 사라져 로그인이 풀린다.
        if profile in self._browsers:
            self._shutdown(profile)
            self._current_profile = profile
        last_error = None
        for attempt in range(6):
            try:
                pw, ctx, page = self._launch(profile)
                break
            except DraftAbort as e:
                last_error = e
                if not _is_launch_lock_error(e) or attempt == 5:
                    raise
                time.sleep(0.7)
            except Exception as e:
                last_error = e
                if not _is_launch_lock_error(e) or attempt == 5:
                    raise DraftAbort(
                        f"크롬을 열지 못했습니다: {e} — 예전 방식으로 따로 연 "
                        "크롬 창이 같은 프로필을 쓰고 있으면 그 창만 한 번 "
                        "닫고 다시 누르세요.") from e
                time.sleep(0.7)
        else:  # pragma: no cover
            raise DraftAbort(f"크롬을 열지 못했습니다: {last_error}")
        state = {"pw": pw, "ctx": ctx, "pages": {"main": page},
                 "closed": False}
        self._browsers[profile] = state
        self._current_profile = profile
        try:
            ctx.on("close",
                   lambda *_, st=state: st.__setitem__("closed", True))
        except Exception:
            pass
        return ctx

    def _launch(self, profile: str):
        """프로필 창 열기. 기본 경로는 공유 Playwright 인스턴스를 쓴다.

        반환 (pw, ctx, page). 공유 인스턴스를 쓸 때 pw는 None이다 —
        프로필 창을 닫을 때 공유 인스턴스를 멈추면 다른 블로그 창까지
        죽으므로, 종료는 _shutdown(전체)에서만 한다.
        """
        if self._launcher is not None:
            return self._launcher(profile)
        if self._shared_pw is None:
            self._shared_pw = start_playwright()
        try:
            ctx, page = open_chrome_context(self._shared_pw, profile)
        except Exception:
            # 공유 인스턴스가 죽었으면 버려서 다음 시도에서 새로 시작한다.
            # (다른 프로필 창이 살아 있으면 그 창은 이미 열린 상태라
            # 인스턴스 교체와 무관하게 유지된다.)
            if not any(self._alive(p) for p in list(self._browsers)):
                try:
                    self._shared_pw.stop()
                except Exception:
                    pass
                self._shared_pw = None
            raise
        return None, ctx, page

    def _page_for(self, profile: str, site: str):
        profile = str(Path(profile).expanduser())
        for attempt in range(2):
            ctx = self._ensure_browser(profile)
            pages = self._browsers[profile]["pages"]
            page = pages.get(site)
            if page is None or _page_closed(page):
                page = pages.get("main")
                if page is None or _page_closed(page):
                    try:
                        page = ctx.new_page()
                    except Exception as e:
                        if _is_closed_error(e) and attempt == 0:
                            self._forget_dead_browser(profile)
                            continue
                        raise
                pages[site] = page
                pages["main"] = page
            return page
        raise DraftAbort("크롬 창을 다시 열지 못했습니다 — "
                         "해당 블로그 로그인 버튼을 한 번 다시 눌러주세요.")

    def _open_site(self, profile: str, site: str) -> str:
        # 로그인 화면에서 비밀번호 입력 중 [네이버 로그인]을 다시 누르면
        # 같은 로그인 URL을 새로 불러와 입력하던 내용이 지워졌다
        # (2026-12-17 실사용). 그래서 로그인/인증 화면이거나 에디터
        # 화면일 때만 goto하지 않고 창을 앞으로 가져온다.
        # 반대로 작업을 끝내고 네이버 메인/블로그 홈에 있는 상태에서
        # 다시 누르면 로그인 화면으로 이동해야 다른 아이디로 바꿀 수
        # 있다. 창을 닫은 뒤 누른 경우도 새 창에서 로그인 화면이 뜬다.
        for attempt in range(2):
            page = self._page_for(profile, site)
            try:
                if not _should_keep_page(page, site):
                    page.goto(LOGIN_URLS[site])
                break
            except Exception as e:
                if not _is_closed_error(e):
                    raise DraftAbort(
                        f"{LOGIN_LABELS[site]} 창을 열지 못했습니다: {e}") from e
                # 사용자가 창/탭을 닫은 직후 클릭하면 Playwright가
                # TargetClosedError를 낸다. 죽은 참조를 버리고 한 번만
                # 새 창을 열어 복구한다 (traceback을 사용자에게 보여주지 않음).
                self._forget_dead_browser(profile)
                if attempt == 1:
                    raise DraftAbort(
                        f"{LOGIN_LABELS[site]} 창이 닫혀 있어 다시 열지 "
                        "못했습니다. 크롬 창을 모두 닫은 뒤 버튼을 한 번만 "
                        "다시 눌러주세요.") from e
        try:
            page.bring_to_front()
        except Exception:
            pass
        return LOGIN_LABELS[site]

    def _forget_dead_browser(self, profile=None) -> None:
        # 해당 프로필만 정리한다 (다른 블로그 창은 유지).
        self._shutdown(profile or self._current_profile)

    def _execute_package(self, root: str, profile: str) -> int:
        from .package import load_package
        from .runner import run_package
        pkg = load_package(root)
        platform = pkg.blog_info.get("platform")
        site = "naver" if platform == "naver" else "tistory"
        page = self._page_for(profile, site)
        try:
            page.bring_to_front()
        except Exception:
            pass
        # page를 넘기면 runner가 브라우저를 새로 열거나 닫지 않는다.
        return run_package(root, execute_flag=True, page=page)

    def _execute_doc_paste(self, doc_url, blog, drive_profile,
                           blog_profile, title, category, topic,
                           tags) -> int:
        from .runner import run_doc_paste
        doc_page = self._page_for(drive_profile, "drive")
        naver_page = self._page_for(blog_profile, "naver")
        return run_doc_paste(
            blog, doc_url, execute_flag=True, title=title,
            category=category, topic=topic, tags=tags,
            doc_page=doc_page, naver_page=naver_page)

    # ------------------------------------------------------------ 큐 실행
    def _execute_queue(self, items: list[dict], on_result=None) -> list[dict]:
        results: list[dict] = []
        total = len(items)
        for index, item in enumerate(items, start=1):
            result = self._execute_queue_item(index, total, item)
            results.append(result)
            if on_result is not None:
                try:
                    on_result(result)
                except Exception:
                    # 진행 표시 실패가 임시저장 큐를 멈추면 안 된다.
                    pass
        if total:
            counts = {status: sum(1 for r in results
                                   if r["status"] == status)
                      for status in ("done", "needs_login", "failed")}
            print(f"\n큐 완료: 완료 {counts['done']}건 / "
                  f"로그인 필요 {counts['needs_login']}건 / "
                  f"실패 {counts['failed']}건 (총 {total}건)")
            if counts["needs_login"]:
                print("로그인 필요 건은 해당 블로그 프로필 창에서 직접 "
                      "로그인한 뒤 그 건만 다시 실행하세요. "
                      "재실행 전 임시저장 목록에서 중복을 확인하세요.")
        return results

    def _execute_queue_item(self, index: int, total: int,
                            item: dict) -> dict:
        result = {"index": index, "root": item["root"],
                  "profile": item["profile"], "blog": "", "title": "",
                  "status": "failed", "reason": "", "warning": "",
                  "code": 1}
        print(f"\n=== 큐 {index}/{total}: {item['root'] or '(폴더 없음)'} ===")
        if item["error"]:
            result["reason"] = item["error"]
            print(f"✗ {result['reason']}")
            return result
        if not item["profile"]:
            result["reason"] = ("프로필 폴더가 지정되지 않았습니다 — "
                                "profiles.ensure_profile 경로를 넘기세요.")
            print(f"✗ {result['reason']}")
            return result

        # 원고 검증은 브라우저를 열기 전에 끝낸다. 검증 실패 건 때문에
        # 창을 닫고 프로필을 전환하는 일이 없어야 한다.
        try:
            from .package import load_package
            from .plan import PlanError, build_full_plan
            pkg = load_package(item["root"])
            result["blog"] = pkg.blog
            result["title"] = pkg.title or pkg.raw_title
            if item["blog"] and pkg.blog and item["blog"] != pkg.blog:
                result["reason"] = (
                    f"큐 항목 블로그({item['blog']})와 원고 블로그"
                    f"({pkg.blog})가 다릅니다 — 다른 블로그 프로필에 "
                    "저장되는 사고 방지를 위해 이 건은 실행하지 않습니다.")
                print(f"✗ {result['reason']}")
                return result
            try:
                # 계획 생성은 부수효과가 없고, runner가 다시 만들며
                # 정리 안내를 출력하므로 여기서는 출력을 버린다.
                with contextlib.redirect_stdout(_NullWriter()):
                    build_full_plan(pkg)
            except PlanError as e:
                result["reason"] = str(e)
                print(f"✗ {result['reason']}")
                return result
        except Exception as e:
            result["reason"] = f"원고를 읽지 못했습니다: {e}"
            print(f"✗ {result['reason']}")
            return result

        # runner는 DraftAbort를 잡아 "✗ 중단: 사유"를 출력하고 코드 1을
        # 반환하므로, 사유를 건별 결과에 담으려면 출력을 함께 받아야
        # 한다. Tee로 원래 출력(GUI 로그)에도 실시간으로 흘려보낸다.
        tee = _TeeWriter(sys.stdout)
        try:
            with contextlib.redirect_stdout(tee), \
                    contextlib.redirect_stderr(tee):
                code = self._execute_package(item["root"], item["profile"])
        except Exception as e:
            # _page_for/_ensure_browser의 DraftAbort 등. 한 건 실패로
            # 큐 전체를 멈추지 않는다 (KeyboardInterrupt 등은 제외).
            result["reason"] = str(e) or repr(e)
            result["status"] = ("needs_login" if is_login_failure(result["reason"])
                                else "failed")
            print(f"✗ {result['reason']}")
            return result
        result["code"] = code
        if code == 0:
            result["status"] = "done"
            result["warning"] = _extract_warning(tee.text())
        else:
            result["reason"] = (_extract_abort_reason(tee.text())
                                or f"임시저장이 중단됐습니다 (코드 {code}) — "
                                   "위 로그와 원고 폴더의 _draft_logs를 "
                                   "확인하세요.")
            result["status"] = ("needs_login"
                                if is_login_failure(result["reason"])
                                else "failed")
        return result


def _page_closed(page) -> bool:
    try:
        return bool(page.is_closed())
    except Exception:
        return False


# 로그인/인증 화면 호스트 — 여기서 버튼을 다시 눌러도 새로고침하지
# 않는다 (비밀번호 입력이 지워지는 문제 방지).
_LOGIN_HOSTS = {
    "naver": ("nid.naver.com",),
    "tistory": ("accounts.kakao.com", "kauth.kakao.com"),
    "drive": ("accounts.google.com",),
}

# 작업 중 화면 — 로그인 버튼을 잘못 눌러도 이동하지 않는다
# (작성 중 글이 날아가는 사고 방지).
_EDITOR_MARKERS = ("postwrite", "smarteditor", "/manage/newpost",
                   "/manage/post", "docs.google.com/document",
                   "docs.google.com/spreadsheets")


def _should_keep_page(page, site: str) -> bool:
    """로그인 화면/에디터 화면이면 True (goto 없이 창만 앞으로)."""
    url = str(getattr(page, "url", "") or "")
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    if any(host == h or host.endswith("." + h)
           for h in _LOGIN_HOSTS.get(site, ())):
        return True
    lowered = url.lower()
    return any(marker in lowered for marker in _EDITOR_MARKERS)


def _is_closed_error(exc: BaseException) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return ("targetclosed" in text or "target page" in text
            or "context or browser has been closed" in text
            or "browser has been closed" in text
            or "page has been closed" in text)


def _is_launch_lock_error(exc: BaseException) -> bool:
    """창을 닫은 직후 프로필 잠금이 안 풀려 실행이 실패하는 경우인지."""
    text = f"{type(exc).__name__}: {exc}".lower()
    if "크롬 프로필 폴더가 없습니다" in text or "playwright가 없습니다" in text:
        return False
    return any(marker in text for marker in (
        "singleton", "profile", "in use", "locked", "lock",
        "failed to launch", "launch_persistent_context",
        "크롬을 열지 못했습니다", "targetclosed", "browser has been closed"))


# ------------------------------------------------------------ 큐 보조

def _normalize_queue_item(item) -> dict:
    """큐 항목 1건을 {root, profile, blog, error}로 정규화한다.

    형식이 잘못된 항목은 예외 대신 error를 담아, 그 건만 failed로
    기록되고 나머지 큐는 계속 진행하게 한다.
    """
    normalized = {"root": "", "profile": "", "blog": "", "error": ""}
    if isinstance(item, dict):
        root = item.get("root", item.get("folder", item.get("path", "")))
        profile = item.get("profile", item.get("profile_dir", ""))
        blog = item.get("blog", "")
    elif isinstance(item, (tuple, list)) and len(item) in (2, 3):
        root, profile = item[0], item[1]
        blog = item[2] if len(item) == 3 else ""
    else:
        normalized["error"] = (
            f"큐 항목 형식이 잘못됐습니다: {item!r} — (root, profile) "
            "튜플이나 {'root': ..., 'profile': ...} dict여야 합니다.")
        return normalized
    normalized["root"] = str(root or "")
    normalized["profile"] = str(profile or "")
    normalized["blog"] = str(blog or "")
    if not normalized["root"]:
        normalized["error"] = "큐 항목에 원고 폴더(root)가 없습니다."
    return normalized


# 로그인/인증 문제로 보는 사유 문구. 사용자가 해당 프로필 창에서
# 직접 로그인/인증을 마친 뒤 그 건만 다시 실행하면 되는 경우다.
_LOGIN_FAILURE_MARKERS = (
    "로그인", "캡챠", "캡차", "captcha", "보안문자", "자동입력 방지",
    "인증", "본인 확인", "2단계", "환경 차단", "이 환경에서는",
    "계정 불일치", "다른 계정", "계정이 다", "권한이 없", "접근 권한",
    "내 블로그가 아닙니다", "블로그 주인이 아닙니다",
)

# 안내 문구에 "로그인"이 섞여 있어도 로그인 문제가 아닌 실패.
# (크롬 실행/프로필 잠금 실패는 창을 닫는 등 다른 조치가 필요하다.)
_NON_LOGIN_FAILURE_MARKERS = (
    "크롬을 열지 못했습니다", "크롬 프로필 폴더가 없습니다",
    "playwright가 없습니다", "브라우저 세션 응답이 없습니다",
)


def is_login_failure(reason: str) -> bool:
    """실패 사유가 로그인/캡차/인증/계정 문제인지 판정한다.

    execute_queue의 needs_login 판정 기준이며, 단건 실행 결과를
    GUI에서 분류할 때도 재사용할 수 있다.
    """
    text = str(reason or "").lower()
    if any(marker in text for marker in _NON_LOGIN_FAILURE_MARKERS):
        return False
    return any(marker in text for marker in _LOGIN_FAILURE_MARKERS)


def _extract_abort_reason(output: str) -> str:
    """runner 출력에서 마지막 '✗ 중단: 사유' (또는 '✗ 사유')를 뽑는다."""
    reason = ""
    for line in (output or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("✗ 중단:"):
            reason = stripped[len("✗ 중단:"):].strip()
        elif stripped.startswith("✗ "):
            reason = stripped[2:].strip()
    return reason


def _extract_warning(output: str) -> str:
    """완료됐지만 확인할 경고(⚠ ...)가 있으면 마지막 것을 뽑는다."""
    warning = ""
    for line in (output or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("⚠"):
            warning = stripped.lstrip("⚠").strip()
    return warning


class _NullWriter:
    """출력 버리기용 (계획 사전 검증의 중복 안내 억제)."""

    def write(self, text):
        return len(text or "")

    def flush(self):
        pass


class _TeeWriter:
    """원래 출력으로 흘려보내면서 사유 추출용으로 복사본을 모은다.

    redirect_stdout은 프로세스 전역이라 큐 실행 중 다른 스레드의
    출력이 복사본에 섞일 수 있지만, 원래 출력으로는 그대로 나가고
    사유 추출은 마지막 '✗ 중단:' 줄만 보므로 영향이 작다.
    """

    def __init__(self, target):
        self._target = target
        self._chunks: list[str] = []

    def write(self, text):
        text = str(text or "")
        self._chunks.append(text)
        try:
            self._target.write(text)
        except Exception:
            pass
        return len(text)

    def flush(self):
        try:
            self._target.flush()
        except Exception:
            pass

    def text(self) -> str:
        return "".join(self._chunks)
