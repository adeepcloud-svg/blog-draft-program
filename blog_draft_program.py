"""블로그 임시저장 프로그램 .exe 진입점 (PyInstaller 빌드용).

인자 없이 더블클릭하면 GUI 창이 뜬다 (버튼으로 검증/썸네일/임시저장).
인자를 주면 기존 명령줄 모드로 동작한다. 예:
  blog-draft-program.exe validate <원고폴더>
  blog-draft-program.exe run <원고폴더> --execute
"""
import sys


def _attach_console() -> None:
    """windowed 빌드에서 명령줄 모드 출력이 보이도록 부모 콘솔에 붙는다."""
    if sys.stdout is not None:
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except Exception:
        pass


if __name__ == "__main__":
    if len(sys.argv) <= 1:
        from draft_program.gui import main as gui_main
        raise SystemExit(gui_main())
    _attach_console()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    from draft_program.cli import main
    raise SystemExit(main())
