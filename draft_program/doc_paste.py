"""Google Docs 복사-붙여넣기 모드 — Doc을 열어 그대로 복사해 네이버
스마트에디터 ONE 본문에 붙여넣고, 번호 소제목을 인용구(왼쪽 세로 바)
형식으로 자동 변환한 뒤 임시저장까지만 한다.

2026-12-24 사용자 지시로 추가한 새 방식이다. 기존 원고 패키지
타이핑 방식(runner.run_package)은 그대로 두고, 이 모듈은 별도
모드로만 동작한다.

흐름:
1. Google Docs 문서를 연다. 로그인은 사용자가 직접 해 둔 상태를
   쓴다 (비밀번호를 받지지도 저장하지도 않는다). 로그인 화면으로
   튕기면 중단하고 직접 로그인하라고 안내한다.
2. 문서 전체 선택(Ctrl+A) → 복사(Ctrl+C). 원고 내용을 타이핑하지
   않는다. 복사 실패(복사 권한 비활성 등)로 옛 클립보드 내용이
   붙는 사고를 막기 위해, 복사 전에 클립보드에 확인용 표시를
   넣고 붙여넣기 결과에 그 표시가 있으면 저장하지 않고 중단한다.
3. 네이버 글쓰기 화면을 열어 계정을 확인하고 제목을 넣은 뒤
   본문에 Ctrl+V로 그대로 붙여넣는다. 제목은 --title/GUI 입력이
   우선이고 없으면 Doc 문서 제목을 쓴다 (제목만 짧게 입력하며,
   원고 본문은 타이핑하지 않는다).
4. 붙여넣은 본문에서 번호 소제목 문단("2. 끝자리 1 가정은 왜
   생겼나" 같은 줄)을 찾아 인용구 형식으로 변환한다 (아래
   레퍼런스 패턴). 변환에 실패한 소제목은 본문을 건드리지 않고
   경고+체크리스트로 남긴 뒤 임시저장까지 진행한다.
5. 카테고리·주제·태그는 지정했을 때만 발행 설정 패널에서 설정하고
   패널을 닫는다. 최종 발행 버튼은 어떤 경우에도 누르지 않는다.
6. 임시저장 버튼만 누르고, 임시저장 개수 증가 또는 임시저장
   목록 제목으로 저장 여부를 확인한다.

소제목 변환 레퍼런스 패턴 (2026-12-24 확인):
- 스마트에디터 ONE 붙여넣기 실측(dynamiclabs, 2026-10-02 PC 크롬):
  h2/h3는 굵은 19px/15px 소제목으로, blockquote는 네이버 기본
  인용구(가운데 큰따옴표)로 들어가고, 왼쪽 테두리 블록은 1칸
  표로 바뀐다. 즉 HTML/붙여넣기만으로는 왼쪽 세로 바 소제목을
  만들 수 없다.
- 인용구 HTML(se-quotation-container)은 항상 따옴표 스타일로
  렌더링되고 버티컬 라인 등 다른 모양은 에디터 UI에서만 고를 수
  있다 (naver-blog-editor 스킬 자료). 자동화 실측(cutroom-notes)
  도 "붙여넣은 인용구는 항상 따옴표 모양이라, 붙여넣은 뒤
  인용구를 클릭해 스타일 버튼으로 모양을 바꾼다"고 정리한다.
- 문단 서식은 본문/소제목/인용구 3종뿐이며, 속성 도구막대의
  서식 드롭다운(button[data-name="text-format"])에서
  button[data-value="text|sectionTitle|quotation"]로 고른다.
  텍스트 선택이 활성화돼 있어야 도구막대가 뜬다 (auto-blog-upload
  2026-09-09 실화면 검증 셀렉터). 같은 자료는 sectionTitle이
  긴 글에서 불안정해 제목에 굵게+글자크기(button[data-name=
  "bold"], button[data-name="font-size"] → button[data-value=
  "fs19"])를 쓴다고 기록한다.
- 인용구 스타일 중 버티컬 라인(왼쪽 세로 바)이 사용자가 말한
  소제목 모양이다 (황금비서 인용구2=버티컬 라인, 인용구는 문단
  단위로 적용). 그래서 변환 순서는
  인용구(quotation) 변환 → 인용구 클릭 → 스타일 버튼에서
  버티컬/세로 라인 선택 → 실패 시 소제목(sectionTitle) →
  실패 시 굵게+19px → 그래도 실패하면 원문 유지+체크리스트다.
  상단 도구막대 인용구 버튼은 새 인용구 블록 삽입용이라 기존
  문단 변환에는 쓰지 않는다 (빈 블록이 끼는 사고 방지).
- 임시저장 확인은 저장 버튼 옆 임시저장 개수
  (button[class*="save_count_btn"]) 증가가 가장 확실한 신호다
  (auto-blog-upload·cutroom-notes 실측). 개수를 못 읽으면
  임시저장 목록 제목 확인으로 폴백한다.

미검증 표시: 인용구 스타일 버튼의 실제 라벨/클래스(버티컬 라인
선택지)와 Google Docs 복사→네이버 붙여넣기 시 이미지·표가
어떻게 들어가는지는 실화면 미검증이다. 스타일 버튼을 못 찾으면
후보 버튼 라벨을 로그에 남겨 다음 수정 근거로 삼고, 이미지·표는
개수를 세어 체크리스트로 확인을 남긴다. 성공으로 단정하지 않는다.
"""
from __future__ import annotations

