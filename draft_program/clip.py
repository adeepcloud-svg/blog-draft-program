"""네이버 클립 임시저장 — 공개 업로드가 아니다 (SPEC 7절).

상태: **실제 네이버 클립 화면에서 아직 검증 안 됨.** SELECTORS는 일반적인
aria-label/placeholder/class 후보이며, 사용자 노트북 첫 실행에서 probe 덤프와
대조해 확정해야 한다. 후보가 안 맞으면 그 자리에서 DraftAbort로 중단한다.

경계:
- 공개(게시) 버튼은 누르지 않는다. 저장은 click_save_draft(임시저장)만 쓴다.
  직접 .click()은 입력 필드와 파일 선택 도구 버튼에만 쓴다.
- 클립 파일 첨부는 1회만. 전송/인코딩 확인이 안 돼도 재첨부하지 않는다
  (중복 클립 방지). 재실행은 임시저장 목록 확인 후 수동으로만.
- AI 활용 설정: meta.clip.ai_generated가 true(기본값)인데 토글이 없거나
  OFF면 끈 채로 저장하지 않고 중단한다.
- **클립 실패가 블로그 글 임시저장 결과를 되돌리지 않는다.** 이 모듈은
  블로그 글을 건드리지 않으며, 호출자(runner)가 DraftAbort를 받아 글 결과와
  따로 기록한다.
- 비밀번호를 받지 않는다. 로그인해 둔 크롬 프로필만 쓴다.

page는 Playwright Page 또는 테스트용 가짜 페이지이며,
browser_common docstring에 명시된 API 표면만 사용한다.
"""
from __future__ import annotations

from .blogs import BlogInfo, get_blog
from .browser_common import (DraftAbort, RunLog, body_text, check_common_aborts,
                             click_save_draft, click_text, count_of,
                             first_visible, pace, require,
                             verify_naver_account)
from .package import Package

# 셀렉터 후보 — 앞쪽이 우선. 실제 화면 미검증 (probe로 확정할 것).
SELECTORS: dict[str, list[str]] = {
    # 파일 입력칸은 보통 숨겨져 있어 first_visible이 아니라 count로 찾는다.
    "file_input": [
        "input[type='file'][accept*='video']",
        "input[type='file']",
    ],
    "file_button": [
        "button[aria-label*='동영상']",
        "button[aria-label*='파일 선택']",
        "button[aria-label*='클립']",
        "[class*='upload'] button",
    ],
    "preview": [
        "video",
        "[class*='clip-preview']",
        "[class*='video-preview']",
        "[class*='preview'] video",
    ],
    "title": [
        "input[placeholder*='제목']",
        "textarea[placeholder*='제목']",
        "[class*='title'] input",
        "[class*='title'] textarea",
    ],
    "description": [
        "textarea[placeholder*='설명']",
        "input[placeholder*='설명']",
        "[class*='description'] textarea",
        "[class*='desc'] textarea",
    ],
    "hashtags": [
        "input[placeholder*='해시태그']",
        "input[placeholder*='태그']",
        "[class*='hashtag'] input",
        "[class*='tag'] input",
    ],
    "ai_toggle": [
        "[role='switch'][aria-label*='AI']",
        "input[type='checkbox'][name*='ai']",
        "input[type='checkbox'][aria-label*='AI']",
        "[class*='ai'] [role='switch']",
        "button[aria-label*='AI']",
    ],
    "link_button": [
        "button[aria-label*='링크']",
        "button[aria-label*='블로그 글']",
        "[class*='link'] button",
    ],
    "link_url_input": [
        "input[type='url']",
        "input[placeholder*='URL']",
        "[class*='link'] input[placeholder*='링크']",
        "input[placeholder*='링크']",
    ],
}

FILE_BUTTON_TEXTS = ["동영상 선택", "파일 선택", "클립 선택"]
LINK_BUTTON_TEXTS = ["블로그 글 연결", "링크 연결", "글 연결"]

