"""네이버 스마트에디터 ONE 새 글 입력 → 임시저장까지만.

표 입력은 정확한 크기의 HTML 표 붙여넣기가 1순위다. 공개 실측
(LeeYudok/agents-scaffold dok3-naver-blog, 2026-11-18 표 7개)에서
`<table><tbody><tr><td>` 붙여넣기는 se-table 컴포넌트가 됐고,
클립보드에는 text/html과 text/plain을 **둘 다** 넣었다. 반대로
2026-12-19 실사용에서 실패한 붙여넣기는 text/plain(TSV)을 뺀
HTML 단독이었다. 표 버튼은 기본 3x3만 넣고 행 늘리기(3->7행)와
열 줄이기(3->2열)가 실화면에서 모두 실패했으므로(같은 날 부의
캔버스·원더코드), 크기 조정은 붙여넣기가 아무것도 만들지 못했을
때의 폴백으로만 쓴다.

2026-12-19 재실행에서 원더코드 마지막 표(4x4)는 1차 클립보드
붙여넣기가 텍스트로 박혀 실행취소로 복구됐는데, 그 경우 재시도를
끊고 표 버튼 크기 조정으로 넘어가 3열->4열에서 중단됐다. 합성
paste 이벤트 경로는 시도조차 되지 않은 것이다. 공개 레퍼런스
Johnhyeon/naver-blog-mcp는 2026-10-13 실측(화면 잠금 시 OS
클립보드 붙여넣기는 표가 글자로 감, paste 이벤트는 표 0->1 확인)
이후 이벤트를 1순위로, OS 클립보드를 2순위로 쓴다. 이벤트는
activeElement의 iframe 사슬을 따라가 커서가 있는 문서의
activeElement에 composed:true로 쏘고 defaultPrevented로 수신
여부를 확인한다. 커서는 Ctrl+End로 끌고 가지 않고 타이핑 흐름의
자리를 유지하며, 이미지 등으로 포커스가 빠졌을 때만 문서 끝 빈
본문 컴포넌트를 클릭한다(_focus_tail). 표 HTML은 셀 안에 <p>를
넣지 않고 머리 행 td+b(LeeYudok/agents-scaffold dok3-naver-blog
2026-11-18 표 7개 실측), 평문은 태그를 벗긴 텍스트다.

같은 날 부의 캔버스(표 3개)는 붙여넣기가 전부 성공했는데
원더코드(표 6개)는 일부 표에서 텍스트로 박히거나 무반응이었다.
같은 코드·같은 방식이라 차이는 표 자체보다 에디터 상태로 본다:
JS로 DOM 선택만 옮기면 스마트에디터 내부 문서 모델의 커서와
어긋나, 커서가 빈 문단이 아닌 기존 문단/컴포넌트 안에 있다고
판단되면 표 변환을 거부하고 텍스트만 넣는 것으로 추정한다.
그래서 붙여넣기 전에는 JS 선택 조작 대신 실제 키 입력
(Ctrl+End -> Enter)으로 빈 문단을 만들어 내부 모델과 커서를
맞추고, 합성 paste 이벤트는 내부 contentEditable iframe까지
찾아 그쪽에 전달한다. 표 변환은 비동기일 수 있어 최대 10초
기다리고, 텍스트로 박히면 본문 전체 일치 대신 '넣은 셀 텍스트가
사라졌는지'로 실행취소 성공을 판단한다(전체 일치는 자동저장
표시 등 무관한 변화에도 실패해 전체를 중단시켰다).

그래도 붙여넣기와 표 버튼이 모두 실패하면 표를 이미지로
렌더링해 첨부하는 최후 폴백으로 임시저장을 끝낸다(표 텍스트가
검색·AI 인용에 안 읽히는 단점이 있어 경고+체크리스트를 남긴다).
깨진 표가 화면에 남아 있으면 지우기를 시도하고, 못 지우면
이미지 폴백을 쓰지 않고 중단한다. 셀 수·내용이 원고와 어긋난
표는 저장하지 않는다.

카테고리·주제·태그는 에디터 본화면에 없고 발행 설정 패널 안에 있다
(2026-12-17 실화면 확인). 상단 발행 버튼(button[class*='publish_btn'])은
패널만 열고 발행하지 않으며, 패널 안 최종 발행 버튼
(button[class*='confirm_btn'])이 실제 발행이다 (공개 레퍼런스
LeeYudok/agents-scaffold yd-naver-blog 실측과 동일). 그래서 이 모듈은
publish_btn 셀렉터로만 패널을 열어 카테고리·주제·태그를 설정하고,
confirm_btn은 패널이 열렸다는 증거로만 확인한 뒤 절대 누르지 않으며,
패널을 닫고 임시저장한다.

절대 규칙 (SPEC 5·6·8·9절, browser_common과 동일):
- 최종 발행(confirm_btn)·공개 버튼은 누르지 않는다. 텍스트 버튼은
  click_text/click_save_draft만 쓰고(금지 문구는 browser_common이 거부),
  직접 .click()은 입력 필드·도구 버튼과 패널 여는 publish_btn에만 쓴다.
  '발행' 텍스트로는 어떤 버튼도 누르지 않는다.
- 자동 재시도 없음. 이미지 첨부가 실패하면 다른 방법으로 다시 첨부하지
  않는다 (중복 첨부 방지). 재실행은 사용자 확인 후 수동으로만.
- 비밀번호를 받지 않는다. 사용자가 로그인해 둔 크롬 프로필만 쓴다.
- 계정 확인 실패·캡챠·이미지/표 장수 불일치 시 중단. '작성 중인 글'
  이어쓰기 안내창은 '취소'를 눌러 새 글로 시작한다 ('확인'은 이전 글에
  이어 쓰는 것이라 절대 누르지 않는다 — 실사용 확인).

page는 Playwright Page 또는 테스트용 가짜 페이지이며,
browser_common docstring에 명시된 API 표면만 사용한다.
"""
from __future__ import annotations

import html as _html
import re
from pathlib import Path

from .blogs import BlogInfo, get_blog
from .browser_common import (DraftAbort, RunLog, assert_click_allowed,
                             choice_match_tier,
                             body_text, check_common_aborts,
                             click_save_draft, click_text, count_of,
                             first_visible, pace, require,
                             verify_naver_account)
from .markdown_parse import (Block, clean_blocks, extract_related,
                             merge_related, parse_post, plain,
                             sanitize_tags)
from .package import Package
from .shopping import apply_insertions, select_products

# 셀렉터 후보 — 앞쪽이 우선. 실제 화면 미검증 (probe로 확정할 것).
SELECTORS: dict[str, list[str]] = {
    "title": [
        ".se-title-text",
        ".se-title-text [contenteditable='true']",
        "[contenteditable='true'][data-placeholder*='제목']",
        "input[placeholder*='제목']",
        "textarea[placeholder*='제목']",
    ],
    "body": [
        ".se-main-container",
        ".se-component-content",
        ".se-text-paragraph",
        "[contenteditable='true']",
    ],
    "image_block": [
        ".se-image",
        ".se-component.se-image",
        ".se-image-resource",
    ],
    # 파일 입력칸은 보통 숨겨져 있어 first_visible이 아니라 count로 찾는다.
    "file_input": [
        "input[type='file'][accept*='image']",
        "input[type='file']",
    ],
    "photo_button": [
        "button[aria-label*='사진']",
        "button[aria-label*='이미지']",
        ".se-toolbar-item-image button",
        "[class*='toolbar'] [class*='image'] button",
    ],
    "heading_button": [
        "button[aria-label*='소제목']",
        ".se-toolbar-item-heading button",
        "[class*='toolbar'] [class*='heading'] button",
    ],
    "body_style_button": [
        "button[aria-label*='본문']",
        "[class*='toolbar'] [class*='text'] button",
    ],
    "bullets_button": [
        "button[aria-label*='목록']",
        "button[aria-label*='글머리']",
        ".se-toolbar-item-list button",
        "[class*='toolbar'] [class*='list'] button",
    ],
    "quote_button": [
        "button[aria-label*='인용']",
        ".se-toolbar-item-quote button",
        "[class*='toolbar'] [class*='quote'] button",
    ],
    "hr_button": [
        "button[aria-label*='구분선']",
        ".se-toolbar-item-divider button",
        "[class*='toolbar'] [class*='divider'] button",
        "[class*='toolbar'] [class*='horizontal'] button",
    ],
    # 의미 기반(data-name/data-click-area)이 난독화 클래스보다 오래 간다
    # (naver-blog-mcp selectors.py 원칙). 텍스트 매칭은 최후수단.
    "table_button": [
        # 실제 클래스 (공개 구조 덤프 실측: text '표표 추가')
        "button.se-table-toolbar-button",
        "button[data-name='table']",
        "[data-click-area*='table']",
        "button[aria-label*='표']",
        ".se-toolbar-item-table button",
        "[class*='toolbar'] [class*='table'] button",
    ],
    "undo_button": [
        "button.se-undo-toolbar-button",
        "button[aria-label*='실행 취소']",
        "button[aria-label*='되돌리기']",
        "button[title*='실행 취소']",
    ],
    "table_block": [
        ".se-table",
        ".se-component.se-table",
        ".se-main-container table",
    ],
    "table_cell": [
        ".se-table td",
        ".se-table th",
        ".se-main-container table td",
        ".se-main-container table th",
    ],
    "table_rows_input": [
        "input[placeholder*='행']",
        "input[aria-label*='행']",
        "[class*='table'] input[name*='row']",
    ],
    "table_cols_input": [
        "input[placeholder*='열']",
        "input[aria-label*='열']",
        "[class*='table'] input[name*='col']",
    ],
    # 표를 선택하면 뜨는 표 도구막대의 행/열 추가·삭제 버튼 후보.
    # (실사용 확인: 표 버튼을 누르면 기본 3×3 표가 바로 삽입된다.
    #  원고가 8행×3열이면 9칸만 있어 예전 코드는 셀 수 불일치로 중단했다.)
    "table_add_row": [
        "button[aria-label*='행 추가']",
        "button[aria-label*='아래에 행']",
        "button[aria-label*='행 삽입']",
        "button[title*='행 추가']",
        "button[title*='아래에 행']",
        "button[class*='se-table'][class*='add-row']",
        "[class*='add-row']",
        "[class*='insert-row']",
        "[class*='row-add']",
    ],
    "table_add_col": [
        "button[aria-label*='열 추가']",
        "button[aria-label*='오른쪽에 열']",
        "button[aria-label*='열 삽입']",
        "button[title*='열 추가']",
        "button[title*='오른쪽에 열']",
        "button[class*='se-table'][class*='add-col']",
        "[class*='add-col']",
        "[class*='insert-col']",
        "[class*='col-add']",
        "[class*='add-column']",
    ],
    "table_del_row": [
        "button[aria-label*='행 삭제']",
        "button[aria-label*='행 제거']",
        "button[title*='행 삭제']",
        "button[class*='se-table'][class*='delete-row']",
        "[class*='delete-row']",
        "[class*='remove-row']",
    ],
    "table_del_col": [
        "button[aria-label*='열 삭제']",
        "button[aria-label*='열 제거']",
        "button[title*='열 삭제']",
        "button[class*='se-table'][class*='delete-col']",
        "[class*='delete-col']",
        "[class*='remove-col']",
        "[class*='delete-column']",
    ],
    # 행/열 선택 격자 레이어가 뜨는 경우의 격자 칸 후보 (본문 표와 구분).
    "table_grid_cell": [
        ".se-table-layer td",
        ".se-layer-table td",
        "[class*='table-layer'] td",
        "[class*='table-picker'] td",
        "[class*='table'] [class*='grid'] td",
        ".se-toolbar-item-table [class*='layer'] td",
    ],
    # 로그인 직후 첫 글쓰기 화면에서 도움말 패널이 자동으로 열려
    # 툴바 클릭을 막는다 (naver-blog-mcp 2026-08-27 실측).
    "help_panel_close": [
        "button.se-help-panel-close-button",
        ".se-help-panel-close-button",
    ],
    "link_button": [
        "button[aria-label*='링크']",
        ".se-toolbar-item-link button",
        "[class*='toolbar'] [class*='link'] button",
    ],
    "link_url_input": [
        "input[type='url']",
        "input[placeholder*='URL']",
        "[class*='link'] input[placeholder*='링크']",
        "input[placeholder*='링크']",
    ],
    # 발행 설정 패널 (카테고리·주제·태그는 이 안에만 있다)
    "publish_panel_button": [
        "button[class*='publish_btn']",
    ],
    # 패널 안 최종 발행 버튼 — 패널 열림 증거로만 쓰고 절대 클릭 금지
    "publish_confirm": [
        "button[class*='confirm_btn']",
    ],
    "publish_panel_close": [
        "button[aria-label*='닫기']",
        "[class*='publish'] button[class*='close']",
        "button[class*='close_btn']",
        "[class*='layer'] button[class*='close']",
    ],
    # 패널 카테고리/주제 선택 상자와 그 옵션 목록
    "selectbox_button": [
        "button[class*='selectbox_button']",
    ],
    "selectbox_option": [
        "[class*='selectbox'] li",
        "[class*='selectbox'] [role='option']",
        "[role='listbox'] li",
        "[role='option']",
    ],
    # 상단 임시저장 버튼 (개수 버튼 save_count_btn과 구분됨)
    "save_button": [
        "button[class*='save_btn']",
    ],
    "category": [
        "button[class*='selectbox_button']",
        "select[name*='category']",
        "[class*='category'] select",
        "button[aria-label*='카테고리']",
        "[class*='category'] button",
        "input[placeholder*='카테고리']",
    ],
    "topic": [
        "select[name*='topic']",
        "[class*='topic'] select",
        "button[aria-label*='주제']",
        "[class*='topic'] button",
        "input[placeholder*='주제']",
    ],
    "tags": [
        "input[placeholder*='태그']",
        "[class*='tag'] input",
        "input[name*='tag']",
    ],
}

