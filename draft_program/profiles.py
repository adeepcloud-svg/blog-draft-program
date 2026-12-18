"""블로그별 크롬 프로필 분리 — 블로그 4곳이 각자 로그인 상태를 갖는다.

왜 나누는가 (2026-12-17 대개편 1단계):
예전에는 exe 옆 ``chrome-profile`` 폴더 하나를 네 블로그가 공유했다.
네이버 계정이 2개(부의 캔버스 kyoungh010 / 원더코드 adeepcloud)라
블로그를 바꿀 때마다 로그아웃/재로그인이 필요했고, 티스토리(카카오)
로그인까지 같은 프로필에 섞였다. 이제 블로그마다 전용 프로필 폴더를
쓴다::

    <exe 옆 폴더>/profiles/buyi-canvas/
    <exe 옆 폴더>/profiles/wondercode/
    <exe 옆 폴더>/profiles/nakchal/
    <exe 옆 폴더>/profiles/body-revive/

각 프로필에서 사용자가 한 번씩 직접 로그인해 두면, 이후에는 그
블로그 작업 때 해당 프로필 창이 열려 로그인 상태가 그대로 유지된다.
블로그를 바꾸면 프로그램이 창을 닫고 다른 프로필로 새로 연다
(session.BrowserSession의 기존 프로필 전환 동작).

비밀번호 저장 금지:
이 모듈은 물론 프로그램 전체가 비밀번호를 받지도, 저장하지도 않는다.
프로필 폴더에 남는 것은 크롬 자체가 보관하는 로그인 세션(쿠키 등)뿐이며,
로그인은 항상 사용자가 열린 크롬 창에서 직접 한다. 프로필 폴더는
로그인 세션을 담고 있으므로 다른 사람에게 공유하거나 저장소에
올리면 안 된다.

기존 단일 프로필(``chrome-profile``)은 지우지 않는다.
``migrate_legacy_profile``로 원하는 블로그 프로필에 복사해 올 수 있고,
원본은 그대로 남는다.
"""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .browser_common import DraftAbort

# 블로그 표시/처리 순서. GUI 목록과 큐 정렬의 기준 순서다.
BLOGS: tuple[str, ...] = (
    "buyi-canvas",   # 부의 캔버스 (네이버 kyoungh010)
    "wondercode",    # 원더코드 (네이버 adeepcloud)
    "nakchal",       # 낙찰해적단 (티스토리)
    "body-revive",   # 바디 리바이브 (티스토리)
)
BLOG_ORDER = BLOGS

PROFILES_DIRNAME = "profiles"
LEGACY_PROFILE_DIRNAME = "chrome-profile"


@dataclass(frozen=True)
class BlogProfile:
    """블로그 1곳의 프로필/로그인 메타데이터 (비밀번호 정보는 없음)."""

    key: str
    name: str
    platform: str   # naver | tistory — 로그인 사이트와 같다
    account: str    # 기대 로그인 계정 (티스토리는 카카오)


BLOG_PROFILES: dict[str, BlogProfile] = {
    "buyi-canvas": BlogProfile(
        key="buyi-canvas", name="부의 캔버스",
        platform="naver", account="kyoungh010"),
    "wondercode": BlogProfile(
        key="wondercode", name="원더코드",
        platform="naver", account="adeepcloud"),
    "nakchal": BlogProfile(
        key="nakchal", name="낙찰해적단",
        platform="tistory", account="kakao"),
    "body-revive": BlogProfile(
        key="body-revive", name="바디 리바이브",
        platform="tistory", account="kakao"),
}


def _require_blog(blog: str) -> BlogProfile:
    try:
        return BLOG_PROFILES[blog]
    except (KeyError, TypeError):
        raise DraftAbort(
            f"알 수 없는 블로그: {blog!r} (가능: {', '.join(BLOGS)})") from None


def blog_login_site(blog: str) -> str:
    """블로그의 로그인 사이트: 'naver' 또는 'tistory'.

    session.BrowserSession.open_site(profile, site)의 site 인자로
    그대로 쓸 수 있다. 알 수 없는 블로그면 DraftAbort.
    """
    return _require_blog(blog).platform


def profiles_root(base_dir: str | Path) -> Path:
    """블로그별 프로필들을 담는 폴더: <base_dir>/profiles/.

    base_dir은 보통 exe가 있는 폴더(GUI의 _base_dir())다.
    폴더를 만들지는 않는다 (ensure_profile이 만든다).
    """
    return Path(base_dir).expanduser() / PROFILES_DIRNAME


def profile_dir_for(base_dir: str | Path, blog: str) -> Path:
    """블로그 전용 크롬 프로필 경로: <base_dir>/profiles/<blog>/.

    경로만 계산하고 폴더는 만들지 않는다. 만들려면 ensure_profile.
    """
    _require_blog(blog)
    return profiles_root(base_dir) / blog


