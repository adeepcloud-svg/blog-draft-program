"""원고 패키지 로딩과 검증.

글 1편 = 폴더 1개. 기본 형식은 post.md + meta.yaml + 이미지지만,
티스토리 원고처럼 마크다운 파일 하나로 오는 경우도 받는다
(2026-12-18 실사용: 2026-12-25_낙찰해적단_2 검증 실패 —
post.md 없음 / blog 값이 '낙찰해적단 (0bbang2.tistory.com)' /
thumbnail 항목 없음으로 3건 중단).

받아주는 형태:
- 본문 파일명이 post.md가 아니어도 된다. 폴더 안 .md/.markdown 중
  안내 문서가 아닌 가장 큰 파일을 본문으로 쓴다.
- 마크다운 맨 앞 YAML front matter(--- ... ---)를 meta로 읽는다.
  meta.yaml이 있으면 meta.yaml이 우선한다.
- meta.yaml이 없어도 front matter·폴더명·본문 첫 제목에서
  blog/title을 채운다.
- blog 값은 영문 키(nakchal 등)뿐 아니라 한글 블로그명·도메인
  (낙찰해적단, 0bbang2.tistory.com 등)도 정규화한다. 값이 없거나
  못 읽으면 폴더명에서 자동 감지한다.
- thumbnail 항목이 없으면 제목에서 문구를 나눠 자동 생성한다
  (경고로 남긴다). 썸네일 원본 이미지가 없으면 단색 배경으로 만든다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .keyword_opt import KeywordReport, analyze_keywords
from .markdown_parse import clean_title, split_title_lines
from .shopping import validate_shopping

BLOGS = {
    "buyi-canvas": {"name": "부의 캔버스", "platform": "naver", "account": "kyoungh010"},
    "wondercode": {"name": "원더코드", "platform": "naver", "account": "adeepcloud"},
    "nakchal": {"name": "낙찰해적단", "platform": "tistory", "account": "kakao"},
    "body-revive": {"name": "바디 리바이브", "platform": "tistory", "account": "kakao"},
}

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
POSITIONS = {"left", "center", "bottom"}

# blog 값 별칭: 한글명·도메인·계정명을 영문 키로 정규화한다.
# 주의: bbanghoon2(부의 캔버스 네이버)와 0bbang2(낙찰해적단 티스토리)는
# 다른 블로그다. 부분 문자열이 겹치므로 긴 별칭부터 검사한다.
_BLOG_ALIASES = {
    "nakchal": ("낙찰해적단", "해적단", "0bbang2", "bidpirates",
                "bid.pirates", "nakchal"),
    "body-revive": ("바디리바이브", "리바이브", "1jjanggu", "jjanggu",
                    "bodyrevive", "body-revive"),
    "buyi-canvas": ("부의캔버스", "buyicanvas", "buyi-canvas",
                    "bbanghoon2", "kyoungh010"),
    "wondercode": ("원더코드", "wondercode", "adeepcloud"),
}

_GUIDE_KEYWORDS = ("안내", "가이드", "guide", "발행안내", "썸네일문구",
                   "클립안내", "설명서", "readme")


def _norm_blog_text(text: str) -> str:
    return re.sub(r"[\s_\-./\\()]+", "", str(text).lower())


def normalize_blog(value: str) -> str | None:
    """blog 값을 영문 키로 정규화. 못 읽으면 None."""
    text = str(value or "").strip()
    if text in BLOGS:
        return text
    joined = _norm_blog_text(text)
    if not joined:
        return None
    # 긴 별칭 우선 (0bbang2가 bbanghoon2보다 먼저 걸리게)
    pairs = [(alias, blog) for blog, aliases in _BLOG_ALIASES.items()
             for alias in aliases]
    for alias, blog in sorted(pairs, key=lambda p: -len(p[0])):
        if _norm_blog_text(alias) in joined:
            return blog
    return None


def infer_blog_from_name(name: str) -> str | None:
    """폴더명에서 블로그 자동 감지 (예: 2026-12-25_낙찰해적단_2)."""
    return normalize_blog(name)


def find_post_file(root: str | Path) -> Path | None:
    """폴더 안 본문 마크다운 파일. post.md 우선, 없으면 안내 문서가
    아닌 .md/.markdown 중 가장 큰 파일."""
    root = Path(root)
    if not root.is_dir():
        return None
    post = root / "post.md"
    if post.is_file():
        return post
    cands = []
    for p in root.iterdir():
        if not p.is_file() or p.suffix.lower() not in (".md", ".markdown"):
            continue
        stem = p.stem.lower().replace(" ", "").replace("_", "")
        if any(k in stem for k in _GUIDE_KEYWORDS):
            continue
        cands.append(p)
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_size)


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def split_front_matter(text: str) -> tuple[dict, str]:
    """마크다운 맨 앞 YAML front matter를 분리한다.

    --- 로 시작해 --- 로 끝나는 블록만 인정한다. 파싱 실패나
    매핑이 아니면 원본 그대로 돌려준다 (본문 첫 구분선 오인 방지:
    블록 안에 '키: 값' 줄이 하나도 없으면 front matter가 아니다).
    """
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n?", text, re.S)
    if not m:
        return {}, text
    block = m.group(1)
    if not re.search(r"^[A-Za-z_][\w-]*\s*:", block, re.M):
        return {}, text
    try:
        data = yaml.safe_load(block)
    except yaml.YAMLError:
        return {}, text
    if not isinstance(data, dict):
        return {}, text
    return data, text[m.end():]


@dataclass
class Package:
    root: Path
    meta: dict = field(default_factory=dict)
    post_text: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    keyword_report: KeywordReport | None = None
    preset: dict = field(default_factory=dict)
    preset_checklist: list[str] = field(default_factory=list)

    @property
    def blog(self) -> str:
        return str(self.meta.get("blog", ""))

    @property
    def blog_info(self) -> dict:
        return BLOGS.get(self.blog, {})

    @property
    def raw_title(self) -> str:
        return str(self.meta.get("title", "")).strip()

    @property
    def title(self) -> str:
        # 발행용 제목: [블로그명]·끝 날짜 제거 (실사용 스크린샷 반영)
        return clean_title(self.raw_title)

    @property
    def thumbnail(self) -> dict:
        t = self.meta.get("thumbnail")
        return t if isinstance(t, dict) else {}

    @property
    def body_images(self) -> list[str]:
        """본문에 표시된 본문 이미지 파일명 (표시 순서)."""
        return re.findall(r"!\[[^\]]*\]\(([^)]+)\)", self.post_text)

    @property
    def ok(self) -> bool:
        return not self.errors


def _find_thumb_image(root: Path) -> str | None:
    """썸네일 원본 후보: thumb/썸네일/대표/cover 이름의 이미지."""
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and any(
                k in p.stem.lower() for k in
                ("thumb", "썸네일", "대표", "cover", "thumbnail")):
            return p.name
    return None


def load_package(root: str | Path) -> Package:
    root = Path(root)
    pkg = Package(root=root)
    if not root.is_dir():
        pkg.errors.append(f"원고 폴더가 없습니다: {root}")
        return pkg

    meta_path = root / "meta.yaml"
    if meta_path.is_file():
        try:
            data = yaml.safe_load(_read_text(meta_path))
            if isinstance(data, dict):
                pkg.meta = data
            elif data is not None:
                pkg.errors.append("meta.yaml 형식이 잘못됐습니다 (최상위가 매핑이 아님).")
        except yaml.YAMLError as e:
            pkg.errors.append(f"meta.yaml 파싱 실패: {e}")

    post_path = find_post_file(root)
    if post_path is None:
        pkg.errors.append(
            "본문 마크다운 파일이 없습니다. post.md 또는 원고 .md 파일을 "
            "폴더에 넣어주세요.")
    else:
        if post_path.name != "post.md":
            pkg.warnings.append(
                f"post.md가 없어 '{post_path.name}'을 본문으로 읽었습니다.")
        pkg.post_text = _read_text(post_path)
        front, body = split_front_matter(pkg.post_text)
        if front:
            pkg.post_text = body
            # meta.yaml 값이 우선, front matter는 빈 항목만 채운다
            for key, val in front.items():
                pkg.meta.setdefault(key, val)
            pkg.warnings.append(
                "마크다운 front matter에서 원고 정보를 읽었습니다.")
        if not pkg.post_text.strip():
            pkg.errors.append(f"본문이 비어 있습니다: {post_path.name}")

    if not meta_path.is_file() and pkg.post_text:
        pkg.warnings.append(
            "meta.yaml이 없어 마크다운·폴더명에서 원고 정보를 채웁니다.")

    # --- blog 정규화·자동 감지 ---
    raw_blog = str(pkg.meta.get("blog", "")).strip()
    blog = normalize_blog(raw_blog)
    if blog is None:
        blog = infer_blog_from_name(root.name)
        if blog:
            pkg.warnings.append(
                f"blog 값({raw_blog or '없음'})을 폴더명에서 "
                f"'{blog}'({BLOGS[blog]['name']})로 자동 감지했습니다.")
    elif blog != raw_blog:
        pkg.warnings.append(
            f"blog 값 '{raw_blog}'을 '{blog}'({BLOGS[blog]['name']})로 "
            "읽었습니다.")
    if blog:
        pkg.meta["blog"] = blog

    # --- 제목 폴백: 본문 첫 # 제목 ---
    if not pkg.raw_title and pkg.post_text:
        m = re.search(r"^#\s+(.+)$", pkg.post_text, re.M)
        if m:
            pkg.meta["title"] = m.group(1).strip()
            pkg.post_text = pkg.post_text.replace(m.group(0), "", 1).lstrip()
            pkg.warnings.append("제목을 본문 첫 제목에서 가져왔습니다.")

    if pkg.meta:
        # 블로그별 스타일 프리셋: 비어 있는 category/topic만 채우고
        # 발행 전 체크리스트를 보관한다 (meta에 있는 값은 덮지 않음).
        from .presets import apply_preset_defaults, load_preset
        if pkg.blog in BLOGS:
            pkg.preset = load_preset(pkg.blog)
            pkg.preset_checklist = apply_preset_defaults(pkg.meta, pkg.preset)
            pkg.warnings.extend(
                f"프리셋: {w}" for w in pkg.preset.get("_warnings", []))
        _validate(pkg)
        # 업리카 키워드 판정 데이터가 있으면 제목·태그 점검을 경고로 반영.
        # 최적화 제안은 임시저장을 막지 않는다. 데이터 형식 오류만 중단 사유.
        pkg.keyword_report = analyze_keywords(pkg.meta, pkg.root)
        shop_errors, shop_warnings = validate_shopping(pkg.meta, pkg.root,
                                                       pkg.post_text)
        pkg.errors.extend(shop_errors)
        pkg.warnings.extend(shop_warnings)
        if pkg.keyword_report.has_data:
            pkg.warnings.extend(f"키워드: {w}" for w in pkg.keyword_report.warnings)
            pkg.errors.extend(f"키워드: {e}" for e in pkg.keyword_report.errors)
    return pkg


def _validate(pkg: Package) -> None:
    m, err, warn = pkg.meta, pkg.errors, pkg.warnings
    root = pkg.root

    if pkg.blog not in BLOGS:
        err.append(
            f"blog 값을 읽지 못했습니다: {pkg.blog!r} "
            f"(가능: {', '.join(BLOGS)} 또는 한글 블로그명·도메인, "
            "폴더명에 블로그명이 있어도 됩니다)")
    if not pkg.title:
        err.append("title이 없습니다. meta.yaml/front matter에 title을 "
                   "넣거나 본문 맨 위에 '# 제목'을 써주세요.")
    if not str(m.get("category", "")).strip():
        err.append("category가 없습니다.")

    platform = pkg.blog_info.get("platform")
    if platform == "naver" and not str(m.get("topic", "")).strip():
        warn.append("네이버 블로그인데 topic(주제)이 없습니다.")

    tags = m.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip().strip("#") for t in re.split(r"[,\s]+", tags)
                if t.strip()]
        m["tags"] = tags
    if not isinstance(tags, list) or not tags:
        warn.append("tags가 없습니다.")
    elif platform == "naver" and len(tags) != 10:
        warn.append(f"네이버 태그는 10개 기준인데 {len(tags)}개입니다.")

    # --- 썸네일: 항목·멘트가 없으면 제목에서 자동 생성 (경고) ---
    thumb = pkg.thumbnail
    lines = thumb.get("lines") if isinstance(thumb, dict) else None
    if not thumb or not lines:
        auto_lines = split_title_lines(pkg.title) if pkg.title else []
        image = (thumb.get("image") if thumb else None) \
            or _find_thumb_image(root) or "thumb.png"
        m["thumbnail"] = {
            "image": image,
            "lines": auto_lines,
            "highlight": next(
                (ln for ln in auto_lines if re.search(r"\d", ln)),
                auto_lines[len(auto_lines) // 2] if auto_lines else ""),
            "position": (thumb.get("position") if thumb else None) or "left",
        }
        warn.append(
            f"thumbnail 항목이 없어 제목에서 썸네일 문구를 자동 생성했습니다: "
            f"{auto_lines} — 발행 전 확인하세요.")
        thumb = pkg.thumbnail
        lines = thumb.get("lines") or []
    if not isinstance(lines, list) or not (2 <= len(lines) <= 3):
        err.append(f"thumbnail.lines는 2~3줄이어야 합니다 (현재 {len(lines) if isinstance(lines, list) else '형식 오류'}).")
    else:
        for line in lines:
            text = str(line)
            # 안내 문서 표/섹션 제목이 잘못 들어간 경우 (실사용 사고:
            # "| 항목 | 내용 |", "2-5 저장하고 적용하는 순서"가 찍힘)
            if "|" in text or text.startswith("#") or re.match(
                    r"^(?:\d+(?:-\d+)+|\d+[.)])\s+\S", text):
                err.append(
                    f"썸네일 문구가 안내 문서 표/제목으로 보입니다: {text!r} "
                    "— 원고를 다시 가져오거나 meta.yaml의 "
                    "thumbnail.lines를 직접 고치세요.")
            if len(text) > 12:
                warn.append(f"썸네일 한 줄이 12자를 넘습니다: {line!r} (자동 축소되지만 가독성 확인 필요)")
    highlight = thumb.get("highlight")
    if highlight and highlight not in (lines or []):
        err.append(f"thumbnail.highlight가 lines 안에 없습니다: {highlight!r}")
    pos = thumb.get("position", "left")
    if pos not in POSITIONS:
        err.append(f"thumbnail.position이 잘못됐습니다: {pos!r} (left|center|bottom)")
    image = thumb.get("image", "thumb.png")
    if not (root / str(image)).is_file():
        found = _find_thumb_image(root)
        if found:
            thumb["image"] = found
            warn.append(f"썸네일 원본 '{image}'이 없어 '{found}'을 씁니다.")
        else:
            warn.append(
                f"썸네일 원본 이미지({image})가 없어 단색 배경으로 "
                "썸네일을 만듭니다. 실제 이미지로 교체하면 더 좋습니다.")

    # --- 본문 이미지 ---
    for name in pkg.body_images:
        if name.startswith(("http://", "https://")):
            continue
        p = root / name
        if not p.is_file():
            err.append(f"본문 이미지가 없습니다: {name}")
        elif p.suffix.lower() not in IMAGE_EXTS:
            warn.append(f"본문 이미지 확장자가 낯섭니다: {name}")

    # --- 관련글 ---
    for item in m.get("related") or []:
        if not isinstance(item, dict) or not item.get("title") or not item.get("url"):
            err.append(f"related 항목은 title과 url이 모두 필요합니다: {item!r}")

    # --- 클립 ---
    clip = m.get("clip")
    clip_file_exists = (root / "clip.mp4").is_file()
    if clip_file_exists and not clip:
        err.append("clip.mp4는 있는데 meta.clip이 없습니다. 제목·AI 설정을 임의로 정하지 않고 중단합니다.")
    if clip:
        if platform != "naver":
            err.append("clip은 네이버 블로그(부의 캔버스·원더코드)만 가능합니다.")
        if not isinstance(clip, dict):
            err.append("meta.clip 형식이 잘못됐습니다.")
        else:
            fname = clip.get("file", "clip.mp4")
            if not (root / str(fname)).is_file():
                err.append(f"클립 파일이 없습니다: {fname}")
            if not str(clip.get("title", "")).strip():
                err.append("clip.title이 없습니다.")
            cover = clip.get("cover")
            if cover and not (root / str(cover)).is_file():
                err.append(f"클립 커버가 없습니다: {cover}")
            # ai_generated 기본값 true. 끄려면 명시해야 한다.
            if clip.get("ai_generated", True) is not True:
                warn.append("clip.ai_generated가 true가 아닙니다. AI 활용 설정 ON이 기본입니다.")
