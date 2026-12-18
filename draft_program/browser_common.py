"""브라우저 공통 안전 장치 — 모든 에디터/클립/통계 모듈이 공유한다.

절대 규칙 (SPEC 5·7·8·9절):
- 발행/공개 버튼은 누르지 않는다. click 계열 헬퍼가 금지 문구를 거부한다.
- 비밀번호를 받지 않는다. 사용자가 로그인해 둔 크롬 프로필만 쓴다.
- 중단 조건(캡챠·계정 불일치·복원 팝업·장수 불일치 등)에서는 그 자리에서
  멈추고 스크린샷+사유를 남긴다. 자동 재시도 없음.
- 창 1개·탭 1개, 입력 사이 사람 간격.

에디터 모듈이 쓰는 Page API 표면 (오프라인 가짜 페이지 테스트와 동일):
  page.goto(url), page.inner_text("body"), page.url,
  page.locator(sel) -> .first/.count()/.click()/.fill(v)/.type(v)/.press(k)/
                       .is_visible()/.inner_text()/.get_attribute(n)/
                       .set_input_files(path)/.nth(i)
  page.get_by_text(t, exact=True), page.get_by_placeholder(t)
  page.keyboard.press(k), page.keyboard.type(t)
  page.expect_file_chooser() 컨텍스트 -> .value.set_files(path)
  page.evaluate(js, arg), page.screenshot(path=...), page.wait_for_timeout(ms)
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

PACE_SECONDS = 0.8

# 이 문구의 버튼은 어떤 경우에도 누르지 않는다 (발행/공개 경계).
FORBIDDEN_CLICK_TEXTS = {
    "발행", "공개", "게시", "게시하기", "공개하기", "발행하기",
    "완료", "등록", "올리기", "업로드", "공개 업로드", "publish",
}
# 임시저장 계열만 허용되는 저장 문구
SAVE_DRAFT_TEXTS = {"임시저장", "임시 저장", "저장", "임시저장하기"}

CAPTCHA_TEXTS = ["자동입력 방지", "보안문자", "캡챠", "captcha"]
LOGIN_TEXTS = ["로그인이 필요합니다", "로그인 후 이용해", "NAVER 로그인"]
BROKEN_IMAGE_TEXT = "존재하지 않는 이미지입니다"


class DraftAbort(Exception):
    """중단 규칙에 걸렸을 때. 재시도는 사용자 확인 후 수동으로만."""


def pace(seconds: float = PACE_SECONDS) -> None:
    time.sleep(seconds)


def assert_click_allowed(text: str) -> None:
    """발행/공개 계열 클릭을 코드 차원에서 거부한다."""
    t = (text or "").strip()
    if t in FORBIDDEN_CLICK_TEXTS or t.lower() in FORBIDDEN_CLICK_TEXTS:
        raise DraftAbort(
            f"금지된 버튼 클릭 시도 차단: {t!r} — 발행/공개는 사용자가 직접 누릅니다.")
    # '임시저장'은 허용, '발행'/'공개'가 포함된 복합 문구는 차단
    if ("발행" in t or "공개" in t or "게시" in t) and "임시" not in t:
        raise DraftAbort(
            f"금지된 버튼 클릭 시도 차단: {t!r} — 발행/공개는 사용자가 직접 누릅니다.")


def normalize_choice(text: str) -> str:
    """카테고리/주제 이름 비교용 정규화 (공백·구분자·글 수 표기 제거)."""
    t = re.sub(r"\(\s*\d+\s*\)\s*$", "", (text or "").strip())
    t = re.sub(r"\s*\d+\s*$", "", t) if re.search(r"[가-힣A-Za-z]\s+\d+$", t) else t
    return re.sub(r"[\s·・\-_/|>()\[\]]+", "", t).lower()


def choice_match_tier(value: str, option: str) -> int | None:
    """value와 옵션 텍스트의 일치 등급. 0=정확, 1=접두, 2=포함, None=불일치.

    실사용 사고: 실제 카테고리는 '생활 경제 팔렛트'인데 meta에는
    '생활 경제'로 잘려 있어 정확 일치만으로는 못 찾고 본문 입력까지
    끝낸 뒤 중단됐다. 접두/포함 일치는 호출 쪽에서 후보가 유일할
    때만 채택한다 (여러 개면 추측하지 않음).
    옵션은 '하위 카테고리\n이름', '상위 > 이름', '이름 (12)' 형태일 수 있다.
    """
    v = normalize_choice(value)
    if not v:
        return None
    segments = [option or ""]
    segments += (option or "").splitlines()
    segments += re.split(r"[>/]", option or "")
    best = None
    for seg in segments:
        o = normalize_choice(seg)
        if not o:
            continue
        if o == v:
            return 0
        if o.startswith(v) or (len(o) >= 2 and v.startswith(o)):
            tier = 1
        elif v in o or (len(o) >= 2 and o in v):
            tier = 2
        else:
            continue
        if best is None or tier < best:
            best = tier
    return best

def click_text(page, text: str, exact: bool = True) -> None:
    """텍스트로 버튼을 찾아 클릭. 금지 문구는 거부, 없으면 중단."""
    assert_click_allowed(text)
    loc = page.get_by_text(text, exact=exact)
    if loc.count() == 0:
        raise DraftAbort(f"버튼을 찾지 못해 중단: {text!r} "
                         "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
    loc.first.click()
    pace()


def click_save_draft(page) -> str:
    """임시저장 버튼만 클릭한다. 발행 버튼은 찾지도 않는다."""
    for text in ("임시저장", "임시 저장", "임시저장하기"):
        loc = page.get_by_text(text, exact=True)
        if loc.count() > 0:
            assert_click_allowed(text)
            loc.first.click()
            pace(1.5)
            return text
    raise DraftAbort("임시저장 버튼을 찾지 못해 중단 "
                     "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")


def body_text(page) -> str:
    try:
        return page.inner_text("body")
    except Exception:
        return ""


def check_common_aborts(page, *, restore_popup_text: str | None = None) -> None:
    """캡챠·로그인 풀림·복원 팝업·깨진 이미지를 먼저 검사한다."""
    text = body_text(page)
    if any(t in text for t in CAPTCHA_TEXTS):
        raise DraftAbort("캡챠가 떴습니다 — 중단합니다 (자동으로 풀지 않음)")
    if any(t in text for t in LOGIN_TEXTS) and "nid.naver.com" in (page.url or ""):
        raise DraftAbort("로그인이 풀렸습니다 — 사용자가 직접 로그인한 뒤 재실행하세요")
    if restore_popup_text and restore_popup_text in text:
        raise DraftAbort("자동저장 복원 팝업 — 복원하지 않고 중단합니다 "
                         "(이미지 깨짐 전례, SPEC 6절)")
    if BROKEN_IMAGE_TEXT in text:
        raise DraftAbort(f"깨진 이미지 표시({BROKEN_IMAGE_TEXT}) — 중단합니다")


def first_visible(page, selectors: list[str]):
    """후보 셀렉터 중 처음 보이는 로케이터. 없으면 None."""
    for sel in selectors:
        try:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        except Exception:
            continue
    return None


def require(page, selectors: list[str], what: str):
    loc = first_visible(page, selectors)
    if loc is None:
        raise DraftAbort(
            f"{what}을(를) 찾지 못해 중단: 후보 {selectors} "
            "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
    return loc


def count_of(page, selectors: list[str]) -> int:
    total = 0
    for sel in selectors:
        try:
            total = max(total, page.locator(sel).count())
        except Exception:
            pass
    return total


class RunLog:
    """실행 결과 로그 (성공/중단, 단계, 스크린샷). 재실행 중복 방지 근거."""

    def __init__(self, log_dir: Path, label: str):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.data: dict = {"label": label, "stamp": self.stamp,
                           "status": "started", "steps_done": [],
                           "warnings": [], "checklist": []}

    def step(self, name: str) -> None:
        self.data["steps_done"].append(name)

    def warn(self, msg: str) -> None:
        if msg not in self.data["warnings"]:
            self.data["warnings"].append(msg)

    def checklist(self, msg: str) -> None:
        # 표 3개면 같은 체크리스트가 3번 찍히던 문제 방지
        if msg not in self.data["checklist"]:
            self.data["checklist"].append(msg)

    def finish(self, status: str, page=None, reason: str = "") -> dict:
        self.data["status"] = status
        if reason:
            self.data["reason"] = reason
        if page is not None and status == "aborted":
            shot = self.log_dir / f"abort-{self.stamp}.png"
            try:
                page.screenshot(path=str(shot))
                self.data["screenshot"] = str(shot)
            except Exception:
                pass
            self.data["note"] = ("임시저장 상태가 아닐 수 있음 — 재실행 전 "
                                 "임시저장 목록에서 중복 확인")
        path = self.log_dir / f"result-{self.stamp}.json"
        path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        self.data["log_file"] = str(path)
        return self.data


def start_playwright():
    """Playwright sync 인스턴스 1개 시작.

    같은 스레드에서 sync_playwright().start()를 두 번 부르면
    "Sync API inside the asyncio loop" 오류가 난다 (2026-12-17 실사용:
    부의 캔버스 로그인 후 원더코드 로그인이 이 오류로 실패).
    프로필이 여럿이어도 인스턴스는 하나만 시작해 공유하고,
    프로필마다 persistent context만 따로 연다.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise DraftAbort(
            "playwright가 없습니다. `pip install -r requirements-browser.txt` 후 "
            "다시 실행하세요 (브라우저 다운로드는 하지 않습니다 — "
            "설치된 크롬을 channel='chrome'으로 씁니다).") from e
    return sync_playwright().start()


