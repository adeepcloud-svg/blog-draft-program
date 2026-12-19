"""에디터/클립/통계/계획 통합 테스트 (오프라인 가짜 페이지).

실제 네이버/티스토리에 붙지 않는다. 검증 대상:
- 발행/공개 클릭 차단, 임시저장만 클릭
- 계정 불일치·캡챠·이미지 미증가·AI 토글 OFF 중단
- 네이버/티스토리/클립 정상 흐름 (가짜 화면)
- 4개 블로그 계획 + 클립 단계, 통계 집계·대시보드, HTML 이스케이프
실행: python tests/run_editor_tests.py
"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
time.sleep = lambda *_: None  # pace 무력화 (테스트 속도)

from fake_page import FakePage  # noqa: E402
from draft_program.browser_common import (DraftAbort, RunLog,  # noqa: E402
                                         assert_click_allowed)
from draft_program.package import load_package  # noqa: E402
from draft_program.plan import build_full_plan  # noqa: E402

ROOT = Path(__file__).parent.parent
passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


def el(text="", selectors=(), **kw):
    d = {"text": text, "selectors": set(selectors)}
    d.update(kw)
    return d


def log_tmp():
    return RunLog(Path(tempfile.mkdtemp()), "test")


# ---------- 발행 차단 ----------
for forbidden in ("발행", "공개", "게시하기", "완료", "지금 발행하기"):
    try:
        assert_click_allowed(forbidden)
        check(f"금지 클릭 차단: {forbidden}", False)
    except DraftAbort:
        check(f"금지 클릭 차단: {forbidden}", True)
assert_click_allowed("임시저장")
check("임시저장 클릭 허용", True)

# ---------- 4개 블로그 계획 ----------
for blog in ("buyi-canvas", "wondercode", "nakchal", "body-revive"):
    plan = build_full_plan(load_package(ROOT / "samples" / blog))
    check(f"{blog} 계획: 발행 단계 없음+임시저장 있음",
          "save_draft" in plan.kinds()
          and not any("publish" in k for k in plan.kinds()))

# ---------- 네이버 정상 흐름 ----------
from draft_program import naver_editor  # noqa: E402

pkg = load_package(ROOT / "samples" / "buyi-canvas")


def naver_page(account="kyoungh010", body_extra=""):
    def add_table(page):
        page.table_blocks += 1
        page._sync_counts()
        for _ in range(4):  # 샘플 표 2행×2열
            cell = el(selectors={".se-table td"})
            cell["on_click"] = lambda pg, c=cell: setattr(
                pg, "_active_cell", c)
            page.elements.append(cell)
    elements = [
        el(selectors={".se-title-text"}),
        el(selectors={".se-main-container"}),
        el(selectors={".se-image"}, count_source="images", _count=0),
        el(selectors={".se-table"}, count_source="tables", _count=0),
        el(selectors={"input[type='file'][accept*='image']"}),
        el("확인", on_click=add_table),
        el(selectors={"input[placeholder*='행']"}),
        el(selectors={"input[placeholder*='열']"}),
        el(selectors={"button[aria-label*='표']"}),
        # 카테고리·주제·태그는 발행 설정 패널 안에만 있다 (실화면 확인).
        # 상단 publish_btn은 패널만 열고, confirm_btn이 최종 발행이다.
        el(selectors={"button[class*='publish_btn']"},
           on_click=lambda page: [e.update(visible=True)
                                  for e in page.elements
                                  if e.get("panel")]),
        el(selectors={"button[class*='selectbox_button']"},
           text="카테고리 선택", visible=False, panel=True),
        el(selectors={"button[class*='selectbox_button']"},
           text="주제 선택", visible=False, panel=True),
        el(pkg.meta["category"],
           selectors={"[class*='selectbox'] li"}, visible=False, panel=True),
        el(pkg.meta["topic"],
           selectors={"[class*='selectbox'] li"}, visible=False, panel=True),
        el(selectors={"input[placeholder*='태그']"},
           visible=False, panel=True),
        el("발행", selectors={"button[class*='confirm_btn']"},
           visible=False, panel=True),
        el(selectors={"button[aria-label*='닫기']"},
           visible=False, panel=True,
           on_click=lambda page: [e.update(visible=False)
                                  for e in page.elements
                                  if e.get("panel")]),
        el(selectors={"button[class*='save_btn']"}),
        el("임시저장"),
    ]
    page = FakePage(body=f"{account} {pkg.title} {body_extra}",
                    elements=elements)
    orig_type = page.keyboard.type

    def type_into_cell(text, delay=0):
        orig_type(text, delay)
        cell = getattr(page, "_active_cell", None)
        if cell is not None:
            cell["text"] += text
    page.keyboard.type = type_into_cell
    return page


page = naver_page()
result = naver_editor.save_naver_draft(page, pkg, log_tmp())
check("네이버 임시저장 완료(가짜 화면)", result["status"].startswith("saved"))
check("네이버: 패널 열어 설정 후 닫고 임시저장, 최종 발행 미클릭",
      "button[class*='publish_btn']" in page.clicks
      and "button[aria-label*='닫기']" in page.clicks
      and "button[class*='save_btn']" in page.clicks
      and "발행" not in page.clicks
      and page.clicks.index("button[aria-label*='닫기']")
      < page.clicks.index("button[class*='save_btn']"))
check("네이버: 패널 카테고리·주제 옵션 클릭",
      pkg.meta["category"] in page.clicks
      and pkg.meta["topic"] in page.clicks)

# 카테고리 이름이 잘린 meta (실사용 사고: meta '생활 경제' vs 실제
# '생활 경제 팔렛트') — 접두 일치 유일 후보를 골라 중단 없이 저장한다
import copy as _copy
pkg_short = _copy.deepcopy(pkg)
pkg_short.meta["category"] = "생활 경제"
page = naver_page()
_log = log_tmp()
result = naver_editor.save_naver_draft(page, pkg_short, _log)
check("네이버: 잘린 카테고리명 접두 일치로 선택+저장",
      result["status"].startswith("saved")
      and "생활 경제 팔렛트" in page.clicks
      and any("생활 경제 팔렛트" in w for w in _log.data["warnings"])
      and "발행" not in page.clicks)

# 카테고리가 아예 없으면 중단하지 않고 경고+체크리스트 후 임시저장한다
pkg_none = _copy.deepcopy(pkg)
pkg_none.meta["category"] = "없는 카테고리xyz"
page = naver_page()
_log = log_tmp()
result = naver_editor.save_naver_draft(page, pkg_none, _log)
check("네이버: 카테고리 없어도 경고 후 임시저장 진행",
      result["status"].startswith("saved")
      and "button[class*='save_btn']" in page.clicks
      and any("카테고리 직접 설정" in c for c in _log.data["checklist"])
      and "발행" not in page.clicks)

# 가져오기 기본 카테고리는 실제 블로그 카테고리 이름 그대로 (잘림 방지)
from draft_program.drive_import import BLOG_DEFAULTS
check("기본 카테고리 실제 이름과 일치",
      BLOG_DEFAULTS["buyi-canvas"]["category"] == "생활 경제 팔렛트"
      and BLOG_DEFAULTS["nakchal"]["category"] == "부동산"
      and BLOG_DEFAULTS["body-revive"]["category"] == "해부학")

# 발행 패널이 안 열리면 중단하고 임시저장도 하지 않는다
page = naver_page()
for e in page.elements:
    if "button[class*='publish_btn']" in e["selectors"]:
        e["on_click"] = lambda page: None
try:
    naver_editor.save_naver_draft(page, pkg, log_tmp())
    check("네이버: 발행 패널 안 열리면 중단", False)
except DraftAbort as e:
    check("네이버: 발행 패널 안 열리면 중단",
          "패널이 열리지 않아" in str(e)
          and "button[class*='save_btn']" not in page.clicks
          and "발행" not in page.clicks)
check("네이버: 대표+본문 이미지 2장 첨부", len(page.uploaded) == 2)

# 계정 불일치 중단
try:
    naver_editor.save_naver_draft(naver_page(account="adeepcloud"), pkg, log_tmp())
    check("네이버 계정 불일치 중단", False)
except DraftAbort:
    check("네이버 계정 불일치 중단", True)

# 계정 아이디가 화면에 없어도 에디터가 열리면 통과 (실사용 회귀 방지:
# 스마트에디터에는 kyoungh010이 표시되지 않아 예전 방식은 항상 실패했다)
page = naver_page(account="")
result = naver_editor.save_naver_draft(page, pkg, log_tmp())
check("네이버: 아이디 미표시여도 에디터 진입으로 통과",
      result["status"].startswith("saved"))

# 로그인 페이지로 튕기면 중단 (로그인 후 창 안 닫고 재실행 안내)
page = naver_page(account="")
page.goto = lambda url: setattr(page, "url",
                               "https://nid.naver.com/nidlogin.login")
try:
    naver_editor.save_naver_draft(page, pkg, log_tmp())
    check("네이버 로그인 튕김 중단", False)
except DraftAbort as e:
    check("네이버 로그인 튕김 중단", "④ 임시저장 실행을 다시" in str(e))

# 권한 없음 문구면 중단
try:
    naver_editor.save_naver_draft(
        naver_page(account="", body_extra="권한이 없습니다"), pkg, log_tmp())
    check("네이버 권한 없음 중단", False)
except DraftAbort:
    check("네이버 권한 없음 중단", True)

# 캡챠 중단
try:
    naver_editor.save_naver_draft(
        naver_page(body_extra="자동입력 방지"), pkg, log_tmp())
    check("네이버 캡챠 중단", False)
except DraftAbort:
    check("네이버 캡챠 중단", True)

# 이어쓰기 안내창: '취소'를 눌러 새 글로 시작한다 ('확인'은 이전 글
# 이어쓰기라 절대 누르지 않음 — 실사용 확인)
page = naver_page(body_extra="작성 중인 글이 있습니다")
page.elements.append(el("확인"))
page.elements.append(el(
    "취소", selectors={"[role='dialog'] button"},
    on_click=lambda pg: setattr(pg, "body", pg.body.replace(
        "작성 중인 글이 있습니다", ""))))
result = naver_editor.save_naver_draft(page, pkg, log_tmp())
check("네이버 이어쓰기 창: 취소 눌러 새 글로 저장",
      result["status"].startswith("saved")
      and "취소" in page.clicks and "발행" not in page.clicks)
# 팝업만 있는 화면에서는 확인을 절대 누르지 않는다
_popup = FakePage(body="작성 중인 글이 있습니다", elements=[
    el("확인"), el("취소", on_click=lambda pg: setattr(pg, "body", ""))])
naver_editor._dismiss_continue_popup(_popup, log_tmp())
check("이어쓰기 창: 취소만 클릭, 확인 미클릭",
      _popup.clicks == ["취소"])

# 이어쓰기 창인데 취소 버튼이 없으면 이전 글 입력 방지를 위해 중단
page = naver_page(body_extra="작성 중인 글이 있습니다")
try:
    naver_editor.save_naver_draft(page, pkg, log_tmp())
    check("네이버 이어쓰기 창: 취소 없으면 중단", False)
except DraftAbort as e:
    check("네이버 이어쓰기 창: 취소 없으면 중단",
          "취소" in str(e)
          and "button[class*='save_btn']" not in page.clicks)

# 관련글: 본문 끝 섹션(제목 불릿+URL 문단)을 뽑아 링크로 넣는다.
# 이미 가져온 원고 폴더를 다시 실행해도 동작해야 한다.
pkg_rel = _copy.deepcopy(pkg)
pkg_rel.post_text = pkg.post_text + (
    "\n\n관련 글\n"
    "- 청년미래적금 총정리\n"
    "https://blog.naver.com/bbanghoon2/224512604932\n"
    "- [청년도약계좌 만기](https://blog.naver.com/bbanghoon2/224514324987)\n")
page = naver_page()
_log = log_tmp()
result = naver_editor.save_naver_draft(page, pkg_rel, _log)
check("네이버 관련글: 제목+URL이 본문에 들어감",
      result["status"].startswith("saved")
      and "청년미래적금 총정리" in page.typed_text
      and "224512604932" in page.typed_text
      and "청년도약계좌 만기" in page.typed_text
      and "224514324987" in page.typed_text
      and _log.data["steps_done"].count("related_link") >= 2)
plan_rel = build_full_plan(pkg_rel)
check("계획: 관련글 단계 있음, 날 URL 문단 단계 없음",
      plan_rel.kinds().count("related_link") >= 2
      and not any(s.kind == "paragraph" and "224512604932" in s.detail
                  for s in plan_rel.steps))

# 관련글 추출 단위 (안내문서/본문 공통)
from draft_program.markdown_parse import extract_related
_cleaned, _rel = extract_related(
    "본문\n\n관련 글\n- 제목 A\nhttps://example.com/a\n\n"
    "![body_1](body_1.png)\n")
check("관련글 추출: 섹션 제거, 뒤 이미지 유지",
      _rel == [{"title": "제목 A", "url": "https://example.com/a"}]
      and "관련 글" not in _cleaned and "body_1.png" in _cleaned)

# 이미지 첨부해도 블록 안 생기면 중단 (재첨부 없음)
page = naver_page()
page.upload_adds_image = False
try:
    naver_editor.save_naver_draft(page, pkg, log_tmp())
    check("네이버 이미지 미증가 중단", False)
except DraftAbort:
    check("네이버 이미지 미증가 중단", True)
check("이미지 실패 시 재첨부 반복 없음", len(page.uploaded) == 1)

# ---------- 표 크기 조정 (실사용 사고 회귀) ----------
# 스마트에디터는 표 버튼을 누르면 기본 3×3(9칸)이 바로 들어간다.
# 원고 8행×3열(24칸)이면 예전 코드는 셀 수 불일치로 중단했다.
from draft_program.markdown_parse import Block  # noqa: E402


def table_page(with_add_row=True, with_del=True, tab_adds_row=False,
               context_menu=False, edge_handle=False, paste=None,
               with_table_button=True, dims_unknown=False):
    state = {"rows": 0, "cols": 0}

    def cells(page):
        return [e for e in page.elements
                if ".se-table td" in e.get("selectors", set())]

    def sync(page):
        page.table_blocks = 1 if state["rows"] else 0
        page._sync_counts()

    def make_cell(page):
        cell = el(selectors={".se-table td"}, on_right_click=show_menu)
        cell["on_click"] = lambda pg, c=cell: setattr(pg, "_active_cell", c)
        page.elements.append(cell)
        return cell

    def insert_default(page):  # 표 버튼 -> 기본 3×3
        state["rows"], state["cols"] = 3, 3
        for _ in range(9):
            make_cell(page)
        sync(page)

    def show_menu(page):
        for e in page.elements:
            if e["text"] == "아래에 행 추가":
                e["visible"] = True

    def add_row(page):
        state["rows"] += 1
        for _ in range(state["cols"]):
            make_cell(page)
        for e in page.elements:
            if e["text"] == "아래에 행 추가":
                e["visible"] = False
        sync(page)

    def del_row(page):
        state["rows"] -= 1
        for e in cells(page)[-state["cols"]:]:
            page.elements.remove(e)
        sync(page)

    def del_col(page):
        state["cols"] -= 1
        for e in cells(page)[-state["rows"]:]:
            page.elements.remove(e)
        sync(page)

    elements = [
        el(selectors={".se-main-container"}),
        el(selectors={".se-table"}, count_source="tables", _count=0),
    ]
    if with_table_button:
        elements.append(el(selectors={"button[aria-label*='표']"},
                           on_click=insert_default))
    if with_add_row:
        elements.append(el(selectors={"button[aria-label*='행 추가']"},
                           on_click=add_row))
    if with_del:
        elements.append(el(selectors={"button[aria-label*='행 삭제']"},
                           on_click=del_row))
        elements.append(el(selectors={"button[aria-label*='열 삭제']"},
                           on_click=del_col))
    if context_menu:
        elements.append(el("아래에 행 추가", visible=False,
                           on_click=add_row))
    page = FakePage(body="kyoungh010", elements=elements)
    pending = {}

    def do_paste():
        html_text = pending.pop("html", "")
        import re as _re
        cell_texts = [_re.sub(r"<[^>]+>", "", c) for c in
                      _re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", html_text)]

        def make_table():
            first_row = html_text.split("</tr>")[0]
            n_cols = len(_re.findall(r"<t[hd][ >]", first_row))
            state["cols"] = n_cols
            state["rows"] = len(cell_texts) // n_cols
            for t in cell_texts:
                page.elements.append(el(t, selectors={".se-table td"}))
            sync(page)

        def contaminate():  # 표 변환 거부 -> 셀 텍스트만 본문에 박힘
            chunk = "\n".join(cell_texts)
            page.typed_text += chunk
            pending["chunk"] = chunk

        if paste == "retry_ok":
            # 첫 붙여넣기(이벤트)는 무반응, 다음 방식(클립보드)에서 성공
            state["paste_calls"] = state.get("paste_calls", 0) + 1
            if state["paste_calls"] >= 2:
                make_table()
        elif paste in ("ok", "event_ok",
                       "event_ok_clipboard_text",
                       "event_text_clipboard_ok"):
            # event_text_clipboard_ok: 이벤트는 오염, 클립보드는 성공
            if paste == "event_text_clipboard_ok" and \
                    pending.get("via") == "event":
                contaminate()
            else:
                make_table()
        elif paste == "simple_ok":
            # 스타일 HTML(th/StartFragment)은 거부, 단순 HTML만 표로 변환
            if "<th" in html_text or "StartFragment" in html_text:
                contaminate()
            else:
                make_table()
        elif paste == "wrong":  # 붙여넣었는데 3x3으로 깨져 들어감
            state["rows"], state["cols"] = 3, 3
            for _ in range(9):
                page.elements.append(el(selectors={".se-table td"}))
            sync(page)
        elif paste == "text":  # 표가 아닌 텍스트로 박힘
            contaminate()

    def fake_evaluate(js, arg=None):
        if "navigator.clipboard.write" in js:
            page._clipboard_arg = arg or {}
            if paste is None or paste == "event_ok":
                return False  # 클립보드 쓰기 거부 흉내
            pending.update(arg or {})
            pending["via"] = "clipboard"
            return True
        if "ClipboardEvent" in js:
            # 레퍼런스 방식: [html, text] 리스트 인자, defaultPrevented 반환
            if paste in ("ok", "event_ok", "retry_ok", "wrong", "text",
                         "event_ok_clipboard_text",
                         "event_text_clipboard_ok", "simple_ok"):
                html_text, plain_text = (arg or ["", ""])[:2]
                page._event_arg = {"html": html_text, "plain": plain_text}
                pending.update(page._event_arg)
                pending["via"] = "event"
                do_paste()
                return True
            return False  # 에디터가 이벤트를 받지 않는 화면 흉내
        if "anchorNode" in js:  # 커서 상태: 빈 본문 문단 안
            return {"in_text": True, "empty": True}
        if "closest('.se-table')" in js:  # 커서 이동
            return True
        if "rowBounds" in js:  # 표 기하 (행 높이 100, 열 너비 200)
            if not edge_handle or not state["rows"]:
                return None
            rows_n, cols_n = state["rows"], state["cols"]
            return {"x": 100, "y": 100, "width": 200 * cols_n,
                    "height": 100 * rows_n, "right": 100 + 200 * cols_n,
                    "bottom": 100 + 100 * rows_n,
                    "rowBounds": [100 + 100 * (i + 1)
                                  for i in range(rows_n)],
                    "colBounds": [100 + 200 * (i + 1)
                                  for i in range(cols_n)],
                    "rows": rows_n, "cols": cols_n}
        if "[class*=add]" in js:  # 핸들 DOM 후보 없음 -> 좌표 폴백
            return []
        if "slice(0, 120)" in js:  # 실패 진단 덤프
            return []
        if "td.innerText" in js:  # 마지막 표 셀 텍스트
            if dims_unknown:
                return None  # DOM 표 탐색 실패 흉내 (셀은 잡힘)
            return [e["text"] for e in cells(page)]
        if dims_unknown and "getClientRects" in js:
            return None  # 행/열 DOM 조회 실패 흉내
        return ({"rows": state["rows"], "cols": state["cols"],
                 "cells": state["rows"] * state["cols"]}
                if state["rows"] else None)
    page.evaluate = fake_evaluate
    orig_press_paste = page.keyboard.press

    def press_paste(key):
        orig_press_paste(key)
        if key == "Control+v" and "html" in pending:
            do_paste()
        elif key == "Control+z" and pending.get("chunk"):
            # 텍스트로 박힌 붙여넣기를 되돌리는 에디터 undo 흉내
            page.typed_text = page.typed_text.replace(
                pending.pop("chunk"), "", 1)
    page.keyboard.press = press_paste
    orig_type = page.keyboard.type

    def type_into_cell(text, delay=0):
        orig_type(text, delay)
        cell = getattr(page, "_active_cell", None)
        if cell is not None:
            cell["text"] += text
    page.keyboard.type = type_into_cell
    if edge_handle:
        def handle_click(x, y):
            # 실측: 왼쪽 경계 + 버튼, 맨 아래 +를 누르면 행 추가
            bottom = 100 + 100 * state["rows"]
            if x < 100 and abs(y - bottom) <= 2 and state["rows"] < 8:
                add_row(page)
        page.on_mouse_click = handle_click
    if tab_adds_row:
        orig_press = page.keyboard.press  # paste 래핑 위에 얹음
        tabs = {"n": 0}

        def press(key):
            orig_press(key)
            if key == "Tab":
                tabs["n"] += 1
                # 마지막 셀에서 Tab을 누르면 행이 생기는 동작 흉내
                # (프로그램은 행이 모자랄 때만 Tab을 누른다)
                if state["rows"] < 8:
                    add_row(page)
        page.keyboard.press = press
    return page, state


rows8x3 = [[f"r{r}c{c}" for c in range(3)] for r in range(8)]
page, state = table_page()
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 기본 3×3에서 행 추가로 24칸 입력",
      state == {"rows": 8, "cols": 3}
      and all(f"r{r}c{c}" in page.typed_text
              for r in range(8) for c in range(3)))

page, state = table_page(with_add_row=False, tab_adds_row=True)
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 행 추가 버튼 없으면 Tab 확장으로 24칸 입력",
      state == {"rows": 8, "cols": 3})

page, state = table_page()
naver_editor._input_table(
    page, Block(kind="table", rows=[["구분", "금리"], ["기본", "연 5%"]]),
    log_tmp())
check("표 2×2: 기본 3×3에서 행/열 삭제로 축소",
      state == {"rows": 2, "cols": 2})

page, state = table_page(with_add_row=False, with_del=False)
try:
    naver_editor._input_table(
        page, Block(kind="table", rows=[["구분", "금리"], ["기본", "연 5%"]]),
        log_tmp())
    check("표 축소 불가 시 중단(빈 열 저장 방지)", False)
except DraftAbort:
    check("표 축소 불가 시 중단(빈 열 저장 방지)", True)

# 실사용 회귀 (2026-12-17): aria-label 행 추가 버튼도 Tab 확장도
# 안 되는 실제 화면. 우클릭 메뉴 / 표 왼쪽 ⊕ 핸들로 늘려야 한다.
page, state = table_page(with_add_row=False, context_menu=True)
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 버튼·Tab 없이 우클릭 메뉴로 행 추가",
      state == {"rows": 8, "cols": 3}
      and all(f"r{r}c{c}" in page.typed_text
              for r in range(8) for c in range(3)))

page, state = table_page(with_add_row=False, edge_handle=True)
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 왼쪽 경계 맨 아래 + 버튼으로 행 추가 (실측 방식)",
      state == {"rows": 8, "cols": 3} and page.mouse_clicks
      and all(x < 100 for x, _y in page.mouse_clicks))

# v2.0.9: 정확한 크기 표 붙여넣기 1순위 (html+plain 둘 다).
# 2026-12-19 실사용 실패 크기 그대로: 7행x3열(행 늘리기 실패)과
# 7행x2열(열 줄이기 실패)이 크기 조정 없이 들어가야 한다.
rows7x3 = [[f"r{r}c{c}" for c in range(3)] for r in range(7)]
rows7x2 = [[f"r{r}c{c}" for c in range(2)] for r in range(7)]
for _rows, _dims in ((rows7x3, {"rows": 7, "cols": 3}),
                     (rows7x2, {"rows": 7, "cols": 2})):
    page, state = table_page(with_add_row=False, with_del=False,
                             paste="ok", with_table_button=False)
    naver_editor._input_table(page, Block(kind="table", rows=_rows),
                              log_tmp())
    check(f"표 {_dims['rows']}x{_dims['cols']}: 붙여넣기로 정확한 크기 삽입"
          " (크기 조정·표 버튼 불필요)",
          state == _dims and "Control+v" not in page.keys)
check("붙여넣기 이벤트 1순위: html+plain 둘 다, 셀 안 <p> 없는 단순 표",
      page._event_arg["html"].startswith("<table><tbody><tr><td><b>r0c0</b></td>")
      and "<p>" not in page._event_arg["html"]
      and page._event_arg["plain"].startswith("r0c0r0c1"))

# 실사용 회귀 (2026-12-19 부의 캔버스 연말정산): 표는 7x3=21칸으로
# 제대로 들어갔는데 행/열 DOM 조회가 실패해 "삽입된 표 크기를 확인할
# 수 없어 중단 (셀 21칸)"으로 멈췄다. 셀 개수+내용 대조로 통과해야 한다.
page, state = table_page(with_add_row=False, with_del=False,
                         paste="ok", with_table_button=False,
                         dims_unknown=True)
naver_editor._input_table(page, Block(kind="table", rows=rows7x3),
                          log_tmp())
check("표 7x3: 행/열 DOM 조회 실패해도 셀 21칸+내용 대조로 통과",
      state == {"rows": 7, "cols": 3})

# 붙여넣은 표가 원고와 다른 크기(3x3 빈 표)면 여전히 중단
page, state = table_page(with_add_row=False, with_del=False,
                         paste="wrong", with_table_button=False)
try:
    naver_editor._input_table(page, Block(kind="table", rows=rows7x3),
                              log_tmp())
    check("붙여넣은 표 크기·내용 불일치 시 중단", False)
except DraftAbort:
    check("붙여넣은 표 크기·내용 불일치 시 중단", True)

# 붙여넣기가 텍스트로 박히면 실행취소로 되돌린 뒤 표 버튼 폴백
page, state = table_page(with_add_row=True, paste="text",
                         with_table_button=True)
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 붙여넣기 오염 시 되돌리고 표 버튼 폴백 (중복 없음)",
      state == {"rows": 8, "cols": 3}
      and "Control+z" in page.keys
      and page.typed_text.count("r0c0") == 1
      and page.typed_text.count("r7c2") == 1)

# 실사용 회귀 (2026-12-19 원더코드 4x4 표): 앞 표들은 붙여넣기가
# 됐는데 마지막 표만 사유 없이 크기 조정 폴백으로 넘어가 3열->4열
# 늘리기에서 중단됐다. 붙여넣기 실패 사유를 로그에 남기고, 본문이
# 그대로면 재시도(클립보드 -> 합성 이벤트)해야 한다.
rows4x4 = [[f"r{r}c{c}" for c in range(4)] for r in range(4)]
page, state = table_page(with_add_row=False, with_del=False,
                         paste="retry_ok", with_table_button=False)
log_retry = log_tmp()
naver_editor._input_table(page, Block(kind="table", rows=rows4x4),
                          log_retry)
check("표 4x4: 이벤트 무반응이면 클립보드로 재시도해 정확한 크기 삽입",
      state == {"rows": 4, "cols": 4, "paste_calls": 2}
      and any("붙여넣기 실패" in w for w in log_retry.data["warnings"])
      and any("성공" in w for w in log_retry.data["warnings"]))

page, state = table_page(with_add_row=False, with_del=False,
                         paste="event_ok", with_table_button=False)
log_event = log_tmp()
naver_editor._input_table(page, Block(kind="table", rows=rows4x4),
                          log_event)
check("표 4x4: 합성 paste 이벤트 1순위로 삽입 (클립보드 안 씀)",
      state == {"rows": 4, "cols": 4}
      and "Control+v" not in page.keys)

# 실사용 회귀 (2026-12-19 원더코드 4x4, v2.0.12 중단 로그):
# 클립보드 붙여넣기가 텍스트로 박히면 재시도를 끊고 크기 조정으로
# 넘어가 중단됐다. 이벤트가 1순위면 클립보드 오염 경로 자체를 안 탄다.
page, state = table_page(with_add_row=False, with_del=False,
                         paste="event_ok_clipboard_text",
                         with_table_button=False)
naver_editor._input_table(page, Block(kind="table", rows=rows4x4),
                          log_tmp())
check("표 4x4: 클립보드가 오염되는 화면에서도 이벤트로 표 삽입",
      state == {"rows": 4, "cols": 4}
      and "Control+v" not in page.keys
      and "Control+z" not in page.keys)

# 이벤트가 오염돼도 복구 후 클립보드 방식을 시도한다 (재시도 중단 금지)
page, state = table_page(with_add_row=False, with_del=False,
                         paste="event_text_clipboard_ok",
                         with_table_button=False)
log_ev_text = log_tmp()
naver_editor._input_table(page, Block(kind="table", rows=rows4x4),
                          log_ev_text)
check("표 4x4: 이벤트 오염 복구 후 클립보드로 표 삽입 (중복 없음)",
      state == {"rows": 4, "cols": 4}
      and "Control+z" in page.keys and "Control+v" in page.keys
      and page.typed_text.count("r0c0") == 0)

# 붙여넣기도 폴백도 실패하면 중단 사유에 붙여넣기 실패 원인이 남는다
page, state = table_page(with_add_row=False, with_del=False,
                         paste=None, with_table_button=True)
try:
    naver_editor._input_table(page, Block(kind="table", rows=rows4x4),
                              log_tmp())
    check("표 4x4: 폴백 실패 중단 사유에 붙여넣기 실패 원인 포함", False)
except DraftAbort as e:
    check("표 4x4: 폴백 실패 중단 사유에 붙여넣기 실패 원인 포함",
          "붙여넣기 실패 사유" in str(e)
          and "클립보드 쓰기 거부" in str(e))

# 붙여넣기 무반응 + 표 버튼도 없으면 중단
page, state = table_page(with_add_row=False, paste=None,
                         with_table_button=False)
try:
    naver_editor._input_table(page, Block(kind="table", rows=rows8x3),
                              log_tmp())
    check("붙여넣기 무반응+표 버튼 없으면 중단", False)
except DraftAbort as e:
    check("붙여넣기 무반응+표 버튼 없으면 중단",
          "표 삽입 버튼" in str(e) and "r0c0" not in page.typed_text)

# v2.0.13 레퍼런스 정렬 (Johnhyeon/naver-blog-mcp 실측 구현):
# ① paste 이벤트 1순위, activeElement iframe 사슬 + composed +
#    defaultPrevented 수신 확인
# ② 커서는 Ctrl+End로 끌고 가지 않고 타이핑 흐름 유지
# ③ 붙여넣기·표 버튼 모두 실패하면 표 이미지 최후 폴백으로 완료
page, state = table_page(with_add_row=False, with_del=False,
                         paste="ok", with_table_button=False)
naver_editor._input_table(page, Block(kind="table", rows=rows7x2),
                          log_tmp())
check("표 붙여넣기 전 Ctrl+End로 커서를 끌고 가지 않음 (레퍼런스 방식)",
      page.keys == ["Control+End", "Enter"])  # 삽입 후 이동만 남음
import inspect as _inspect  # noqa: E402
_event_src = _inspect.getsource(naver_editor._paste_via_event_reason)
check("합성 paste 이벤트: activeElement iframe 사슬+composed+수신 확인",
      "tagName === 'IFRAME'" in _event_src
      and "composed: true" in _event_src
      and "defaultPrevented" in _event_src)

# 표 이미지 최후 폴백: 붙여넣기 무반응 + 표 버튼 없음 + pkg_root 있음
page, state = table_page(with_add_row=False, paste=None,
                         with_table_button=False)
page.elements.append(el(selectors={"input[type='file']"}))
page.elements.append(el(selectors={".se-image"},
                        count_source="images", _count=0))
_pkg_root = Path(tempfile.mkdtemp())
log_img = log_tmp()
_result = naver_editor._input_table(
    page, Block(kind="table",
                rows=[["구분", "조건"], ["소액 경매", "1,780만 원부터"]]),
    log_img, pkg_root=_pkg_root)
check("표 붙여넣기·버튼 모두 실패 시 표 이미지 폴백으로 완료",
      _result == "table_image"
      and (_pkg_root / "table_image_1.png").is_file()
      and page.uploaded
      and page.uploaded[-1].endswith("table_image_1.png")
      and any("이미지로 넣었습니다" in w
              for w in log_img.data["warnings"])
      and any("이미지로 들어갔습니다" in c
              for c in log_img.data["checklist"]))

# 표 이미지 렌더러 단독: 긴 셀 줄바꿈, 머리 행, 파일 생성
from draft_program.table_image import render_table_image  # noqa: E402
_img_out = render_table_image(
    [["항목", "설명"], ["긴 셀", "아주 긴 설명 " * 12], ["짧은 셀", "값"]],
    _pkg_root / "render_check.png")
from PIL import Image as _PILImage  # noqa: E402
with _PILImage.open(_img_out) as _im:
    check("표 이미지 렌더러: 1200px 너비 PNG 생성",
          _im.size[0] == 1200 and _im.size[1] > 100)

# 격자 선택 레이어: 표 버튼 -> 5x5 격자에서 크기 클릭 (8행은 격자
# 최대 5행으로 넣고 경계 +로 늘림)
def grid_table_page():
    page, state = table_page(with_add_row=False, edge_handle=True,
                             with_table_button=False)

    def show_grid(pg):
        for i in range(25):
            cell = el(selectors={".se-table-layer td"})
            cell["on_click"] = (lambda p, i=i: insert_grid(p, i))
            pg.elements.append(cell)

    def insert_grid(pg, idx):
        state["rows"], state["cols"] = idx // 5 + 1, idx % 5 + 1
        for _ in range(state["rows"] * state["cols"]):
            c = el(selectors={".se-table td"})
            c["on_click"] = lambda p, c=c: setattr(p, "_active_cell", c)
            pg.elements.append(c)
        pg.table_blocks = 1
        pg._sync_counts()

    page.elements.append(el(selectors={"button[aria-label*='표']"},
                            on_click=show_grid))
    return page, state


page, state = grid_table_page()
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 격자 선택(5×3) 후 경계 +로 행 확장+셀 입력",
      state == {"rows": 8, "cols": 3}
      and all(f"r{r}c{c}" in page.typed_text
              for r in range(8) for c in range(3)))

# 행/열 입력칸: 표 버튼 -> 입력칸에 크기 지정+확인
def rows_cols_table_page():
    page, state = table_page(with_add_row=False, with_table_button=False)

    def show_inputs(pg):
        pg.elements.append(el(selectors={"input[placeholder*='행']"}))
        pg.elements.append(el(selectors={"input[placeholder*='열']"}))
        pg.elements.append(el("확인", on_click=insert_sized))

    def insert_sized(pg):
        filled = dict(pg.filled)
        state["rows"] = int(filled["input[placeholder*='행']"])
        state["cols"] = int(filled["input[placeholder*='열']"])
        for _ in range(state["rows"] * state["cols"]):
            c = el(selectors={".se-table td"})
            c["on_click"] = lambda p, c=c: setattr(p, "_active_cell", c)
            pg.elements.append(c)
        pg.table_blocks = 1
        pg._sync_counts()

    page.elements.append(el(selectors={"button[aria-label*='표']"},
                            on_click=show_inputs))
    return page, state


page, state = rows_cols_table_page()
naver_editor._input_table(page, Block(kind="table", rows=rows8x3), log_tmp())
check("표 8×3: 행/열 입력칸으로 크기 지정+셀 입력",
      state == {"rows": 8, "cols": 3}
      and all(f"r{r}c{c}" in page.typed_text
              for r in range(8) for c in range(3)))

check("표 버튼 셀렉터: 실제 클래스(se-table-toolbar-button)가 앞",
      naver_editor.SELECTORS["table_button"][0]
      == "button.se-table-toolbar-button")

page, state = table_page(with_add_row=False)
try:
    naver_editor._input_table(page, Block(kind="table", rows=rows8x3),
                              log_tmp())
    check("표 행 추가 전부 실패 시 중단(저장 방지)", False)
except DraftAbort as e:
    check("표 행 추가 전부 실패 시 중단(저장 방지)",
          "PC 화면" in str(e))

# ---------- 티스토리 정상 흐름 ----------
from draft_program import tistory_editor  # noqa: E402

tpkg = load_package(ROOT / "samples" / "nakchal")


def tistory_page():
    elements = [
        el(selectors={"textarea[placeholder*='제목']"}),
        el(selectors={"div[contenteditable='true']"}),
        el(selectors={"div[contenteditable='true'] img"},
           count_source="images", _count=0),
        el(selectors={"div[contenteditable='true'] table"},
           count_source="tables", _count=0),
        el(selectors={"input[type='file'][accept*='image']"}),
        el(selectors={"#category-btn", "select[name='category']"}),
        el(tpkg.meta["category"], selectors={".category-list li"}),
        el(selectors={"input[placeholder*='태그']",
                      "#tagText", "input[name='tag']"}),
        el("임시저장"),
        el("완료"),
    ]
    return FakePage(body=tpkg.title, elements=elements)


page = tistory_page()
result = tistory_editor.save_tistory_draft(page, tpkg, log_tmp())
check("티스토리 임시저장 완료(가짜 화면)", result["status"] == "saved")
check("티스토리: 임시저장 클릭, 완료 미클릭",
      "임시저장" in page.clicks and "완료" not in page.clicks)
check("티스토리: 새 글 URL로만 진입",
      page.goto_urls[0].endswith("/manage/newpost/"))
check("티스토리: 저장 후 에디터 재진입 없음",
      sum("newpost" in u for u in page.goto_urls) == 1)

# 카카오 로그인 화면 중단
page = tistory_page()
page.body = "카카오계정으로 로그인"
try:
    tistory_editor.save_tistory_draft(page, tpkg, log_tmp())
    check("티스토리 로그인 화면 중단", False)
except DraftAbort:
    check("티스토리 로그인 화면 중단", True)

# ---------- HTML 렌더 ----------
from draft_program.html_render import blocks_to_html  # noqa: E402
from draft_program.markdown_parse import parse_post  # noqa: E402

blocks, _ = parse_post("# 제목\n\n<script>alert(1)</script> **굵게**\n\n"
                       "| a<b | c |\n|---|---|\n| 1 | 2 |\n\n![x](body_1.png)\n")
html_out = blocks_to_html(blocks)
check("HTML: script 이스케이프", "<script>" not in html_out)
check("HTML: 표+셀 이스케이프", "<table " in html_out and "a&lt;b" in html_out and "data-ke-align" in html_out)
check("HTML: 굵게 변환", "<strong>굵게</strong>" in html_out)

# v2.0.9: 네이버 표 붙여넣기(html+plain) + CF_HTML 형식 확인
check("네이버 표: 붙여넣기 함수와 단순 표 HTML 생성",
      hasattr(naver_editor, "_try_paste_table")
      and naver_editor._table_html([["a", "b"]]).startswith(
          "<table><tbody><tr><td><b>a</b></td>"))
_cf = naver_editor._cf_html_bytes("<table><tbody></tbody></table>")
import re as _re2
_off = {k.decode(): int(v) for k, v in
        _re2.findall(rb"(StartHTML|EndHTML|StartFragment|EndFragment):(\d+)",
                     _cf)}
check("CF_HTML 오프셋이 fragment 위치와 일치",
      _cf[_off["StartFragment"]:_off["EndFragment"]]
      == b"<table><tbody></tbody></table>"
      and _off["EndHTML"] == len(_cf))
check("티스토리 셀렉터: 실측 제목/태그/카테고리/첨부",
      tistory_editor.SELECTORS["title"][0] == "#post-title-inp"
      and tistory_editor.SELECTORS["tag_input"][0] == "#tagText"
      and tistory_editor.SELECTORS["category"][0] == "#category-btn"
      and tistory_editor.SELECTORS["attach_button"][0] == "#attach-image")


class TinyPage(FakePage):
    def __init__(self, cells):
        super().__init__(body="")
        self.cells = cells
    def evaluate(self, js, arg=None):
        if "insertContent" in js:
            return {"before": {"tables": 0, "cells": 0, "images": 0},
                    "after": {"tables": 1, "cells": self.cells,
                              "images": 0}}
        return None


tpage = TinyPage(4)
tistory_editor._insert_segment(
    tpage, None, "#tinymce",
    [Block(kind="table", rows=[["a", "b"], ["1", "2"]])], log_tmp())
check("티스토리 TinyMCE 표 삽입 셀 수 검증 통과", True)
try:
    tistory_editor._insert_segment(
        TinyPage(3), None, "#tinymce",
        [Block(kind="table", rows=[["a", "b"], ["1", "2"]])], log_tmp())
    check("티스토리 TinyMCE 표 셀 수 불일치 중단", False)
except DraftAbort:
    check("티스토리 TinyMCE 표 셀 수 불일치 중단", True)


# 티스토리 격자 선택 (실측: 표 버튼 -> 10x10 격자 -> 클릭 삽입, Tab 이동)
def tistory_grid_page():
    state = {"tables": 0, "cells": 0}

    def show_grid(page):
        for _ in range(100):
            page.elements.append(el(
                selectors={".mce-grid a"}, on_click=insert_grid))

    def insert_grid(page):
        # 격자 칸 index = (행-1)*10+(열-1) — 클릭된 칸 위치로 크기 결정
        idx = page._grid_clicked
        state["tables"] += 1
        state["cells"] += ((idx // 10) + 1) * ((idx % 10) + 1)
        page.table_blocks = state["tables"]
        page._sync_counts()

    elements = [
        el(selectors={"div[contenteditable='true']"}),
        el(selectors={"div[contenteditable='true'] table"},
           count_source="tables", _count=0),
        el(selectors={"button[aria-label*='테이블']"},
           on_click=show_grid),
    ]
    page = FakePage(body="", elements=elements)
    page._grid_clicked = 0
    orig_locator = page.locator

    def locator(sel):
        loc = orig_locator(sel)
        if sel == ".mce-grid a":
            orig_nth = loc.nth

            def nth(i):
                item = orig_nth(i)
                orig_click = item.click

                def click(button="left"):
                    page._grid_clicked = i
                    orig_click(button)
                item.click = click
                return item
            loc.nth = nth
        if sel.endswith(" td"):
            class CellLoc(type(loc)):
                def count(self_inner):
                    return state["cells"]
            return CellLoc(page, sel)
        return loc
    page.locator = locator
    # 마지막 셀 Tab 행 추가 흉내: 셀 수만큼 Tab이 쌓이면 행 추가
    orig_press = page.keyboard.press
    tabs = {"n": 0}

    def press(key):
        orig_press(key)
        if key == "Tab":
            tabs["n"] += 1
            if state["cells"] and tabs["n"] >= state["cells"]:
                state["cells"] += 3  # 3열 표 기준 새 행
    page.keyboard.press = press
    page.evaluate = lambda js, arg=None: None  # TinyMCE API 없음 흉내
    return page, state


gpage, gstate = tistory_grid_page()
tistory_editor._insert_segment(
    gpage, gpage.locator("div[contenteditable='true']").first,
    "div[contenteditable='true']",
    [Block(kind="table", rows=rows8x3)], log_tmp())
check("티스토리 격자 선택으로 8행×3열 표 입력 (Tab 셀 이동)",
      gstate == {"tables": 1, "cells": 24}
      and gpage.keys.count("Tab") == 23
      and all(f"r{r}c{c}" in gpage.typed_text
              for r in range(8) for c in range(3)))

gpage, gstate = tistory_grid_page()
rows12x3 = [[f"r{r}c{c}" for c in range(3)] for r in range(12)]
tistory_editor._insert_segment(
    gpage, gpage.locator("div[contenteditable='true']").first,
    "div[contenteditable='true']",
    [Block(kind="table", rows=rows12x3)], log_tmp())
check("티스토리 격자 10행 초과는 마지막 셀 Tab으로 행 추가해 입력",
      gstate == {"tables": 1, "cells": 36})

# ---------- 클립 ----------
from draft_program import clip as clip_mod  # noqa: E402
import shutil  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    dst = Path(tmp) / "pkg"
    shutil.copytree(ROOT / "samples" / "buyi-canvas", dst)
    (dst / "clip.mp4").write_bytes(b"fake")
    meta = dst / "meta.yaml"
    meta.write_text(meta.read_text(encoding="utf-8") + """