import re
import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from .blogs import get_blog
from .browser_common import (DraftAbort, RunLog, assert_click_allowed,
                             body_text, check_common_aborts, count_of,
                             first_visible, pace, verify_naver_account)
from .naver_editor import (SELECTORS, _click_save_draft,
                           _dismiss_continue_popup, _dismiss_help_panel,
                           _focus_body_end, _input_title,
                           _set_category_topic_tags,
                           _set_windows_html_clipboard,
                           _verify_in_draft_list)

# Google Docs 편집 화면 요소 후보 (실화면 미검증 — 없으면 제목/주소로 판정)
DOC_EDITOR_SELECTORS = [
    ".kix-appview-editor",
    ".kix-page",
    ".docs-texteventtarget-iframe",
    "[contenteditable='true']",
]
DOC_ACCESS_DENIED_TEXTS = (
    "권한이 필요합니다", "액세스 권한", "접근 권한이 없습니다",
    "You need access", "Request access", "권한 요청",
)
UNTITLED_TITLES = {"", "제목 없는 문서", "Untitled document", "Untitled"}

# 문단 서식 드롭다운 (auto-blog-upload 2026-09-09 실화면 검증)
TEXT_FORMAT_BUTTON = "button[data-name='text-format']"
BOLD_BUTTON = "button[data-name='bold']"
FONT_SIZE_BUTTON = "button[data-name='font-size']"
HEADING_FONT_SIZE = 19  # h2 붙여넣기 실측 소제목 크기 (dynamiclabs)

# 인용구 스타일 선택지 후보 — 실제 라벨/클래스 미검증이라 넓게 스캔한다.
QUOTE_STYLE_SELECTORS = [
    "button[data-value*='vertical']",
    "button[aria-label*='버티컬']",
    "button[aria-label*='세로']",
    "button[title*='버티컬']",
    "button[title*='세로']",
    "[class*='quotation'] button",
    "[class*='quote'] button",
    ".se-layer button",
    "[class*='layer'] button",
    "[role='option']",
]
# 버티컬 라인 선택지로 볼 키워드와 점수. '라인'만으로는 구분선 등
# 다른 스타일과 헷갈릴 수 있어 단독으로는 채택하지 않는다.
_VERTICAL_KEYWORDS = (("버티컬", 3), ("vertical", 3), ("세로", 2),
                      ("라인", 1), ("line", 1), ("bar", 1))


# ---------------------------------------------------------------- Doc 주소

def parse_doc_url(url: str) -> str:
    """Google Docs 링크를 편집 주소로 정규화한다. 아니면 DraftAbort.

    받는 형태: docs.google.com/document/d/<id>/...,
    drive.google.com/file/d/<id>/... (Doc 파일이라고 가정),
    drive.google.com/open?id=<id>. 폴더·시트·슬라이드는 받지 않는다.
    """
    raw = (url or "").strip()
    parsed = urlparse(raw)
    doc_id = ""
    if parsed.scheme == "https" and parsed.netloc == "docs.google.com":
        m = re.match(r"^/document/d/([-\w]{10,})(?:/|$)", parsed.path)
        if m:
            doc_id = m.group(1)
    elif parsed.scheme == "https" and parsed.netloc == "drive.google.com":
        m = re.match(r"^/file/d/([-\w]{10,})(?:/|$)", parsed.path)
        if m:
            doc_id = m.group(1)
        elif parsed.path == "/open":
            ids = parse_qs(parsed.query).get("id") or []
            if ids and re.fullmatch(r"[-\w]{10,}", ids[0]):
                doc_id = ids[0]
    if not doc_id:
        raise DraftAbort(
            "Google Docs 문서 링크가 아닙니다. Doc을 열고 주소창의 "
            "docs.google.com/document/d/... 링크를 복사해 넣어주세요 "
            "(드라이브 폴더·시트·슬라이드 링크는 이 모드에서 열 수 "
            f"없습니다): {raw[:120]}")
    return f"https://docs.google.com/document/d/{doc_id}/edit"


