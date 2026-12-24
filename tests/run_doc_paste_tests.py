"""Google Docs 복사·붙여넣기 모드 테스트 (오프라인 가짜 페이지).

실제 Google/Naver에 붙지 않는다. 검증 대상:
- Doc 링크 정규화/거부, 번호 소제목 감지(목록·서술문 제외)
- Doc 전체 복사(Ctrl+A/C) → 네이버 붙여넣기(Ctrl+V), 본문 타이핑 없음
- 소제목 변환: 인용구+버티컬 라인 / 소제목 서식 / 굵게+19px 폴백 /
  전부 실패 시 원문 유지+체크리스트 후 임시저장
- 복사 실패(확인 표시 잔류)·붙여넣기 실패·로그인 튕김 시 저장 없이 중단
- 최종 발행 버튼 미클릭, 임시저장 개수 증가로 저장 확인
실행: python tests/run_doc_paste_tests.py
"""
import copy
import sys
import tempfile
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
time.sleep = lambda *_: None  # pace 무력화

from fake_page import FakePage  # noqa: E402
from draft_program import doc_paste  # noqa: E402
from draft_program.browser_common import DraftAbort, RunLog  # noqa: E402
from draft_program.doc_paste import (clean_doc_title,  # noqa: E402
                                     find_heading_candidates,
                                     is_numbered_heading, parse_doc_url,
                                     save_doc_paste_draft)

passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


def log_tmp():
    return RunLog(Path(tempfile.mkdtemp()), "doc-paste-test")


# 클립보드 확인 표시를 윈도우가 아닌 환경에서도 켜진 것으로 본다.
doc_paste._set_windows_html_clipboard = lambda html, plain: True
# 확인 표시를 예측 가능하게 고정한다.
doc_paste.uuid = types.SimpleNamespace(
    uuid4=lambda: types.SimpleNamespace(hex="abcd1234" + "0" * 24))
MARKER = "__BLOG_DRAFT_COPY_CHECK_abcd1234__"

DOC_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
DOC_URL = f"https://docs.google.com/document/d/{DOC_ID}/edit?usp=sharing"
MANUSCRIPT = (
    "연말정산 미리보기\n"
    "1. 한 표로 보는 두 상품\n"
    "첫 번째 본문 문단입니다. 내용이 충분히 길게 들어갑니다.\n"
    "2. 끝자리 1 가정은 왜 생겼나\n"
    "두 번째 본문 문단입니다. 역시 내용이 충분히 들어갑니다.\n"
    "마무리 문단입니다.\n"
)

# ---------- Doc 링크 ----------
check("Doc 편집 링크 정규화",
      parse_doc_url(DOC_URL)
      == f"https://docs.google.com/document/d/{DOC_ID}/edit")
check("드라이브 파일 링크도 Doc으로 정규화",
      parse_doc_url(f"https://drive.google.com/file/d/{DOC_ID}/view")
      == f"https://docs.google.com/document/d/{DOC_ID}/edit")
for bad in (f"https://drive.google.com/drive/folders/{DOC_ID}",
            f"https://docs.google.com/spreadsheets/d/{DOC_ID}/edit",
            "https://example.com/document/d/" + DOC_ID,
            "그냥 텍스트"):
    try:
        parse_doc_url(bad)
        check(f"잘못된 링크 거부: {bad[:40]}", False)
    except DraftAbort:
        check(f"잘못된 링크 거부: {bad[:40]}", True)
check("탭 제목에서 문서 제목 추출",
      clean_doc_title("연말정산 정리 - Google Docs") == "연말정산 정리"
      and clean_doc_title("제목 없는 문서 - Google 문서") == "")

# ---------- 소제목 감지 ----------
check("번호 소제목 감지 (사용자 예시)",
      is_numbered_heading("2. 끝자리 1 가정은 왜 생겼나"))
check("서술문 줄은 소제목 아님",
      not is_numbered_heading("1. 먼저 신청해야 합니다."))
check("긴 문단은 소제목 아님",
      not is_numbered_heading("1. " + "아주 긴 설명이 이어지는 문단 " * 6))
check("소수점 숫자는 소제목 아님", not is_numbered_heading("3.5% 인상"))
texts = ["도입 문단", "1. 첫째 소제목", "본문입니다", "2. 둘째 소제목",
         "본문입니다", "1. 목록 항목", "2. 목록 항목", "3. 목록 항목"]