# 도구 버튼 텍스트 후보 (셀렉터로 못 찾을 때만, click_text 경유).
TOOL_TEXTS: dict[str, list[str]] = {
    "photo_button": ["사진", "이미지"],
    "heading_button": ["소제목"],
    "body_style_button": ["본문"],
    "bullets_button": ["목록", "글머리 기호"],
    "quote_button": ["인용구", "인용"],
    "hr_button": ["구분선"],
    "table_button": ["표"],
    "table_add_row": ["행 추가", "아래에 행 추가", "아래 행 추가",
                      "위에 행 추가", "행 삽입", "아래에 행 삽입",
                      "줄 추가", "아래에 줄 추가", "행 추가하기"],
    "table_add_col": ["열 추가", "오른쪽에 열 추가", "오른쪽 열 추가",
                      "왼쪽에 열 추가", "열 삽입", "오른쪽에 열 삽입",
                      "칸 추가", "오른쪽에 칸 추가", "열 추가하기"],
    "table_del_row": ["행 삭제", "행 제거", "줄 삭제", "행 삭제하기"],
    "table_del_col": ["열 삭제", "열 제거", "칸 삭제", "열 삭제하기"],
    "link_button": ["링크"],
}

IMAGE_WAIT_LOOPS = 30      # 첨부 후 이미지 블록 생성 대기 (1초 간격, 재첨부 아님)
TABLE_WAIT_LOOPS = 10


def save_naver_draft(page, pkg: Package, log: RunLog) -> dict:
    """새 글을 입력해 임시저장까지만 한다. 발행은 하지 않는다.

    반환: {status, verified, image_total_expected, table_count, title, blog}
    status는 "saved"(목록에서 제목 확인됨) 또는 "saved_unverified"
    (임시저장은 눌렀으나 목록 검증을 확인하지 못함 — 성공 단정 아님).
    중단 조건에서는 DraftAbort를 던진다.
    """
    info, blocks, image_total, table_count, related = _preflight(pkg)
    for _c in getattr(pkg, "preset_checklist", []):
        log.checklist(f"프리셋: {_c}")

    page.goto(info.write_url)
    page.wait_for_timeout(1500)
    _dismiss_continue_popup(page, log)
    check_common_aborts(page)
    _dismiss_help_panel(page, log)
    _check_account(page, info, log)
    log.step("open_editor")
    log.step("check_account")

    _input_title(page, pkg.title)
    log.step("title")

    # 제목 칸에 커서가 있는 채로 첨부하면 제목 배경으로 들어가 본문에
    # 썸네일(글자 있는 thumb_final)이 안 보일 수 있다. 본문으로 먼저
    # 옮긴 뒤 첨부해 본문 상단에 글자 있는 썸네일이 보이게 한다.
    _focus_body_end(page)
    _attach_image(page, pkg.root / "thumb_final.png", "대표 이미지")
    log.step("representative_image")

    shopping = select_products(pkg.meta, pkg.root, pkg.post_text)
    if shopping.errors:
        raise DraftAbort("쇼핑커넥트 설정 오류: " + "; ".join(shopping.errors))
    for w in shopping.warnings:
        log.warn(f"쇼핑커넥트: {w}")
    blocks = apply_insertions(blocks, shopping)
    if shopping.insertions:
        log.checklist("쇼핑커넥트 링크와 수수료 표시가 보이는지 발행 전 확인 "
                      "(자기 링크 클릭 금지)")

    _focus_body_end(page)
    for block in blocks:
        # 표가 이미지 폴백으로 들어가면 장수 검증 기준도 함께 옮긴다
        if _input_block(page, pkg, block, log) == "table_image":
            image_total += 1
            table_count -= 1

    _input_related(page, related, log)

    # 저장 전 장수 검증 (SPEC 5절): 첨부마다 증가는 확인했지만,
    # 중복 첨부 등으로 총량이 어긋나면 저장하지 않고 중단한다.
    image_now = count_of(page, SELECTORS["image_block"])
    if image_now != image_total:
        raise DraftAbort(
            f"이미지 장수 불일치: 원고 {image_total}장(대표 1+본문 "
            f"{image_total - 1})인데 에디터에 {image_now}개 — 임시저장하지 "
            "않고 중단합니다")
    table_now = count_of(page, SELECTORS["table_block"])
    if table_now != table_count:
        raise DraftAbort(
            f"표 개수 불일치: 원고 {table_count}개인데 에디터에 "
            f"{table_now}개 — 임시저장하지 않고 중단합니다")
    check_common_aborts(page)

    _set_category_topic_tags(page, pkg, log)

    _click_save_draft(page)
    log.step("save_draft")
    page.wait_for_timeout(2000)

    verified = _verify_in_draft_list(page, info, pkg.title, log)
    return {
        "status": "saved" if verified else "saved_unverified",
        "verified": verified,
        "image_total_expected": image_total,
        "table_count": table_count,
        "title": pkg.title,
        "blog": pkg.blog,
        "shopping_links": [i.product.name for i in shopping.insertions],
    }


# ---------------------------------------------------------------- 준비/확인

def _preflight(pkg: Package) -> tuple[BlogInfo, list[Block], int, int, list]:
    """브라우저를 건드리기 전에 패키지·파일을 먼저 확인한다."""
    try:
        info = get_blog(pkg.blog)
    except KeyError:
        raise DraftAbort(f"알 수 없는 블로그: {pkg.blog!r}") from None
    if info.platform != "naver":
        raise DraftAbort(f"{info.name}은(는) 네이버 블로그가 아닙니다 "
                         f"(platform={info.platform})")
    if pkg.errors:
        raise DraftAbort("패키지 검증 오류가 있어 중단: "
                         + "; ".join(pkg.errors))
    if not pkg.title:
        raise DraftAbort("제목이 없어 중단합니다")
    if not str(pkg.meta.get("category", "")).strip():
        raise DraftAbort("카테고리가 없어 중단합니다")

    # 이미 가져온 원고라도 본문 끝 관련글 섹션을 실행 시점에 뽑는다
    # (다시 가져오지 않아도 링크로 들어가게). meta.related와 합친다.
    cleaned_text, body_related = extract_related(pkg.post_text)
    related = merge_related(pkg.meta.get("related"), body_related)
    blocks, warnings = parse_post(cleaned_text)
    blocks, _notes = clean_blocks(
        blocks, pkg.title, pkg.root,
        str(pkg.thumbnail.get("image", "thumb.png")))
    if warnings:
        raise DraftAbort("post.md 경고가 있어 중단: " + "; ".join(warnings))

    thumb = pkg.root / "thumb_final.png"
    if not thumb.is_file():
        raise DraftAbort("thumb_final.png가 없습니다 — 썸네일 생성 단계를 "
                         "먼저 실행하세요 (원본 thumb.png를 그대로 올리지 않음)")
    body_images = [b for b in blocks if b.kind == "image"]
    for b in body_images:
        if not (pkg.root / b.image).is_file():
            raise DraftAbort(f"본문 이미지가 없습니다: {b.image}")
    table_count = sum(1 for b in blocks if b.kind == "table")
    return info, blocks, 1 + len(body_images), table_count, related



CONTINUE_POPUP_TEXTS = ("작성 중인 글이 있습니다", "작성 중인 글",
                        "이어서 작성", "이어쓰기")


def _dismiss_continue_popup(page, log: RunLog) -> None:
    """'작성 중인 글이 있습니다' 안내창을 '취소'로 닫아 새 글로 시작한다.

    실사용 확인: 이 창에서 '확인'을 누르면 이전에 작성하던 글에 이어서
    작성되고, '취소'를 눌러야 새 글 작성이다. 예전 코드는 이 창을
    복원 팝업으로 보고 중단만 해서 사용자가 직접 취소를 눌러야 했다.
    '확인'은 절대 누르지 않는다. 취소를 못 찾거나 창이 안 닫히면
    이전 글에 잘못 입력하는 사고를 막기 위해 중단한다.
    """
    for _ in range(6):  # 팝업이 늦게 뜨는 경우까지 최대 ~3초 확인
        text = body_text(page)
        if any(t in text for t in CONTINUE_POPUP_TEXTS):
            break
        page.wait_for_timeout(500)
    else:
        return
    # 다이얼로그 안의 취소 버튼 우선, 없으면 보이는 '취소' 텍스트 버튼.
    # (스코프 없는 부분 매칭은 다른 버튼을 누를 수 있어 exact만 쓴다.)
    cancel = None
    for sel in ("[role='dialog'] button", ".se-popup button",
                "[class*='popup'] button", "[class*='layer'] button",
                "[class*='modal'] button"):
        try:
            loc = page.locator(sel)
            for i in range(loc.count()):
                item = loc.nth(i)
                if item.is_visible() and \
                        item.inner_text().strip() == "취소":
                    cancel = item
                    break
        except Exception:
            continue
        if cancel is not None:
            break
    if cancel is None:
        loc = page.get_by_text("취소", exact=True)
        for i in range(loc.count()):
            try:
                if loc.nth(i).is_visible():
                    cancel = loc.nth(i)
                    break
            except Exception:
                continue
    if cancel is None:
        raise DraftAbort(
            "'작성 중인 글' 이어쓰기 안내창이 떴는데 '취소' 버튼을 찾지 "
            "못해 중단합니다 — '확인'을 누르면 이전 글에 이어서 작성되니 "
            "직접 '취소'를 눌러 새 글 화면으로 만든 뒤 다시 실행하세요")
    assert_click_allowed("취소")
    cancel.click()
    pace(1.0)
    if any(t in body_text(page) for t in CONTINUE_POPUP_TEXTS):
        raise DraftAbort(
            "이어쓰기 안내창이 '취소' 후에도 닫히지 않아 중단합니다 — "
            "이전 글에 입력되는 사고를 막기 위해 진행하지 않습니다. "
            "직접 '취소'를 눌러 새 글 화면으로 만든 뒤 다시 실행하세요")
    log.warn("이어쓰기 안내창에서 '취소'를 눌러 새 글로 시작했습니다 "
             "('확인'은 이전 글 이어쓰기라 누르지 않음)")
    log.step("dismiss_continue_popup")


def _dismiss_help_panel(page, log: RunLog) -> None:
    """도움말 패널이 열려 있으면 닫는다. 없으면 아무것도 안 한다.

    스코프 없는 텍스트 매칭('취소' 등)은 툴바 취소선 버튼을 부분
    매칭하는 사고가 있어 쓰지 않는다 (naver-blog-mcp 실측).
    """
    loc = first_visible(page, SELECTORS["help_panel_close"])
    if loc is None:
        return
    try:
        loc.click()
        pace(0.5)
        log.warn("도움말 패널을 닫았습니다 (툴바 클릭 차단 해제)")
    except Exception:
        pass