def clean_doc_title(raw_title: str) -> str:
    """브라우저 탭 제목에서 문서 제목만 뽑는다. 제목 없으면 ''."""
    title = (raw_title or "").strip()
    for suffix in (" - Google Docs", " - Google 문서",
                   " - Google Drive", " - Google 드라이브"):
        if title.endswith(suffix):
            title = title[: -len(suffix)].strip()
            break
    return "" if title in UNTITLED_TITLES else title


# ---------------------------------------------------------------- 소제목 감지

_HEADING_RE = re.compile(r"^(\d{1,2})[.)]\s+(\S.*)$")


def is_numbered_heading(text: str) -> bool:
    """번호 소제목 한 줄인지. 예: '2. 끝자리 1 가정은 왜 생겼나'.

    짧은 단독 줄만 소제목으로 본다. 문장형 줄(마침표로 끝나는
    서술, 중간에 문장 경계, URL 포함)은 본문/목록으로 보고 제외한다.
    """
    stripped = (text or "").strip()
    if not stripped or len(stripped) > 60:
        return False
    m = _HEADING_RE.match(stripped)
    if not m:
        return False
    rest = m.group(2).strip()
    if len(rest) < 2 or "http" in rest:
        return False
    if re.search(r"[.!?。]\s+\S", rest):
        return False  # 한 줄 안에 문장이 둘 이상이면 본문이다
    if re.search(r"(다|요|니다|입니다|함|됨)\.$", rest):
        return False  # 서술문으로 끝나는 줄은 소제목이 아니다
    return True


def find_heading_candidates(texts: list[str]) -> list[int]:
    """문단 텍스트 목록에서 번호 소제목 문단 인덱스를 찾는다.

    바로 붙어 이어지는 번호 줄(1.→2.→3.)은 소제목이 아니라
    번호 목록/목차로 보고 제외한다. 소제목은 본문 문단 사이에
    떨어져 있는 것이 원고 구조다 (markdown_parse와 같은 기준).
    """
    candidates = [i for i, t in enumerate(texts) if is_numbered_heading(t)]
    numbers = {i: int(_HEADING_RE.match(texts[i].strip()).group(1))
               for i in candidates}
    excluded: set[int] = set()
    run: list[int] = []
    for i in candidates + [None]:  # type: ignore[list-item]
        if run and i is not None and i == run[-1] + 1 \
                and numbers[i] == numbers[run[-1]] + 1:
            run.append(i)
            continue
        if len(run) >= 2:
            excluded.update(run)
        run = [i] if i is not None else []
    return [i for i in candidates if i not in excluded]


# ---------------------------------------------------------------- 작은 헬퍼

def _bring_to_front(page) -> None:
    # 숨은 탭은 에디터가 반응하지 않는다 (cutroom-notes 실측).
    try:
        page.bring_to_front()
    except Exception:
        pass


def _page_title(page) -> str:
    try:
        return str(page.title() or "")
    except Exception:
        return ""


def _set_clipboard_marker(page, marker: str) -> bool:
    """복사 전에 클립보드에 확인용 표시를 넣는다.

    복사가 실패하면 붙여넣기 결과에 이 표시가 그대로 나타나므로,
    옛 클립보드 내용이 원고인 척 저장되는 사고를 막을 수 있다.
    윈도우 네이티브 클립보드를 먼저 쓰고, 아니면 브라우저
    클립보드 API를 시도한다. 둘 다 안 되면 False (경고로 남김).
    """
    if _set_windows_html_clipboard(f"<p>{marker}</p>", marker):
        return True
    try:
        ok = page.evaluate(
            "async (text) => { try {"
            " await navigator.clipboard.writeText(text); return true;"
            " } catch (e) { return false; } }", marker)
    except Exception:
        return False
    return ok is True


def _read_clipboard_text(page) -> str | None:
    """복사된 평문을 읽어 본다. 권한/환경 때문에 못 읽으면 None."""
    ctx = getattr(page, "context", None)
    if ctx is not None:
        try:
            parsed = urlparse(getattr(page, "url", "") or "")
            origin = (f"{parsed.scheme}://{parsed.netloc}"
                      if parsed.scheme and parsed.netloc
                      else "https://docs.google.com")
            ctx.grant_permissions(
                ["clipboard-read", "clipboard-write"], origin=origin)
        except Exception:
            pass
    try:
        text = page.evaluate(
            "async () => { try {"
            " return await navigator.clipboard.readText();"
            " } catch (e) { return null; } }")
    except Exception:
        return None
    return text if isinstance(text, str) else None


def _save_count(page) -> int | None:
    """임시저장 개수 버튼의 숫자. 못 읽으면 None."""
    try:
        loc = page.locator("button[class*='save_count_btn']")
        if loc.count() == 0:
            return None
        m = re.search(r"\d+", loc.first.inner_text() or "")
        return int(m.group(0)) if m else None
    except Exception:
        return None


# ---------------------------------------------------------------- Doc 복사

