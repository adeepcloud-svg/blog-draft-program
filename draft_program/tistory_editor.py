"""티스토리 새 글 작성 → 임시저장 드라이버 (낙찰해적단·바디 리바이브).

실제 티스토리 에디터 구조(2026-12-17 실측): 제목
#post-title-inp, 본문은 TinyMCE iframe(#editor-tistory_ifr).
카테고리(#category-btn 드롭다운)와 태그(#tagText)는 네이버와 달리
에디터 본화면에 있어 완료 패널을 열지 않고 설정한다. 완료 버튼은
발행 패널을 여는 버튼이라 누르지 않는다.
표 버튼(인용·링크 사이 격자 아이콘)을 누르면 10×10 격자
선택창이 뜨고, 원하는 크기(표시 '열 x 행')를 클릭하면 그
크기의 빈 표가 삽입된다. 셀 입력은 Tab으로 다음 셀로 이동하고
마지막 셀에서 Tab을 누르면 행이 추가된다. 표는 이 격자 방식을
1순위로 쓰고, 격자 UI를 못 찾을 때만 TinyMCE insertContent로
폴백한다. 어느 쪽이든 삽입 전후 표·셀 수를 검증한다.

핵심 특칙 (사고 이력 때문에 절대 바꾸지 말 것):
- 새 글만 쓴다. 진입은 write_url(/manage/newpost/)뿐이며 기존 글
  수정·재저장 기능은 이 모듈에 없다.
- 저장 후 에디터로 다시 열지 않는다. 브라우저 에디터 재저장 시
  본문 이미지가 소실된 사고가 2회 있었다. 장수 검증은 저장 전
  에디터 img 수로 하고, 저장 후에는 글 목록에서 제목 존재만 본다.
- 임시저장까지만. 발행/완료 버튼은 누르지 않는다 (browser_common의
  금지 문구 차단을 그대로 쓴다). 대표 이미지가 완료 패널 안에만
  있어 못 찾으면 경고만 남기고 본문 첫 이미지로 대체하지 않는다.
- 비밀번호를 입력하지 않는다. 카카오 로그인 화면이면 중단한다.
- 장수·표 수 불일치 시 저장하지 않고 중단한다. 카테고리를 못
  찾으면 경고+체크리스트만 남기고 임시저장은 진행한다 (본문 입력
  보호). 자동 재시도 없음 (중복 임시저장 방지).

page는 Playwright Page 또는 가짜 페이지이며, browser_common
docstring의 Page API 표면만 사용한다.
"""
from __future__ import annotations

from pathlib import Path

from .blogs import get_blog
from .browser_common import (
    DraftAbort,
    assert_click_allowed,
    body_text,
    choice_match_tier,
    check_common_aborts,
    click_save_draft,
    count_of,
    first_visible,
    pace,
)
from .html_render import blocks_to_html
from .markdown_parse import (Block, clean_blocks, extract_related,
                             merge_related, parse_post, plain,
                             sanitize_tags)
from .package import Package
from .plan import PlanError, build_full_plan
from .shopping import apply_insertions, select_products

# TODO(노트북 첫 실행): 아래 후보를 실제 티스토리 에디터 화면과 대조해
# 확정할 것. 확정 전까지는 못 찾으면 중단하는 쪽이 안전하다.
SELECTORS: dict[str, list[str]] = {
    "title": [
        "#post-title-inp",
        "textarea[placeholder*='제목']",
        "input[placeholder*='제목']",
        "#post-title",
        "textarea.title",
        "input[name='title']",
    ],
    "body": [
        "#tinymce",
        "body.mce-content-body",
        "div[contenteditable='true']",
        ".mce-content-body",
        "div.editor-content[contenteditable]",
        "[data-placeholder][contenteditable='true']",
    ],
    # 본문 이미지 첨부 버튼 후보 (텍스트 후보는 ATTACH_TEXTS)
    "attach_button": [
        "#attach-image",
        "button[aria-label*='사진']",
        "button[aria-label*='이미지']",
        "button[title*='사진']",
        "button[title*='이미지']",
        ".btn-attach-image",
    ],
    "file_input": [
        "input[type='file'][accept*='image']",
        "input[type='file']",
    ],
    # 대표/썸네일 전용 파일 입력 후보 (본문 첨부 입력과 구분되는 것만)
    "representative_input": [
        "input#thumbnail[type='file']",
        "input[name='thumbnail'][type='file']",
        ".thumbnail input[type='file']",
        "[class*='thumb'] input[type='file']",
        "[class*='representative'] input[type='file']",
    ],
    "category": [
        "#category-btn",
        "select[name='category']",
        "#category",
        "select.category",
        "button[aria-label*='카테고리']",
        ".category-select",
        "[class*='category'] button",
    ],
    # 표 버튼 (실측: 인용·링크 사이 격자 아이콘 '테이블')
    "table_button": [
        "button[aria-label*='테이블']",
        "button[title*='테이블']",
        "button:has(.mce-i-table)",
        "button[aria-label*='표']",
        "[class*='toolbar'] [class*='table'] button",
    ],
    # 10x10 격자 선택창의 칸 (TinyMCE 표준 .mce-grid)
    "table_grid_cell": [
        ".mce-grid a",
        ".mce-grid td",
        ".mce-grid [role='button']",
        "[class*='table-grid'] td",
        "[class*='table-picker'] td",
    ],
    # 카테고리 드롭다운 옵션 (본문/사이드바 동명 텍스트와 구분)
    "category_option": [
        "#category-list li",
        ".category-list li",
        "[class*='category'] li",
        "[class*='category'] a",
    ],
    "tag_input": [
        "#tagText",
        "input[placeholder*='태그']",
        "#tag",
        "input[name='tag']",
        ".tag-input input",
        "input[placeholder*='tag']",
    ],
}

