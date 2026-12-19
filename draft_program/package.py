"""원고 패키지 로딩과 검증.

노을이는 지금 쓰던 형식 그대로 쓰면 된다. 어떤 형식으로 와도
프로그램이 내부 마크다운으로 변환해 처리한다 (convert.py).

글 1편 = 폴더 1개. 기본 형식은 post.md + meta.yaml + 이미지지만,
티스토리 원고처럼 마크다운 파일 하나로 오는 경우도 받는다
(2026-12-18 실사용: 2026-12-25_낙찰해적단_2 검증 실패 —
post.md 없음 / blog 값이 '낙찰해적단 (0bbang2.tistory.com)' /
thumbnail 항목 없음으로 3건 중단).

받아주는 형태 (노을이는 지금 형식 그대로 쓰면 된다):
- 본문 파일명이 post.md가 아니어도 된다. 마크다운·docx·txt·html
  중 안내 문서가 아닌 파일을 골라 내부 마크다운으로 변환한다.
  하위 폴더에 묶여 있어도 찾는다.
- 원고 맨 위 머리말(블로그:/제목:/카테고리:/태그:/썸네일 문구:)과
  발행 안내 문서, 마크다운 front matter를 meta로 읽는다.
  우선순위: meta.yaml(yml/json) > front matter > 머리말 > 안내 문서.
- meta가 없어도 머리말·안내 문서·폴더명·본문 첫 제목에서
  blog/title/category/tags를 채운다 (추정한 값은 경고로 남긴다).
- [이미지1] 자리표시와, 본문에 표시 안 된 본문 이미지는
  프로그램이 본문에 배치한다.
- blog 값은 영문 키(nakchal 등)뿐 아니라 한글 블로그명·도메인
  (낙찰해적단, 0bbang2.tistory.com 등)도 정규화한다. 값이 없거나
  못 읽으면 폴더명에서 자동 감지한다.
- thumbnail 항목이 없으면 제목에서 문구를 나눠 자동 생성한다
  (경고로 남긴다). 썸네일 원본 이미지가 없으면 단색 배경으로 만든다.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .convert import (DOC_EXTS, document_to_markdown, insert_images,
                      is_guide_name, normalize_image_placeholders,
                      parse_guide, parse_inline_meta, read_text_file)
from .keyword_opt import KeywordReport, analyze_keywords
from .markdown_parse import (clean_title, is_internal_meta, merge_related,
                             parse_post, sanitize_tags, split_title_lines)
from .shopping import validate_shopping

BLOGS = {
    "buyi-canvas": {"name": "부의 캔버스", "platform": "naver", "account": "kyoungh010"},
    "wondercode": {"name": "원더코드", "platform": "naver", "account": "adeepcloud"},
    "nakchal": {"name": "낙찰해적단", "platform": "tistory", "account": "kakao"},
    "body-revive": {"name": "바디 리바이브", "platform": "tistory", "account": "kakao"},
}

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
POSITIONS = {"left", "center", "bottom"}

# 클립/릴스 커버로 보이는 이미지 이름. 대표 이미지(블로그 썸네일)는
# 가로형이어야 하는데, 클립 커버(세로형)가 이름의 "cover"에 걸려
# 썸네일로 뽑히는 사고가 있었다 (2026-12-19 부의 캔버스 연말정산:
# clip_cover가 썸네일.png보다 이름순으로 앞서 대표 이미지가 됐다).
CLIP_IMAGE_KEYWORDS = ("clip", "클립", "reels", "릴스", "shorts", "쇼츠")


def is_clip_image_name(name: str | Path) -> bool:
    """파일명이 클립/릴스 커버로 보이면 True."""
    stem = Path(str(name)).stem.lower()
    return any(k in stem for k in CLIP_IMAGE_KEYWORDS)


def image_size(path: str | Path) -> tuple[int, int] | None:
    """이미지 (폭, 높이). 못 읽으면 None."""
    try:
        from PIL import Image
        with Image.open(path) as img:
            return img.size
    except Exception:
        return None


def thumb_name_rank(path: str | Path) -> int:
    """썸네일 이름 순위: 0=정확한 이름, 1=썸네일/대표 포함,
    2=cover 포함, 3=이름으로는 썸네일이 아님."""
    stem = Path(str(path)).stem.lower()
    if stem in ("thumb", "thumbnail", "썸네일", "대표이미지", "대표"):
        return 0
    if any(k in stem for k in ("thumb", "thumbnail", "썸네일", "대표")):
        return 1
    if "cover" in stem:
        return 2
    return 3


def pick_thumb_image(candidates, require_named: bool = False):
    """대표 이미지 후보 중 블로그 썸네일로 쓸 1장을 고른다.

    클립/릴스 커버 이름과 생성물 thumb_final은 제외한다. 클립처럼
    세로로 긴(높이/폭 >= 1.5) 이미지는 이름이 썸네일이어도 뒤로
    미룬다 — 대표 이미지는 가로형 블로그 썸네일이어야 한다.
    require_named면 이름 순위 2(cover)까지만 후보로 본다.
    """
    pool = []
    for p in candidates:
        p = Path(p)
        if p.suffix.lower() not in IMAGE_EXTS:
            continue
        if is_clip_image_name(p.name) or p.stem.lower() == "thumb_final":
            continue
        rank = thumb_name_rank(p)
        if require_named and rank > 2:
            continue
        size = image_size(p)
        clip_like_vertical = bool(
            size and size[0] and size[1] / size[0] >= 1.5)
        vertical = bool(size and size[1] > size[0])
        try:
            file_size = p.stat().st_size
        except OSError:
            file_size = 0
        pool.append(((clip_like_vertical, rank, vertical,
                      -file_size, p.name), p))
    if not pool:
        return None
    return min(pool, key=lambda item: item[0])[1]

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

# 안내 문서 판정은 convert.is_guide_name 공유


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
    cands = [p for p in root.iterdir()
             if p.is_file() and p.suffix.lower() in (".md", ".markdown")
             and not is_guide_name(p)]
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_size)


# 원고 파일 우선순위: 마크다운 > docx > txt > html.
# 같은 확장자면 가장 큰 파일 (안내 문서는 제외).
_MANUSCRIPT_PRIORITY = {".md": 0, ".markdown": 0, ".docx": 1,
                        ".txt": 2, ".html": 3, ".htm": 3}


def find_manuscript_file(root: str | Path) -> Path | None:
    """어떤 형식의 원고든 찾는다. 폴더에 없으면 바로 아래 하위
    폴더까지 본다 (원고/이미지가 하위 폴더에 묶여 오는 경우)."""
    root = Path(root)
    if not root.is_dir():
        return None
    post = root / "post.md"
    if post.is_file():
        return post

    def pick(folder: Path) -> Path | None:
        cands = [p for p in folder.iterdir()
                 if p.is_file() and p.suffix.lower() in DOC_EXTS
                 and not is_guide_name(p)
                 and not p.name.startswith((".", "~$"))]
        if not cands:
            return None
        return min(cands, key=lambda p: (
            _MANUSCRIPT_PRIORITY.get(p.suffix.lower(), 9),
            -p.stat().st_size, p.name))

    found = pick(root)
    if found is not None:
        return found
    for sub in sorted(d for d in root.iterdir()
                      if d.is_dir() and not d.name.startswith((".", "_"))):
        found = pick(sub)
        if found is not None:
            return found
    return None


def _guide_files(root: Path, manuscript: Path | None) -> list[Path]:
    """폴더 안 발행 안내 문서들 (원고 파일 자체는 제외)."""
    out = []
    for folder in {root, manuscript.parent if manuscript else root}:
        if not folder.is_dir():
            continue
        for p in sorted(folder.iterdir()):
            if p.is_file() and p.suffix.lower() in DOC_EXTS \
                    and is_guide_name(p) and p != manuscript \
                    and p not in out:
                out.append(p)
    return out


def _body_image_candidates(root: Path,
                           manuscript: Path | None) -> list[str]:
    """본문 이미지 후보 파일명 (root 기준 상대경로, 이름순).

    썸네일/대표/클립 커버로 보이는 이미지는 제외한다.
    """
    names: list[str] = []
    folders = [root]
    if manuscript is not None and manuscript.parent != root:
        folders.append(manuscript.parent)
    for folder in folders:
        if not folder.is_dir():
            continue
        for p in sorted(folder.iterdir()):
            if not p.is_file() or p.suffix.lower() not in IMAGE_EXTS:
                continue
            stem = p.stem.lower()
            if is_clip_image_name(p.name) or any(
                    k in stem for k in ("thumb", "썸네일", "대표",
                                        "cover", "thumbnail")):
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                rel = p.name
            if rel not in names:
                names.append(rel)
    return names


def _extract_cache_dir(manuscript: Path) -> Path:
    """docx 본문 이미지 추출 위치 (동기화 폴더를 더럽히지 않게 임시 폴더).

    원고 경로+수정시각 해시라 같은 원고는 같은 위치를 재사용한다.
    """
    try:
        stamp = manuscript.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = hashlib.sha256(
        f"{manuscript.resolve()}|{stamp}".encode()).hexdigest()[:16]
    dest = Path(tempfile.gettempdir()) / "blog-draft-converted" / key
    dest.mkdir(parents=True, exist_ok=True)
    return dest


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
    """썸네일 원본 후보: thumb/썸네일/대표/cover 이름의 이미지.

    클립 커버(clip_cover 등 세로형)는 제외하고 가로형 블로그
    썸네일을 우선한다 (pick_thumb_image). 하위 폴더에 있으면
    root 기준 상대경로로 돌려준다.
    """
    folders = [root] + sorted(
        d for d in root.iterdir()
        if d.is_dir() and not d.name.startswith((".", "_")))
    candidates = [p for folder in folders for p in sorted(folder.iterdir())
                  if p.is_file()]
    picked = pick_thumb_image(candidates, require_named=True)
    if picked is None:
        return None
    try:
        return picked.relative_to(root).as_posix()
    except ValueError:
        return picked.name


def _hash_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _load_meta_file(root: Path, pkg: Package) -> Path | None:
    """meta.yaml/meta.yml/meta.json 중 있는 것을 읽는다."""
    for name in ("meta.yaml", "meta.yml", "meta.json"):
        path = root / name
        if not path.is_file():
            continue
        try:
            text = read_text_file(path)
            data = json.loads(text) if name.endswith(".json") \
                else yaml.safe_load(text)
            if isinstance(data, dict):
                pkg.meta = data
            elif data is not None:
                pkg.errors.append(
                    f"{name} 형식이 잘못됐습니다 (최상위가 매핑이 아님).")
        except Exception as e:
            pkg.errors.append(f"{name} 파싱 실패: {e}")
        return path
    return None


def _fill_meta(pkg: Package, extra: dict, source_label: str) -> None:
    """extra의 값으로 비어 있는 meta 항목만 채운다."""
    filled = []
    for key, val in (extra or {}).items():
        if val in (None, "", [], {}):
            continue
        if key == "thumbnail" and isinstance(val, dict):
            thumb = pkg.meta.get("thumbnail")
            if not isinstance(thumb, dict) or not thumb.get("lines"):
                merged = dict(thumb) if isinstance(thumb, dict) else {}
                merged.update(val)
                pkg.meta["thumbnail"] = merged
                filled.append("썸네일 문구")
            continue
        if pkg.meta.get(key) in (None, "", [], {}):
            pkg.meta[key] = val
            filled.append(key)
    if filled:
        pkg.warnings.append(
            f"{source_label}에서 원고 정보를 채웠습니다: "
            f"{', '.join(filled)}")


def load_package(root: str | Path) -> Package:
    root = Path(root)
    pkg = Package(root=root)
    if not root.is_dir():
        pkg.errors.append(f"원고 폴더가 없습니다: {root}")
        return pkg

    meta_path = _load_meta_file(root, pkg)
    manuscript = find_manuscript_file(root)
    converted = False
    if manuscript is None:
        pkg.errors.append(
            "원고 파일을 찾지 못했습니다. 마크다운·docx·txt·html 원고가 "
            "들어 있는 폴더인지 확인하세요. (.gdoc 바로가기는 본문을 "
            "읽을 수 없어 docx로 내려받아 넣어주세요)")
    else:
        if manuscript.name != "post.md":
            pkg.warnings.append(
                f"'{manuscript.name}'을 원고로 읽었습니다.")
        try:
            image_dir = _extract_cache_dir(manuscript) \
                if manuscript.suffix.lower() == ".docx" else None
            md, embedded = document_to_markdown(manuscript,
                                                image_dir=image_dir)
        except Exception as e:
            pkg.errors.append(
                f"원고 변환 실패 ({manuscript.name}): {e}")
            md, embedded = "", []
        converted = manuscript.suffix.lower() not in (".md", ".markdown")
        if converted and md.strip():
            pkg.warnings.append(
                f"{manuscript.suffix.lower()} 원고를 마크다운으로 "
                "변환해 처리합니다.")
        pkg.post_text = md
        # docx에서 추출한 본문 이미지는 임시 폴더 절대경로로 가리킨다
        # (동기화 폴더에 파일을 만들지 않기 위해). 에디터는
        # pkg.root / 절대경로 = 절대경로라 그대로 첨부할 수 있다.
        for img in embedded:
            pkg.post_text = pkg.post_text.replace(
                f"]({img.name})", f"]({img})")
        front, body = split_front_matter(pkg.post_text)
        if front:
            pkg.post_text = body
            _fill_meta(pkg, front, "마크다운 front matter")
        inline, body = parse_inline_meta(pkg.post_text)
        if inline:
            pkg.post_text = body
            _fill_meta(pkg, inline, "원고 머리말")
        if not pkg.post_text.strip() and not pkg.errors:
            pkg.errors.append(f"본문이 비어 있습니다: {manuscript.name}")

    # 발행 안내 문서에서 제목·썸네일 문구·태그·관련글 보충
    for guide in _guide_files(root, manuscript):
        try:
            gtext, _ = document_to_markdown(guide, normalize=False)
        except Exception:
            continue
        info = parse_guide(gtext)
        extra: dict = {}
        if info.get("title"):
            extra["title"] = info["title"]
        if info.get("tags"):
            extra["tags"] = info["tags"]
        if info.get("thumb_lines"):
            extra["thumbnail"] = {"lines": info["thumb_lines"]}
        _fill_meta(pkg, extra, f"안내 문서({guide.name})")
        if info.get("related"):
            merged = merge_related(pkg.meta.get("related"),
                                   info["related"])
            if merged != (pkg.meta.get("related") or []):
                pkg.meta["related"] = merged
                pkg.warnings.append(
                    f"안내 문서에서 관련글 {len(info['related'])}개를 "
                    "가져왔습니다.")

    if meta_path is None and pkg.post_text:
        pkg.warnings.append(
            "meta.yaml이 없어 원고·안내 문서·폴더명에서 정보를 채웁니다.")

    # --- blog 정규화·자동 감지 (폴더명 -> 원고 파일명 순) ---
    raw_blog = str(pkg.meta.get("blog", "")).strip()
    blog = normalize_blog(raw_blog)
    if blog is None:
        for name in (root.name,
                     manuscript.name if manuscript else "",
                     manuscript.parent.name if manuscript else ""):
            blog = infer_blog_from_name(name)
            if blog:
                pkg.warnings.append(
                    f"blog 값({raw_blog or '없음'})을 '{name}'에서 "
                    f"'{blog}'({BLOGS[blog]['name']})로 자동 감지했습니다.")
                break
    elif blog != raw_blog:
        pkg.warnings.append(
            f"blog 값 '{raw_blog}'을 '{blog}'({BLOGS[blog]['name']})로 "
            "읽었습니다.")
    if blog:
        pkg.meta["blog"] = blog

    # --- 제목 폴백: 본문 첫 # 제목 -> 첫 짧은 문단 -> 파일명 ---
    if not pkg.raw_title and pkg.post_text:
        m = re.search(r"^#\s+(.+)$", pkg.post_text, re.M)
        if m:
            pkg.meta["title"] = m.group(1).strip()
            pkg.post_text = pkg.post_text.replace(m.group(0), "", 1).lstrip()
            pkg.warnings.append("제목을 본문 첫 제목에서 가져왔습니다.")
    if not pkg.raw_title and pkg.post_text:
        paras = [ln.strip() for ln in pkg.post_text.splitlines()
                 if ln.strip()]
        for para in paras[:4]:
            if is_internal_meta(para) or para.startswith(
                    ("▲", "!", "|", "#", "-", ">")):
                continue
            if len(para) <= 100 and not para.endswith(
                    ("다.", "요.", "니다.")):
                pkg.meta["title"] = para
                pkg.warnings.append(
                    "제목을 원고 첫 문단에서 가져왔습니다. "
                    "발행 전 확인하세요.")
            break
    if not pkg.raw_title and manuscript is not None:
        stem = clean_title(manuscript.stem.replace("_", " "))
        if stem and stem.lower() not in ("post", "원고", "글", "본문"):
            pkg.meta["title"] = stem
            pkg.warnings.append(f"제목을 파일명에서 가져왔습니다: {stem}")

    # --- 본문 이미지: 자리표시 변환 + 미배치 이미지 배치 ---
    if pkg.post_text:
        candidates = _body_image_candidates(root, manuscript)
        before = pkg.post_text
        pkg.post_text = normalize_image_placeholders(
            pkg.post_text, candidates)
        if pkg.post_text != before:
            pkg.warnings.append(
                "이미지 자리표시([이미지1] 등)를 본문 이미지로 바꿨습니다.")
        referenced = set(pkg.body_images)
        missing = [n for n in candidates if n not in referenced]
        # 변환 원고이거나 이미지 표시가 아예 없을 때만 자동 배치한다.
        # 마크다운 패키지에서 일부러 뺀 이미지까지 넣지 않기 위해.
        if missing and (converted or not referenced):
            pkg.post_text = insert_images(pkg.post_text, missing)
            pkg.warnings.append(
                f"본문 이미지 {len(missing)}장을 본문에 배치했습니다. "
                "위치를 확인하세요.")

    # --- 태그 폴백: 제목·소제목 핵심어에서 생성 ---
    if pkg.post_text and pkg.title and not pkg.meta.get("tags"):
        tags = sanitize_tags([], pkg.title,
                             parse_post(pkg.post_text)[0])
        if tags:
            pkg.meta["tags"] = tags
            pkg.warnings.append(
                "태그를 제목·본문 핵심어에서 만들었습니다. 확인하세요.")

    if pkg.meta or pkg.post_text:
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

    # 썸네일이 클립 커버와 같은 이미지면 가로형으로 교체한다.
    # 이미 가져온 패키지(thumb.png에 클립 커버가 복사된 경우)도
    # 다시 가져오지 않고 고쳐지도록 검증 단계에서 잡는다
    # (2026-12-19 부의 캔버스: 대표 이미지가 클립 세로 이미지였다).
    _clip_meta = m.get("clip") if isinstance(m.get("clip"), dict) else {}
    _cover_name = str(_clip_meta.get("cover") or "")
    _thumb_path = root / str(thumb.get("image", "thumb.png"))
    _cover_path = root / _cover_name if _cover_name else None
    _same_as_clip = bool(
        _cover_path is not None and _thumb_path.is_file()
        and _cover_path.is_file()
        and _hash_file(_thumb_path) is not None
        and _hash_file(_thumb_path) == _hash_file(_cover_path))
    _thumb_size = image_size(_thumb_path) if _thumb_path.is_file() else None
    _clip_like_vertical = bool(
        _thumb_size and _thumb_size[0]
        and _thumb_size[1] / _thumb_size[0] >= 1.5)
    if _same_as_clip or _clip_like_vertical \
            or is_clip_image_name(str(thumb.get("image", ""))):
        _found = _find_thumb_image(root)
        _found_path = root / _found if _found else None
        _found_size = image_size(_found_path) \
            if _found_path is not None and _found_path.is_file() else None
        if _found_size and _found_size[0] \
                and _found_size[1] / _found_size[0] >= 1.5:
            _found = None  # 교체 후보도 클립형 세로면 받지 않는다
            _found_path = None
        if _found and _found != str(thumb.get("image")) and not (
                _cover_path is not None and _found_path is not None
                and _found_path.is_file() and _cover_path.is_file()
                and _hash_file(_found_path) == _hash_file(_cover_path)):
            warn.append(
                f"썸네일 원본 '{thumb.get('image')}'이 클립 커버와 같은 "
                f"이미지라 가로형 썸네일 '{_found}'으로 바꿨습니다. "
                "발행 전 대표 이미지를 확인하세요.")
            thumb["image"] = _found
        else:
            # 이름 있는 가로형 썸네일이 없으면 본문/폴더 이미지 중
            # 가로형(썸네일 비율 1200x630에 가까운 것)을 쓴다.
            # 원래 가로 썸네일이 본문 이미지로 잘못 들어간 경우다.
            _pool = []
            _seen_names = set()
            for _name in list(pkg.body_images) + [
                    p.name for p in sorted(root.iterdir())
                    if p.is_file()]:
                if _name in _seen_names:
                    continue
                _seen_names.add(_name)
                _p = root / _name
                if not _p.is_file() \
                        or _p.suffix.lower() not in IMAGE_EXTS \
                        or is_clip_image_name(_name) \
                        or _p.stem.lower() == "thumb_final" \
                        or (_cover_path is not None
                            and _hash_file(_p) == _hash_file(_cover_path)):
                    continue
                _size = image_size(_p)
                if not _size or _size[0] < _size[1]:
                    continue
                _pool.append((abs(_size[0] / _size[1] - 1200 / 630),
                              -_p.stat().st_size, _name))
            if _pool:
                _picked = min(_pool)[2]
                warn.append(
                    f"썸네일 원본 '{thumb.get('image')}'이 클립 커버와 "
                    f"같은 이미지라 가로형 이미지 '{_picked}'으로 "
                    "바꿨습니다. 발행 전 대표 이미지를 확인하세요.")
                thumb["image"] = _picked
            else:
                warn.append(
                    f"썸네일 원본 '{thumb.get('image')}'이 클립 커버와 "
                    "같은 세로 이미지입니다. 가로형 블로그 썸네일로 "
                    "교체하거나 원고를 다시 가져오세요.")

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