def _check_account(page, info: BlogInfo, log: RunLog | None = None) -> None:
    """계정 확인 — 에디터 화면에 아이디가 안 보이는 게 정상이라,
    로그인 튕김·권한 없음·다른 계정 노출 같은 긍정 신호로만 중단한다.
    (browser_common.verify_naver_account 참고)"""
    verify_naver_account(page, info,
                         editor_selectors=SELECTORS["title"], log=log)


def _verify_in_draft_list(page, info: BlogInfo, title: str,
                          log: RunLog) -> bool:
    """임시저장 목록에서 제목 확인 시도. 실패해도 저장 자체를 되돌리거나
    재시도하지 않고 '검증 미확인'으로 남긴다."""
    try:
        page.goto(info.draft_list_url)
        page.wait_for_timeout(1500)
        if title in body_text(page):
            log.step("verify_reopen")
            return True
    except Exception:
        pass
    log.warn("임시저장 목록에서 제목을 확인하지 못했습니다 — 검증 미확인 "
             "(성공으로 단정하지 않음, 임시저장 목록에서 직접 확인하세요)")
    return False


# ---------------------------------------------------------------- 입력 조각

def _input_title(page, title: str) -> None:
    loc = require(page, SELECTORS["title"], "제목 입력칸")
    loc.click()
    pace()
    page.keyboard.type(title)
    page.keyboard.press("Enter")  # 본문으로 이동 (대표 이미지가 상단에 붙도록)
    pace()


def _focus_body_end(page) -> None:
    loc = require(page, SELECTORS["body"], "본문 편집 영역")
    loc.click()
    pace()
    page.keyboard.press("Control+End")
    page.keyboard.press("Enter")
    pace()


def _move_to_end(page) -> None:
    """이미지/표 삽입 뒤 커서를 문서 끝으로 옮긴다."""
    page.keyboard.press("Control+End")
    page.keyboard.press("Enter")
    pace()


def _type_block(page, text: str) -> None:
    t = plain(text)
    # "1. …"로 시작하면 에디터가 자동 번호 목록으로 바꿔 다음 문단까지
    # 번호가 이어진다. 점 뒤에 보이지 않는 문자를 넣어 막는다.
    t = re.sub(r"^(\d{1,2}[.)])\s+", lambda m: m.group(1) + "\u200b ", t)
    page.keyboard.type(t)
    page.keyboard.press("Enter")
    pace()


def _click_tool(page, key: str) -> bool:
    """도구 버튼 클릭 시도. 셀렉터 우선, 없으면 텍스트 후보(click_text)."""
    loc = first_visible(page, SELECTORS[key])
    if loc is not None:
        loc.click()
        pace()
        return True
    for text in TOOL_TEXTS.get(key, []):
        if page.get_by_text(text, exact=True).count() > 0:
            click_text(page, text)
            return True
    return False