ATTACH_TEXTS = ["사진", "이미지", "첨부"]
REPRESENTATIVE_TEXTS = ["대표 이미지", "대표이미지", "썸네일"]
# 카카오 로그인 화면으로 판단하는 신호 (비밀번호 입력 금지 → 중단)
KAKAO_LOGIN_TEXTS = ["카카오계정으로 로그인", "카카오 로그인"]
KAKAO_LOGIN_URL_PARTS = ["accounts.kakao.com", "/auth/login"]

# TinyMCE API로 본문 끝에 HTML을 삽입하고 전후 표/이미지 수를 돌려준다.
# 티스토리 본문은 iframe 안이라 메인 페이지 querySelector로는 닿지 않는다.
_TINYMCE_INSERT_JS = """
(arg) => {
  const ed = window.tinymce && window.tinymce.activeEditor;
  if (!ed || !ed.initialized || !ed.getBody()) return null;
  const body = ed.getBody();
  const before = {
    tables: body.querySelectorAll('table').length,
    cells: body.querySelectorAll('td,th').length,
    images: body.querySelectorAll('img').length};
  ed.focus();
  ed.selection.select(body, true);
  ed.selection.collapse(false);
  ed.insertContent(arg.html);
  if (ed.undoManager) ed.undoManager.add();
  ed.fire('change');
  ed.setDirty(true);
  return {before: before, after: {
    tables: body.querySelectorAll('table').length,
    cells: body.querySelectorAll('td,th').length,
    images: body.querySelectorAll('img').length}};
}
"""

_TINYMCE_COUNTS_JS = """
() => {
  const ed = window.tinymce && window.tinymce.activeEditor;
  if (!ed || !ed.initialized || !ed.getBody()) return null;
  const body = ed.getBody();
  return {tables: body.querySelectorAll('table').length,
          cells: body.querySelectorAll('td,th').length,
          images: body.querySelectorAll('img').length};
}
"""

# TinyMCE 본문 끝으로 캐럿 이동 (격자 표를 본문 끝에 넣기 위해).
_TINYMCE_CARET_END_JS = """
() => {
  const ed = window.tinymce && window.tinymce.activeEditor;
  if (!ed || !ed.initialized || !ed.getBody()) return null;
  ed.focus();
  ed.selection.select(ed.getBody(), true);
  ed.selection.collapse(false);
  return true;
}
"""

# 마지막 표의 셀 텍스트 목록 (격자 입력 내용 검증용).
_TINYMCE_LAST_TABLE_TEXTS_JS = """
() => {
  const ed = window.tinymce && window.tinymce.activeEditor;
  if (!ed || !ed.initialized || !ed.getBody()) return null;
  const ts = ed.getBody().querySelectorAll('table');
  const t = ts[ts.length - 1];
  if (!t) return null;
  return Array.from(t.querySelectorAll('td,th'))
    .map(td => (td.innerText || '').trim());
}
"""

# 본문 끝에 캐럿을 놓고 HTML을 삽입한다. 성공 여부를 bool로 돌려준다.
_INSERT_HTML_JS = """
(arg) => {
  const el = document.querySelector(arg.selector);
  if (!el) return false;
  el.focus();
  const sel = window.getSelection();
  sel.selectAllChildren(el);
  sel.collapseToEnd();
  return document.execCommand('insertHTML', false, arg.html);
}
"""