def open_chrome_context(pw, profile_dir: str):
    """공유 Playwright 인스턴스로 프로필 창 1개 열기. (context, page) 반환."""
    if not profile_dir or not Path(profile_dir).is_dir():
        raise DraftAbort(
            "크롬 프로필 폴더가 없습니다. DRAFT_CHROME_PROFILE 환경변수에 "
            "사용자가 로그인해 둔 크롬 프로필 경로를 지정하세요. "
            "실행 전 크롬 창을 모두 닫아야 프로필 잠금이 풀립니다. "
            "(전용 프로필을 따로 만들어 한 번 로그인해 두는 방법 권장 — MANUAL.md)")
    try:
        ctx = pw.chromium.launch_persistent_context(
            profile_dir, channel="chrome", headless=False,
            viewport={"width": 1280, "height": 900})
    except Exception as e:
        raise DraftAbort(
            f"크롬을 열지 못했습니다: {e} — 예전 방식으로 따로 연 크롬 "
            "창이 같은 프로필을 쓰고 있으면 그 창만 한 번 닫고 다시 "
            "누르세요. (로그인 버튼으로 연 창은 프로그램이 관리하므로 "
            "닫지 않아도 됩니다)") from e
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page


def open_chrome(profile_dir: str):
    """사용자 크롬 프로필로 창 1개 열기. (playwright, context, page) 반환.

    호출자가 finally에서 context.close() + playwright.stop() 해야 한다.
    창을 여러 프로필로 동시에 열 때는 이 함수를 프로필마다 부르면
    안 된다 — start_playwright()를 한 번만 부르고
    open_chrome_context()를 프로필마다 불러야 한다.
    """
    pw = start_playwright()
    try:
        ctx, page = open_chrome_context(pw, profile_dir)
    except Exception:
        pw.stop()
        raise
    return pw, ctx, page


