"""업데이트 롤백(교체 실패) + 계정 확인 회귀 테스트 (2026-12-17)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program import updater
from draft_program.browser_common import DraftAbort, verify_naver_account
from draft_program.blogs import get_blog

passed = 0
def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1; print(f"✓ {name}")

check("버전 1.3.0 이상", updater.is_newer(updater.VERSION, "1.3.0")
      and updater.is_newer("1.3.0", "1.1.0"))

bat = updater.build_apply_bat(
    Path(r"C:\Users\young\Downloads\blog-draft-program.exe"),
    Path(r"C:\Users\young\Downloads\blog-draft-program-1.3.0.exe.new"),
    1234,
    Path(r"C:\Users\young\Downloads\_pending_update.json"),
    Path(r"C:\Users\young\Downloads\_update_log.txt"))
check("배치: move 재시도 루프", ":moveloop" in bat and "GEQ 180" in bat)
check("배치: 오류를 숨기지 않음(로그 기록)",
      "_update_log.txt" in bat and 'move /y' in bat
      and 'move /y "C:\\Users\\young\\Downloads\\blog-draft-program-1.3.0.exe.new" '
          '"C:\\Users\\young\\Downloads\\blog-draft-program.exe" >nul' not in bat)
check("배치: 성공 시 pending 삭제+재실행",
      'del "C:\\Users\\young\\Downloads\\_pending_update.json"' in bat
      and 'start "" "C:\\Users\\young\\Downloads\\blog-draft-program.exe"' in bat)
check("배치: 실패 시 pending 유지(다음 실행 재시도)",
      "pending kept" in bat)
check("pending 없음(비frozen) -> False",
      updater.check_pending_on_startup() is False)


class FakePage:
    def __init__(self, url, text="", editor_after=0):
        self.url = url
        self._text = text
        self.editor_after = editor_after  # 이 횟수만큼 기다린 뒤 에디터 표시
        self.waits = 0

    def inner_text(self, _sel):
        return self._text

    def wait_for_timeout(self, _ms):
        self.waits += 1

    def locator(self, _sel):
        page = self

        class Loc:
            @property
            def first(self):
                return self

            def count(self):
                return 1 if page.waits >= page.editor_after else 0

            def is_visible(self):
                return page.waits >= page.editor_after
        return Loc()


info = get_blog("buyi-canvas")
sel = ["textarea[placeholder*='제목']"]

# 아이디 미표시 + 에디터 열림 -> 통과 (기존 1.1.0 실패 모양)
check("계정: 아이디 없어도 에디터 열리면 통과",
      "글쓰기 화면 진입" in verify_naver_account(
          FakePage("https://blog.naver.com/bbanghoon2/postwrite"),
          info, editor_selectors=sel))
# 에디터가 늦게 뜸 -> 기다렸다 통과
p = FakePage("https://blog.naver.com/bbanghoon2/postwrite", editor_after=4)
check("계정: 에디터 지연 로딩 기다림",
      "글쓰기 화면 진입" in verify_naver_account(
          p, info, editor_selectors=sel) and p.waits >= 4)
# 주소가 PostWriteForm으로 바뀌어도 통과
check("계정: PostWriteForm 주소 통과",
      "글쓰기 화면 진입" in verify_naver_account(
          FakePage("https://blog.naver.com/PostWriteForm.naver?blogId=bbanghoon2"),
          info, editor_selectors=sel))
# 로그인 튕김 -> 중단
try:
    verify_naver_account(FakePage("https://nid.naver.com/nidlogin.login"),
                         info, editor_selectors=sel)
    check("계정: 로그인 튕김 중단", False)
except DraftAbort:
    check("계정: 로그인 튕김 중단", True)
# 다른 계정 노출 -> 중단
try:
    verify_naver_account(
        FakePage("https://blog.naver.com/bbanghoon2/postwrite",
                 text="adeepcloud 님"),
        info, editor_selectors=sel)
    check("계정: 다른 계정 중단", False)
except DraftAbort:
    check("계정: 다른 계정 중단", True)
# 에디터 끝내 안 뜸 -> 주소 포함해 중단
try:
    verify_naver_account(
        FakePage("https://blog.naver.com/bbanghoon2/postwrite",
                 editor_after=999),
        info, editor_selectors=sel, wait_ms=1000)
    check("계정: 에디터 없음 중단", False)
except DraftAbort as e:
    check("계정: 에디터 없음 중단(주소 표시)", "postwrite" in str(e))

print(f"전부 통과 ({passed}건)")