def _attach_image(page, path: Path, label: str) -> None:
    """이미지 1장 첨부 후 블록 수 증가를 확인한다. 실패 시 재첨부 없이 중단."""
    before = count_of(page, SELECTORS["image_block"])
    attached = False
    for sel in SELECTORS["file_input"]:
        loc = page.locator(sel)
        if loc.count() > 0:
            try:
                loc.first.set_input_files(str(path))
            except Exception as e:
                raise DraftAbort(
                    f"{label} 첨부 실패({path.name}): {e} — 재첨부하지 않고 "
                    "중단합니다") from e
            attached = True
            break
    if not attached:
        # 파일 입력칸이 없으면 사진 버튼 + 파일 선택창으로 1회만 시도.
        button = first_visible(page, SELECTORS["photo_button"])
        text = None
        if button is None:
            for cand in TOOL_TEXTS["photo_button"]:
                if page.get_by_text(cand, exact=True).count() > 0:
                    text = cand
                    break
        if button is None and text is None:
            raise DraftAbort(
                f"{label} 첨부 컨트롤(파일 입력칸/사진 버튼)을 찾지 못해 중단 "
                "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
        try:
            with page.expect_file_chooser() as chooser:
                if button is not None:
                    button.click()
                else:
                    click_text(page, text)
            chooser.value.set_files(str(path))
        except DraftAbort:
            raise
        except Exception as e:
            raise DraftAbort(
                f"{label} 첨부 실패({path.name}): {e} — 재첨부하지 않고 "
                "중단합니다") from e

    for _ in range(IMAGE_WAIT_LOOPS):
        if count_of(page, SELECTORS["image_block"]) > before:
            break
        page.wait_for_timeout(1000)
    if count_of(page, SELECTORS["image_block"]) <= before:
        raise DraftAbort(
            f"{label} 첨부 후 이미지 블록이 생기지 않아 중단합니다 "
            f"({path.name}, 블록 {before}개 그대로 — 재첨부 반복 금지, "
            "임시저장 목록 확인 후 수동 재실행)")
    check_common_aborts(page)  # 깨진 이미지/캡챠 표시 확인
    pace()


def _input_block(page, pkg: Package, block: Block,
                 log: RunLog) -> str | None:
    """블록 1개 입력. 표가 이미지 폴백으로 들어가면 "table_image"."""
    kind = block.kind
    result = None
    if kind in ("subtitle", "paragraph"):
        _type_block(page, block.text)
    elif kind == "heading":
        page.keyboard.press("Enter")  # 소제목 앞 여백
        pace(0.3)
        styled = _click_tool(page, "heading_button")
        if not styled:
            log.warn(f"소제목 서식 버튼을 찾지 못해 일반 문단으로 입력: "
                     f"{plain(block.text)[:40]}")
        _type_block(page, block.text)
        if styled and not _click_tool(page, "body_style_button"):
            log.warn("소제목 뒤 본문 서식 복귀를 확인하지 못함 — 발행 전 확인")
    elif kind == "bullets":
        _input_bullets(page, block, log)
    elif kind == "quote":
        styled = _click_tool(page, "quote_button")
        if not styled:
            log.warn(f"인용 서식 버튼을 찾지 못해 일반 문단으로 입력: "
                     f"{plain(block.text)[:40]}")
        _type_block(page, block.text)
        if styled and not _click_tool(page, "body_style_button"):
            log.warn("인용 뒤 본문 서식 복귀를 확인하지 못함 — 발행 전 확인")
    elif kind == "hr":
        if _click_tool(page, "hr_button"):
            _move_to_end(page)
        else:
            log.warn("구분선 버튼을 찾지 못해 구분선을 넣지 않음")
            log.checklist("구분선(hr) 미입력 — 발행 전 직접 추가 필요")
    elif kind == "image":
        _attach_image(page, pkg.root / block.image,
                      f"본문 이미지({block.image})")
        _move_to_end(page)
        kind = "body_image"
    elif kind == "shopping_disclosure":
        _type_block(page, block.text)
    elif kind == "shopping_link":
        _input_shopping_link(page, block, log)
    elif kind == "table":
        result = _input_table(page, block, log,
                              getattr(pkg, 'preset', None) or None,
                              pkg_root=pkg.root)
    else:
        raise DraftAbort(f"알 수 없는 블록 종류: {kind!r} — 중단합니다")
    log.step(kind)
    return result


def _input_bullets(page, block: Block, log: RunLog) -> None:
    """불릿 입력: HTML 목록 붙여넣기 우선, 안 되면 '- 항목' 직접 입력.

    실사용에서 목록 버튼 클릭 후 타이핑한 불릿 4개가 본문에 남지
    않았다. 붙여넣기/타이핑 어느 쪽이든 항목이 본문에 실제로
    들어갔는지 확인하고, 사라졌으면 저장 전에 중단한다.
    """
    items = [plain(i) for i in block.items if plain(i).strip()]
    if not items:
        return
    before = body_text(page)
    pasted = False
    try:
        _focus_body_caret_end(page)
        html_text = "<ul>" + "".join(
            f"<li>{_html.escape(i)}</li>" for i in items) + "</ul>"
        if _paste_via_clipboard(page, html_text):
            pasted = True
        elif _paste_via_event(page, html_text):
            pasted = True
        if pasted:
            for _ in range(4):
                if all(body_text(page).count(i) > before.count(i)
                       for i in items):
                    break
                page.wait_for_timeout(500)
    except Exception:
        pasted = False
    if pasted and all(body_text(page).count(i) > before.count(i)
                      for i in items):
        _move_to_end(page)
        return
    # 폴백: '- 항목'으로 직접 입력 (자동 목록 변환돼도 내용은 남는다)
    _move_to_end(page)
    for item in items:
        if body_text(page).count(item) <= before.count(item):
            _type_block(page, f"- {item}")
    missing = [i for i in items
               if body_text(page).count(i) <= before.count(i)]
    if missing:
        raise DraftAbort(
            f"불릿 {len(missing)}개가 본문에 들어가지 않아 중단합니다: "
            f"{missing[0][:40]} — 깨진 상태로 저장하지 않습니다")
    log.warn("불릿은 '- 항목' 문단으로 넣었습니다 — 발행 전 목록 서식 확인")
    log.checklist("불릿 목록 서식 확인")


def _input_shopping_link(page, block: Block, log: RunLog) -> None:
    """쇼핑커넥트 링크 1개 입력. 링크 도구 우선, 실패하면 앵커+URL을
    본문에 남기고 체크리스트로 넘긴다 (링크 자체를 클릭하지는 않음)."""
    anchor, url = block.text, block.items[0]
    _type_block(page, anchor)
    try:
        if not _click_tool(page, "link_button"):
            raise DraftAbort("링크 버튼 없음")
        url_input = first_visible(page, SELECTORS["link_url_input"])
        if url_input is None:
            raise DraftAbort("링크 URL 입력칸 없음")
        url_input.fill(url)
        pace()
        confirmed = False
        for text in ("확인", "삽입", "적용"):
            if page.get_by_text(text, exact=True).count() > 0:
                click_text(page, text)
                confirmed = True
                break
        if not confirmed:
            raise DraftAbort("링크 확인 버튼 없음")
        _move_to_end(page)
    except Exception as e:
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        log.warn(f"쇼핑 링크 도구 입력 실패({block.items[1]}): {e} — "
                 "URL을 본문에 남깁니다")
        log.checklist(f"쇼핑커넥트 링크 연결 직접 확인 필요: "
                      f"{block.items[1]} ({url})")
        _type_block(page, url)


def _cell_locator(page):
    """전체 표 셀 로케이터 (가장 많이 잡히는 후보)와 그 개수."""
    best, best_count = None, -1
    for sel in SELECTORS["table_cell"]:
        try:
            loc = page.locator(sel)
            n = loc.count()
        except Exception:
            continue
        if n > best_count:
            best, best_count = loc, n
    return best, max(best_count, 0)


def _table_dims_or_none(page) -> tuple[int, int] | None:
    """마지막 표의 (행, 열)을 DOM에서 읽는다. 못 읽으면 None.

    2026-12-19 실사용: 표는 7×3(셀 21칸)으로 제대로 들어갔는데
    '.se-main-container' 안쪽만 찾는 셀렉터가 표를 못 찾아
    크기 확인 실패로 중단됐다. 셀 로케이터('.se-table td')는
    잡혔으므로, 표 탐색 범위를 그만큼 넓히고 보이는 표만 본다.
    """
    try:
        dims = page.evaluate(
            "() => { const ts = Array.from(document.querySelectorAll("
            "'.se-table table, .se-main-container table, table'))"
            ".filter(t => t.querySelectorAll('td,th').length"
            " && t.getClientRects().length);"
            " const t = ts[ts.length - 1]; if (!t) return null;"
            " const trs = t.querySelectorAll('tr');"
            " const cols = trs.length ?"
            " trs[0].querySelectorAll('td,th').length : 0;"
            " return {rows: trs.length, cols: cols,"
            " cells: t.querySelectorAll('td,th').length}; }")
    except Exception:
        return None
    if isinstance(dims, dict) and dims.get("rows") and dims.get("cols"):
        return int(dims["rows"]), int(dims["cols"])
    return None


def _last_table_dims(page, new_cells: int) -> tuple[int, int]:
    """방금 삽입된 표의 (행, 열). DOM 조회 우선, 안 되면 기본 3×3 추정."""
    dims = _table_dims_or_none(page)
    if dims is not None:
        return dims
    if new_cells == 9:
        return 3, 3  # 스마트에디터 기본 삽입 크기 (실사용 확인)
    # 정사각형이면 그 크기, 아니면 열 수를 알 수 없어 중단 쪽으로.
    root = int(new_cells ** 0.5)
    if root * root == new_cells and root > 0:
        return root, root
    raise DraftAbort(
        f"삽입된 표 크기를 확인할 수 없어 중단합니다 (셀 {new_cells}칸 — "
        "probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")


def _cells_changed(page, before_cells: int) -> bool:
    # 핸들 후보를 여러 개 눌러야 해서 짧게 폴링한다 (0.25초×4).
    # 클릭 성공만으로 판단하지 않고 셀 수 변화를 확인한다.
    for _ in range(4):
        if _cell_locator(page)[1] != before_cells:
            return True
        page.wait_for_timeout(250)
    return _cell_locator(page)[1] != before_cells


def _click_table_tool(page, key: str, before_cells: int) -> bool:
    """표 도구 버튼 클릭 후 셀 수 변화를 확인한다. 변화 없으면 False."""
    if not _click_tool(page, key):
        return False
    return _cells_changed(page, before_cells)


def _click_cell(page, index: int) -> None:
    # td 자체를 누르면 셀 선택만 되고 캐럿이 안 들어갈 수 있어
    # 셀 안 문단(.se-text-paragraph)을 먼저 누른다 (Tab 확장·타이핑용).
    loc, total = _cell_locator(page)
    if loc is None:
        return
    for sel in (".se-table td .se-text-paragraph",
                ".se-table th .se-text-paragraph",
                ".se-main-container table td .se-text-paragraph"):
        try:
            inner = page.locator(sel)
            if inner.count() == total and total > 0:
                inner.nth(index).click()
                pace(0.3)
                return
        except Exception:
            continue
    try:
        loc.nth(index).click()
        pace(0.3)
    except Exception:
        pass


def _try_context_menu(page, cell_index: int, key: str,
                      before_cells: int) -> bool:
    """셀 우클릭 메뉴에서 행/열 추가·삭제 항목을 찾아 누른다.

    실사용 확인(2026-12-17): 스마트에디터 표 도구막대에는 aria-label이
    '행 추가'인 버튼이 없고, 마지막 셀에서 Tab을 눌러도 행이 생기지
    않는다. 그래서 우클릭 메뉴와 표 가장자리 ⊕ 핸들까지 시도한다.
    """
    loc, _ = _cell_locator(page)
    if loc is None:
        return False
    try:
        loc.nth(cell_index).click(button="right")
    except TypeError:
        return False  # 우클릭을 지원하지 않는 가짜 페이지 등
    except Exception:
        return False
    pace(0.5)
    for text in TOOL_TEXTS.get(key, []):
        # 정확히 일치하는 메뉴 항목 우선, 없으면 짧은 부분 일치도 허용
        # (예: '+ 행 추가', '행 추가하기'처럼 접두/접미가 붙은 경우).
        for exact in (True, False):
            try:
                menu = page.get_by_text(text, exact=exact)
                for i in range(min(menu.count(), 5)):
                    item = menu.nth(i)
                    if not item.is_visible():
                        continue
                    if not exact and len(item.inner_text().strip()) > 14:
                        continue
                    item.click()
                    pace()
                    return _cells_changed(page, before_cells)
            except Exception:
                continue
    try:
        page.keyboard.press("Escape")
        pace(0.3)
    except Exception:
        pass
    return False


def _table_geometry(page) -> dict | None:
    """마지막 표의 화면 좌표와 행/열 경계 위치.

    ⊕ 버튼은 표 왼쪽(행)·위쪽(열) 경계의 각 칸 경계마다 뜨고,
    맨 아래 +를 누르면 맨 아래에 행이 추가된다 (2026-12-17 실측).
    경계 좌표를 DOM에서 직접 읽는다.
    """
    try:
        geo = page.evaluate(
            "() => { const ts = Array.from(document.querySelectorAll("
            "'.se-table table, .se-main-container table, table'))"
            ".filter(t => t.querySelectorAll('td,th').length"
            " && t.getClientRects().length);"
            " const t = ts[ts.length - 1]; if (!t) return null;"
            " t.scrollIntoView({block: 'center'});"
            " const r = t.getBoundingClientRect();"
            " const trs = Array.from(t.querySelectorAll('tr'));"
            " const rowBounds = trs.map(tr =>"
            "   tr.getBoundingClientRect().bottom);"
            " const firstCells = trs.length ? Array.from("
            "   trs[0].querySelectorAll('td,th')) : [];"
            " const colBounds = firstCells.map(td =>"
            "   td.getBoundingClientRect().right);"
            " return {x: r.x, y: r.y, width: r.width, height: r.height,"
            " right: r.right, bottom: r.bottom,"
            " rowBounds: rowBounds, colBounds: colBounds,"
            " rows: trs.length, cols: firstCells.length}; }")
    except Exception:
        return None
    if not isinstance(geo, dict):
        return None
    try:
        out = {k: float(geo[k])
               for k in ("x", "y", "width", "height", "right", "bottom")}
        out["rowBounds"] = [float(v) for v in geo.get("rowBounds") or []]
        out["colBounds"] = [float(v) for v in geo.get("colBounds") or []]
        out["rows"] = int(geo.get("rows") or len(out["rowBounds"]))
        out["cols"] = int(geo.get("cols") or len(out["colBounds"]))
    except (KeyError, TypeError, ValueError):
        return None
    if out["width"] <= 0 or out["height"] <= 0:
        return None
    # 경계 목록이 비면 행/열 수로 균등 분할 추정
    if not out["rowBounds"] and out["rows"]:
        step = out["height"] / out["rows"]
        out["rowBounds"] = [out["y"] + step * (i + 1)
                            for i in range(out["rows"])]
    if not out["colBounds"] and out["cols"]:
        step = out["width"] / out["cols"]
        out["colBounds"] = [out["x"] + step * (i + 1)
                            for i in range(out["cols"])]
    return out


def _table_rect(page) -> dict | None:
    """마지막 표의 화면 좌표. 못 구하면 None (좌표 클릭 생략)."""
    return _table_geometry(page)


def _handle_points(page, rect: dict, kind: str) -> list[tuple[float, float]]:
    """표 가장자리 ⊕ 핸들 후보 좌표들.

    1순위: DOM에서 add/insert/plus 계열 요소 중 행이면 표 왼쪽,
    열이면 표 위쪽에 있는 것의 중심 (위치는 경계 근처 어디든 허용).
    2순위: 칸 사이 경계 좌표 직접 클릭 — 행 핸들은 표 왼쪽에서
    10~22px 떨어진 곳의 **내부 행 경계 높이**에, 열 핸들은 표
    위쪽에서 같은 거리의 **내부 열 경계 위치**에 있다. 맨 아래/
    맨 오른쪽 경계는 핸들이 없을 수 있어 마지막 후보로만 둔다.
    """
    points: list[tuple[float, float]] = []
    try:
        found = page.evaluate(
            "() => { const out = [];"
            " const els = document.querySelectorAll("
            "'button, [role=button], [class*=add], [class*=insert],"
            " [class*=plus], [class*=handle]');"
            " for (const e of els) {"
            "  const tag = ((e.className || '') + ' ' +"
            "   (e.getAttribute('aria-label') || '') + ' ' +"
            "   (e.getAttribute('title') || '')).toLowerCase();"
            "  if (!/(add|insert|plus|handle|추가|삽입)/.test(tag))"
            "   continue;"
            "  const r = e.getBoundingClientRect();"
            "  if (r.width > 0 && r.width < 60 && r.height > 0"
            "      && r.height < 60)"
            "   out.push({x: r.x + r.width / 2, y: r.y + r.height / 2});"
            " } return out; }")
    except Exception:
        found = None
    if isinstance(found, list):
        for pt in found:
            try:
                x, y = float(pt["x"]), float(pt["y"])
            except (KeyError, TypeError, ValueError):
                continue
            # 왼쪽 여백의 문단 추가(+) 버튼을 표 핸들로 오인하면
            # 컴포넌트 메뉴가 열리고 표 선택이 풀린다. DOM 후보는
            # 칸 사이 내부 경계와 거의 같은 위치일 때만 받는다.
            # 실측(2026-12-17): 왼쪽 경계 + 버튼은 각 행 경계마다 있고
            # 맨 아래 +를 누르면 맨 아래에 행이 추가된다. DOM 후보도
            # 맨 아래/맨 오른쪽 경계를 포함해 받는다.
            if kind == "row" and rect["x"] - 28 < x < rect["x"] - 2 and \
                    any(abs(y - b) <= 4
                        for b in (rect.get("rowBounds") or [])):
                points.append((x, y))
            elif kind == "col" and rect["y"] - 28 < y < rect["y"] - 2 and \
                    any(abs(x - b) <= 4
                        for b in (rect.get("colBounds") or [])):
                points.append((x, y))
    if kind == "row":
        bounds = rect.get("rowBounds") or [rect["bottom"]]
        # 맨 아래 경계 +부터 (실측으로 행 추가 확인), 그다음 내부 경계
        ordered = bounds[-1:] + list(reversed(bounds[:-1]))
        for b in ordered:
            for off in (14, 12, 16, 10, 18, 20):
                points.append((rect["x"] - off, b))
    else:
        bounds = rect.get("colBounds") or [rect["right"]]
        ordered = bounds[-1:] + list(reversed(bounds[:-1]))
        for b in ordered:
            for off in (14, 12, 16, 10, 18, 20):
                points.append((b, rect["y"] - off))
    # 중복 제거 (순서 유지)
    seen, uniq = set(), []
    for pt in points:
        key = (round(pt[0]), round(pt[1]))
        if key not in seen:
            seen.add(key)
            uniq.append(pt)
    return uniq


def _try_edge_handle(page, kind: str, before_cells: int) -> bool:
    """표 가장자리 ⊕ 핸들을 눌러 행/열을 1개 늘린다.

    핸들은 표 경계 근처에 마우스를 올렸을 때만 보이므로, 후보
    좌표마다 표 안쪽 경계 지점으로 먼저 이동해 핸들을 띄우고
    잠깐 기다린 뒤 핸들 위치로 이동해 누른다. 셀 수가 늘어난
    순간 멈춘다 (한 번에 한 행/열만 추가).
    """
    mouse = getattr(page, "mouse", None)
    if mouse is None:
        return False
    rect = _table_geometry(page)
    if rect is None:
        return False
    pace(0.5)  # scrollIntoView 후 위치 안정
    rect = _table_geometry(page) or rect
    for x, y in _handle_points(page, rect, kind):
        if x < 0 or y < 0:
            continue
        try:
            # 경계 안쪽에 hover해 ⊕ 핸들을 띄운다
            if kind == "row":
                mouse.move(rect["x"] + 6, y)
            else:
                mouse.move(x, rect["y"] + 6)
            pace(0.4)
            mouse.move(x, y)
            pace(0.4)
            mouse.click(x, y)
        except Exception:
            continue
        if _cells_changed(page, before_cells):
            return True
        # Escape를 누르면 표 선택이 풀려 핸들이 사라지므로 누르지 않는다.
    return False


def _try_tab_expand(page, cell_index: int, before_cells: int) -> bool:
    """마지막 셀 끝에서 Tab으로 행 확장 시도 (에디터에 따라 동작)."""
    _click_cell(page, cell_index)
    try:
        page.keyboard.press("End")
        page.keyboard.press("Tab")
    except Exception:
        return False
    pace(0.5)
    return _cells_changed(page, before_cells)


def _grow_table(page, key: str, cell_index: int, kind: str,
                before_cells: int, log: RunLog) -> bool:
    """행/열 1개 추가: 경계 + 버튼(실측) → 도구막대 → 우클릭 → Tab."""
    _click_cell(page, cell_index)
    if _try_edge_handle(page, kind, before_cells):
        log.warn(f"표 {kind} 추가: 표 경계 + 버튼으로 진행했습니다")
        return True
    if _click_table_tool(page, key, before_cells):
        return True
    if _try_context_menu(page, cell_index, key, before_cells):
        log.warn(f"표 {kind} 추가: 우클릭 메뉴로 진행했습니다")
        return True
    if kind == "row" and _try_tab_expand(page, cell_index, before_cells):
        log.warn("표 행 추가: Tab 확장으로 진행했습니다")
        return True
    return False


def _shrink_table(page, key: str, cell_index: int,
                  before_cells: int) -> bool:
    """행/열 1개 삭제: 도구막대 버튼 → 우클릭 메뉴."""
    _click_cell(page, cell_index)
    if _click_table_tool(page, key, before_cells):
        return True
    return _try_context_menu(page, cell_index, key, before_cells)


def _adjust_table_size(page, offset: int, cur_rows: int, cur_cols: int,
                       n_rows: int, n_cols: int, log: RunLog) -> None:
    """기본 표(3×3)를 원고 행/열 수에 맞춘다.

    열 먼저, 행 다음. 추가는 경계 + 버튼(실측) → 도구막대 버튼 →
    셀 우클릭 메뉴 → Tab 순으로 시도한다.
    끝내 못 맞추면 빈 행/열이 남으므로 저장하지 않고 중단한다.
    """
    _click_cell(page, offset)  # 표 선택 -> 표 도구막대/핸들 표시
    guard = 0
    while cur_cols != n_cols and guard < 20:
        guard += 1
        _, cells = _cell_locator(page)
        last_col_cell = offset + cur_cols - 1
        if cur_cols < n_cols:
            if not _grow_table(page, "table_add_col", last_col_cell,
                               "col", cells, log):
                _dump_table_controls(page, log)
                raise DraftAbort(
                    f"표 열을 {cur_cols}열에서 {n_cols}열로 늘리지 못해 "
                    "중단합니다 (열 추가 버튼·우클릭 메뉴·⊕ 핸들 모두 "
                    "실패 — 에디터 화면이 PC 화면 모드인지 확인하세요)")
            cur_cols += 1
        else:
            if not _shrink_table(page, "table_del_col", last_col_cell,
                                 cells):
                raise DraftAbort(
                    f"표 열을 {cur_cols}열에서 {n_cols}열로 줄이지 못해 "
                    "중단합니다 (빈 열이 남는 표는 저장하지 않음)")
            cur_cols -= 1
    guard = 0
    while cur_rows > n_rows and guard < 20:
        guard += 1
        _, cells = _cell_locator(page)
        last_row_cell = offset + (cur_rows - 1) * cur_cols
        if not _shrink_table(page, "table_del_row", last_row_cell, cells):
            raise DraftAbort(
                f"표 행을 {cur_rows}행에서 {n_rows}행으로 줄이지 못해 "
                "중단합니다 (빈 행이 남는 표는 저장하지 않음)")
        cur_rows -= 1
    guard = 0
    while cur_rows < n_rows and guard < 30:
        guard += 1
        _, cells = _cell_locator(page)
        last_row_cell = offset + (cur_rows - 1) * cur_cols
        if not _grow_table(page, "table_add_row", last_row_cell,
                           "row", cells, log):
            _dump_table_controls(page, log)
            raise DraftAbort(
                f"표 행을 {cur_rows}행에서 {n_rows}행으로 늘리지 못해 "
                "중단합니다 (행 추가 버튼·우클릭 메뉴·왼쪽 경계 + 버튼·"
                "Tab 모두 실패 — 에디터 화면이 PC 화면 모드인지, "
                "표 왼쪽에 ⊕ 버튼이 보이는지 확인하세요. "
                "이 표는 저장하지 마세요)")
        cur_rows += 1


def _try_grid_picker(page, n_rows: int, n_cols: int) -> bool:
    """행/열 격자 선택 레이어가 떠 있으면 원하는 크기를 골라 클릭."""
    for sel in SELECTORS["table_grid_cell"]:
        try:
            loc = page.locator(sel)
            total = loc.count()
        except Exception:
            continue
        if total < 4:
            continue
        grid_cols = int(total ** 0.5)
        if grid_cols * grid_cols != total:
            continue
        # 격자보다 큰 표는 격자 최대 크기로 먼저 넣고, 모자란
        # 행/열은 크기 조정 단계(경계 + 버튼 등)에서 늘린다.
        pick_rows = min(n_rows, grid_cols)
        pick_cols = min(n_cols, grid_cols)
        target = loc.nth((pick_rows - 1) * grid_cols + (pick_cols - 1))
        try:
            if hasattr(target, "hover"):
                target.hover()
                pace(0.3)
            target.click()
            pace()
            return True
        except Exception:
            continue
    return False


# ---------------------------------------------------------------- 표 입력
# 1순위: 정확한 크기의 HTML 표 붙여넣기 (text/html + text/plain 둘 다).
# 공개 실측에서 `<table><tbody><tr><td>` 붙여넣기는 se-table이 됐고,
# 2026-12-19 실사용 실패는 text/plain을 뺀 HTML 단독 붙여넣기였다.
# 표 버튼 기본 3x3의 행 늘리기·열 줄이기도 같은 날 실화면에서
# 실패했으므로 크기 조정은 폴백으로만 쓴다.

def _focus_body_caret_end(page) -> None:
    """본문 마지막 텍스트 영역(표 셀 제외) 끝으로 커서를 옮긴다."""
    try:
        page.evaluate(
            "() => { let eds = Array.from(document.querySelectorAll("
            "'.se-main-container .se-text-paragraph'))"
            ".filter(e => !e.closest('.se-table'));"
            " if (!eds.length) eds = Array.from(document.querySelectorAll("
            "'.se-main-container [contenteditable=true]'))"
            ".filter(e => !e.closest('.se-table'));"
            " const el = eds[eds.length - 1]; if (!el) return false;"
            " el.focus();"
            " const sel = window.getSelection();"
            " const range = document.createRange();"
            " range.selectNodeContents(el); range.collapse(false);"
            " sel.removeAllRanges(); sel.addRange(range);"
            " return true; }")
    except Exception:
        pass
    pace(0.3)


def _table_html(rows: list[list[str]]) -> str:
    """붙여넣기용 단순 표 HTML. 머리 행은 td+b, 셀 안에 <p> 없음.

    LeeYudok/agents-scaffold dok3-naver-blog 실측(2026-11-18,
    표 7개): `<table><tbody><tr><td>` 붙여넣기가 se-table이 되고
    머리 행은 `<td><b>`로 굵게 넣는다. Johnhyeon/naver-blog-mcp도
    셀 안에 문단을 넣지 않는다(thead/th 또는 td 직접 텍스트).
    """
    out = ["<table><tbody>"]
    for r, row in enumerate(rows):
        out.append("<tr>")
        for cell in row:
            text = _html.escape(cell).replace("\n", "<br>")
            if r == 0 and text:
                text = f"<b>{text}</b>"
            out.append(f"<td>{text}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def _cf_html_bytes(fragment: str) -> bytes:
    """Windows CF_HTML 클립보드 형식 바이트 (오프셋은 바이트 기준)."""
    prefix = "<html><body><!--StartFragment-->"
    suffix = "<!--EndFragment--></body></html>"
    header_tpl = ("Version:0.9\r\nStartHTML:{:010d}\r\n"
                  "EndHTML:{:010d}\r\nStartFragment:{:010d}\r\n"
                  "EndFragment:{:010d}\r\n")
    header_len = len(header_tpl.format(0, 0, 0, 0).encode())
    start_html = header_len
    start_frag = start_html + len(prefix.encode())
    end_frag = start_frag + len(fragment.encode())
    end_html = end_frag + len(suffix.encode())
    header = header_tpl.format(start_html, end_html, start_frag, end_frag)
    return (header + prefix + fragment + suffix).encode()


def _set_windows_html_clipboard(html_text: str, plain_text: str) -> bool:
    """윈도우 네이티브 클립보드에 CF_HTML+유니코드 텍스트를 넣는다.

    엑셀에서 복사한 표와 같은 형식이라 브라우저 클립보드 API보다
    에디터가 표로 인식할 가능성이 높다. 윈도우가 아니면 False.
    """
    import sys
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.RegisterClipboardFormatW.restype = wintypes.UINT
        cf_html = user32.RegisterClipboardFormatW("HTML Format")
        if not cf_html:
            return False
        # 다른 프로그램이 클립보드를 잠깐 잡고 있으면 OpenClipboard가
        # 실패한다. 표 몇 개는 붙여넣기가 되고 하나만 안 되는
        # 간헐 실패(2026-12-19 원더코드 4x4 표)의 유력한 원인이라
        # 짧게 재시도한다.
        import time
        opened = False
        for _ in range(6):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.25)
        if not opened:
            return False
        try:
            user32.EmptyClipboard()
            ok = True
            for fmt, data in ((cf_html, _cf_html_bytes(html_text)),
                              (13, plain_text.encode("utf-16-le") + b"\x00\x00")):
                handle = kernel32.GlobalAlloc(0x0002, len(data))  # MOVEABLE
                if not handle:
                    ok = False
                    break
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    kernel32.GlobalFree(handle)
                    ok = False
                    break
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(fmt, handle):
                    kernel32.GlobalFree(handle)
                    ok = False
                    break
                # 성공하면 소유권이 시스템으로 넘어가 해제하면 안 된다.
            return ok
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


def _paste_via_clipboard(page, html_text: str,
                         plain_text: str | None = None) -> bool:
    return _paste_via_clipboard_reason(page, html_text, plain_text)[0]


def _paste_via_clipboard_reason(page, html_text: str,
                                plain_text: str | None = None
                                ) -> tuple[bool, str]:
    """클립보드에 text/html과 text/plain을 둘 다 넣고 Ctrl+V.

    HTML 단독 붙여넣기는 2026-12-19 실사용에서 텍스트로 박혔다.
    둘 다 넣는 방식이 공개 실측(표 7개 성공)과 엑셀 복사와 같다.
    윈도우에서는 네이티브 CF_HTML을 먼저 시도한다.
    실패하면 (False, 사유)를 돌려준다 — 사유 없이 크기 조정
    폴백으로 넘어가면 왜 붙여넣기가 안 됐는지 로그로 알 수 없다.
    """
    if plain_text is None:
        plain_text = re.sub(r"<[^>]+>", "\n", html_text)
        plain_text = "\n".join(
            line.strip() for line in plain_text.splitlines() if line.strip())
    try:
        page.bring_to_front()
    except Exception:
        pass
    if _set_windows_html_clipboard(html_text, plain_text):
        page.keyboard.press("Control+v")
        pace()
        return True, "윈도우 CF_HTML 클립보드"
    ctx = getattr(page, "context", None)
    if ctx is not None:
        try:
            from urllib.parse import urlparse
            parsed = urlparse(getattr(page, "url", "") or "")
            origin = (f"{parsed.scheme}://{parsed.netloc}"
                      if parsed.scheme and parsed.netloc
                      else "https://blog.naver.com")
            ctx.grant_permissions(
                ["clipboard-read", "clipboard-write"], origin=origin)
        except Exception:
            pass
    try:
        ok = page.evaluate(
            "async (arg) => { try {"
            " await navigator.clipboard.write([new ClipboardItem({"
            "  'text/html': new Blob([arg.html], {type: 'text/html'}),"
            "  'text/plain': new Blob([arg.plain], {type: 'text/plain'})"
            " })]); return true;"
            " } catch (e) { return false; } }",
            {"html": html_text, "plain": plain_text})
    except Exception as e:
        return False, f"클립보드 쓰기 평가 실패: {e}"
    if ok is not True:
        return False, ("클립보드 쓰기 거부 (윈도우 CF_HTML 실패 + "
                       "navigator.clipboard.write 거부 — 포커스/권한/"
                       "클립보드 점유 가능)")
    page.keyboard.press("Control+v")
    pace()
    return True, "브라우저 클립보드 API"


def _paste_via_event(page, html_text: str,
                     plain_text: str | None = None) -> bool:
    return _paste_via_event_reason(page, html_text, plain_text)[0]


def _paste_via_event_reason(page, html_text: str,
                            plain_text: str | None = None
                            ) -> tuple[bool, str]:
    """합성 paste 이벤트로 HTML+평문 전달 (표 붙여넣기 1순위).

    Johnhyeon/naver-blog-mcp paste_html_event 실측 구현 그대로:
    activeElement가 iframe이면 커서가 있는 문서까지 내려가 그
    문서의 activeElement에 DataTransfer를 실어 쏘고(composed:true),
    에디터가 받았는지를 defaultPrevented로 확인한다. OS 클립보드를
    거치지 않아 화면 잠금·창 포커스·클립보드 점유와 무관하다
    (2026-10-13 실측: 잠긴 화면에서 OS 클립보드 붙여넣기는 표가
    글자로 갔고, 이벤트 방식은 표 0->1 확인).
    예전 코드는 아무 contentEditable iframe의 body나 마지막 문단에
    쏴서 커서 자리와 어긋날 수 있었고 수신 여부도 확인하지 않았다.
    """
    if plain_text is None:
        plain_text = re.sub(r"<[^>]+>", "", html_text)
    try:
        handled = page.evaluate(
            "([html, text]) => {"
            " let doc = document, t = doc.activeElement;"
            " while (t && t.tagName === 'IFRAME' && t.contentDocument)"
            "  { doc = t.contentDocument; t = doc.activeElement; }"
            " t = t || doc.body;"
            " const dt = new DataTransfer();"
            " dt.setData('text/html', html);"
            " dt.setData('text/plain', text);"
            " const ev = new ClipboardEvent('paste',"
            "  {clipboardData: dt, bubbles: true, cancelable: true,"
            "   composed: true});"
            " t.dispatchEvent(ev);"
            " return ev.defaultPrevented; }",
            [html_text, plain_text])
    except Exception as e:
        return False, f"합성 paste 이벤트 평가 실패: {e}"
    pace()
    if handled is True:
        return True, "합성 paste 이벤트(에디터 수신 확인)"
    return False, ("합성 paste 이벤트를 에디터가 받지 않음"
                   "(defaultPrevented=false — 커서가 본문에 없을 수 있음)")


def _last_table_texts(page, count: int | None = None) -> list[str] | None:
    """마지막 표의 셀 텍스트 목록. 못 읽으면 None.

    DOM 표 탐색이 실패해도 셀 로케이터('.se-table td' 등)는 잡히는
    경우가 있어(2026-12-19 실사용), count가 주어지면 마지막 count칸을
    셀 로케이터로 직접 읽는 폴백을 쓴다.
    """
    try:
        texts = page.evaluate(
            "() => { const ts = Array.from(document.querySelectorAll("
            "'.se-table table, .se-main-container table, table'))"
            ".filter(t => t.querySelectorAll('td,th').length"
            " && t.getClientRects().length);"
            " const t = ts[ts.length - 1]; if (!t) return null;"
            " return Array.from(t.querySelectorAll('td,th'))"
            ".map(td => (td.innerText || '').trim()); }")
    except Exception:
        texts = None
    if isinstance(texts, list) and texts and \
            (count is None or len(texts) >= count):
        out = [str(t).strip() for t in texts]
        return out[-count:] if count else out
    if count:
        loc, total = _cell_locator(page)
        if loc is not None and total >= count:
            try:
                return [loc.nth(i).inner_text().strip()
                        for i in range(total - count, total)]
            except Exception:
                return None
    return None



def _dump_table_controls(page, log: RunLog) -> None:
    """표 행/열 추가 실패 시 화면 컨트롤 목록을 로그에 남긴다.

    다음 수정 때 셀렉터를 확정할 근거가 된다 (사용자가 로그 파일을
    보내주면 실제 버튼 클래스/라벨을 알 수 있다).
    """
    try:
        items = page.evaluate(
            "() => Array.from(document.querySelectorAll("
            "'button, [role=button]')).slice(0, 120).map(e => ({"
            " text: (e.innerText || '').trim().slice(0, 30),"
            " cls: String(e.className || '').slice(0, 80),"
            " aria: e.getAttribute('aria-label') || '',"
            " title: e.getAttribute('title') || ''))"
            ".filter(o => o.text || o.aria || o.title)")
    except Exception:
        return
    if isinstance(items, list) and items:
        log.warn(f"표 컨트롤 덤프(실패 진단용): {items!r}"[:3000])


def _norm_body(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


_CARET_STATE_JS = (
    "() => { const n = window.getSelection().anchorNode;"
    " const el = n && (n.nodeType === 1 ? n : n.parentElement);"
    " const p = el && el.closest('.se-text-paragraph');"
    " if (!p || p.closest('.se-table')) return {in_text: false};"
    " return {in_text: true,"
    "  empty: p.innerText.split(String.fromCharCode(8203))"
    "   .join('').trim() === ''}; }")


def _caret_state(page) -> dict | None:
    try:
        state = page.evaluate(_CARET_STATE_JS)
    except Exception:
        return None
    return state if isinstance(state, dict) else None


def _prepare_table_caret(page) -> None:
    """표 붙여넣기 커서를 레퍼런스 방식으로 맞춘다.

    Johnhyeon/naver-blog-mcp: 붙여넣기 전에 컴포넌트를 다시
    클릭하지 않고 타이핑 흐름의 커서를 그대로 쓴다. 이미지/파일
    등으로 포커스가 캡션에 빠졌을 때만 문서 끝 빈 본문 컴포넌트를
    클릭해 돌아오고(_focus_tail), 커서 줄이 비어 있지 않을 때만
    Enter로 새 줄을 만든다(_fresh_line).
    예전 코드는 매 시도 Ctrl+End+Enter로 커서를 문서 끝으로 끌고
    갔는데, 이는 레퍼런스에 없는 조작이라 내부 모델 커서와
    어긋나는 원인이 될 수 있어 제거했다.
    """
    state = _caret_state(page)
    if state is not None and state.get("in_text"):
        if not state.get("empty"):
            page.keyboard.press("Enter")
            pace(0.3)
        return
    # 포커스가 본문 텍스트 밖에 있음 (이미지 캡션, 표 셀, 툴바 등):
    # 문서 끝 본문 문단을 클릭해 돌아온다. 그 문단이 차 있으면
    # 끝으로 가서 새 줄을 만든다.
    try:
        loc = page.locator(".se-component.se-text .se-text-paragraph")
        count = loc.count()
    except Exception:
        count = 0
    if count:
        try:
            loc.nth(count - 1).click()
            pace(0.3)
        except Exception:
            pass
        state = _caret_state(page)
        if state is not None and state.get("in_text") \
                and not state.get("empty"):
            page.keyboard.press("End")
            page.keyboard.press("Enter")
            pace(0.3)
        return
    # 본문 문단을 못 찾는 화면(가짜 페이지 등)에서만 옛 방식 폴백
    page.keyboard.press("Control+End")
    pace(0.3)
    page.keyboard.press("Enter")
    pace(0.5)


def _attempt_paste_table(page, rows: list[list[str]], before: int,
                         before_cells: int, log: RunLog,
                         method: str) -> tuple[str, str]:
    """표 붙여넣기 1회 시도. (결과, 사유)를 돌려준다.

    결과: "ok" 표 삽입·검증 완료 / "dispatch_failed" 클립보드·이벤트
    전달 자체 실패 / "no_reaction" 전달됐지만 표도 본문 변화도 없음 /
    "contaminated" 텍스트로 박혔다가 실행취소로 복구됨.
    표가 생겼는데 크기·내용이 어긋나거나 오염을 되돌리지 못하면
    DraftAbort (깨진 본문 저장 방지).
    """
    n_rows, n_cols = len(rows), len(rows[0])
    flat = [c for row in rows for c in row]
    _prepare_table_caret(page)
    before_body = _norm_body(body_text(page))
    plain_text = re.sub(r"<[^>]+>", "", _table_html(rows))
    if method == "event":
        dispatched, reason = _paste_via_event_reason(
            page, _table_html(rows), plain_text)
    else:
        dispatched, reason = _paste_via_clipboard_reason(
            page, _table_html(rows), plain_text)
    if not dispatched:
        return "dispatch_failed", reason
    # 표 변환은 비동기일 수 있다. 너무 일찍 본문 변화만 보고
    # 텍스트 오염으로 판단해 실행취소하면 변환 중인 표까지
    # 되돌리거나 복구 판정이 꼬인다. 최대 10초 기다린다.
    for _ in range(40):
        if count_of(page, SELECTORS["table_block"]) > before:
            break
        page.wait_for_timeout(250)
    tables_now = count_of(page, SELECTORS["table_block"])
    if tables_now == before + 1:
        _, cells_now = _cell_locator(page)
        cells_delta = cells_now - before_cells
        dims = _table_dims_or_none(page)
        texts = _last_table_texts(page, len(flat))
        norm = lambda t: " ".join(t.replace("\xa0", " ").split())  # noqa: E731
        content_ok = texts is not None and len(texts) == len(flat) and \
            all(norm(a) == norm(b) for a, b in zip(texts, flat))
        content_bad = texts is not None and len(texts) == len(flat) and \
            not content_ok
        # 검증 기준: 셀 개수 + 셀 내용 대조가 기본이다. 행/열을 DOM에서
        # 읽을 수 있으면 그것도 맞아야 하지만, 못 읽는다는 이유만으로
        # 중단하지 않는다 (2026-12-19: 7x3=21칸이 제대로 들어갔는데
        # 크기 확인 실패로 중단된 사고). 단, 크기도 못 읽고 내용도
        # 대조할 수 없으면 확인 불가라 중단한다.
        if cells_delta != len(flat) or content_bad or \
                (dims is not None and dims != (n_rows, n_cols)) or \
                (dims is None and not content_ok):
            _dump_table_controls(page, log)
            dims_text = (f"{dims[0]}행x{dims[1]}열" if dims
                         else "행/열 확인 불가")
            raise DraftAbort(
                f"붙여넣은 표가 원고와 달라 중단합니다 (원고 "
                f"{n_rows}행x{n_cols}열 {len(flat)}칸, 화면 {dims_text} "
                f"셀 {cells_delta}칸, 내용 "
                f"{'일치' if content_ok else '불일치/확인 불가'} "
                "— 깨진 표는 저장하지 않음. 이 글은 저장하지 마세요)")
        if dims is None:
            log.warn(f"표 {n_rows}행x{n_cols}열: 행/열은 DOM에서 못 읽어 "
                     f"셀 {cells_delta}칸과 셀 내용 대조로 검증했습니다 "
                     "— 발행 전 표 모양을 눈으로 확인하세요")
        else:
            log.warn(f"표 {n_rows}행x{n_cols}열을 HTML 붙여넣기로 "
                     "넣었습니다 — 발행 전 표 모양을 눈으로 확인하세요")
        pace()
        _move_to_end(page)
        return "ok", reason
    if tables_now != before:
        raise DraftAbort(
            f"표 붙여넣기 후 표 개수가 기대와 달라 중단합니다 "
            f"({before}개 -> {tables_now}개 — 저장하지 않음)")
    if _norm_body(body_text(page)) == before_body:
        return "no_reaction", f"{reason}로 전달됐지만 표가 생기지 않음"
    # 텍스트로 박힘: 실행취소로 넣은 셀 텍스트가 사라지는지 본다.
    # 본문 전체가 붙여넣기 전과 똑같아졌는지는 자동저장 표시 같은
    # 무관한 변화에도 실패해, 실제로는 되돌아왔는데도 전체를
    # 중단시키는 원인이 됐다(2026-12-19 원더코드). 반대로 셀
    # 텍스트가 남아 있는 동안만 실행취소를 눌러, 이전 정상 입력까지
    # 되돌리는 과잉 실행취소는 막는다.
    distinctive = [c for c in dict.fromkeys(flat) if len(c.strip()) >= 2]
    before_counts = {c: before_body.count(c) for c in distinctive}

    def contaminated_left() -> bool:
        now = _norm_body(body_text(page))
        return any(now.count(c) > before_counts[c] for c in distinctive)

    for _ in range(6):
        if not contaminated_left():
            return "contaminated", "표가 아닌 텍스트로 들어가 실행취소로 복구"
        page.keyboard.press("Control+z")
        pace(0.6)
        if count_of(page, SELECTORS["table_block"]) > before:
            break  # 늦게 표로 변환됨 — 아래에서 다시 판단하지 않고 중단
    if not contaminated_left() and \
            count_of(page, SELECTORS["table_block"]) == before:
        return "contaminated", "표가 아닌 텍스트로 들어가 실행취소로 복구"
    undo = first_visible(page, SELECTORS["undo_button"])
    if undo is not None and contaminated_left():
        try:
            undo.click()
            pace(0.6)
        except Exception:
            pass
        if not contaminated_left():
            return "contaminated", \
                "표가 아닌 텍스트로 들어가 실행취소 버튼으로 복구"
    raise DraftAbort(
        "표 붙여넣기가 표가 아닌 텍스트로 들어갔고 실행취소로도 "
        "되돌리지 못해 중단합니다 — 깨진 상태로 저장하지 않습니다. "
        "본문을 확인한 뒤 수동으로 다시 실행하세요")


def _try_paste_table(page, rows: list[list[str]], before: int,
                     before_cells: int, log: RunLog
                     ) -> tuple[bool, str]:
    """정확한 크기 표 붙여넣기 (1순위). (성공 여부, 실패 사유 요약).

    순서는 합성 paste 이벤트 -> OS 클립보드다
    (Johnhyeon/naver-blog-mcp 2026-10-13 실측 이후 순서).
    이벤트는 OS 클립보드·창 포커스·화면 잠금과 무관하고,
    클립보드는 이벤트를 에디터가 받지 않을 때의 2순위다.
    어느 쪽이 텍스트로 박혀 실행취소로 복구돼도 다른 쪽은
    시도한다 — 예전 코드는 클립보드 1차 오염에서 재시도를 끊어
    이벤트를 시도조차 하지 않고 크기 조정(3열->4열, 실화면 실패
    이력)으로 넘어가 중단됐다(2026-12-19 원더코드 4x4 표).
    """
    n_rows, n_cols = len(rows), len(rows[0])
    reasons: list[str] = []
    # event -> clipboard 순서 (레퍼런스 실측 순서).
    # dispatch_failed와 no_reaction은 본문이 그대로라 재시도해도
    # 중복이 생기지 않고, contaminated는 실행취소 복구 후라
    # 다른 방식으로 다시 시도해도 중복이 생기지 않는다.
    for attempt, method in enumerate(
            ("event", "clipboard"), start=1):
        outcome, reason = _attempt_paste_table(
            page, rows, before, before_cells, log, method)
        if outcome == "ok":
            if reasons:
                log.warn(
                    f"표 {n_rows}행x{n_cols}열 붙여넣기 {attempt}번째 "
                    f"시도({method})에서 성공했습니다. 앞선 실패: "
                    + " / ".join(reasons))
            return True, ""
        reasons.append(f"{attempt}차 {method}: {reason}")
        log.warn(f"표 {n_rows}행x{n_cols}열 붙여넣기 실패 "
                 f"({attempt}차 {method}): {reason}")
        # contaminated여도 다른 전달 방식은 시도한다. 예전 코드는
        # 클립보드 오염 복구 후 재시도를 끊어 이벤트 방식을 시도조차
        # 하지 않고 크기 조정으로 넘어갔다(2026-12-19 원더코드 중단).
        pace(0.5)
    summary = " / ".join(reasons)
    log.warn(f"표 {n_rows}행x{n_cols}열 붙여넣기 최종 실패: {summary} "
             "— 표 버튼+크기 조정 폴백으로 진행합니다")
    return False, summary

def _delete_broken_table(page, before: int) -> bool:
    """폴백 실패로 남은 깨진 표를 지운다. 표 개수가 원래대로면 True.

    DOM을 직접 지우면 내부 모델과 어긋나므로, 표를 클릭해 선택한
    뒤 실제 Delete/Backspace 키로 지운다. 못 지우면 False —
    그 경우 이미지 폴백을 쓰지 않고 중단해야 깨진 표가 저장되지
    않는다.
    """
    if count_of(page, SELECTORS["table_block"]) == before:
        return True
    for key in ("Delete", "Backspace"):
        try:
            loc = page.locator(SELECTORS["table_block"][0])
            if loc.count() > before:
                loc.nth(before).click()
                pace(0.4)
            page.keyboard.press(key)
            pace(0.6)
        except Exception:
            pass
        if count_of(page, SELECTORS["table_block"]) == before:
            return True
    return count_of(page, SELECTORS["table_block"]) == before


def _input_table(page, block: Block, log: RunLog, preset=None,
                 pkg_root: Path | None = None) -> str:
    """표 1개를 에디터에 넣는다. "table" 또는 "table_image" 반환.

    1순위: 정확한 크기 HTML 표 붙여넣기 (합성 paste 이벤트 먼저,
    OS 클립보드 다음 — 레퍼런스 실측 순서).
    2순위: 표 버튼 -> 행/열 입력칸·격자·기본 3x3 크기 조정 ->
    셀 타이핑.
    최후: 표를 이미지로 렌더링해 첨부 (pkg_root가 있을 때만).
    표 텍스트가 검색·AI 인용에 안 읽히는 단점이 있어 경고와
    발행 전 체크리스트를 남긴다. 깨진 표가 남아 못 지우면
    이미지 폴백 없이 중단한다.
    """
    rows = [[plain(c) for c in row] for row in block.rows]
    n_rows, n_cols = len(rows), len(rows[0])
    before = count_of(page, SELECTORS["table_block"])
    _, before_cells = _cell_locator(page)

    pasted, paste_reason = _try_paste_table(
        page, rows, before, before_cells, log)
    if pasted:
        return "table"
    try:
        _input_table_fallback(page, rows, before, before_cells, log)
        return "table"
    except DraftAbort as e:
        fallback_reason = str(e)
    # 최후 폴백: 표 이미지 첨부. 깨진 표가 남아 있으면 먼저 지우고,
    # 못 지우면 깨진 표+이미지를 함께 저장하지 않도록 중단한다.
    if pkg_root is None or not _delete_broken_table(page, before):
        raise DraftAbort(
            f"{fallback_reason} (붙여넣기 실패 사유: {paste_reason})")
    from .table_image import render_table_image
    img_path = Path(pkg_root) / f"table_image_{before + 1}.png"
    try:
        render_table_image(rows, img_path)
    except Exception as e:
        raise DraftAbort(
            f"{fallback_reason} (붙여넣기 실패 사유: {paste_reason}; "
            f"표 이미지 생성도 실패: {e})") from e
    _prepare_table_caret(page)
    _attach_image(page, img_path, f"표 이미지({n_rows}행x{n_cols}열)")
    _move_to_end(page)
    log.warn(
        f"표 {n_rows}행x{n_cols}열은 붙여넣기·표 버튼이 모두 실패해 "
        "이미지로 넣었습니다 — 표 안 텍스트가 검색·AI 인용에 "
        "안 읽히니 발행 전 표를 직접 다시 만들지 확인하세요. "
        f"(붙여넣기: {paste_reason} / 표 버튼: {fallback_reason})")
    log.checklist(
        f"표 {n_rows}행x{n_cols}열이 이미지로 들어갔습니다 — 발행 전 "
        "표로 다시 만들거나 이미지 가독성을 확인하세요")
    return "table_image"


def _input_table_fallback(page, rows: list[list[str]], before: int,
                          before_cells: int, log: RunLog) -> None:
    """표 버튼 폴백: 행/열 입력칸·격자·기본 3x3 크기 조정 -> 셀 타이핑."""
    n_rows, n_cols = len(rows), len(rows[0])
    needed = n_rows * n_cols
    _prepare_table_caret(page)
    if not _click_tool(page, "table_button"):
        raise DraftAbort(
            "표 삽입 버튼을 찾지 못해 중단합니다 "
            "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
    pace()
    # 행/열 입력칸이 있으면 크기를 지정하고 확인을 누른다.
    rows_input = first_visible(page, SELECTORS["table_rows_input"])
    cols_input = first_visible(page, SELECTORS["table_cols_input"])
    if rows_input is not None and cols_input is not None:
        rows_input.fill(str(n_rows))
        cols_input.fill(str(n_cols))
        pace()
        for text in ("확인", "삽입", "만들기"):
            if page.get_by_text(text, exact=True).count() > 0:
                click_text(page, text)
                break
    elif count_of(page, SELECTORS["table_block"]) == before:
        # 표가 바로 안 들어갔으면 격자 선택 레이어일 수 있다.
        _try_grid_picker(page, n_rows, n_cols)

    for _ in range(TABLE_WAIT_LOOPS):
        if count_of(page, SELECTORS["table_block"]) > before:
            break
        page.wait_for_timeout(1000)
    if count_of(page, SELECTORS["table_block"]) != before + 1:
        raise DraftAbort(
            f"표 삽입 후 표 개수가 기대와 달라 중단합니다 "
            f"({before}개 → {count_of(page, SELECTORS['table_block'])}개, "
            "행/열 선택 방식은 probe로 확정 필요)")

    _, cells_now = _cell_locator(page)
    new_cells = cells_now - before_cells
    if new_cells <= 0:
        raise DraftAbort(
            "표는 생겼는데 셀을 찾지 못해 중단합니다 "
            "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
    cur_rows, cur_cols = _last_table_dims(page, new_cells)
    if (cur_rows, cur_cols) != (n_rows, n_cols):
        log.warn(f"표 기본 크기 {cur_rows}행×{cur_cols}열을 원고 "
                 f"{n_rows}행×{n_cols}열로 조정합니다")
        _adjust_table_size(page, before_cells, cur_rows, cur_cols,
                           n_rows, n_cols, log)

    # 셀 단위 입력. 크기는 위에서 맞췄지만, 그래도 셀이 모자라면
    # 입력 중에도 같은 확장 전략(버튼→우클릭→⊕ 핸들→Tab)을 쓴다.
    flat = [c for row in rows for c in row]
    for index, cell in enumerate(flat):
        _, cells_now = _cell_locator(page)
        if before_cells + index >= cells_now:
            last_cell = cells_now - 1
            _grow_table(page, "table_add_row", last_cell, "row",
                        cells_now, log)
            _, cells_now = _cell_locator(page)
            if before_cells + index >= cells_now:
                raise DraftAbort(
                    f"표 행을 늘리지 못해 중단합니다 (원고 {n_rows}행×"
                    f"{n_cols}열 {needed}칸, 화면 {cells_now - before_cells}"
                    "칸에서 멈춤 — 행 추가 버튼·우클릭 메뉴·표 왼쪽 "
                    "⊕ 핸들·Tab 모두 실패. 에디터 화면이 PC 화면 "
                    "모드인지 확인하세요. 이 표는 저장하지 마세요)")
        loc, _ = _cell_locator(page)
        loc.nth(before_cells + index).click()
        pace(0.3)
        if cell:
            page.keyboard.type(cell)

    _, cells_now = _cell_locator(page)
    if cells_now - before_cells != needed:
        raise DraftAbort(
            f"표 셀 수가 원고와 달라 중단합니다 (원고 {needed}칸, 화면 "
            f"{cells_now - before_cells}칸 — 빈 행/열이 남는 표는 "
            "저장하지 않음)")
    # 셀 내용 검증: 화면에서 읽히면 원고와 대조한다. 타이핑이 셀에
    # 안 들어갔거나 엉뚱한 칸에 들어간 경우를 저장 전에 잡는다.
    texts = _last_table_texts(page, needed)
    if texts is not None and len(texts) == needed:
        norm = lambda t: " ".join(t.replace("\xa0", " ").split())  # noqa: E731
        mismatch = [i for i, (a, b) in enumerate(zip(texts, flat))
                    if norm(a) != norm(b)]
        if mismatch:
            raise DraftAbort(
                f"표 셀 내용이 원고와 달라 중단합니다 "
                f"({len(mismatch)}칸 불일치, 첫 불일치 "
                f"{mismatch[0] + 1}번째 칸: 화면 "
                f"{texts[mismatch[0]]!r} vs 원고 {flat[mismatch[0]]!r} "
                "— 깨진 표는 저장하지 않음)")
    log.warn(f"표 {n_rows}행x{n_cols}열을 표 버튼+셀 직접 입력으로 "
             "넣었습니다 — 발행 전 표 모양을 눈으로 확인하세요")
    pace()
    _move_to_end(page)


def _input_related(page, related: list, log: RunLog) -> None:
    """관련글을 본문 끝에 하나씩 넣는다 (제목 문단 + URL 줄).

    실사용: 앵커 링크 붙여넣기는 링크+카드가 중복됐고 두 번째
    관련글은 카드 안에 묻혀 사라졌다. 제목을 일반 문단으로 쓰고
    다음 줄에 URL을 입력하면 에디터가 링크 카드로 바꾸며, 항목마다
    빈 줄을 두고 본문에 실제로 들어갔는지 확인한다.
    """
    if not related:
        return
    _move_to_end(page)
    page.keyboard.press("Enter")
    _type_block(page, "관련 글")
    for item in related:
        title = str(item.get("title", "")).strip()
        url = str(item.get("url", "")).strip()
        if not url:
            continue
        anchor = title or url
        before = body_text(page)
        _move_to_end(page)
        if anchor != url:
            _type_block(page, anchor)
        _type_block(page, url)
        for _ in range(4):
            if body_text(page).count(url) > before.count(url) or \
                    body_text(page).count(anchor) > before.count(anchor):
                break
            page.wait_for_timeout(500)
        if body_text(page).count(url) > before.count(url) or \
                body_text(page).count(anchor) > before.count(anchor):
            log.step("related_link")
            log.checklist(f"관련글 링크 카드가 눌리는지 발행 전 확인: {anchor}")
        else:
            log.warn(f"관련글 입력 확인 실패: {anchor} ({url})")
            log.checklist(f"관련글 직접 추가 필요: {anchor} ({url})")
        page.keyboard.press("Enter")  # 다음 관련글과 간격
        pace(0.3)

def _panel_open(page) -> bool:
    """발행 설정 패널이 열렸는지 (최종 발행 버튼/태그칸/선택상자 존재)."""
    for key in ("publish_confirm", "tags", "selectbox_button"):
        if first_visible(page, SELECTORS[key]) is not None:
            return True
    return False


def _open_publish_panel(page, log: RunLog) -> bool:
    """상단 publish_btn으로 발행 설정 패널만 연다 (발행 아님).

    패널이 이미 열려 있으면 True. 패널 버튼이 없고 카테고리 컨트롤이
    본화면에 보이는 옛 화면이면 False를 돌려주고 그대로 설정한다.
    publish_btn을 눌렀는데 패널이 안 열리면 엉뚱한 클릭을 이어가지
    않고 중단한다. '발행' 텍스트 버튼은 찾지도 누르지도 않는다.
    """
    if _panel_open(page):
        return True
    btn = first_visible(page, SELECTORS["publish_panel_button"])
    if btn is None:
        if first_visible(page, SELECTORS["category"]) is not None:
            log.warn("발행 패널 버튼이 없어 본화면 카테고리 컨트롤로 설정")
            return False
        raise DraftAbort(
            "발행 설정 패널 버튼(publish_btn)을 찾지 못해 중단합니다 — "
            "카테고리·태그는 패널 안에 있어 설정할 수 없습니다 "
            "(probe로 화면을 덤프해 셀렉터를 확정하세요)")
    btn.click()
    pace(1.2)
    if not _panel_open(page):
        raise DraftAbort(
            "발행 설정 패널이 열리지 않아 중단합니다 — 최종 발행 버튼은 "
            "누르지 않았고 임시저장도 하지 않았습니다. 화면 상태를 "
            "확인한 뒤 수동으로 다시 실행하세요")
    log.step("open_publish_panel")
    return True


def _close_publish_panel(page, log: RunLog) -> None:
    """패널을 닫는다. 안 닫히면 임시저장하지 않고 중단한다."""
    if not _panel_open(page):
        return
    close = first_visible(page, SELECTORS["publish_panel_close"])
    if close is not None:
        close.click()
        pace(0.8)
    if _panel_open(page):
        page.keyboard.press("Escape")
        pace(0.8)
    if _panel_open(page):
        raise DraftAbort(
            "발행 설정 패널을 닫지 못해 중단합니다 — 최종 발행은 누르지 "
            "않았습니다. 패널을 직접 닫고 임시저장을 눌러주세요 "
            "(본문·카테고리·태그는 화면에 그대로 있습니다)")
    log.step("close_publish_panel")


def _panel_options(page) -> list[tuple[str, object]]:
    """열린 드롭다운의 보이는 옵션 (텍스트, locator) 목록. 중복 텍스트 제거."""
    seen: set[str] = set()
    out: list[tuple[str, object]] = []
    for sel in SELECTORS["selectbox_option"]:
        options = page.locator(sel)
        for j in range(options.count()):
            opt = options.nth(j)
            try:
                if not opt.is_visible():
                    continue
                text = opt.inner_text().strip()
                if not text:
                    # 스크롤 목록 아래쪽 옵션은 스크롤해야 텍스트가 읽힌다
                    opt.scroll_into_view_if_needed()
                    text = opt.inner_text().strip()
            except Exception:
                continue
            if text and text not in seen:
                seen.add(text)
                out.append((text, opt))
    return out


def _click_panel_option(opt, text: str) -> None:
    assert_click_allowed(text.splitlines()[-1].strip())
    try:
        opt.scroll_into_view_if_needed()
    except Exception:
        pass
    opt.click()
    pace(0.6)


def _set_panel_choice(page, value: str) -> str | None:
    """패널 선택 상자(카테고리/주제)에서 값을 고르고 고른 옵션명을 돌려준다.

    정확 일치를 먼저 전 상자에서 찾고, 없을 때만 접두/포함 일치
    (예: meta '생활 경제' → 실제 '생활 경제 팔렛트')를 후보가
    유일할 때 채택한다. 후보가 여럿이면 추측하지 않고 None.
    드롭다운을 닫을 때 Escape를 쓰면 패널까지 닫힐 수 있어 같은
    상자를 다시 눌러 토글로 닫는다.
    """
    boxes = page.locator(SELECTORS["selectbox_button"][0])
    fuzzy: list[tuple[int, int, str]] = []  # (등급, 상자 번호, 옵션명)
    for i in range(boxes.count()):
        box = boxes.nth(i)
        try:
            if not box.is_visible():
                continue
            shown = box.inner_text().strip()
        except Exception:
            continue
        if choice_match_tier(value, shown) == 0:
            return shown  # 이미 선택돼 있음
        box.click()
        pace(0.6)
        picked = None
        for text, opt in _panel_options(page):
            tier = choice_match_tier(value, text)
            if tier == 0:
                picked = (text, opt)
                break
            if tier is not None:
                fuzzy.append((tier, i, text))
        if picked:
            _click_panel_option(picked[1], picked[0])
            return picked[0]
        try:
            box.click()  # 토글로 드롭다운만 닫기 (Escape는 패널까지 닫힘)
        except Exception:
            pass
        pace(0.4)
        if not _panel_open(page):
            break  # 패널이 닫혔으면 더 찾지 않는다 (호출 쪽이 경고+저장 진행)
    if not fuzzy:
        return None
    fuzzy.sort()
    best_tier = fuzzy[0][0]
    best = {(i, t) for tier, i, t in fuzzy if tier == best_tier}
    if len({t for _, t in best}) != 1:
        return None  # 부분 일치 후보가 여럿 — 엉뚱한 카테고리 방지
    box_idx, text = next(iter(best))
    if not _panel_open(page):
        return None
    box = boxes.nth(box_idx)
    box.click()
    pace(0.6)
    for opt_text, opt in _panel_options(page):
        if opt_text == text:
            _click_panel_option(opt, opt_text)
            return opt_text
    try:
        box.click()
    except Exception:
        pass
    pace(0.4)
    return None

def _set_category_topic_tags(page, pkg: Package, log: RunLog) -> None:
    """발행 패널을 열어 카테고리·주제·태그 설정 후 패널을 닫는다.

    최종 발행(confirm_btn)은 누르지 않는다. 패널 설정이 임시저장 글에
    그대로 남는지는 실화면 미검증이라 체크리스트로 남긴다.
    """
    meta = pkg.meta
    # 카테고리 없이 태그/주제만 지정하는 경우도 받는다 (Doc 복사·
    # 붙여넣기 모드). 원고 패키지 경로는 _preflight에서 카테고리를
    # 먼저 강제하므로 기존 동작은 변하지 않는다.
    category = str(meta.get("category", "") or "").strip()
    topic = str(meta.get("topic", "")).strip()
    tags = sanitize_tags(meta.get("tags"), pkg.title, limit=10)

    panel = _open_publish_panel(page, log)
    try:
        # 카테고리를 못 찾아도 중단하지 않는다. 본문 입력이 이미 끝난
        # 뒤라 중단하면 입력이 전부 날아가므로, 경고+체크리스트를 남기고
        # 임시저장까지 진행해 발행 전에 직접 고르게 한다.
        if not category:
            log.warn("카테고리가 지정되지 않아 설정하지 않음 — "
                     "임시저장은 진행하니 발행 전 직접 선택하세요")
            log.checklist("카테고리 직접 설정 필요 (지정하지 않음)")
        elif panel:
            matched = _set_panel_choice(page, category)
            if matched:
                if matched != category:
                    log.warn(f"카테고리 {category!r}와 정확히 같은 옵션이 "
                             f"없어 {matched!r}를 선택했습니다 — "
                             "meta.yaml category를 이 이름으로 고치세요")
                    log.checklist(f"카테고리 확인: {matched} (meta는 {category})")
                log.step("category")
            else:
                log.warn(f"발행 패널에서 카테고리({category!r})를 찾지 "
                         "못해 카테고리를 설정하지 않음 — 임시저장은 "
                         "진행하니 발행 전 직접 선택하세요")
                log.checklist(f"카테고리 직접 설정 필요: {category}")
        else:
            try:
                _set_choice(page, "category", "카테고리", category)
                log.step("category")
            except DraftAbort as e:
                log.warn(f"카테고리 설정 실패 — 임시저장은 진행합니다: {e}")
                log.checklist(f"카테고리 직접 설정 필요: {category}")

        if topic:
            if panel:
                matched_topic = _set_panel_choice(page, topic)
                if not matched_topic:
                    # 주제 표기 차이(비즈니스·경제 vs 경제/비즈니스) 후보 시도
                    for cand in [c.strip() for c in
                                 topic.replace("·", "/").split("/")
                                 if c.strip()]:
                        matched_topic = _set_panel_choice(page, cand)
                        if matched_topic:
                            break
                if matched_topic:
                    if matched_topic != topic:
                        log.warn(f"주제 {topic!r}와 정확히 같은 옵션이 "
                                 f"없어 {matched_topic!r}를 선택했습니다")
                    log.step("topic")
                else:
                    log.warn(f"발행 패널에서 주제({topic!r})를 찾지 못해 "
                             "주제를 설정하지 않음 — 발행 전 직접 확인")
                    log.checklist(f"주제 직접 설정 필요: {topic}")
            else:
                _set_choice(page, "topic", "주제", topic)
                log.step("topic")
        else:
            log.warn("meta.topic이 없어 주제를 설정하지 않음")

        if tags:
            loc = require(page, SELECTORS["tags"], "태그 입력칸")
            loc.click()
            pace()
            for tag in tags:
                page.keyboard.type(tag)
                page.keyboard.press("Enter")
                pace(0.3)
            log.step("tags")
            shown = sum(1 for t in tags if f"#{t}" in body_text(page))
            if shown < len(tags):
                log.warn(f"태그 칩 확인 {shown}/{len(tags)}개 — "
                         "발행 전 태그가 다 들어갔는지 확인")
        else:
            log.warn("meta.tags가 없어 태그를 입력하지 않음")
    finally:
        if panel:
            _close_publish_panel(page, log)
    if panel:
        log.checklist("발행 패널에서 설정한 카테고리·주제·태그가 "
                      "임시저장 글에 남았는지 발행 전 확인")


def _click_save_draft(page) -> None:
    """임시저장: save_btn 셀렉터 우선, 없으면 텍스트 방식 폴백."""
    btn = first_visible(page, SELECTORS["save_button"])
    if btn is not None:
        btn.click()
        pace(1.5)
        return
    click_save_draft(page)


def _set_choice(page, key: str, label: str, value: str) -> None:
    """카테고리/주제 선택 (패널 없는 옛 화면 폴백). 못 찾으면 중단."""
    loc = require(page, SELECTORS[key], f"{label} 설정 컨트롤")
    loc.click()
    pace()
    if page.get_by_text(value, exact=True).count() > 0:
        click_text(page, value)
        return
    # 드롭다운 옵션이 아니라 직접 입력칸인 경우만 fill로 시도한다.
    try:
        loc.fill(value)
        page.keyboard.press("Enter")
        pace()
    except Exception as e:
        raise DraftAbort(
            f"{label} 값({value!r})을 선택/입력하지 못해 중단합니다: {e} "
            "(probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)") from e
