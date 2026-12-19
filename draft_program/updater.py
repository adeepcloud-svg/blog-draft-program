"""자동 업데이트 — 서버의 version.json을 확인해 새 exe로 교체한다.

동작:
1. UPDATE_MANIFEST_URL(환경변수 BLOG_DRAFT_UPDATE_URL 또는 GUI 설정
   update_url로 바꿀 수 있음)에서 version.json을 받는다.
   형식: {"version": "1.9.0", "url": "https://.../blog-draft-program.exe",
          "sha256": "...", "notes": "변경 내용"}
2. 내 버전보다 새것이면 exe를 내려받아 sha256을 검증한다.
3. 실행 중인 exe는 자기 자신을 덮어쓸 수 없으므로, 작은 배치 파일이
   프로그램 종료를 기다렸다가 교체(옛 파일은 .bak 보관)하고 다시 켠다.

서버에 올릴 파일은 저장소 루트의 update-server/ 참고 (MANUAL.md).
압축파일을 매번 받아 풀 필요가 없어진다.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

VERSION = "2.0.10"

# 기본 업데이트 서버: GitHub Releases (공개 저장소 필요).
# 저장소를 만들면 이 주소 그대로 동작한다. 다른 서버를 쓰면
# 환경변수 BLOG_DRAFT_UPDATE_URL 또는 GUI 설정 update_url로 지정.
DEFAULT_MANIFEST_URL = (
    "https://github.com/adeepcloud-svg/blog-draft-program"
    "/releases/latest/download/version.json"
)


def manifest_url(settings: dict | None = None) -> str:
    env = os.environ.get("BLOG_DRAFT_UPDATE_URL", "").strip()
    if env:
        return env
    if settings and str(settings.get("update_url", "")).strip():
        return str(settings["update_url"]).strip()
    return DEFAULT_MANIFEST_URL


def _ver_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for piece in str(v).strip().lstrip("v").split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def is_newer(remote: str, current: str = VERSION) -> bool:
    return _ver_tuple(remote) > _ver_tuple(current)


def _fetch(url: str, timeout: float = 15) -> bytes:
    if not (url.startswith("https://")
            or url.startswith(("http://localhost", "http://127.0.0.1"))):
        raise ValueError(f"업데이트 주소는 https여야 합니다: {url}")
    req = urllib.request.Request(
        url, headers={"User-Agent": f"blog-draft-program/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def check_update(settings: dict | None = None) -> dict | None:
    """새 버전이 있으면 manifest dict, 없으면 None. 실패하면 예외."""
    url = manifest_url(settings)
    data = json.loads(_fetch(url).decode("utf-8"))
    if not isinstance(data, dict) or not data.get("version"):
        raise ValueError("version.json 형식이 잘못됐습니다.")
    if is_newer(str(data["version"])):
        if not data.get("url") or not data.get("sha256"):
            raise ValueError("version.json에 url/sha256이 없습니다.")
        return data
    return None


def download_and_verify(manifest: dict, dest_dir: Path,
                        progress=None) -> Path:
    """새 exe를 내려받아 sha256 검증 후 경로 반환."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"blog-draft-program-{manifest['version']}.exe.new"
    url = str(manifest["url"])
    if not (url.startswith("https://")
            or url.startswith(("http://localhost", "http://127.0.0.1"))):
        raise ValueError(f"다운로드 주소는 https여야 합니다: {url}")
    req = urllib.request.Request(
        url, headers={"User-Agent": f"blog-draft-program/{VERSION}"})
    h = hashlib.sha256()
    done = 0
    with urllib.request.urlopen(req, timeout=60) as resp, \
            open(dest, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if h.hexdigest().lower() != str(manifest["sha256"]).lower():
        dest.unlink(missing_ok=True)
        raise ValueError("다운로드 파일 검증(sha256) 실패 — 업데이트를 중단합니다.")
    return dest


PENDING_NAME = "_pending_update.json"
LOG_NAME = "_update_log.txt"

# PyInstaller onefile 부트로더가 자식 프로세스에 심어 두는 환경변수.
# 2026-12-17 실사용 문제: 업데이트 배치를 이 환경 그대로 띄우면 배치가
# start로 켠 새 exe가 변수를 물려받아, 자기가 이미 풀린 자식인 줄 알고
# 옛 임시폴더(_MEI...)에서 python312.dll을 찾다가
# "Failed to load Python DLL ... 지정된 모듈을 찾을 수 없습니다"로 죽었다.
# (옛 폴더는 종료 중인 옛 부트로더가 지우는 중이라 더 확실히 없다.)
# 그래서 배치를 띄울 때와 배치 안에서 새 exe를 켜기 전, 두 곳 모두 지운다.
PYI_ENV_VARS = (
    "_PYI_ARCHIVE_FILE",
    "_PYI_APPLICATION_HOME_DIR",
    "_PYI_PARENT_PROCESS_LEVEL",
    "_PYI_SPLASH_IPC",
    "_MEIPASS2",
)


def clean_env(env: dict | None = None) -> dict:
    """PyInstaller 내부 환경변수를 뺀 환경 사본 (새 exe 재실행용)."""
    out = dict(os.environ if env is None else env)
    for key in list(out):
        if key in PYI_ENV_VARS or key.startswith("_PYI_"):
            del out[key]
    return out


def build_apply_bat(current: Path, new_exe: Path, pid: int,
                    pending: Path, log: Path) -> str:
    """교체 배치 내용. 실패를 숨기지 않고, 잠금이 풀릴 때까지 재시도한다.

    2026-12-17 실사용 문제: 옛 배치는 PID가 사라지면 move를 딱 한 번
    시도하고 오류를 >nul로 숨겼다. PyInstaller onefile은 자식 프로세스가
    끝나도 부트로더 부모가 exe 파일을 잠깐 더 붙잡고 있어 move가
    실패했고, 그 뒤 옛 exe를 다시 켜 버려 "업데이트했는데 이전 버전으로
    돌아가는" 것처럼 보였다. 그래서 move 성공까지 최대 3분 재시도하고,
    전 과정을 _update_log.txt에 남긴다.
    """
    clear_pyi = "".join(f"set {name}=\r\n" for name in PYI_ENV_VARS)
    return (
        "@echo off\r\n"
        # 옛 부트로더 환경변수를 물려받은 채 새 exe를 켜면
        # python312.dll 로드 실패로 죽는다 (clean_env 주석 참고).
        + clear_pyi
        + f'echo [%date% %time%] update start pid={pid} >> "{log}"\r\n'
        "set /a TRIES=0\r\n"
        ":waitpid\r\n"
        f'tasklist /FI "PID eq {pid}" /NH 2>nul | findstr /R /C:" {pid} " >nul\r\n'
        "if errorlevel 1 goto copystep\r\n"
        "set /a TRIES+=1\r\n"
        "if %TRIES% GEQ 120 goto copystep\r\n"
        "timeout /t 1 /nobreak >nul\r\n"
        "goto waitpid\r\n"
        ":copystep\r\n"
        f'copy /y "{current}" "{current}.bak" >> "{log}" 2>&1\r\n'
        "set /a TRIES=0\r\n"
        ":moveloop\r\n"
        f'move /y "{new_exe}" "{current}" >> "{log}" 2>&1\r\n'
        "if not errorlevel 1 goto done\r\n"
        "set /a TRIES+=1\r\n"
        "if %TRIES% GEQ 180 goto fail\r\n"
        "timeout /t 1 /nobreak >nul\r\n"
        "goto moveloop\r\n"
        ":done\r\n"
        f'echo [%date% %time%] update applied >> "{log}"\r\n'
        f'del "{pending}" >nul 2>&1\r\n'
        # 옛 부트로더의 임시폴더 정리·백신 검사가 끝나길 잠깐 기다린다.
        "timeout /t 2 /nobreak >nul\r\n"
        f'start "" "{current}"\r\n'
        'del "%~f0"\r\n'
        "exit /b 0\r\n"
        ":fail\r\n"
        f'echo [%date% %time%] update FAILED - exe locked, '
        f'pending kept for next launch >> "{log}"\r\n'
        "timeout /t 2 /nobreak >nul\r\n"
        f'start "" "{current}"\r\n'
        'del "%~f0"\r\n'
    )


def _write_bat(bat: Path, text: str) -> None:
    # cmd.exe는 배치 파일을 ANSI 코드페이지로 읽는다. 한글 폴더 경로가
    # 깨지지 않도록 Windows에서는 mbcs(cp949)로 쓴다.
    try:
        bat.write_text(text, encoding="mbcs")
    except (LookupError, UnicodeEncodeError):
        bat.write_text(text, encoding="utf-8", errors="replace")


def apply_update(new_exe: Path, version: str = "") -> None:
    """종료 후 교체·재실행하는 배치 파일을 띄운다 (Windows exe 전용).

    교체가 실패해도 _pending_update.json이 남아, 다음 실행 때
    check_pending_on_startup()이 다시 적용을 시도한다.
    """
    if not getattr(sys, "frozen", False):
        raise RuntimeError("exe로 실행 중일 때만 자동 교체할 수 있습니다. "
                           f"새 파일: {new_exe}")
    current = Path(sys.executable).resolve()
    new_exe = Path(new_exe).resolve()
    pending = current.parent / PENDING_NAME
    pending.write_text(json.dumps(
        {"version": version, "new_exe": str(new_exe), "attempts": 0},
        ensure_ascii=False), encoding="utf-8")
    bat = current.parent / "_update_apply.bat"
    _write_bat(bat, build_apply_bat(
        current, new_exe, os.getpid(), pending,
        current.parent / LOG_NAME))
    subprocess.Popen(["cmd", "/c", str(bat)], env=clean_env(),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def check_pending_on_startup() -> bool:
    """지난 실행에서 교체가 실패한 업데이트가 있으면 다시 적용한다.

    True를 반환하면 호출자는 즉시 종료해야 한다 (배치가 교체 후
    새 버전을 다시 켠다). 무한 재시작을 막기 위해 3회까지만 시도한다.
    """
    if not getattr(sys, "frozen", False):
        return False
    current = Path(sys.executable).resolve()
    pending = current.parent / PENDING_NAME
    if not pending.is_file():
        # 교체가 끝난 뒤 남은 백업 정리 (실패해도 무시)
        try:
            Path(str(current) + ".bak").unlink(missing_ok=True)
        except Exception:
            pass
        return False
    try:
        data = json.loads(pending.read_text(encoding="utf-8"))
    except Exception:
        pending.unlink(missing_ok=True)
        return False
    version = str(data.get("version", ""))
    new_exe = Path(str(data.get("new_exe", "")))
    if not is_newer(version) or not new_exe.is_file():
        pending.unlink(missing_ok=True)
        return False
    attempts = int(data.get("attempts", 0)) + 1
    if attempts > 3:
        print(f"업데이트(v{version}) 교체가 3회 실패했습니다. "
              f"exe 옆 {LOG_NAME}를 확인하거나 새 exe를 직접 받아 "
              "덮어써 주세요.")
        return False
    data["attempts"] = attempts
    pending.write_text(json.dumps(data, ensure_ascii=False),
                       encoding="utf-8")
    bat = current.parent / "_update_apply.bat"
    _write_bat(bat, build_apply_bat(
        current, new_exe, os.getpid(), pending,
        current.parent / LOG_NAME))
    subprocess.Popen(["cmd", "/c", str(bat)], env=clean_env(),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def run_update_check(settings: dict | None = None,
                     base_dir: Path | None = None) -> int:
    """명령줄/GUI 공용: 확인 → (새 버전이면) 다운로드·검증·교체 예약."""
    print(f"현재 버전: {VERSION}")
    print(f"업데이트 서버: {manifest_url(settings)}")
    try:
        manifest = check_update(settings)
    except Exception as e:
        print(f"✗ 업데이트 확인 실패: {e}")
        print("  (서버가 아직 없거나 인터넷이 안 되면 이렇게 나옵니다. "
              "프로그램 사용에는 지장 없습니다.)")
        return 1
    if manifest is None:
        print("최신 버전입니다.")
        return 0
    print(f"새 버전 {manifest['version']} 발견"
          + (f" — {manifest['notes']}" if manifest.get("notes") else ""))
    if base_dir is not None:
        dest_dir = base_dir
    elif getattr(sys, "frozen", False):
        dest_dir = Path(sys.executable).resolve().parent
    else:
        dest_dir = Path.cwd()
    try:
        new_exe = download_and_verify(
            manifest, dest_dir,
            progress=lambda d, t: print(
                f"\r  내려받는 중 {d // 1048576}MB"
                + (f" / {t // 1048576}MB" if t else ""), end=""))
        print()
        apply_update(new_exe, str(manifest['version']))
    except Exception as e:
        print(f"✗ 업데이트 실패: {e}")
        return 1
    print("다운로드·검증 완료. 프로그램을 종료하면 새 버전으로 교체되고 "
          "자동으로 다시 켜집니다.")
    return 2  # 업데이트 준비됨 — GUI가 재시작을 물어본다