def _require_selector(page, selectors: list[str], what: str):
    """(로케이터, 실제로 맞은 셀렉터) 반환. 없으면 중단."""
    for sel in selectors:
        loc = first_visible(page, [sel])
        if loc is not None:
            return loc, sel
    raise DraftAbort(
        f"{what}을(를) 찾지 못해 중단: 후보 {selectors} "
        "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")


def _check_logged_in(page) -> None:
    url = page.url or ""
    text = body_text(page)
    if any(p in url for p in KAKAO_LOGIN_URL_PARTS) or \
            any(t in text for t in KAKAO_LOGIN_TEXTS):
        raise DraftAbort(
            "카카오 로그인 화면입니다 — 비밀번호를 입력하지 않고 중단합니다. "
            "사용자가 직접 로그인한 뒤 재실행하세요")


def _tinymce_counts(page) -> dict | None:
    try:
        counts = page.evaluate(_TINYMCE_COUNTS_JS)
    except Exception:
        return None
    if isinstance(counts, dict) and "tables" in counts:
        return counts
    return None


def _body_img_count(page, body_selector: str) -> int:
    counts = _tinymce_counts(page)
    if counts is not None:
        return int(counts.get("images", 0))
    return count_of(page, [f"{body_selector} img",
                           ".mce-content-body img",
                           "div[contenteditable='true'] img"])


def _table_count(page, body_selector: str) -> int:
    counts = _tinymce_counts(page)
    if counts is not None:
        return int(counts.get("tables", 0))
    return count_of(page, [f"{body_selector} table",
                           ".mce-content-body table",
                           "div[contenteditable='true'] table"])


def _cell_count(page, body_selector: str) -> int:
    counts = _tinymce_counts(page)
    if counts is not None:
        return int(counts.get("cells", 0))
    return count_of(page, [f"{body_selector} td", f"{body_selector} th",
                           ".mce-content-body td", ".mce-content-body th",
                           "div[contenteditable='true'] td"])


def _segment_plain_text(blocks: list[Block]) -> str:
    """타이핑 폴백용 평문. 표는 ' | '로 펼치며 구조가 깨진다."""
    parts: list[str] = []
    for b in blocks:
        if b.kind in ("subtitle", "heading", "paragraph", "quote"):
            parts.append(plain(b.text))
        elif b.kind == "bullets":
            parts.append("\n".join(f"- {plain(i)}" for i in b.items))
        elif b.kind == "table":
            parts.append("\n".join(
                " | ".join(plain(c) for c in row) for row in b.rows))
        elif b.kind == "hr":
            parts.append("---")
    return "\n\n".join(p for p in parts if p)