UPLOAD_WAIT_LOOPS = 90     # 전송/인코딩 완료 대기 (1초 간격, 재첨부 아님)


def save_clip_draft(page, pkg: Package, log: RunLog) -> dict:
    """클립을 첨부해 임시저장까지만 한다. 공개는 하지 않는다.

    meta.clip이 없으면 {"status": "skipped"}.
    반환: {status, verified, title, ai_generated}
    status는 "saved"(목록에서 제목 확인됨) 또는 "saved_unverified"
    (임시저장은 눌렀으나 목록 검증을 확인하지 못함 — 성공 단정 아님).
    중단 조건에서는 DraftAbort를 던진다. 블로그 글 결과는 그대로 유지된다.
    """
    clip = pkg.meta.get("clip")
    if not clip:
        return {"status": "skipped"}
    if not isinstance(clip, dict):
        raise DraftAbort("meta.clip 형식이 잘못돼 클립을 중단합니다")

    info = _preflight(pkg, clip)
    title = str(clip.get("title", "")).strip()
    # ai_generated 기본값 true. 명시적으로 False일 때만 AI 아님으로 본다.
    ai_generated = clip.get("ai_generated", True) is not False

    page.goto(info.clip_write_url)
    page.wait_for_timeout(1500)
    check_common_aborts(page)
    _check_account(page, info)  # 첨부 전에 계정 재확인 (다른 계정 사고 방지)
    log.step("clip_check_account")

    _attach_clip_once(page, pkg, clip)
    log.step("clip_upload")

    _input_meta(page, clip, log)
    log.step("clip_meta")

    _check_ai_setting(page, ai_generated, log)
    log.step("clip_ai_on")

    if clip.get("cover"):
        # 커버 파일 입력칸을 잘못 건드리면 영상이 교체될 수 있어 자동 지정하지
        # 않는다 (화면 미검증). 발행 전 사용자가 확인한다.
        log.checklist(f"클립 커버 지정 확인 필요: {clip['cover']}")

    _link_post(page, clip, log)

    click_save_draft(page)
    log.step("clip_save_draft")
    page.wait_for_timeout(2000)

    verified = _verify_in_clip_list(page, info, title, log)
    return {
        "status": "saved" if verified else "saved_unverified",
        "verified": verified,
        "title": title,
        "ai_generated": ai_generated,
    }


# ---------------------------------------------------------------- 준비/확인

def _preflight(pkg: Package, clip: dict) -> BlogInfo:
    try:
        info = get_blog(pkg.blog)
    except KeyError:
        raise DraftAbort(f"알 수 없는 블로그: {pkg.blog!r}") from None
    if info.platform != "naver" or not info.clip_write_url:
        raise DraftAbort(f"{info.name}에는 네이버 클립이 없습니다")
    if pkg.errors:
        raise DraftAbort("패키지 검증 오류가 있어 클립을 중단: "
                         + "; ".join(pkg.errors))
    if not str(clip.get("title", "")).strip():
        raise DraftAbort("clip.title이 없어 클립을 중단합니다 "
                         "(제목을 임의로 만들지 않음)")
    fname = str(clip.get("file", "clip.mp4"))
    if not (pkg.root / fname).is_file():
        raise DraftAbort(f"클립 파일이 없어 중단합니다: {fname}")
    return info


def _check_account(page, info: BlogInfo) -> None:
    """계정 확인 — 화면에 아이디가 안 보여도 대상 블로그 클립 주소면
    통과, 로그인 튕김·권한 없음·다른 계정 노출이면 중단."""
    verify_naver_account(page, info)


def _verify_in_clip_list(page, info: BlogInfo, title: str,
                         log: RunLog) -> bool:
    """클립 임시저장 목록에서 제목 확인 시도. 실패해도 재시도하지 않고
    '검증 미확인'으로 남긴다."""
    try:
        page.goto(info.clip_list_url)
        page.wait_for_timeout(1500)
        if title in body_text(page):
            log.step("clip_verify")
            return True
    except Exception:
        pass
    log.warn("클립 임시저장 목록에서 제목을 확인하지 못했습니다 — 검증 미확인 "
             "(성공으로 단정하지 않음, 클립 목록에서 직접 확인하세요)")
    return False


