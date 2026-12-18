"""블로그 4곳 레지스트리 — 계정·주소·에디터/통계 진입점.

주소는 알려진 진입 URL이며, 실제 화면 구조(셀렉터)는 사용자 노트북
첫 실행에서 probe 명령으로 덤프해 확정한다. 주소가 바뀌면 여기만 고친다.
환경변수 DRAFT_URL_<KEY>로 개별 주소를 덮어쓸 수 있다.
예: DRAFT_URL_CLIP_WRITE=https://...
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class BlogInfo:
    key: str
    name: str
    platform: str          # naver | tistory
    account: str           # 기대 로그인 계정 (티스토리는 카카오)
    blog_id: str           # 네이버 블로그 아이디 / 티스토리 서브도메인
    home_url: str
    write_url: str         # 새 글 작성 (기존 글 수정 URL은 만들지 않음)
    draft_list_url: str
    stats_url: str
    clip_write_url: str = ""   # 네이버만
    clip_list_url: str = ""


BLOGS_INFO: dict[str, BlogInfo] = {
    "buyi-canvas": BlogInfo(
        key="buyi-canvas", name="부의 캔버스", platform="naver",
        account="kyoungh010", blog_id="bbanghoon2",
        home_url="https://blog.naver.com/bbanghoon2",
        write_url="https://blog.naver.com/bbanghoon2/postwrite",
        draft_list_url="https://blog.naver.com/bbanghoon2/postwrite",
        stats_url="https://blog.naver.com/bbanghoon2/stat",
        clip_write_url="https://m.blog.naver.com/bbanghoon2/clip/write",
        clip_list_url="https://m.blog.naver.com/bbanghoon2/clip",
    ),
    "wondercode": BlogInfo(
        key="wondercode", name="원더코드", platform="naver",
        account="adeepcloud", blog_id="adeepcloud",
        home_url="https://blog.naver.com/adeepcloud",
        write_url="https://blog.naver.com/adeepcloud/postwrite",
        draft_list_url="https://blog.naver.com/adeepcloud/postwrite",
        stats_url="https://blog.naver.com/adeepcloud/stat",
        clip_write_url="https://m.blog.naver.com/adeepcloud/clip/write",
        clip_list_url="https://m.blog.naver.com/adeepcloud/clip",
    ),
    "nakchal": BlogInfo(
        key="nakchal", name="낙찰해적단", platform="tistory",
        account="kakao", blog_id="0bbang2",
        home_url="https://0bbang2.tistory.com",
        write_url="https://0bbang2.tistory.com/manage/newpost/",
        draft_list_url="https://0bbang2.tistory.com/manage/posts/",
        stats_url="https://0bbang2.tistory.com/manage/statistics",
    ),
    "body-revive": BlogInfo(
        key="body-revive", name="바디 리바이브", platform="tistory",
        account="kakao", blog_id="1-jjanggu",
        home_url="https://1-jjanggu.tistory.com",
        write_url="https://1-jjanggu.tistory.com/manage/newpost/",
        draft_list_url="https://1-jjanggu.tistory.com/manage/posts/",
        stats_url="https://1-jjanggu.tistory.com/manage/statistics",
    ),
}


def get_blog(key: str) -> BlogInfo:
    info = BLOGS_INFO[key]
    # 환경변수로 주소 덮어쓰기 (화면 개편 시 코드 수정 없이 대응)
    overrides = {}
    for field in ("write_url", "draft_list_url", "stats_url",
                  "clip_write_url", "clip_list_url"):
        env = os.environ.get(f"DRAFT_URL_{key.upper().replace('-', '_')}_{field.upper()}")
        if env:
            overrides[field] = env
    if overrides:
        from dataclasses import replace
        info = replace(info, **overrides)
    return info