def _copy_from_doc(doc_page, doc_url: str, log: RunLog) -> dict:
    """Doc을 열어 전체 복사한다. {title, marker, marker_set,
    clipboard_text} 반환. 로그인/권한/복사 실패면 DraftAbort."""
    _bring_to_front(doc_page)
    doc_page.goto(doc_url)
    doc_page.wait_for_timeout(2500)
    url = getattr(doc_page, "url", "") or ""
    if "accounts.google.com" in url:
        raise DraftAbort(
            "Google 로그인이 안 돼 있어 로그인 화면으로 이동했습니다. "
            "열려 있는 크롬 창에서 직접 로그인한 뒤 그대로 다시 "
            "실행하세요. 비밀번호는 프로그램에 넣지 않습니다.")
    if "docs.google.com/document/" not in url:
        raise DraftAbort(
            "Google Docs 문서 화면이 열리지 않아 중단합니다 "
            f"(현재 주소: {url[:120]}). 링크가 Doc 문서인지, 지금 "
            "로그인한 Google 계정에 그 문서를 볼 권한이 있는지 "
            "확인하세요.")
    text = body_text(doc_page)
    if any(t in text for t in DOC_ACCESS_DENIED_TEXTS):
        raise DraftAbort(
            "이 Google 계정으로는 문서를 볼 권한이 없어 중단합니다. "
            "문서 공유 설정을 확인하거나 권한 있는 계정으로 직접 "
            "로그인한 뒤 다시 실행하세요.")
    title = clean_doc_title(_page_title(doc_page))
    editor = first_visible(doc_page, DOC_EDITOR_SELECTORS)
    if editor is None and not title:
        raise DraftAbort(
            "Doc 편집 화면을 확인하지 못해 중단합니다 (문서가 아직 "
            "로딩 중이거나 링크가 문서가 아닐 수 있습니다). 크롬 "
            "창에서 문서가 열리는지 확인한 뒤 다시 실행하세요.")
    if editor is None:
        log.warn("Doc 편집 영역 요소를 찾지 못했지만 문서 제목이 "
                 "확인돼 복사를 시도합니다 — 붙여넣기 결과로 검증합니다")
    log.step("open_doc")

    marker = f"__BLOG_DRAFT_COPY_CHECK_{uuid.uuid4().hex[:8]}__"
    marker_set = _set_clipboard_marker(doc_page, marker)
    if not marker_set:
        log.warn("클립보드 확인 표시를 넣지 못했습니다 — 복사 실패 시 "
                 "옛 클립보드 내용이 붙을 수 있으니 발행 전 본문 "
                 "첫 줄을 꼭 확인하세요")
        log.checklist("본문 첫 줄이 Doc 원고와 같은지 확인 (복사 검증 불가)")

    if editor is not None:
        try:
            editor.click()
            pace(0.5)
        except Exception:
            pass
    doc_page.keyboard.press("Control+Home")
    pace(0.3)
    doc_page.keyboard.press("Control+a")
    pace(0.5)
    doc_page.keyboard.press("Control+c")
    pace(0.8)
    log.step("copy_doc")

    clipboard_text = _read_clipboard_text(doc_page)
    if clipboard_text is not None:
        if marker_set and marker in clipboard_text \
                and len(clipboard_text.strip()) <= len(marker) + 10:
            raise DraftAbort(
                "Doc 복사가 되지 않아 중단합니다 (클립보드에 확인 "
                "표시가 그대로 남아 있음). 문서 소유자가 복사·"
                "다운로드·인쇄를 막아 둔 문서일 수 있습니다. "
                "네이버에는 아무것도 붙여넣지 않았고 임시저장도 "
                "하지 않았습니다.")
        if not clipboard_text.strip():
            raise DraftAbort(
                "복사된 내용이 비어 있어 중단합니다. Doc에 본문이 "
                "있는지, 전체 선택이 됐는지 확인한 뒤 다시 실행하세요.")
        log.warn(f"Doc 복사 확인: 평문 {len(clipboard_text)}자")
    else:
        log.warn("클립보드 내용을 읽어 복사 성공을 미리 확인하지 "
                 "못했습니다 — 붙여넣기 결과로 검증합니다")
    return {"title": title, "marker": marker, "marker_set": marker_set,
            "clipboard_text": clipboard_text}


# ---------------------------------------------------------------- 문단 읽기/변환