# ---------------------------------------------------------------- 첨부/입력

def _attach_clip_once(page, pkg: Package, clip: dict) -> None:
    """클립 파일을 딱 1회 첨부하고 미리보기 생성을 기다린다.

    확인이 안 돼도 재첨부하지 않는다 (중복 클립 방지, SPEC 7절).
    """
    path = pkg.root / str(clip.get("file", "clip.mp4"))
    before = count_of(page, SELECTORS["preview"])

    attached = False
    for sel in SELECTORS["file_input"]:
        loc = page.locator(sel)
        if loc.count() > 0:
            try:
                loc.first.set_input_files(str(path))
            except Exception as e:
                raise DraftAbort(
                    f"클립 첨부 실패({path.name}): {e} — 재첨부하지 않고 "
                    "중단합니다") from e
            attached = True
            break
    if not attached:
        button = first_visible(page, SELECTORS["file_button"])
        text = None
        if button is None:
            for cand in FILE_BUTTON_TEXTS:
                if page.get_by_text(cand, exact=True).count() > 0:
                    text = cand
                    break
        if button is None and text is None:
            raise DraftAbort(
                "클립 첨부 컨트롤(파일 입력칸/선택 버튼)을 찾지 못해 중단 "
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
                f"클립 첨부 실패({path.name}): {e} — 재첨부하지 않고 "
                "중단합니다") from e

    for _ in range(UPLOAD_WAIT_LOOPS):
        check_common_aborts(page)  # 캡챠/로그인 풀림이면 그 자리에서 중단
        if count_of(page, SELECTORS["preview"]) > before:
            pace()
            return
        page.wait_for_timeout(1000)
    raise DraftAbort(
        "클립 전송/인코딩 완료(미리보기)를 확인하지 못해 중단합니다 — "
        "재첨부하지 않으니, 클립 임시저장 목록에서 이미 올라간 클립이 "
        "있는지 확인한 뒤에만 수동 재실행하세요")


def _fill(page, selectors: list[str], label: str, value: str) -> None:
    loc = require(page, selectors, label)
    try:
        loc.fill(value)
    except Exception:
        try:
            loc.click()
            pace(0.3)
            page.keyboard.type(value)
        except Exception as e:
            raise DraftAbort(f"{label} 입력 실패로 중단합니다: {e}") from e
    pace()


def _input_meta(page, clip: dict, log: RunLog) -> None:
    _fill(page, SELECTORS["title"], "클립 제목 입력칸",
          str(clip["title"]).strip())

    description = str(clip.get("description", "")).strip()
    if description:
        _fill(page, SELECTORS["description"], "클립 설명 입력칸", description)
    else:
        log.warn("clip.description이 없어 설명을 입력하지 않음")

    hashtags = [str(h).strip() for h in (clip.get("hashtags") or [])
                if str(h).strip()]
    if hashtags:
        loc = require(page, SELECTORS["hashtags"], "클립 해시태그 입력칸")
        loc.click()
        pace()
        for tag in hashtags:
            page.keyboard.type(tag)
            page.keyboard.press("Enter")
            pace(0.3)
    else:
        log.warn("clip.hashtags가 없어 해시태그를 입력하지 않음")