def _insert_table_grid(page, body_loc, body_selector: str,
                       block: Block, log) -> bool:
    """격자 선택(10×10)으로 표를 넣고 Tab으로 셀을 채운다 (실측 방식).

    True: 표가 정확히 들어감. False: 격자 UI를 못 찾아 아무것도
    안 들어감 — HTML 삽입으로 폴백해도 안전. DraftAbort: 표가
    들어갔는데 크기·내용이 원고와 다름.
    열이 10개를 넘는 표는 격자로 못 만들어 False (HTML 폴백).
    행이 10개를 넘으면 마지막 셀 Tab 행 추가로 이어서 채운다.
    """
    rows = [[plain(c) for c in row] for row in block.rows]
    n_rows, n_cols = len(rows), len(rows[0])
    if n_cols > 10:
        log.warn(f"표 열 {n_cols}개는 격자(최대 10열)로 못 만들어 "
                 "HTML 삽입으로 진행합니다")
        return False
    button = first_visible(page, SELECTORS["table_button"])
    if button is None:
        return False
    before_tables = _table_count(page, body_selector)
    before_cells = _cell_count(page, body_selector)
    # 본문 끝으로 캐럿 (표가 엉뚱한 위치에 들어가지 않게)
    try:
        page.evaluate(_TINYMCE_CARET_END_JS)
    except Exception:
        try:
            body_loc.click()
            page.keyboard.press("Control+End")
        except Exception:
            pass
    pace(0.4)
    assert_click_allowed("테이블")
    button.click()
    pace()
    grid_loc, grid_cols = None, 0
    for sel in SELECTORS["table_grid_cell"]:
        try:
            loc = page.locator(sel)
            total = loc.count()
        except Exception:
            continue
        root = int(total ** 0.5)
        if total >= 4 and root * root == total:
            grid_loc, grid_cols = loc, root
            break
    if grid_loc is None:
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        log.warn("표 격자 선택창을 찾지 못해 HTML 삽입으로 진행합니다")
        return False
    pick_rows = min(n_rows, grid_cols)
    target = grid_loc.nth((pick_rows - 1) * grid_cols + (n_cols - 1))
    try:
        if hasattr(target, "hover"):
            target.hover()
            pace(0.3)
    except Exception:
        pass
    target.click()
    pace()
    if _table_count(page, body_selector) != before_tables + 1:
        raise DraftAbort(
            "격자 선택 후 표 개수가 기대와 달라 중단합니다 "
            f"({before_tables}개 → {_table_count(page, body_selector)}개)")
    got_cells = _cell_count(page, body_selector) - before_cells
    if got_cells != pick_rows * n_cols:
        raise DraftAbort(
            f"격자로 만든 표 셀 수가 달라 중단합니다 (기대 "
            f"{pick_rows}행×{n_cols}열={pick_rows * n_cols}칸, "
            f"실제 {got_cells}칸 — 깨진 표는 저장하지 않음)")
    # 셀 채우기: 삽입 직후 캐럿은 첫 셀. Tab으로 다음 셀 이동,
    # 마지막 셀에서 Tab이면 새 행이 생겨 10행 초과도 이어진다.
    flat = [c for row in rows for c in row]
    for i, cell in enumerate(flat):
        if cell:
            page.keyboard.type(cell)
        if i < len(flat) - 1:
            page.keyboard.press("Tab")
            pace(0.15)
    pace()
    got_cells = _cell_count(page, body_selector) - before_cells
    if got_cells != n_rows * n_cols:
        raise DraftAbort(
            f"표 셀 입력 후 셀 수가 원고와 달라 중단합니다 (원고 "
            f"{n_rows}행×{n_cols}열={n_rows * n_cols}칸, 화면 "
            f"{got_cells}칸)")
    try:
        texts = page.evaluate(_TINYMCE_LAST_TABLE_TEXTS_JS)
    except Exception:
        texts = None
    if isinstance(texts, list) and len(texts) == len(flat):
        norm = lambda t: " ".join(str(t).split())  # noqa: E731
        mismatch = [i for i, (a, b) in enumerate(zip(texts, flat))
                    if norm(a) != norm(b)]
        if mismatch:
            raise DraftAbort(
                f"격자 표 내용이 원고와 달라 중단합니다 "
                f"({len(mismatch)}칸 불일치, 첫 불일치 "
                f"{mismatch[0] + 1}번째 칸: 화면 "
                f"{texts[mismatch[0]]!r} vs 원고 {flat[mismatch[0]]!r})")
    log.warn("표는 격자 선택으로 넣었습니다 — 발행 전 표 모양을 "
             "눈으로 확인하세요")
    try:
        page.evaluate(_TINYMCE_CARET_END_JS)
    except Exception:
        pass
    pace()
    return True


def _insert_segment(page, body_loc, body_selector: str,
                    blocks: list[Block], log, preset=None) -> None:
    """구간 삽입: 표는 격자 선택 1순위, 나머지는 HTML 삽입."""
    pending: list[Block] = []
    for block in blocks:
        if block.kind == "table":
            _insert_html_segment(page, body_loc, body_selector,
                                 pending, log, preset)
            pending = []
            if not _insert_table_grid(page, body_loc, body_selector,
                                      block, log):
                _insert_html_segment(page, body_loc, body_selector,
                                     [block], log, preset)
        else:
            pending.append(block)
    _insert_html_segment(page, body_loc, body_selector, pending, log, preset)


