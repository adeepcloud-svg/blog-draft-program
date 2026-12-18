"""부의 캔버스 파일럿 실행 계획 (dry-run).

실제 브라우저를 열기 전에, 원고 패키지에서 '무엇을 어떤 순서로
입력할지'를 결정론적으로 만든다. 이 계획이 곧 파일럿 드라이버
(naver_pilot.py)의 입력이며, 오프라인 테스트로 검증한다.

원칙 (SPEC 5·8·9절):
- 발행 단계는 계획에 존재하지 않는다. 임시저장까지만.
- 계정 불일치·캡챠·이미지 장수 불일치·표 깨짐은
  중단 조건으로 명시한다.
- 대표 이미지 1장 + 본문 N장, 표는 셀 단위 입력으로 펼친다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .markdown_parse import (clean_blocks, extract_related, merge_related,
                             parse_post_detailed, plain, sanitize_tags)
from .package import Package
from .shopping import apply_insertions, select_products

PILOT_BLOG = "buyi-canvas"
EXPECTED_ACCOUNT = "kyoungh010"  # 부의 캔버스 네이버 계정 (SPEC 6절)

ABORT_CONDITIONS = [
    "로그인 계정이 kyoungh010이 아님 (계정 전환은 사용자가 직접)",
    "이어쓰기 안내창에서 '취소'를 못 찾아 새 글로 시작할 수 없음 "
    "('확인'은 이전 글 이어쓰기라 누르지 않음)",
    "캡챠·로그인 풀림",
    "이미지 첨부 후 에디터에 이미지 블록이 생기지 않음",
    "임시저장 후 다시 연 글의 이미지 장수 != 원고 장수 (대표 1 + 본문 N)",
    "표 개수·행·열 수 불일치 또는 원고에 없는 빈 셀",
    "깨진 이미지('존재하지 않는 이미지입니다') 표시",
]


class PlanError(Exception):
    """계획을 만들 수 없을 때 (검증 실패·파일럿 대상 아님)."""


@dataclass
class Step:
    kind: str
    detail: str
    payload: dict = field(default_factory=dict)


@dataclass
class Plan:
    blog: str
    title: str
    steps: list[Step]
    image_total: int          # 대표 1 + 본문 N
    body_image_count: int
    table_count: int
    abort_conditions: list[str] = field(default_factory=lambda: list(ABORT_CONDITIONS))

    def kinds(self) -> list[str]:
        return [s.kind for s in self.steps]

    def to_text(self) -> str:
        lines = [
            f"파일럿 계획: {self.title}",
            f"블로그 {self.blog} / 이미지 총 {self.image_total}장"
            f" (대표 1 + 본문 {self.body_image_count}) / 표 {self.table_count}개",
            "발행 단계 없음 — 임시저장까지만",
            "",
        ]
        for i, s in enumerate(self.steps, 1):
            lines.append(f"{i:2}. [{s.kind}] {s.detail}")
        lines += ["", "중단 조건:"] + [f"  - {c}" for c in self.abort_conditions]
        return "\n".join(lines)


def build_plan(pkg: Package) -> Plan:
    """부의 캔버스 파일럿 전용 계획 (기존 동작 유지)."""
    if pkg.blog != PILOT_BLOG:
        raise PlanError(
            f"파일럿 대상은 부의 캔버스({PILOT_BLOG}) 1편뿐입니다 (현재 {pkg.blog}). "
            "다른 블로그는 run 명령(build_full_plan)을 쓰세요.")
    return _build(pkg)


def build_full_plan(pkg: Package) -> Plan:
    """블로그 4곳 공통 계획. 네이버는 클립 단계 포함, 티스토리는 새 글만."""
    return _build(pkg)


def _build(pkg: Package) -> Plan:
    if not pkg.ok:
        raise PlanError(f"패키지 검증 실패 {len(pkg.errors)}건 — 계획을 만들지 않고 중단: "
                        + "; ".join(pkg.errors))

    cleaned_text, body_related = extract_related(pkg.post_text)
    blocks, warnings, repairs = parse_post_detailed(cleaned_text)
    blocks, clean_notes = clean_blocks(
        blocks, pkg.title, pkg.root,
        str(pkg.thumbnail.get("image", "thumb.png")))
    for n in clean_notes:
        print(f"  🧹 발행 정리: {n}")
    if warnings:
        raise PlanError("post.md 경고가 있어 중단합니다: " + "; ".join(warnings))
    for r in repairs:
        print(f"  🔧 자동수정: {r}")

    meta = pkg.meta
    steps: list[Step] = [
        Step("validate", "meta.yaml·post.md·이미지 파일 검증 (완료 상태여야 시작)"),
        Step("thumbnail", "thumb_final.png 생성·확인 (원본 유지, 발행 전 눈으로 확인)",
             {"output": "thumb_final.png"}),
        Step("open_chrome", "사용자 크롬 프로필로 창 1개·탭 1개 열기 (비밀번호 입력 없음)"),
        Step("check_account",
             f"로그인 계정이 {pkg.blog_info.get('account', '')}인지 확인, 다르면 중단",
             {"expected_account": pkg.blog_info.get("account", "")}),
        Step("check_restore_popup",
             "이어쓰기 안내창이 뜨면 '취소'를 눌러 새 글로 시작 "
             "('확인'은 이전 글 이어쓰기라 누르지 않음)"),
        Step("open_editor", f"{pkg.blog_info.get('name', pkg.blog)} 새 글쓰기 진입"
             + (" (기존 글 수정·재저장 없음)" if pkg.blog_info.get("platform") == "tistory" else "")),
        Step("title", f"제목 입력: {pkg.title}", {"title": pkg.title}),
        Step("representative_image",
             "thumb_final.png를 본문 상단에 첨부하고 대표 이미지로 지정",
             {"file": "thumb_final.png"}),
    ]

    shopping = select_products(meta, pkg.root, pkg.post_text)
    blocks = apply_insertions(blocks, shopping)
    body_images = 0
    tables = 0
    for b in blocks:
        if b.kind == "subtitle":
            steps.append(Step("subtitle", f"부제 입력: {plain(b.text)[:60]}",
                              {"text": plain(b.text)}))
        elif b.kind == "heading":
            steps.append(Step("heading", f"소제목 입력: {plain(b.text)[:60]}",
                              {"text": plain(b.text)}))
        elif b.kind == "paragraph":
            steps.append(Step("paragraph", f"문단 입력: {plain(b.text)[:60]}",
                              {"text": plain(b.text)}))
        elif b.kind == "bullets":
            steps.append(Step("bullets", f"불릿 {len(b.items)}개 입력",
                              {"items": [plain(i) for i in b.items]}))
        elif b.kind == "quote":
            steps.append(Step("quote", f"인용 입력: {plain(b.text)[:60]}",
                              {"text": plain(b.text)}))
        elif b.kind == "hr":
            steps.append(Step("hr", "구분선 입력"))
        elif b.kind == "image":
            body_images += 1
            steps.append(Step(
                "body_image",
                f"본문 이미지 {body_images} 첨부: {b.image} "
                "(첨부 후 이미지 블록 생성 확인하고 다음으로)",
                {"file": b.image, "index": body_images}))
        elif b.kind == "shopping_disclosure":
            steps.append(Step("shopping_disclosure",
                              f"수수료 표시 문구 입력: {b.text[:60]}",
                              {"text": b.text}))
        elif b.kind == "shopping_link":
            steps.append(Step(
                "shopping_link",
                f"쇼핑커넥트 링크 배치: {b.items[1]} → {b.items[0]} "
                "(발행 전 링크·표시 확인, 자기 링크 클릭 금지)",
                {"anchor": b.text, "url": b.items[0], "name": b.items[1]}))
        elif b.kind == "table":
            tables += 1
            steps.append(Step(
                "table",
                f"표 {tables} 셀 단위 입력: {len(b.rows)}행×{len(b.rows[0])}열 "
                "(붙여넣기 금지, 입력 후 행·열·빈 셀 검증)",
                {"rows": [[plain(c) for c in row] for row in b.rows]}))

    for item in merge_related(meta.get("related"), body_related):
        steps.append(Step("related_link",
                          f"관련글 링크 카드 추가: {item.get('title', '')}",
                          {"title": item.get("title", ""), "url": item.get("url", "")}))

    steps.append(Step("category", f"카테고리 설정: {meta.get('category', '')}",
                      {"category": str(meta.get("category", ""))}))
    if meta.get("topic"):
        steps.append(Step("topic", f"주제 설정: {meta['topic']}",
                          {"topic": str(meta["topic"])}))
    tags = sanitize_tags(meta.get("tags"), pkg.title, blocks)
    if tags:
        steps.append(Step("tags", f"태그 {len(tags)}개 입력: {', '.join(tags)}",
                          {"tags": tags}))

    image_total = 1 + body_images
    steps += [
        Step("save_draft", "임시저장 (발행 버튼은 누르지 않는다)"),
        Step("verify_reopen",
             (f"임시저장 목록에서 제목 확인 (티스토리는 재저장 이미지 소실 사고 때문에 "
              f"에디터로 다시 열지 않음 — 장수는 저장 전 에디터에서 검증: "
              f"이미지 {image_total}장·표 {tables}개)"
              if pkg.blog_info.get("platform") == "tistory" else
              f"임시저장 목록에서 다시 열어 제목·이미지 {image_total}장"
              f"(대표 1+본문 {body_images})·표 {tables}개 검증, 다르면 중단·보고"),
             {"image_total": image_total, "table_count": tables,
              "title": pkg.title}),
    ]
    clip = meta.get("clip")
    if clip and pkg.blog_info.get("platform") == "naver":
        steps += [
            Step("clip_check_account", "클립 전 로그인 계정 재확인, 다르면 중단"),
            Step("clip_upload", f"클립 파일 첨부: {clip.get('file', 'clip.mp4')} "
                 "(전송·인코딩 완료 대기, 타임아웃 시 중단·재첨부 반복 금지)",
                 {"file": str(clip.get("file", "clip.mp4"))}),
            Step("clip_meta", f"클립 제목·설명·해시태그 입력: {clip.get('title', '')}",
                 {"title": str(clip.get("title", "")),
                  "description": str(clip.get("description", "")),
                  "hashtags": [str(h) for h in (clip.get("hashtags") or [])]}),
            Step("clip_ai_on", "AI 활용 설정 ON 확인 — 확인 안 되면 중단 "
                 "(끈 채로 임시저장 금지)",
                 {"ai_generated": bool(clip.get("ai_generated", True))}),
            Step("clip_link", "블로그 글 링크 연결 (same이고 미발행이면 비워 두고 "
                 "체크리스트에 '발행 후 연결 필요' 기록)",
                 {"link_post": str(clip.get("link_post", "same"))}),
            Step("clip_save_draft", "클립 임시저장 (공개 버튼은 누르지 않는다)"),
            Step("clip_verify", "클립 임시저장 목록에서 제목·커버 확인"),
        ]
    steps.append(Step("log", "결과 로그 저장 (성공/실패, 스크린샷 경로, 중단 사유, "
                      "사용자 체크리스트)"))

    # 안전망: 계획 어디에도 발행 단계가 없어야 한다.
    assert not any("publish" in s.kind or s.kind == "발행" for s in steps)
    return Plan(blog=pkg.blog, title=pkg.title, steps=steps,
                image_total=image_total, body_image_count=body_images,
                table_count=tables)