_READ_PARAGRAPHS_JS = (
    "() => { let sel = '.se-canvas .se-text-paragraph';"
    " let els = Array.from(document.querySelectorAll(sel));"
    " if (!els.length) { sel = '.se-text-paragraph';"
    "  els = Array.from(document.querySelectorAll(sel)); }"
    " const items = els.map((el, index) => {"
    "  const comp = el.closest('.se-component');"
    "  const quote = el.closest('.se-quotation,"
    ".se-quotation-container,.se-quote,blockquote');"
    "  const cs = window.getComputedStyle(el);"
    "  const border = quote ? parseFloat("
    "   window.getComputedStyle(quote).borderLeftWidth) || 0"
    "   : parseFloat(cs.borderLeftWidth) || 0;"
    "  let weight = parseInt(cs.fontWeight, 10);"
    "  if (isNaN(weight)) weight = cs.fontWeight === 'bold' ? 700 : 400;"
    "  return {index: index, text: (el.innerText || '').trim(),"
    "   in_title: !!el.closest('.se-title-text'),"
    "   in_table: !!el.closest('.se-table'),"
    "   in_quote: !!quote,"
    "   cls: String(el.className || ''),"
    "   comp_cls: comp ? String(comp.className || '') : '',"
    "   font_size: parseFloat(cs.fontSize) || 0,"
    "   font_weight: weight, border_left: border}; });"
    " return {selector: sel, items: items}; }")


def _read_paragraphs(page) -> tuple[str, list[dict]] | None:
    """에디터 문단 목록을 DOM에서 읽는다. 못 읽으면 None."""
    try:
        data = page.evaluate(_READ_PARAGRAPHS_JS)
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    items = [it for it in data["items"] if isinstance(it, dict)]
    return str(data.get("selector") or ".se-text-paragraph"), items


def _find_paragraph(items: list[dict], text: str,
                    occurrence: int = 0) -> dict | None:
    seen = 0
    for it in items:
        if it.get("text") == text and not it.get("in_title"):
            if seen == occurrence:
                return it
            seen += 1
    return None


def _select_paragraph(page, selector: str, index: int) -> bool:
    """문단을 클릭해 커서/선택을 그 문단에 둔다.

    속성 도구막대(서식 드롭다운)는 텍스트 선택이 활성화돼야
    뜨므로 세 번 클릭으로 문단 선택을 먼저 시도하고, 안 되면
    한 번 클릭(커서만)으로 폴백한다.
    """
    try:
        loc = page.locator(selector).nth(index)
    except Exception:
        return False
    try:
        loc.scroll_into_view_if_needed()
    except Exception:
        pass
    try:
        loc.click(click_count=3)
    except Exception:
        try:
            loc.click()
        except Exception:
            return False
    pace(0.5)
    return True


def _click_button_selector(page, selector: str) -> bool:
    """셀렉터 버튼 1개를 클릭한다. 금지 문구면 클릭하지 않는다."""
    loc = first_visible(page, [selector])
    if loc is None:
        return False
    try:
        label = (loc.inner_text() or "").strip()
    except Exception:
        label = ""
    if label:
        assert_click_allowed(label.splitlines()[0].strip())
    loc.click()
    pace(0.6)
    return True


def _apply_paragraph_style(page, selector: str, para: dict,
                           value: str) -> bool:
    """서식 드롭다운에서 본문/소제목/인용구 중 하나를 고른다.

    value: "text" | "sectionTitle" | "quotation"
    (auto-blog-upload 실화면 검증 셀렉터). 드롭다운이 안 열리면
    문단을 다시 선택해 한 번 더 시도한다.
    """
    option = f"button[data-value='{value}']"
    for attempt in range(2):
        if not _select_paragraph(page, selector, int(para["index"])):
            return False
        if not _click_button_selector(page, TEXT_FORMAT_BUTTON):
            return False
        if _click_button_selector(page, option):
            pace(0.8)
            return True
        # 옵션이 안 보이면 드롭다운을 닫고 선택부터 다시 한다.
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        pace(0.3)
    return False


def _style_button_candidates(page) -> list[tuple[int, object, str]]:
    """인용구 스타일 선택지 후보를 (점수, locator, 설명)으로 모은다."""
    found: list[tuple[int, object, str]] = []
    seen_ids: set[int] = set()
    for sel in QUOTE_STYLE_SELECTORS:
        try:
            loc = page.locator(sel)
            count = loc.count()
        except Exception:
            continue
        for i in range(count):
            item = loc.nth(i)
            try:
                if not item.is_visible():
                    continue
                label = " ".join(filter(None, [
                    (item.inner_text() or "").strip(),
                    item.get_attribute("aria-label") or "",
                    item.get_attribute("title") or "",
                    item.get_attribute("data-value") or "",
                    item.get_attribute("data-name") or "",
                    item.get_attribute("class") or "",
                ])).strip()
            except Exception:
                continue
            if not label or label.split()[0] in ("본문", "소제목", "인용구"):
                continue  # 서식 드롭다운 자체는 스타일 선택지가 아니다
            lowered = label.lower()
            score = sum(s for kw, s in _VERTICAL_KEYWORDS
                        if kw in lowered)
            if id(item) in seen_ids:
                continue
            seen_ids.add(id(item))
            found.append((score, item, label[:80]))
    return found