def _insert_html_segment(page, body_loc, body_selector: str,
                         blocks: list[Block], log, preset=None) -> None:
    """텍스트/표 구간을 본문 끝에 HTML로 삽입. 실패 시 타이핑 폴백."""
    if not blocks:
        return
    html_chunk = blocks_to_html(blocks, preset=preset)
    expected_tables = sum(1 for b in blocks if b.kind == "table")
    expected_cells = sum(len(r) for b in blocks if b.kind == "table"
                         for r in b.rows)
    # 1순위: TinyMCE API (iframe 본문에 정확히 들어가고 표가 유지됨)
    try:
        result = page.evaluate(_TINYMCE_INSERT_JS, {"html": html_chunk})
    except Exception:
        result = None
    if isinstance(result, dict) and "after" in result:
        got_tables = result["after"]["tables"] - result["before"]["tables"]
        got_cells = result["after"]["cells"] - result["before"]["cells"]
        if got_tables != expected_tables or got_cells != expected_cells:
            raise DraftAbort(
                f"티스토리 표 삽입 검증 실패로 중단합니다 (기대 표 "
                f"{expected_tables}개/{expected_cells}칸, 실제 {got_tables}개/"
                f"{got_cells}칸 — 깨진 상태로 저장하지 않음)")
        pace()
        return
    if result is True:  # 가짜 페이지 등 단순 성공 신호
        pace()
        return
    # 2순위: 같은 문서 안 contenteditable에 insertHTML
    inserted = False
    try:
        inserted = bool(page.evaluate(
            _INSERT_HTML_JS, {"selector": body_selector, "html": html_chunk}))
    except Exception:
        inserted = False
    if inserted:
        pace()
        return
    # 폴백: 표 구조·서식이 깨질 수 있다. 표가 있으면 저장 전 표 수
    # 검증에서 걸려 저장 없이 중단되므로 조용히 잘못 저장되지는 않는다.
    if any(b.kind == "table" for b in blocks):
        log.warn("insertHTML 실패로 타이핑 폴백 — 표 구조가 깨져 "
                 "저장 전 검증에서 중단될 수 있습니다")
    else:
        log.warn("insertHTML 실패로 타이핑 폴백 — 서식이 단순화될 수 있습니다")
    body_loc.click()
    page.keyboard.press("Control+End")
    page.keyboard.type(_segment_plain_text(blocks))
    page.keyboard.press("Enter")
    pace()


def _attach_file(page, path: Path, what: str) -> None:
    """첨부 버튼+파일 선택창 우선, 없으면 파일 입력에 직접 설정."""
    button = first_visible(page, SELECTORS["attach_button"])
    if button is None:
        # 첨부 드롭다운(#mceu_0-open)을 열어야 사진 항목이 보이는 화면
        opener = first_visible(page, ["#mceu_0-open"])
        if opener is not None:
            try:
                opener.click()
                pace(0.5)
                button = first_visible(page, SELECTORS["attach_button"])
            except Exception:
                button = None
    if button is None:
        for text in ATTACH_TEXTS:
            loc = page.get_by_text(text, exact=True)
            if loc.count() > 0 and loc.first.is_visible():
                assert_click_allowed(text)
                button = loc.first
                break
    if button is not None:
        with page.expect_file_chooser() as chooser:
            button.click()
        chooser.value.set_files(str(path))
        pace(1.5)
        return
    for sel in SELECTORS["file_input"]:
        loc = page.locator(sel)
        if loc.count() > 0:
            # 숨은 파일 입력은 is_visible이 false라 first_visible을 쓰지 않는다.
            loc.first.set_input_files(str(path))
            pace(1.5)
            return
    raise DraftAbort(
        f"{what} 첨부 수단을 찾지 못해 중단: 버튼 후보 "
        f"{SELECTORS['attach_button']} / 텍스트 {ATTACH_TEXTS} / "
        f"파일 입력 {SELECTORS['file_input']} "
        "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")


def _attach_body_image(page, body_selector: str, path: Path,
                       index: int, total: int) -> None:
    """본문 이미지 1장 첨부 후 에디터 img 수 증가를 확인한다."""
    if not path.is_file():
        raise DraftAbort(f"본문 이미지 파일이 없어 중단: {path}")
    before = _body_img_count(page, body_selector)
    _attach_file(page, path, f"본문 이미지 {index}/{total}({path.name})")
    after = _body_img_count(page, body_selector)
    if after <= before:
        # 업로드 지연일 수 있어 한 번만 더 기다려 본다 (재첨부는 하지 않음).
        page.wait_for_timeout(2000)
        after = _body_img_count(page, body_selector)
    if after <= before:
        raise DraftAbort(
            f"본문 이미지 {index}/{total}({path.name}) 첨부 후 에디터 img 수가 "
            f"늘지 않아 중단 (전 {before} → 후 {after}) — 재첨부 반복 금지, "
            "화면을 확인하세요")
    # 다음 구간이 이미지 뒤 새 문단에 들어가도록 캐럿을 끝으로 보낸다.
    try:
        page.keyboard.press("Control+End")
        page.keyboard.press("Enter")
    except Exception:
        pass
    pace()


