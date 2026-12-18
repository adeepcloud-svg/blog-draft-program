"""probe — 에디터/클립/통계 화면을 읽기만 해서 셀렉터 확정 자료를 남긴다.

첫 실행에서 셀렉터가 안 맞으면 중단되는데, 그때 이 명령으로 화면의
버튼·입력칸·편집 영역 목록(텍스트·클래스·placeholder)과 스크린샷을
덤프해 SELECTORS 후보를 확정한다. 아무것도 클릭·입력하지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

from .blogs import get_blog
from .browser_common import DraftAbort, open_chrome, profile_from_env

DUMP_JS = """
() => {
  const pick = (els) => Array.from(els).slice(0, 200).map(e => ({
    tag: e.tagName.toLowerCase(),
    text: (e.innerText || e.value || '').trim().slice(0, 60),
    cls: (e.className && e.className.baseVal !== undefined)
         ? e.className.baseVal : String(e.className || ''),
    id: e.id || '',
    placeholder: e.getAttribute && e.getAttribute('placeholder') || '',
    type: e.getAttribute && e.getAttribute('type') || '',
    aria: e.getAttribute && e.getAttribute('aria-label') || '',
    contenteditable: e.getAttribute && e.getAttribute('contenteditable') || '',
  }));
  return {
    url: location.href, title: document.title,
    buttons: pick(document.querySelectorAll('button, [role=button], a')),
    inputs: pick(document.querySelectorAll('input, textarea, select')),
    editables: pick(document.querySelectorAll('[contenteditable=true]')),
  };
}
"""

TARGETS = ("write", "clip", "stats", "drafts")


def probe(blog_key: str, target: str = "write",
          out_dir: str = "_probe") -> int:
    if target not in TARGETS:
        print(f"target은 {TARGETS} 중 하나여야 합니다")
        return 2
    info = get_blog(blog_key)
    url = {"write": info.write_url, "clip": info.clip_write_url,
           "stats": info.stats_url, "drafts": info.draft_list_url}[target]
    if not url:
        print(f"{info.name}에는 {target} 화면이 없습니다")
        return 2
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pw = ctx = page = None
    try:
        pw, ctx, page = open_chrome(profile_from_env())
        page.goto(url)
        page.wait_for_timeout(2500)
        dump = page.evaluate(DUMP_JS)
        shot = out / f"probe-{blog_key}-{target}.png"
        page.screenshot(path=str(shot))
        dump_path = out / f"probe-{blog_key}-{target}.json"
        dump_path.write_text(json.dumps(dump, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        print(f"덤프: {dump_path} / 스크린샷: {shot}")
        print(f"버튼 {len(dump['buttons'])}개, 입력칸 {len(dump['inputs'])}개, "
              f"편집영역 {len(dump['editables'])}개 — 클릭/입력은 하지 않았습니다.")
        return 0
    except DraftAbort as e:
        print(f"✗ {e}")
        return 1
    finally:
        if ctx is not None:
            ctx.close()
        if pw is not None:
            pw.stop()