def _click_paragraph(page, selector: str, index: int,
                     click_count: int = 1) -> bool:
    try:
        loc = page.locator(selector).nth(index)
        try:
            loc.scroll_into_view_if_needed()
        except Exception:
            pass
        if click_count > 1:
            loc.click(click_count=click_count)
        else:
            loc.click()
    except Exception:
        return False
    pace(0.5)
    return True


def _choose_vertical_quote_style(page, selector: str, para: dict,
                                 log: RunLog) -> bool:
    """인용구를 클릭해 스타일 버튼에서 버티컬 라인을 고른다.

    붙여넣기/변환 직후 인용구는 따옴표 모양이 기본이라, 클릭해
    뜨는 스타일 버튼으로 모양을 바꿔야 왼쪽 세로 바가 된다
    (cutroom-notes 실측). 선택지 라벨은 실화면 미검증이라
    키워드로 찾고, 못 찾으면 후보 라벨을 로그에 남긴다.
    한 번 클릭으로 스타일 버튼이 안 뜨면 문단 선택(세 번 클릭)
    후 한 번 더 스캔한다.
    """
    candidates: list = []
    for click_count in (1, 3):
        if not _click_paragraph(page, selector, int(para["index"]),
                                click_count):
            return False
        candidates = _style_button_candidates(page)
        if any(score >= 2 for score, _item, _label in candidates):
            break
    scored = sorted((c for c in candidates if c[0] >= 2),
                    key=lambda c: -c[0])
    if not scored:
        labels = [label for _s, _l, label in candidates][:12]
        if labels:
            log.warn("인용구 스타일 선택지에서 버티컬 라인을 찾지 "
                     f"못했습니다. 후보 라벨(진단용): {labels!r}"[:1500])
        return False
    _score, item, label = scored[0]
    assert_click_allowed(label.split()[0])
    item.click()
    pace(0.8)
    return True


def _is_converted(para: dict | None, method: str) -> bool:
    if para is None:
        return False
    if method.startswith("quotation"):
        return bool(para.get("in_quote")) or \
            "quotation" in str(para.get("comp_cls", ""))
    cls = f"{para.get('cls', '')} {para.get('comp_cls', '')}".lower()
    if "section" in cls or "heading" in cls or "title" in cls:
        return True
    return float(para.get("font_size") or 0) >= HEADING_FONT_SIZE \
        and int(para.get("font_weight") or 0) >= 600


def _apply_bold_size(page, selector: str, para: dict) -> bool:
    """폴백: 굵게+19px (auto-blog-upload가 제목에 쓰는 방식)."""
    if not _select_paragraph(page, selector, int(para["index"])):
        return False
    if int(para.get("font_weight") or 0) < 600:
        if not _click_button_selector(page, BOLD_BUTTON):
            return False
        # 굵게를 켰으면 선택이 풀릴 수 있어 문단을 다시 선택한다.
        if not _select_paragraph(page, selector, int(para["index"])):
            return False
    if not _click_button_selector(page, FONT_SIZE_BUTTON):
        return False
    if not _click_button_selector(
            page, f"button[data-value='fs{HEADING_FONT_SIZE}']"):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        return False
    pace(0.8)
    return True


def convert_numbered_headings(page, log: RunLog) -> dict:
    """번호 소제목 문단을 인용구(세로 바) 형식으로 변환한다.

    반환: {found, converted: [{text, method}], failed: [text],
    dom_unreadable}. 실패한 소제목은 원문 그대로 두고 경고와
    체크리스트를 남긴다 (본문을 망가뜨리지 않는 폴백).
    """
    result: dict = {"found": 0, "converted": [], "failed": [],
                    "dom_unreadable": False}
    read = _read_paragraphs(page)
    if read is None:
        result["dom_unreadable"] = True
        log.warn("에디터 문단 DOM을 읽지 못해 소제목 자동 변환을 "
                 "하지 못했습니다 — 발행 전 직접 변환하세요")
        log.checklist("번호 소제목을 인용구(버티컬 라인) 형식으로 직접 변환")
        return result
    _selector, items = read
    texts = [str(it.get("text", "")) for it in items]
    # 이미 인용구로 붙은 소제목(Doc 인용 붙여넣기)도 따옴표 모양일
    # 수 있어 버티컬 라인 변환 대상에 포함한다.
    candidate_idx = [i for i in find_heading_candidates(texts)
                     if not items[i].get("in_title")
                     and not items[i].get("in_table")]
    result["found"] = len(candidate_idx)
    if not candidate_idx:
        log.warn("번호 소제목 문단을 찾지 못했습니다 — Doc 소제목이 "
                 "'1. ...' 형태인지 확인하세요")
        log.checklist("소제목 형식이 맞는지 확인 (번호 소제목 미감지)")
        return result

    # 같은 문구가 반복돼도 순서대로 처리하도록 등장 횟수를 센다.
    occurrences: dict[str, int] = {}
    for idx in candidate_idx:
        text = texts[idx]
        occurrence = occurrences.get(text, 0)
        occurrences[text] = occurrence + 1
        method = _convert_one_heading(page, text, occurrence, log)
        if method:
            result["converted"].append({"text": text, "method": method})
            log.step("heading_convert")
        else:
            result["failed"].append(text)
            log.warn(f"소제목 변환 실패(원문 유지): {text[:50]}")
            log.checklist(f"소제목 직접 변환 필요: {text[:50]}")
    return result