def _attach_representative(page, pkg: Package, log) -> bool:
    """thumb_final.png를 대표/썸네일 설정에 첨부 시도. 실패해도 중단 아님.

    못 찾으면 경고만 남긴다. 본문 첫 이미지로 대체하지 않는다.
    """
    thumb = pkg.root / "thumb_final.png"
    if not thumb.is_file():
        log.warn("thumb_final.png가 없어 대표 이미지를 설정하지 못했습니다")
        log.checklist("대표 이미지(thumb_final.png) 수동 설정 필요")
        return False
    # 1) 대표 전용 파일 입력이 있으면 거기에 직접 설정
    for sel in SELECTORS["representative_input"]:
        try:
            loc = page.locator(sel)
            if loc.count() > 0:
                loc.first.set_input_files(str(thumb))
                pace(1.5)
                return True
        except Exception:
            continue
    # 2) 대표 이미지 컨트롤 클릭 → 파일 선택창
    for text in REPRESENTATIVE_TEXTS:
        try:
            loc = page.get_by_text(text, exact=False)
            if loc.count() == 0 or not loc.first.is_visible():
                continue
            assert_click_allowed(text)
            with page.expect_file_chooser() as chooser:
                loc.first.click()
            chooser.value.set_files(str(thumb))
            pace(1.5)
            return True
        except Exception:
            continue
    log.warn("대표/썸네일 설정 위치를 찾지 못해 대표 이미지를 설정하지 "
             "못했습니다 (완료 패널 안에만 있을 수 있음 — 완료 버튼은 "
             "누르지 않음). 본문 첫 이미지로 대체하지 않았습니다")
    log.checklist("대표 이미지(thumb_final.png) 수동 설정 필요")
    return False


def _select_category(page, category: str) -> str | None:
    """본화면 카테고리 드롭다운에서 고르고 고른 옵션명을 돌려준다.

    정확 일치가 없으면 접두/포함 일치 후보가 유일할 때만 고른다
    (meta '부동산 경매' → 실제 '부동산' 같은 잘린 이름 대응).
    못 찾으면 None — 호출 쪽이 경고만 남기고 임시저장을 진행한다
    (본문 입력이 끝난 뒤 중단하면 입력이 날아간다).
    """
    if not category:
        return None
    loc, _ = _require_selector(page, SELECTORS["category"], "카테고리 선택란")
    try:
        shown = loc.inner_text().strip()
        if choice_match_tier(category, shown) == 0:
            return shown  # 이미 선택돼 있음
    except Exception:
        pass
    loc.click()
    pace()
    # 옵션 목록 안에서 먼저 찾고, 없을 때만 전체 텍스트로 폴백한다
    # (본문·사이드바에 같은 이름이 있어도 엉뚱하게 누르지 않기 위해).
    exact = None
    fuzzy: list[tuple[int, str, object]] = []
    seen: set[str] = set()
    for sel in SELECTORS["category_option"]:
        options = page.locator(sel)
        for i in range(options.count()):
            opt = options.nth(i)
            try:
                text = opt.inner_text().strip()
            except Exception:
                continue
            if not text or text in seen:
                continue
            seen.add(text)
            tier = choice_match_tier(category, text)
            if tier == 0 and exact is None:
                exact = (text, opt)
            elif tier is not None:
                fuzzy.append((tier, text, opt))
    picked = exact
    if picked is None and fuzzy:
        fuzzy.sort(key=lambda x: x[0])
        best = [f for f in fuzzy if f[0] == fuzzy[0][0]]
        if len({f[1] for f in best}) == 1:
            picked = (best[0][1], best[0][2])
    if picked is None:
        option = page.get_by_text(category, exact=True)
        if option.count() == 0:
            try:
                loc.click()  # 드롭다운 닫기
            except Exception:
                pass
            return None
        picked = (category, option.first)
    assert_click_allowed(picked[0].splitlines()[-1].strip())
    picked[1].click()
    pace()
    try:
        shown = loc.inner_text().strip()
    except Exception:
        shown = ""
    if shown and choice_match_tier(picked[0], shown) is None:
        return None
    return picked[0]

def _enter_tags(page, tags: list[str], log) -> None:
    if not tags:
        log.warn("meta.yaml에 tags가 없어 태그를 입력하지 않았습니다")
        log.checklist("태그 수동 입력 필요")
        return
    loc, _ = _require_selector(page, SELECTORS["tag_input"], "태그 입력란")
    clean = [str(t).strip() for t in tags if str(t).strip()]
    for tag in clean:
        loc.click()
        loc.type(tag)
        loc.press("Enter")
        pace(0.4)
    shown = sum(1 for t in clean if t in body_text(page))
    if shown < len(clean):
        log.warn(f"태그 표시 확인 {shown}/{len(clean)}개 — "
                 "발행 전 태그가 다 들어갔는지 확인")
        log.checklist("태그 입력 여부 발행 전 확인")