check("본문 사이 소제목만 감지, 붙은 번호 목록 제외",
      find_heading_candidates(texts) == [1, 3])

# ---------- 가짜 페이지 ----------
def el(text="", selectors=(), **kw):
    d = {"text": text, "selectors": set(selectors)}
    d.update(kw)
    return d


class DocPage(FakePage):
    def __init__(self, clipboard_text=MANUSCRIPT, redirect=""):
        super().__init__(
            body="문서 본문",
            elements=[el(selectors={".kix-appview-editor"})],
            url="https://docs.google.com/")
        self.clipboard_text = clipboard_text
        self.redirect = redirect

    def goto(self, url):
        self.goto_urls.append(url)
        self.url = self.redirect or url

    def title(self):
        return "연말정산 미리보기 - Google Docs"

    def bring_to_front(self):
        pass

    def evaluate(self, js, arg=None):
        if "readText" in str(js):
            return self.clipboard_text
        return True


class NaverPage(FakePage):
    """붙여넣기하면 원고 문단이 생기고, 서식 버튼이 문단 상태를 바꾼다."""

    def __init__(self, toolbar=("quotation", "vertical"), paste=True,
                 paste_text=None, dom_readable=True, quote_headings=False):
        self.paras = []
        self.quote_headings = quote_headings
        self.dom_readable = dom_readable
        self.paste_enabled = paste
        self.paste_text = MANUSCRIPT if paste_text is None else paste_text
        self._current = None
        elements = [
            el(selectors={".se-title-text"}),
            el(selectors={".se-main-container"}),
            el(selectors={".se-image"}, count_source="images", _count=0),
            el(selectors={".se-table"}, count_source="tables", _count=0),
            el("발행", selectors={"button[class*='confirm_btn']"},
               visible=False),
            el(selectors={"button[class*='save_count_btn']"},
               text="임시저장된 글 3"),
            el(selectors={"button[class*='save_btn']"},
               on_click=self._on_save),
        ]
        if toolbar:
            elements.append(el(
                "본문", selectors={"button[data-name='text-format']"}))
        if "quotation" in toolbar:
            elements.append(el(
                "인용구", selectors={"button[data-value='quotation']"},
                on_click=lambda pg: pg._mutate(
                    in_quote=True, comp_cls="se-component se-quotation")))
        if "vertical" in toolbar:
            elements.append(el(
                "버티컬 라인",
                selectors={"[class*='quotation'] button"},
                on_click=lambda pg: pg._mutate(border_left=4)))
        if "section" in toolbar:
            elements.append(el(
                "소제목", selectors={"button[data-value='sectionTitle']"},
                on_click=lambda pg: pg._mutate(
                    cls="se-text-paragraph se-section-title",
                    font_size=19, font_weight=700)))
        if "bold_size" in toolbar:
            elements.append(el(
                "굵게", selectors={"button[data-name='bold']"},
                on_click=lambda pg: pg._mutate(font_weight=700)))
            elements.append(el(
                "15", selectors={"button[data-name='font-size']"}))
            elements.append(el(
                "19", selectors={"button[data-value='fs19']"},
                on_click=lambda pg: pg._mutate(font_size=19)))
        super().__init__(body="kyoungh010 글쓰기", elements=elements,
                         url="https://blog.naver.com/bbanghoon2/postwrite")
        orig_press = self.keyboard.press

        def press(key):
            orig_press(key)
            if key == "Control+v" and self.paste_enabled:
                self._paste()
        self.keyboard.press = press

    def bring_to_front(self):
        pass

    def _on_save(self, page):
        for e in self.elements:
            if "button[class*='save_count_btn']" in e["selectors"]:
                e["text"] = "임시저장된 글 4"

    def _mutate(self, **kw):
        if self._current is not None:
            self.paras[self._current].update(kw)

    def _paste(self):
        self.body += "\n" + self.paste_text
        self.paras = []
        for i, line in enumerate(
                ln for ln in self.paste_text.splitlines() if ln.strip()):
            self.paras.append({
                "index": i, "text": line, "in_title": False,
                "in_table": False,
                "in_quote": bool(self.quote_headings
                                 and is_numbered_heading(line)),
                "cls": "se-text-paragraph", "comp_cls": "se-component se-text",
                "font_size": 15, "font_weight": 400, "border_left": 0})
            para_el = el(line, selectors={".se-canvas .se-text-paragraph"})
            para_el["on_click"] = (
                lambda pg, idx=i: setattr(pg, "_current", idx))
            self.elements.append(para_el)

    def evaluate(self, js, arg=None):
        if "se-text-paragraph" in str(js) and "querySelectorAll" in str(js):
            if not self.dom_readable:
                return True  # DOM 읽기 실패 흉내
            return {"selector": ".se-canvas .se-text-paragraph",
                    "items": copy.deepcopy(self.paras)}
        return True