def _convert_one_heading(page, text: str, occurrence: int,
                         log: RunLog) -> str:
    """소제목 1개를 변환하고 성공한 방식 이름을 돌려준다. 실패하면 ''."""
    def current() -> tuple[str, dict | None]:
        read = _read_paragraphs(page)
        if read is None:
            return ".se-text-paragraph", None
        selector, items = read
        return selector, _find_paragraph(items, text, occurrence)

    selector, para = current()
    if para is None:
        return ""

    # 1순위: 인용구 변환 → 스타일 버튼에서 버티컬 라인 선택.
    # 이미 인용구인 문단은 변환을 건너뛰고 모양만 바꾼다.
    if para.get("in_quote") or \
            _apply_paragraph_style(page, selector, para, "quotation"):
        selector, para = current()
        if _is_converted(para, "quotation"):
            if para is not None and float(para.get("border_left") or 0) >= 2:
                return "quotation_vertical"
            if para is not None and _choose_vertical_quote_style(
                    page, selector, para, log):
                _sel, after = current()
                if after is not None and \
                        float(after.get("border_left") or 0) >= 2:
                    return "quotation_vertical"
                log.warn(f"버티컬 라인 스타일을 골랐지만 왼쪽 테두리를 "
                         f"확인하지 못했습니다: {text[:50]}")
                log.checklist(f"인용구 모양이 왼쪽 세로 바인지 확인: {text[:50]}")
                return "quotation_style_unverified"
            log.warn(f"인용구로 변환했지만 버티컬 라인 모양을 확인하지 "
                     f"못했습니다 (따옴표 모양일 수 있음): {text[:50]}")
            log.checklist(f"인용구 클릭 후 버티컬 라인 모양으로 변경: {text[:50]}")
            return "quotation_style_unverified"

    # 2순위 폴백: 소제목(sectionTitle) — 굵은 19px.
    selector, para = current()
    if para is not None and not para.get("in_quote") and \
            _apply_paragraph_style(page, selector, para, "sectionTitle"):
        _sel, after = current()
        if _is_converted(after, "sectionTitle"):
            log.warn(f"소제목을 인용구 대신 소제목 서식(굵은 "
                     f"{HEADING_FONT_SIZE}px)으로 변환했습니다: {text[:50]}")
            log.checklist(f"소제목 왼쪽 세로 바 모양인지 확인: {text[:50]}")
            return "section_title"

    # 3순위 폴백: 굵게+19px.
    selector, para = current()
    if para is not None and not para.get("in_quote") and \
            _apply_bold_size(page, selector, para):
        _sel, after = current()
        if _is_converted(after, "bold_size"):
            log.warn(f"소제목을 굵게+{HEADING_FONT_SIZE}px로 "
                     f"변환했습니다: {text[:50]}")
            log.checklist(f"소제목 왼쪽 세로 바 모양인지 확인: {text[:50]}")
            return "bold_size"
    return ""


# ---------------------------------------------------------------- 본 흐름