def save_tistory_draft(page, pkg: Package, log) -> dict:
    """티스토리 새 글을 작성해 임시저장까지만 한다. 결과 요약 dict 반환.

    log는 browser_common.RunLog (step/warn/checklist 사용).
    중단 조건에서는 DraftAbort를 던지며, 그 경우 저장하지 않은 상태다
    (목록 제목 확인 실패만 저장 이후 단계라 예외 — 메시지 참고).
    """
    info = get_blog(pkg.blog)
    if info.platform != "tistory":
        raise DraftAbort(
            f"티스토리 블로그가 아닙니다: {pkg.blog} ({info.platform})")
    if "/manage/newpost" not in info.write_url:
        # 기존 글 수정 URL로 진입하는 사고를 코드 차원에서 막는다.
        raise DraftAbort(
            f"write_url이 새 글 주소(/manage/newpost/)가 아니어서 중단: "
            f"{info.write_url}")
    try:
        plan = build_full_plan(pkg)  # 패키지 검증·기대 장수/표 수
    except PlanError as e:
        raise DraftAbort(str(e)) from e
    cleaned_text, body_related = extract_related(pkg.post_text)
    related = merge_related(pkg.meta.get("related"), body_related)
    blocks, warnings = parse_post(cleaned_text)
    blocks, _notes = clean_blocks(
        blocks, pkg.title, pkg.root,
        str(pkg.thumbnail.get("image", "thumb.png")))
    for _n in _notes:
        log.warn(f"발행 정리: {_n}")
    if warnings:
        raise DraftAbort("post.md 경고가 있어 중단합니다: " + "; ".join(warnings))
    shopping = select_products(pkg.meta, pkg.root, pkg.post_text)
    if shopping.errors:
        raise DraftAbort("쇼핑커넥트 설정 오류: " + "; ".join(shopping.errors))
    for w in shopping.warnings:
        log.warn(f"쇼핑커넥트: {w}")
    blocks = apply_insertions(blocks, shopping)
    if shopping.insertions:
        log.checklist("쇼핑커넥트 링크와 수수료 표시가 보이는지 발행 전 확인 "
                      "(자기 링크 클릭 금지)")
    for _c in getattr(pkg, "preset_checklist", []):
        log.checklist(f"프리셋: {_c}")
    if related:
        # 본문 끝에 관련글 링크 목록으로 넣는다 (html_render가 <a>로 변환).
        blocks = blocks + [
            Block("heading", text="관련 글"),
            Block("bullets", items=[
                f"[{r['title']}]({r['url']})" for r in related]),
        ]
        log.step("related_link")
        log.checklist("관련글 링크가 눌리는지 발행 전 확인")

    # --- 진입·로그인 확인 ---
    page.goto(info.write_url)
    pace(1.5)
    check_common_aborts(page)
    _check_logged_in(page)
    log.step("open_editor")

    # --- 제목 ---
    title_loc, _ = _require_selector(page, SELECTORS["title"], "제목 입력란")
    try:
        title_loc.fill(pkg.title)
    except Exception:
        title_loc.click()
        title_loc.type(pkg.title)
    pace()
    log.step("title")

    # --- 본문: 이미지 블록을 경계로 구간 삽입 + 이미지 첨부 ---
    try:
        body_loc, body_selector = _require_selector(
            page, SELECTORS["body"], "본문 에디터")
    except DraftAbort:
        # 본문이 TinyMCE iframe 안에만 있는 실제 화면
        frame_locator = getattr(page, "frame_locator", None)
        if frame_locator is None:
            raise
        body_loc = frame_locator("#editor-tistory_ifr").locator(
            "body#tinymce")
        body_selector = "#tinymce"
    baseline_imgs = _body_img_count(page, body_selector)
    if baseline_imgs:
        log.warn(f"빈 새 글인데 본문에 img가 {baseline_imgs}개 있습니다 — "
                 "장수 검증은 이 기준값 대비 증가분으로 합니다")
    body_loc.click()
    pace(0.4)

    segment: list[Block] = []
    image_index = 0
    for block in blocks:
        if block.kind == "image":
            _insert_segment(page, body_loc, body_selector, segment, log,
                        getattr(pkg, 'preset', None) or None)
            segment = []
            image_index += 1
            _attach_body_image(page, body_selector, pkg.root / block.image,
                               image_index, plan.body_image_count)
            log.step(f"body_image_{image_index}")
        else:
            segment.append(block)
    _insert_segment(page, body_loc, body_selector, segment, log,
                        getattr(pkg, 'preset', None) or None)
    log.step("body")

    imgs_before_rep = _body_img_count(page, body_selector)

    # --- 대표 이미지 (실패해도 중단 아님, 대체 금지) ---
    representative_attached = _attach_representative(page, pkg, log)
    if representative_attached:
        log.step("representative_image")
    rep_delta = _body_img_count(page, body_selector) - imgs_before_rep
    if rep_delta > 1:
        raise DraftAbort(
            f"대표 이미지 첨부 후 본문 img가 {rep_delta}개 늘어 중단 "
            "(예상 0 또는 1) — 저장하지 않았습니다")
    representative_in_body = rep_delta == 1
    if representative_in_body:
        log.warn("대표 이미지가 본문 안에 들어간 것으로 보입니다 "
                 f"(본문 img 총 {baseline_imgs + plan.body_image_count + 1}장 "
                 f"= 기준 {baseline_imgs} + 본문 {plan.body_image_count} + 대표 1)")
        log.checklist("대표 이미지가 본문에 중복됐는지 발행 전 확인")

    # --- 카테고리·태그 (못 찾아도 경고만, 임시저장은 진행) ---
    _category = str(pkg.meta.get("category", "")).strip()
    _matched = _select_category(page, _category)
    if _matched:
        if _matched != _category:
            log.warn(f"카테고리 {_category!r}와 정확히 같은 옵션이 없어 "
                     f"{_matched!r}를 선택했습니다 — meta.yaml category를 "
                     "이 이름으로 고치세요")
            log.checklist(f"카테고리 확인: {_matched} (meta는 {_category})")
        log.step("category")
    else:
        log.warn(f"카테고리({_category!r})를 찾지 못해 설정하지 않음 — "
                 "임시저장은 진행하니 발행 전 직접 선택하세요")
        log.checklist(f"카테고리 직접 설정 필요: {_category}")
    _enter_tags(page, sanitize_tags(pkg.meta.get("tags"), pkg.title, blocks), log)
    log.step("tags")

    # --- 저장 전 검증 (불일치면 저장하지 않고 중단) ---
    check_common_aborts(page)
    expected_imgs = baseline_imgs + plan.body_image_count \
        + (1 if representative_in_body else 0)
    actual_imgs = _body_img_count(page, body_selector)
    if actual_imgs != expected_imgs:
        raise DraftAbort(
            f"저장 전 이미지 장수 불일치로 저장하지 않고 중단: "
            f"에디터 {actual_imgs}장, 기대 {expected_imgs}장 "
            f"(기준 {baseline_imgs} + 본문 {plan.body_image_count}"
            + (" + 대표 1" if representative_in_body else ", 대표 제외") + ")")
    actual_tables = _table_count(page, body_selector)
    if actual_tables != plan.table_count:
        raise DraftAbort(
            f"저장 전 표 수 불일치로 저장하지 않고 중단: "
            f"에디터 {actual_tables}개, 원고 {plan.table_count}개")
    log.step("verify_before_save")

    # --- 임시저장 (발행/완료 버튼은 누르지 않음) ---
    click_save_draft(page)
    log.step("save_draft")

    # --- 목록에서 제목만 확인 (에디터로 다시 열지 않음) ---
    page.goto(info.draft_list_url)
    pace(1.5)
    check_common_aborts(page)
    _check_logged_in(page)
    list_text = body_text(page)
    if pkg.title in list_text:
        log.step("verify_list")
    elif len(pkg.title) > 15 and pkg.title[:15] in list_text:
        log.warn("목록에서 제목 전체는 못 찾고 앞부분만 확인했습니다 "
                 "(목록에서 잘려 표시될 수 있음)")
        log.step("verify_list")
    else:
        raise DraftAbort(
            "임시저장 후 글 목록에서 제목을 찾지 못했습니다 — 저장이 됐는지 "
            "사용자가 목록에서 직접 확인하세요. 중복 방지를 위해 자동 "
            "재실행하지 마세요 (에디터로 다시 열어 확인하지도 않습니다)")

    log.checklist("발행은 사용자가 직접 (임시저장 상태)")
    if not representative_attached:
        log.checklist("대표 이미지 설정 여부 확인")
    return {
        "status": "saved",
        "verified": True,  # 목록에서 제목 확인까지 통과한 경우에만 여기 도달
        "blog": pkg.blog,
        "title": pkg.title,
        "body_image_count": plan.body_image_count,
        "table_count": plan.table_count,
        "editor_img_total": actual_imgs,
        "representative_attached": representative_attached,
        "representative_in_body": representative_in_body,
        "shopping_links": [i.product.name for i in shopping.insertions],
    }
