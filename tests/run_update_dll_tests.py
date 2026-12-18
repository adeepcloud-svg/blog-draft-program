"""업데이트 재시작 시 python312.dll 로드 실패 회귀 테스트 (2026-12-17).

원인: PyInstaller onefile 부트로더 환경변수(_PYI_*)가 업데이트 배치를
거쳐 새 exe까지 상속돼, 새 exe가 옛 임시폴더(_MEI...)에서 DLL을 찾다 죽음.
수정: 배치 실행 환경과 배치 내부 양쪽에서 변수를 지운다.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program import updater

passed = 0
def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1; print(f"✓ {name}")

check("버전 1.6.0 이상", updater.is_newer(updater.VERSION, "1.5.0")
      and updater.is_newer("1.6.0", "1.5.0"))

dirty = {
    "_PYI_ARCHIVE_FILE": r"C:\x\blog-draft-program.exe",
    "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI0000556c2",
    "_PYI_PARENT_PROCESS_LEVEL": "1",
    "_PYI_SPLASH_IPC": "123",
    "_PYI_FUTURE_VAR": "x",
    "_MEIPASS2": r"C:\Temp\_MEI0000556c2",
    "PATH": r"C:\Windows",
    "BLOG_DRAFT_UPDATE_URL": "https://example.com/version.json",
}
clean = updater.clean_env(dirty)
check("clean_env: _PYI_* 전부 제거",
      not any(k.startswith("_PYI_") for k in clean))
check("clean_env: _MEIPASS2 제거", "_MEIPASS2" not in clean)
check("clean_env: 일반 변수는 유지",
      clean.get("PATH") == r"C:\Windows"
      and clean.get("BLOG_DRAFT_UPDATE_URL", "").startswith("https://"))
check("clean_env: 원본 불변", "_PYI_ARCHIVE_FILE" in dirty)

bat = updater.build_apply_bat(
    Path(r"C:\Users\young\Downloads\blog-draft-program.exe"),
    Path(r"C:\Users\young\Downloads\blog-draft-program-1.5.0.exe.new"),
    1234,
    Path(r"C:\Users\young\Downloads\_pending_update.json"),
    Path(r"C:\Users\young\Downloads\_update_log.txt"))
for name in updater.PYI_ENV_VARS:
    check(f"배치: {name} 지움", f"set {name}=\r\n" in bat)
check("배치: 변수 지우기가 start보다 먼저",
      bat.index("set _PYI_PARENT_PROCESS_LEVEL=")
      < bat.index('start ""'))
check("배치: 재실행 전 대기", "timeout /t 2" in bat)
check("배치: move 재시도 유지", ":moveloop" in bat and "GEQ 180" in bat)

src = Path(updater.__file__).read_text(encoding="utf-8")
check("배치 실행 2곳 모두 clean_env 사용",
      src.count("env=clean_env()") == 2)

print(f"전부 통과 ({passed}건)")