def profile_from_env() -> str:
    return os.environ.get("DRAFT_CHROME_PROFILE", "")


# ---------------------------------------------------------------- 계정 확인
# 네이버 스마트에디터 화면에는 로그인 계정 아이디가 표시되지 않는다.
# (2026-12-17 실사용 확인: kyoungh010으로 로그인해도 에디터 본문 텍스트에
# 아이디가 없어 기존 "화면에서 아이디 찾기" 방식은 항상 실패했다.)
# 그래서 "없음"이 아니라 "긍정적인 불일치 신호"로 중단한다:
#  - 로그인 페이지로 튕김 / 권한 없음 문구 / 다른 블로그 계정 아이디 노출
#    -> 중단
#  - 기대 아이디 노출 -> 통과
#  - 아이디가 안 보여도 대상 블로그 주소의 글쓰기 화면에 에디터가 열림
#    -> 통과 (다른 계정이면 이 주소의 에디터가 열리지 않고 튕기거나
#       권한 오류가 뜬다). 이 경우 로그에 확인 근거를 남긴다.
ACCOUNT_DENIAL_TEXTS = [
    "권한이 없습니다", "권한이 없", "접근할 수 없습니다", "접근 권한",
    "내 블로그가 아닙니다", "블로그 주인이 아닙니다",
    "글을 작성할 수 없습니다",
]