def run_flow(doc=None, naver=None, **kw):
    doc = doc if doc is not None else DocPage()
    naver = naver if naver is not None else NaverPage()
    log = log_tmp()
    result = save_doc_paste_draft(doc, naver, "buyi-canvas", DOC_URL,
                                  log, **kw)
    return doc, naver, log, result


# ---------- 정상 흐름: 인용구+버티컬 라인 ----------
doc, naver, log, result = run_flow()
check("Doc 전체 선택·복사 키 입력",
      "Control+a" in doc.keys and "Control+c" in doc.keys)
check("네이버 본문에 Ctrl+V 붙여넣기", "Control+v" in naver.keys)
check("본문은 타이핑하지 않음 (제목만 입력)",
      "첫 번째 본문 문단" not in naver.typed_text
      and "연말정산 미리보기" in naver.typed_text)
check("제목은 Doc 문서 제목 사용", result["title"] == "연말정산 미리보기")
check("소제목 2개 인용구 버티컬 라인 변환",
      result["headings"]["found"] == 2
      and [c["method"] for c in result["headings"]["converted"]]
      == ["quotation_vertical", "quotation_vertical"]
      and result["headings"]["failed"] == [])
check("임시저장만 클릭, 최종 발행 미클릭",
      "button[class*='save_btn']" in naver.clicks
      and "발행" not in naver.clicks)
check("임시저장 개수 증가로 저장 확인",
      result["status"] == "saved" and result["verified"])

# ---------- 이미 인용구로 붙은 소제목도 버티컬 변환 ----------
_doc, _naver, _log, result = run_flow(
    naver=NaverPage(toolbar=("vertical",), quote_headings=True))
check("이미 인용구인 소제목도 버티컬 라인으로 변환",
      [c["method"] for c in result["headings"]["converted"]]
      == ["quotation_vertical", "quotation_vertical"])

# ---------- 폴백: 소제목 서식 ----------
_doc, _naver, _log, result = run_flow(
    naver=NaverPage(toolbar=("section",)))
check("인용구 없으면 소제목 서식 폴백",
      [c["method"] for c in result["headings"]["converted"]]
      == ["section_title", "section_title"])

# ---------- 폴백: 굵게+19px ----------
_doc, _naver, _log, result = run_flow(
    naver=NaverPage(toolbar=("bold_size",)))
check("서식 드롭다운 없으면 굵게+19px 폴백",
      [c["method"] for c in result["headings"]["converted"]]
      == ["bold_size", "bold_size"])

# ---------- 인용구 변환됐지만 버티컬 선택지 없음 ----------
_doc, _naver, log, result = run_flow(
    naver=NaverPage(toolbar=("quotation",)))
check("버티컬 선택지 없으면 모양 미확인으로 보고+체크리스트",
      [c["method"] for c in result["headings"]["converted"]]
      == ["quotation_style_unverified"] * 2
      and any("버티컬" in c for c in log.data["checklist"]))

# ---------- 변환 전부 실패: 원문 유지 후 임시저장 ----------
_doc, naver, log, result = run_flow(naver=NaverPage(toolbar=()))
check("변환 실패해도 원문 유지+체크리스트 후 임시저장",
      result["headings"]["failed"] != []
      and result["status"] == "saved"
      and "button[class*='save_btn']" in naver.clicks
      and any("직접 변환" in c for c in log.data["checklist"]))

# ---------- DOM 읽기 실패 ----------
_doc, _naver, log, result = run_flow(
    naver=NaverPage(dom_readable=False))