clip:
  file: clip.mp4
  title: "테스트 클립"
  description: "설명"
  hashtags: [테스트]
  ai_generated: true
  link_post: same
""", encoding="utf-8")
    cpkg = load_package(dst)
    check("클립 패키지 검증 통과", cpkg.ok)
    plan = build_full_plan(cpkg)
    check("계획에 클립 단계+AI 확인 포함",
          "clip_save_draft" in plan.kinds() and "clip_ai_on" in plan.kinds())

    def clip_page(ai_on=True):
        elements = [
            el(selectors={"input[type='file'][accept*='video']"}),
            el(selectors={"input[placeholder*='제목']"}),
            el(selectors={"textarea[placeholder*='설명']"}),
            el(selectors={"input[placeholder*='해시태그']"}),
            el(selectors={"[role='switch'][aria-label*='AI']"},
               attrs={"aria-checked": "true" if ai_on else "false"}),
            el("임시저장"),
            el("공개"),
        ]
        return FakePage(body="kyoungh010 테스트 클립", elements=elements)

    page = clip_page(ai_on=True)
    result = clip_mod.save_clip_draft(page, cpkg, log_tmp())
    check("클립 임시저장 완료(가짜 화면)", result["status"].startswith("saved"))
    check("클립: 공개 미클릭", "공개" not in page.clicks)

    page = clip_page(ai_on=False)
    try:
        clip_mod.save_clip_draft(page, cpkg, log_tmp())
        check("클립 AI OFF면 중단", False)
    except DraftAbort:
        check("클립 AI OFF면 중단", True)
    check("클립 AI OFF 시 임시저장도 안 누름", "임시저장" not in page.clicks)

# 클립 없으면 skipped
check("클립 없으면 skipped",
      clip_mod.save_clip_draft(FakePage(), pkg, log_tmp())["status"] == "skipped")

# ---------- 통계·대시보드 ----------
from draft_program import stats as stats_mod  # noqa: E402
from draft_program.dashboard import render_dashboard  # noqa: E402

records = stats_mod.demo_records()
agg = stats_mod.aggregate(records, days=7)
check("통계 집계: 총 조회수 양수+실패 출처 표시",
      agg["total"]["views"] > 0 and agg["failed_source_count"] >= 1)
check("통계 집계: 유입 비율 합 1",
      abs(sum(agg["total"]["referrer_ratios"].values()) - 1.0) < 0.01)
html_out = render_dashboard(records, days=7)
check("대시보드: 데모 배너+블로그 4곳+SVG, 외부 CDN 없음",
      "데모" in html_out and "<svg" in html_out
      and "부의 캔버스" in html_out and "http-equiv" not in html_out
      and "<script src" not in html_out)
check("대시보드: 수집 실패 숨기지 않음", "수집 실패" in html_out)

with tempfile.TemporaryDirectory() as tmp:
    store = Path(tmp) / "stats.json"
    stats_mod.save_record(store, records[0])
    stats_mod.save_record(store, {**records[0], "views": 999})
    loaded = stats_mod.load_store(store)
    check("통계 저장: 같은 날짜/출처 교체", len(loaded) == 1
          and loaded[0]["views"] == 999)

# 소스 스캔: 발행 클릭 코드가 없는지 (금지 문구 상수 제외)
import re  # noqa: E402
bad = []
for f in (ROOT / "draft_program").glob("*.py"):
    src = f.read_text(encoding="utf-8")
    for m in re.finditer(r'click_text\(page,\s*"(발행|공개|게시|완료)"', src):
        bad.append(f"{f.name}:{m.group(0)}")
check("소스에 발행/공개 클릭 호출 없음", not bad)

print(f"전부 통과 ({passed}건)")