def verify_naver_account(page, info, editor_selectors=None, log=None,
                         wait_ms: int = 10000) -> str:
    """네이버 계정/블로그 확인. 통과 근거 문자열 반환, 불일치면 DraftAbort.

    info: blogs.BlogInfo (account, blog_id, name). editor_selectors를 주면
    에디터 요소가 실제로 보이는지도 확인 근거로 쓴다.
    에디터가 늦게 뜨는 경우가 있어 최대 wait_ms까지 기다리며 다시 본다
    (즉시 판정하면 로그인돼 있어도 "확인할 수 없음"으로 잘못 중단한다).
    """
    deadline_steps = max(1, wait_ms // 500)
    for step in range(deadline_steps + 1):
        url = page.url or ""
        text = body_text(page)
        if "nid.naver.com" in url:
            raise DraftAbort(
                "네이버 로그인이 안 돼 있어 로그인 화면으로 이동했습니다. "
                "열려 있는 크롬 창에서 직접 로그인한 뒤 그대로 "
                "④ 임시저장 실행을 다시 누르세요. 창을 닫았다면 "
                "[네이버 로그인]을 다시 눌러 새 창에서 로그인하세요.")
        if any(t in text for t in ACCOUNT_DENIAL_TEXTS):
            raise DraftAbort(
                f"{info.name}({info.blog_id}) 글쓰기 권한이 없는 화면입니다 — "
                "다른 계정으로 로그인돼 있을 수 있어 중단합니다. 열려 있는 "
                f"크롬 창에서 {info.account} 계정으로 로그인한 뒤 창을 닫지 "
                "말고 ④를 다시 누르세요.")
        if info.account and info.account in text:
            return f"화면에서 계정 {info.account} 확인"
        # 다른 블로그 계정 아이디가 보이는데 기대 계정이 없으면 불일치.
        try:
            from .blogs import BLOGS_INFO
            others = {b.account for b in BLOGS_INFO.values()
                      if b.platform == "naver" and b.account != info.account}
        except Exception:
            others = set()
        for other in others:
            if other and other in text:
                raise DraftAbort(
                    f"로그인 계정이 {other}로 보입니다 (기대: {info.account}) — "
                    "다른 계정 블로그에 저장되는 사고 방지를 위해 중단합니다. "
                    "크롬 창을 닫고 [네이버 로그인]을 다시 눌러 "
                    f"{info.account} 계정으로 로그인한 뒤 ④를 다시 누르세요. "
                    "(프로그램 재시작 불필요)")
        editor_open = True
        if editor_selectors:
            editor_open = first_visible(page, editor_selectors) is not None
        # 글쓰기 주소는 /{blog_id}/postwrite에서 PostWriteForm 등으로
        # 바뀔 수 있어, 블로그 아이디가 주소에서 사라져도 에디터가
        # 열려 있고 위 불일치 신호가 없으면 통과시킨다.
        on_write_page = (info.blog_id in url or "postwrite" in url.lower()
                         or "postwriteform" in url.lower())
        if on_write_page and editor_open:
            basis = (f"계정 아이디는 에디터 화면에 표시되지 않아, "
                     f"{info.blog_id} 글쓰기 화면 진입으로 확인")
            if log is not None:
                log.warn(basis)
            return basis
        if step < deadline_steps:
            try:
                page.wait_for_timeout(500)
            except Exception:
                time.sleep(0.5)
    raise DraftAbort(
        f"{info.name}({info.blog_id}) 글쓰기 화면인지 확인할 수 없어 "
        f"중단합니다. (현재 주소: {page.url or '?'}) 열려 있는 크롬 "
        f"창에서 {info.account} 계정으로 로그인돼 있는지 확인한 뒤 "
        "④를 다시 누르세요. 계정이 다르면 창을 닫고 [네이버 로그인]을 "
        "다시 눌러 다른 아이디로 로그인하세요.")
