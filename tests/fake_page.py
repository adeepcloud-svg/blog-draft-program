"""오프라인 가짜 페이지 — 실제 네이버/티스토리에 붙지 않고 에디터 로직 검증.

browser_common docstring의 Page API 표면을 흉내 낸다. 시나리오별로
화면 텍스트·요소 존재·이미지 블록 증가를 조절할 수 있다.
"""
from __future__ import annotations

import re


class FakeLocator:
    def __init__(self, page, selector, kind="css", text=None, exact=True,
                 index=None):
        self.page = page
        self.selector = selector
        self.kind = kind
        self.text = text
        self.exact = exact
        self.index = index

    def _matches(self) -> list[dict]:
        if self.kind == "text":
            return [e for e in self.page.elements
                    if (e["text"] == self.text if self.exact
                        else self.text in e["text"])]
        if self.kind == "placeholder":
            return [e for e in self.page.elements
                    if self.text in e.get("placeholder", "")]
        # css: 셀렉터 문자열이 요소의 selectors 집합에 있으면 매칭.
        # 쉼표 셀렉터는 분리해서 검사.
        parts = [p.strip() for p in self.selector.split(",")]
        return [e for e in self.page.elements
                if any(p in e.get("selectors", set()) for p in parts)]

    @property
    def first(self):
        return self.nth(0)

    def nth(self, i):
        return FakeLocator(self.page, self.selector, self.kind, self.text,
                           self.exact, index=i)

    def _picked(self):
        m = self._matches()
        i = self.index or 0
        return m[i] if 0 <= i < len(m) else None

    def count(self):
        return len(self._matches())

    def is_visible(self):
        e = self._picked()
        return bool(e) and e.get("visible", True)

    def inner_text(self):
        e = self._picked()
        return e["text"] if e else ""

    def get_attribute(self, name):
        e = self._picked()
        return e.get("attrs", {}).get(name) if e else None

    def hover(self):
        assert self._picked() is not None, \
            f"hover할 요소 없음: {self.selector or self.text}"

    def click(self, button="left"):
        e = self._picked()
        assert e is not None, f"클릭할 요소 없음: {self.selector or self.text}"
        self.page.clicks.append(e["text"] or self.selector)
        handler = e.get("on_right_click") if button == "right" \
            else e.get("on_click")
        if handler:
            handler(self.page)

    def bounding_box(self):
        e = self._picked()
        return e.get("box") if e else None

    def scroll_into_view_if_needed(self):
        pass

    def fill(self, value):
        self.page.filled.append((self.selector or self.text, value))
        self.page.typed_text += value + "\n"

    def type(self, value, delay=0):
        self.fill(value)

    def press(self, key):
        self.page.keys.append(key)

    def set_input_files(self, path):
        self.page.uploaded.append(str(path))
        self.page.on_upload(str(path))


class _Keyboard:
    def __init__(self, page):
        self.page = page

    def press(self, key):
        self.page.keys.append(key)

    def type(self, text, delay=0):
        self.page.typed_text += text


class _Mouse:
    def __init__(self, page):
        self.page = page

    def move(self, x, y):
        self.page.mouse_moves.append((x, y))

    def click(self, x, y, button="left"):
        self.page.mouse_clicks.append((x, y))
        if self.page.on_mouse_click:
            self.page.on_mouse_click(x, y)


class _FileChooser:
    def __init__(self, page):
        self.page = page

    @property
    def value(self):
        return self

    def set_files(self, path):
        self.page.uploaded.append(str(path))
        self.page.on_upload(str(path))


class _ChooserCtx:
    def __init__(self, page):
        self.page = page

    def __enter__(self):
        return _FileChooser(self.page)

    def __exit__(self, *a):
        return False


class FakePage:
    """elements: [{text, selectors:set, placeholder, visible, attrs, on_click}]"""

    def __init__(self, body="", elements=None, url="https://example.test/"):
        self.body = body
        self.elements = elements or []
        self.url = url
        self.clicks: list[str] = []
        self.filled: list[tuple] = []
        self.uploaded: list[str] = []
        self.keys: list[str] = []
        self.typed_text = ""
        self.keyboard = _Keyboard(self)
        self.mouse = _Mouse(self)
        self.mouse_moves: list[tuple] = []
        self.mouse_clicks: list[tuple] = []
        self.on_mouse_click = None  # (x, y) 콜백 — ⊕ 핸들 흉내 등
        self.image_blocks = 0
        self.table_blocks = 0
        self.upload_adds_image = True   # False면 첨부해도 블록이 안 생김
        self.goto_urls: list[str] = []
        self.screenshots: list[str] = []
        self.evaluated: list[str] = []

    # --- 업로드 시 이미지 블록 증가 흉내 ---
    def on_upload(self, path):
        if path.endswith((".mp4", ".mov")):
            self.elements.append({"text": "", "selectors": {"video"}})
            return
        if self.upload_adds_image:
            self.image_blocks += 1
            self._sync_counts()

    def _sync_counts(self):
        for e in self.elements:
            if e.get("count_source") == "images":
                e["_count"] = self.image_blocks
            if e.get("count_source") == "tables":
                e["_count"] = self.table_blocks

    # --- Page API ---
    def goto(self, url):
        self.goto_urls.append(url)
        self.url = url

    def inner_text(self, selector):
        return self.body + "\n" + self.typed_text

    def locator(self, selector):
        # 이미지/표 카운트 셀렉터는 동적 개수 반환
        page = self

        class CountLocator(FakeLocator):
            def count(self_inner):
                m = self_inner._matches()
                if m and "_count" in m[0]:
                    return m[0]["_count"]
                return len(m)
        return CountLocator(page, selector)

    def get_by_text(self, text, exact=True):
        return FakeLocator(self, "", kind="text", text=text, exact=exact)

    def get_by_placeholder(self, text):
        return FakeLocator(self, "", kind="placeholder", text=text)

    def get_by_role(self, role, name=None):
        return FakeLocator(self, "", kind="text", text=name or "", exact=False)

    def expect_file_chooser(self, timeout=None):
        return _ChooserCtx(self)

    def evaluate(self, js, arg=None):
        self.evaluated.append(str(js)[:80])
        if "navigator.clipboard" in str(js) or \
                "ClipboardEvent" in str(js):
            return False  # 붙여넣기 불가 화면 흉내 -> 표 버튼 폴백
        html = arg.get("html", "") if isinstance(arg, dict) else (arg or "")
        if isinstance(html, str) and "<" in html:
            self.typed_text += re.sub(r"<[^>]+>", " ", html)
            if "<table" in html:
                self.table_blocks += html.count("<table")
                self._sync_counts()
        return True

    def screenshot(self, path=None):
        self.screenshots.append(str(path))

    def wait_for_timeout(self, ms):
        pass