def _check_ai_setting(page, ai_generated: bool, log: RunLog) -> None:
    """AI 활용 토글이 ON인지 확인한다. 토글을 직접 켜지는 않는다 —
    못 찾거나 OFF면 끈 채로 저장하지 않고 중단 (SPEC 7절)."""
    if not ai_generated:
        log.warn("clip.ai_generated=false 명시 — AI 활용 설정이 꺼져 있는지 "
                 "발행 전 직접 확인하세요")
        log.checklist("클립 AI 활용 설정 OFF 여부 확인 필요 "
                      "(ai_generated=false)")
        return
    loc = first_visible(page, SELECTORS["ai_toggle"])
    if loc is None:
        # 숨겨진 체크박스만 있는 UI일 수 있어 상태만이라도 확인한다.
        for sel in SELECTORS["ai_toggle"]:
            if "checkbox" not in sel:
                continue
            hidden = page.locator(sel)
            if hidden.count() > 0:
                loc = hidden.first
                break
    if loc is None:
        raise DraftAbort(
            "AI 활용 설정 토글을 찾지 못해 중단합니다 — 끈 채로 임시저장하지 "
            "않습니다 (probe 명령으로 화면을 덤프해 셀렉터를 확정하세요)")
    if not _toggle_is_on(loc):
        raise DraftAbort(
            "AI 활용 설정이 ON으로 확인되지 않아 중단합니다 — 끈 채로 "
            "임시저장하지 않습니다. 화면에서 직접 켠 뒤 재실행하세요")


def _toggle_is_on(loc) -> bool:
    for attr in ("aria-checked", "checked", "data-checked", "data-state"):
        try:
            value = loc.get_attribute(attr)
        except Exception:
            value = None
        if value is not None and str(value).lower() in ("true", "checked",
                                                         "on", "1"):
            return True
    try:
        cls = str(loc.get_attribute("class") or "").lower()
    except Exception:
        cls = ""
    # 부분문자열 금지 ('button'/'icon' 안의 'on' 오탐 방지) — 토큰 단위만.
    tokens = set(cls.replace("_", "-").split())
    if tokens & {"on", "is-on", "checked", "is-checked", "active",
                 "selected"}:
        return True
    if any(t.endswith("-on") for t in tokens):
        return True
    try:
        text = loc.inner_text().strip().upper()
    except Exception:
        text = ""
    return text in ("ON", "켜짐", "사용")


def _link_post(page, clip: dict, log: RunLog) -> None:
    """블로그 글 링크 연결. same이면 발행 후 수동 연결로 남기고,
    URL이면 연결을 시도하되 실패 시 체크리스트로 남긴다 (중단 아님)."""
    link_post = str(clip.get("link_post", "same")).strip()
    if link_post == "same":
        # 이 패키지 글은 아직 임시저장(미발행)이라 링크를 비워 둔다.
        log.checklist("발행 후 클립에 블로그 글 링크 연결 필요")
        log.step("clip_link")
        return
    if link_post in ("", "none"):
        log.step("clip_link")
        return
    if not link_post.startswith(("http://", "https://")):
        log.warn(f"clip.link_post 값을 해석할 수 없음: {link_post!r}")
        log.checklist(f"클립에 블로그 글 링크 연결 필요: {link_post}")
        log.step("clip_link")
        return

    try:
        button = first_visible(page, SELECTORS["link_button"])
        if button is not None:
            button.click()
            pace()
        else:
            clicked = False
            for text in LINK_BUTTON_TEXTS:
                if page.get_by_text(text, exact=True).count() > 0:
                    click_text(page, text)
                    clicked = True
                    break
            if not clicked:
                raise DraftAbort("링크 연결 버튼 없음")
        url_input = first_visible(page, SELECTORS["link_url_input"])
        if url_input is None:
            raise DraftAbort("링크 URL 입력칸 없음")
        url_input.fill(link_post)
        pace()
        confirmed = False
        for text in ("확인", "연결", "삽입"):
            if page.get_by_text(text, exact=True).count() > 0:
                click_text(page, text)
                confirmed = True
                break
        if not confirmed:
            raise DraftAbort("링크 확인 버튼 없음")
        log.step("clip_link")
    except Exception as e:
        log.warn(f"클립 블로그 글 링크 연결 실패: {e}")
        log.checklist(f"클립에 블로그 글 링크 연결 필요: {link_post}")
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        pace()
        log.step("clip_link")
