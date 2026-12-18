"""블로그 임시저장 자동프로그램 (제작 중).

1차: 원고 패키지 검증 + 썸네일 합성.
다음: 부의 캔버스 파일럿 (Playwright, 사용자 크롬 프로필, 임시저장까지만).
발행·클립 공개 버튼은 누르지 않는다.
"""


# 윈도우 콘솔 기본 인코딩(cp1252 등)에서는 한글·✓ 출력이
# UnicodeEncodeError로 죽는다 (GitHub Actions windows 러너에서 실증).
# 패키지를 import하는 모든 진입점(프로그램·테스트)에서 표준 출력을
# UTF-8로 고정한다. 창 모드 exe처럼 stdout이 없을 수도 있어 방어한다.
import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):
    try:
        if _stream is not None and hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
del _sys, _stream
