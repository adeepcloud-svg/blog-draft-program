"""부의 캔버스 파일럿 드라이버 (Playwright, 사용자 크롬 프로필).

상태: 코드 준비 완료, **실제 네이버 화면에서 아직 검증 안 됨.**
셀렉터는 사용자 노트북에서 첫 실행 때 화면과 대조해 확정해야 한다
(SELECTORS의 TODO 표시 참고). 그래서 기본값은 dry-run이며,
실행은 --execute를 명시했을 때만 한다.

경계 (SPEC 5·8·9절, 절대 바꾸지 말 것):
- 임시저장까지만. 발행 버튼은 찾지도, 누르지도 않는다.
- 비밀번호를 받지 않는다. 사용자가 로그인해 둔 크롬 프로필을 쓴다.
- 계정 불일치·복원 팝업·캡챠·장수 불일치 시 그 자리에서 중단하고
  스크린샷+사유를 남긴다. 자동 재시도 없음 (중복 임시저장 방지).
- 창 1개·탭 1개, 입력 사이 사람 간격. 대량 자동화 아님.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

from .package import Package, load_package
from .plan import EXPECTED_ACCOUNT, Plan, build_plan
from .thumbnail import make_thumbnail

# TODO(노트북 첫 실행): 아래 셀렉터를 실제 네이버 스마트에디터 화면과
# 대조해 확정할 것. 텍스트 기반 로케이터를 우선해 화면 변경에 덜 깨지게 했다.
SELECTORS = {
    "write_url": "https://blog.naver.com/{account}/postwrite",  # TODO 확인
    "draft_list_url": "https://blog.naver.com/{account}",       # TODO 확인
    "restore_popup_text": "작성 중인 글",                        # TODO 확인
    "captcha_texts": ["자동입력 방지", "보안문자"],
    "broken_image_text": "존재하지 않는 이미지입니다",
    "save_draft_text": "임시저장",
    # 발행 버튼 텍스트는 '누르지 않기' 확인용으로만 둔다. 클릭 코드 없음.
    "publish_text_forbidden": "발행",
}

PACE_SECONDS = 0.8  # 입력 사이 간격 (사람 속도)


class PilotAbort(Exception):
    """중단 규칙에 걸렸을 때. 재시도는 사용자 확인 후 수동으로만."""


def _pace() -> None:
    time.sleep(PACE_SECONDS)


def dry_run(pkg: Package) -> Plan:
    """브라우저를 열지 않고 계획만 반환한다 (기본 동작)."""
    return build_plan(pkg)


def execute(pkg: Package, profile_dir: str, log_dir: Path) -> dict:
    """실제 임시저장 실행. 사용자 노트북에서만, --execute 명시 시에만 호출.

    반환: 결과 로그 dict. 중단 시 PilotAbort를 던지고 스크린샷을 남긴다.
    """
    plan = build_plan(pkg)  # 검증 실패·대상 아님은 여기서 중단
    if not profile_dir or not Path(profile_dir).is_dir():
        raise PilotAbort(
            "크롬 프로필 폴더가 없습니다. DRAFT_CHROME_PROFILE 환경변수에 "
            "사용자가 로그인해 둔 크롬 프로필 경로를 지정하세요. "
            "실행 전 크롬 창을 모두 닫아야 프로필 잠금이 풀립니다.")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise PilotAbort(
            "playwright가 없습니다. 노트북에서 `pip install playwright` 후 "
            "다시 실행하세요 (브라우저 다운로드는 하지 않습니다 — "
            "설치된 크롬을 channel='chrome'으로 씁니다).") from e

    make_thumbnail(pkg)  # thumb_final.png (원본 유지)
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    result: dict = {"title": pkg.title, "blog": pkg.blog, "stamp": stamp,
                    "image_total_expected": plan.image_total,
                    "table_count_expected": plan.table_count,
                    "status": "started", "steps_done": []}

    def abort(page, reason: str):
        shot = log_dir / f"abort-{stamp}.png"
        try:
            page.screenshot(path=str(shot))
        except Exception:
            shot = None
        result.update(status="aborted", reason=reason,
                      screenshot=str(shot) if shot else None,
                      note="임시저장 상태가 아닐 수 있음 — 재실행 전 임시저장 목록에서 중복 확인")
        (log_dir / f"result-{stamp}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        raise PilotAbort(f"{reason} (스크린샷: {shot})")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            profile_dir, channel="chrome", headless=False)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(SELECTORS["write_url"].format(account=EXPECTED_ACCOUNT))
            _pace()
            body_text = page.inner_text("body")

            # --- 중단 조건 먼저 확인 ---
            if any(t in body_text for t in SELECTORS["captcha_texts"]):
                abort(page, "캡챠가 떴습니다")
            if SELECTORS["restore_popup_text"] in body_text:
                abort(page, "자동저장 복원 팝업 — 복원하지 않고 중단")
            # TODO(노트북 첫 실행): 로그인 계정 표시 위치를 확인해
            # EXPECTED_ACCOUNT가 화면에 있는지 정확히 검사할 것.
            # 계정을 확인할 수 없으면 진행하지 않는 쪽이 안전하다.
            if EXPECTED_ACCOUNT not in body_text:
                abort(page, f"로그인 계정({EXPECTED_ACCOUNT})을 화면에서 "
                            "확인할 수 없어 중단 (다른 계정 사고 방지)")
            result["steps_done"].append("check_account")

            # TODO(노트북 첫 실행): 아래 입력 단계들을 실제 스마트에디터
            # 셀렉터로 확정할 것. 계획(plan.steps) 순서 그대로,
            # 이미지 첨부마다 블록 생성 확인, 표는 셀 단위 입력.
            # 확정 전까지는 여기서 중단해 엉뚱한 입력을 막는다.
            abort(page, "에디터 셀렉터 미확정 — 노트북 첫 실행에서 화면 대조 후 "
                        "naver_pilot.py의 입력 단계를 확정해야 합니다 "
                        "(계획은 dry-run으로 확인 가능)")
        finally:
            ctx.close()
    return result


def run(root: str, execute_flag: bool = False) -> int:
    pkg = load_package(root)
    if not execute_flag:
        try:
            plan = dry_run(pkg)
        except Exception as e:
            print(f"✗ {e}")
            return 1
        print(plan.to_text())
        print("\n[dry-run] 브라우저를 열지 않았습니다. 실제 실행은 사용자 "
              "노트북에서 --execute 명시 시에만 합니다.")
        return 0
    profile = os.environ.get("DRAFT_CHROME_PROFILE", "")
    log_dir = Path(root) / "_pilot_logs"
    try:
        result = execute(pkg, profile, log_dir)
    except PilotAbort as e:
        print(f"✗ 중단: {e}")
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