def save_doc_paste_draft(doc_page, naver_page, blog_key: str,
                         doc_url: str, log: RunLog, title: str = "",
                         category: str = "", topic: str = "",
                         tags: list[str] | None = None) -> dict:
    """Doc 복사 → 네이버 붙여넣기 → 소제목 변환 → 임시저장까지만.

    반환 dict: status(saved|saved_unverified), verified, title,
    blog, pasted_chars, image_count, table_count, headings.
    중단 조건에서는 DraftAbort를 던진다. 발행은 하지 않는다.
    """
    try:
        info = get_blog(blog_key)
    except KeyError:
        raise DraftAbort(f"알 수 없는 블로그: {blog_key!r}") from None
    if info.platform != "naver":
        raise DraftAbort(
            f"{info.name}은(는) 네이버 블로그가 아니라 Doc 복사·"
            "붙여넣기 모드를 쓸 수 없습니다 (부의 캔버스·원더코드만 가능)")
    normalized_url = parse_doc_url(doc_url)

    copied = _copy_from_doc(doc_page, normalized_url, log)
    final_title = (title or "").strip() or copied["title"]
    if not final_title:
        raise DraftAbort(
            "글 제목을 정하지 못해 중단합니다. Doc 문서 제목이 "
            "비어 있으면 제목을 직접 지정해 다시 실행하세요 "
            "(CLI --title, GUI 제목 칸). 네이버에는 아직 아무것도 "
            "입력하지 않았습니다.")

    _bring_to_front(naver_page)
    naver_page.goto(info.write_url)
    naver_page.wait_for_timeout(1500)
    _dismiss_continue_popup(naver_page, log)
    check_common_aborts(naver_page)
    _dismiss_help_panel(naver_page, log)
    verify_naver_account(naver_page, info,
                         editor_selectors=SELECTORS["title"], log=log)
    log.step("open_editor")
    log.step("check_account")

    save_count_before = _save_count(naver_page)
    _input_title(naver_page, final_title)
    log.step("title")
    _focus_body_end(naver_page)

    before_text = body_text(naver_page)
    images_before = count_of(naver_page, SELECTORS["image_block"])
    tables_before = count_of(naver_page, SELECTORS["table_block"])
    naver_page.keyboard.press("Control+v")
    naver_page.wait_for_timeout(2500)
    pace()
    log.step("paste_doc")

    after_text = body_text(naver_page)
    if copied["marker_set"] and copied["marker"] in after_text:
        raise DraftAbort(
            "붙여넣기 결과에 클립보드 확인 표시가 그대로 있어 "
            "중단합니다 — Doc 복사가 되지 않은 것입니다. 임시저장"
            "하지 않았으니, Doc 복사 권한과 로그인 계정을 확인한 "
            "뒤 다시 실행하세요 (중복 임시저장 없음).")
    pasted_chars = max(0, len(after_text) - len(before_text))
    clipboard_text = copied["clipboard_text"] or ""
    # Doc 첫 줄이 제목과 같은 경우가 많아, 제목과 다른 본문 줄로
    # 확인한다 (제목 입력만으로 붙여넣기 성공으로 오판 방지).
    first_line = next(
        (ln.strip() for ln in clipboard_text.splitlines()
         if len(ln.strip()) >= 4 and ln.strip() != final_title), "")
    snippet_ok = bool(first_line) and first_line[:20] in after_text
    if pasted_chars < 30 and not snippet_ok:
        raise DraftAbort(
            "붙여넣은 본문이 확인되지 않아 중단합니다 "
            f"(늘어난 글자 {pasted_chars}자). Doc 복사와 네이버 "
            "본문 포커스를 확인한 뒤 다시 실행하세요. 임시저장하지 "
            "않았습니다.")
    if clipboard_text and not snippet_ok:
        log.warn("붙여넣은 본문에서 Doc 첫 줄을 확인하지 못했습니다 "
                 "— 발행 전 본문 시작 부분을 확인하세요")
        log.checklist("본문 첫 줄이 Doc 원고와 같은지 확인")
    check_common_aborts(naver_page)

    image_count = count_of(naver_page, SELECTORS["image_block"]) \
        - images_before
    table_count = count_of(naver_page, SELECTORS["table_block"]) \
        - tables_before
    if image_count > 0:
        log.warn(f"Doc 이미지가 {image_count}개 붙여넣어진 것으로 "
                 "보입니다 (실화면 미검증 — 깨진 이미지가 없는지 확인)")
        log.checklist("붙여넣은 이미지가 깨지지 않았는지 확인")
    if table_count > 0:
        log.checklist("붙여넣은 표 모양 확인")
    log.checklist("Doc 머리말·제목이 본문에 중복으로 들어가지 않았는지 확인")

    headings = convert_numbered_headings(naver_page, log)

    if category or topic or tags:
        pkg_like = SimpleNamespace(
            title=final_title,
            meta={"category": category or "", "topic": topic or "",
                  "tags": list(tags or [])})
        _set_category_topic_tags(naver_page, pkg_like, log)
    else:
        log.checklist("카테고리·주제·태그 직접 설정 (지정하지 않음)")

    check_common_aborts(naver_page)
    if save_count_before is None:
        # 개수 버튼이 본문 입력 후에야 나타나는 화면 대비 재확인.
        save_count_before = _save_count(naver_page)
    _click_save_draft(naver_page)
    log.step("save_draft")
    naver_page.wait_for_timeout(2000)

    save_count_after = _save_count(naver_page)
    verified = save_count_before is not None \
        and save_count_after is not None \
        and save_count_after > save_count_before
    if verified:
        log.step("verify_save_count")
    else:
        verified = _verify_in_draft_list(naver_page, info,
                                         final_title, log)
    return {
        "status": "saved" if verified else "saved_unverified",
        "verified": verified,
        "title": final_title,
        "blog": blog_key,
        "doc_url": normalized_url,
        "pasted_chars": pasted_chars,
        "image_count": image_count,
        "table_count": table_count,
        "headings": headings,
    }
