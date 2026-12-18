@echo off
rem Windows에서 .exe 다시 빌드하기 (Python 3.12 기준)
rem   pip install pyinstaller pillow pyyaml playwright
rem   build_exe.bat
chcp 65001 >nul
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name blog-draft-program ^
  --collect-all playwright ^
  --collect-submodules draft_program ^
  blog_draft_program.py
echo.
echo 완성: dist\blog-draft-program.exe
pause