def ensure_profile(base_dir: str | Path, blog: str) -> Path:
    """블로그 프로필 폴더를 만들고(있으면 그대로) 경로를 반환한다.

    같은 자리에 파일이 있으면 DraftAbort — 임의로 지우지 않는다.
    """
    path = profile_dir_for(base_dir, blog)
    if path.exists() and not path.is_dir():
        raise DraftAbort(
            f"프로필 자리에 폴더가 아닌 파일이 있습니다: {path} "
            "— 그 파일을 다른 곳으로 옮긴 뒤 다시 시도하세요.")
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise DraftAbort(f"프로필 폴더를 만들지 못했습니다: {path} ({e})") from e
    return path


def has_profile_content(base_dir: str | Path, blog: str) -> bool:
    """프로필 폴더에 내용물이 있는지 (크롬이 한 번이라도 돈 흔적).

    True라고 로그인돼 있다는 보장은 없다 — 로그인 여부는 실제
    에디터 진입/계정 확인으로만 판정한다.
    """
    path = profile_dir_for(base_dir, blog)
    return path.is_dir() and any(path.iterdir())


# ------------------------------------------------------------ 기존 프로필 이전

def legacy_profile_dir(base_dir: str | Path) -> Path:
    """예전 단일 프로필 경로: <base_dir>/chrome-profile/ (계산만 한다)."""
    return Path(base_dir).expanduser() / LEGACY_PROFILE_DIRNAME


def has_legacy_profile(base_dir: str | Path) -> bool:
    """이전할 기존 프로필이 있는지.

    폴더가 있어도 비어 있으면(자동 생성만 된 경우) False다 —
    옮길 로그인 상태가 없으므로 마이그레이션을 권할 이유가 없다.
    """
    path = legacy_profile_dir(base_dir)
    return path.is_dir() and any(path.iterdir())


def migrate_legacy_profile(base_dir: str | Path, blog: str) -> Path:
    """기존 chrome-profile을 블로그 전용 프로필로 복사한다.

    - 원본(chrome-profile)은 지우지 않고 그대로 둔다. 다른 블로그로도
      또 복사할 수 있다 (예: 네이버 계정 2곳 모두에 같은 출발점 복사).
    - 대상 프로필에 이미 내용물이 있으면 DraftAbort — 기존 로그인
      상태를 덮어쓰지 않는다. 정말 교체하려면 사용자가 대상 폴더를
      직접 비운 뒤 다시 실행해야 한다.
    - 기존 프로필이 없거나 비어 있으면 DraftAbort.
    - 복사는 임시 폴더에 먼저 한 뒤 제자리로 옮긴다. 중간에 실패하면
      부분 복사본을 정리하고 DraftAbort를 던지며, 대상은 이전 상태
      (없음 또는 빈 폴더) 그대로 남는다.
    - 크롬이 기존 프로필을 쓰고 있으면 파일 잠금으로 복사가 실패할 수
      있다. 그때는 크롬 창을 모두 닫고 다시 시도해야 한다.

    성공하면 대상 프로필 경로를 반환한다.
    """
    info = _require_blog(blog)
    legacy = legacy_profile_dir(base_dir)
    if not has_legacy_profile(base_dir):
        raise DraftAbort(
            f"이전할 기존 프로필이 없습니다: {legacy} "
            "(폴더가 없거나 비어 있음) — 블로그별 프로필에서 새로 "
            "로그인하면 됩니다.")
    target = profile_dir_for(base_dir, blog)
    if target.exists() and not target.is_dir():
        raise DraftAbort(
            f"프로필 자리에 폴더가 아닌 파일이 있습니다: {target} "
            "— 그 파일을 다른 곳으로 옮긴 뒤 다시 시도하세요.")
    if target.is_dir() and any(target.iterdir()):
        raise DraftAbort(
            f"{info.name} 프로필에 이미 내용물이 있어 덮어쓰지 않습니다: "
            f"{target} — 기존 로그인을 교체하려면 크롬을 닫고 이 폴더를 "
            "직접 비운 뒤 다시 시도하세요.")

    root = profiles_root(base_dir)
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise DraftAbort(f"프로필 폴더를 만들지 못했습니다: {root} ({e})") from e

    target_existed_empty = target.is_dir()
    staging = Path(tempfile.mkdtemp(
        prefix=f".{blog}.migrate-", dir=str(root)))
    try:
        shutil.copytree(legacy, staging, dirs_exist_ok=True)
        if target_existed_empty:
            target.rmdir()  # 비어 있음이 위에서 확인됨
        staging.rename(target)
    except Exception as e:
        # 부분 복사 정리: 임시 폴더를 지우고 대상을 이전 상태로 되돌린다.
        shutil.rmtree(staging, ignore_errors=True)
        if target_existed_empty and not target.exists():
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        raise DraftAbort(
            f"기존 프로필 복사에 실패했습니다 ({legacy} → {target}): {e} "
            "— 크롬 창이 기존 프로필을 쓰고 있으면 모두 닫고 다시 "
            "시도하세요. 원본 프로필은 그대로 있습니다.") from e
    return target