check("DOM 읽기 실패 시 변환 생략+체크리스트, 저장은 진행",
      result["headings"]["dom_unreadable"]
      and result["status"] == "saved")

# ---------- 중단 경로 ----------
# Google 로그인 튕김: 네이버를 건드리지 않는다
naver = NaverPage()
try:
    save_doc_paste_draft(
        DocPage(redirect="https://accounts.google.com/signin"),
        naver, "buyi-canvas", DOC_URL, log_tmp())
    check("Google 로그인 튕김 중단", False)
except DraftAbort as e:
    check("Google 로그인 튕김 중단",
          "직접 로그인" in str(e) and naver.goto_urls == [])

# 복사 실패: 클립보드에 확인 표시가 그대로 남음
naver = NaverPage()
try:
    save_doc_paste_draft(DocPage(clipboard_text=MARKER), naver,
                         "buyi-canvas", DOC_URL, log_tmp())
    check("복사 실패 중단", False)
except DraftAbort as e:
    check("복사 실패 중단 (네이버 미입력)",
          "복사가 되지 않아" in str(e) and naver.goto_urls == [])

# 붙여넣기 결과에 확인 표시: 저장하지 않고 중단
naver = NaverPage(paste_text=MARKER)
try:
    save_doc_paste_draft(DocPage(), naver, "buyi-canvas", DOC_URL,
                         log_tmp())
    check("붙여넣기 확인 표시 중단", False)
except DraftAbort:
    check("붙여넣기 확인 표시 중단 (임시저장 안 함)",
          "button[class*='save_btn']" not in naver.clicks)

# 붙여넣기가 아무것도 안 넣음: 저장하지 않고 중단
naver = NaverPage(paste=False)
try:
    save_doc_paste_draft(DocPage(), naver, "buyi-canvas", DOC_URL,
                         log_tmp())
    check("붙여넣기 무반응 중단", False)
except DraftAbort:
    check("붙여넣기 무반응 중단 (임시저장 안 함)",
          "button[class*='save_btn']" not in naver.clicks)

# 티스토리 블로그는 이 모드 불가
try:
    save_doc_paste_draft(DocPage(), NaverPage(), "nakchal", DOC_URL,
                         log_tmp())
    check("티스토리 블로그 거부", False)
except DraftAbort:
    check("티스토리 블로그 거부", True)

# ---------- CLI dry-run ----------
from draft_program.cli import main as cli_main  # noqa: E402
check("CLI doc-paste dry-run",
      cli_main(["doc-paste", DOC_URL, "--blog", "buyi-canvas"]) == 0)
check("CLI doc-paste 블로그 누락은 사용법 오류",
      cli_main(["doc-paste", DOC_URL]) == 2)
check("CLI doc-paste 티스토리는 거부",
      cli_main(["doc-paste", DOC_URL, "--blog", "nakchal"]) == 2)
check("CLI doc-paste 잘못된 링크 거부",
      cli_main(["doc-paste", "https://example.com/x",
                "--blog", "buyi-canvas"]) == 2)

# ---------- GUI 세션 연결 (드라이브 창 + 블로그 창) ----------
import os  # noqa: E402
from draft_program.session import BrowserSession  # noqa: E402


class _FakeContext:
    def __init__(self, page):
        self.pages = [page]

    def new_page(self):
        return self.pages[0]

    def close(self):
        pass


_session_pages = {}


def _launcher(profile):
    page = DocPage() if "drive" in profile else NaverPage()
    page.is_closed = lambda: False
    _session_pages[profile] = page
    return types.SimpleNamespace(stop=lambda: None), _FakeContext(page), page


with tempfile.TemporaryDirectory() as _tmp:
    _cwd = os.getcwd()
    os.chdir(_tmp)  # RunLog가 cwd/_draft_logs에 쓰므로 격리
    try:
        _session = BrowserSession(launcher=_launcher)
        _code = _session.execute_doc_paste(
            DOC_URL, "buyi-canvas",
            str(Path(_tmp) / "drive"), str(Path(_tmp) / "buyi-canvas"))
        _session.close()
    finally:
        os.chdir(_cwd)
check("세션: 드라이브 창 복사 → 블로그 창 붙여넣기 임시저장",
      _code == 0 and len(_session_pages) == 2)

print(f"전부 통과 ({passed}건)")
