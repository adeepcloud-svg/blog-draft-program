"""쇼핑커넥트(제휴) 제품 링크 자동 배치.

설계 원칙:
- 링크는 사용자가 쇼핑커넥트/쿠팡파트너스 등에서 직접 발급받아 카탈로그에
  넣어둔 것만 쓴다. 프로그램이 링크를 만들거나, 쇼핑몰을 긁거나,
  자기 링크를 클릭하지 않는다.
- 글과 맞는 제품만 넣는다. 제목·태그·소제목·본문 키워드 점수가 기준
  미만이면 넣지 않고 경고만 남긴다 (억지 배치로 신뢰를 깎지 않음).
- 수수료 표시(대가성 문구)는 링크 앞에 자동으로 함께 들어간다.
  끌 수 없고, 문구를 바꿔도 '수수료/대가' 취지가 없으면 검증 오류다.
- 글 1편 최대 2개, 기본 1개. 같은 URL 중복 금지.
- 임시저장까지만. 발행 전 사용자가 링크·표시를 확인하는 체크리스트를 남긴다.

입력 (우선순위):
1. meta.yaml `shopping.products` 인라인 목록
2. 원고 폴더의 shopping_products.yaml / .json / .csv
3. meta.shopping.catalog 경로 또는 환경변수 DRAFT_SHOPPING_CATALOG의
   공유 카탈로그 파일 (yaml/json/csv) — 평소엔 이걸 한 번 만들어 두고 재사용

제품 항목: {name, url, keywords:[...], anchor(선택), blogs:[...](선택)}
meta.shopping: {enabled, max_links(1~2), min_score, position(auto|end),
                disclosure(선택), catalog(선택)}
shopping 항목 자체가 없으면 기능 꺼짐 (아무것도 넣지 않음).
enabled:true인데 제품 목록이 비어 있으면 검증 오류로 중단한다
(수익 링크를 넣으려다 조용히 빠지는 사고 방지).
"""
from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml

from .markdown_parse import Block, parse_post, plain

DEFAULT_DISCLOSURE = ("※ 이 글에는 쇼핑커넥트 제휴 링크가 포함되어 있으며, "
                      "링크를 통해 구매하시면 일정액의 수수료를 제공받을 수 있습니다.")
MAX_LINKS_CAP = 2
DEFAULT_MIN_SCORE = 3
# 앵커/제품명에 들어가면 안 되는 과장·의료 효능 표현
FORBIDDEN_CLAIMS = ("완치", "치료 효과", "효과 보장", "100%", "무조건", "기적")
KNOWN_DOMAINS = ("naver.", "coupang.", "smartstore.", "shoppingconnect")


@dataclass
class Product:
    name: str
    url: str
    keywords: list[str] = field(default_factory=list)
    anchor: str = ""
    blogs: list[str] = field(default_factory=list)

    @property
    def link_text(self) -> str:
        return self.anchor or f"{self.name} 보러 가기"


@dataclass
class Insertion:
    product: Product
    score: int
    matched: list[str]
    after_index: int          # 이 블록 인덱스 뒤에 삽입 (-1이면 맨 앞)


@dataclass
class ShoppingSelection:
    enabled: bool = False
    insertions: list[Insertion] = field(default_factory=list)
    disclosure: str = DEFAULT_DISCLOSURE
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    candidates: int = 0

    def to_text(self) -> str:
        if not self.enabled:
            return "쇼핑커넥트: 꺼짐 (meta.shopping 없음 — 링크를 넣지 않음)"
        lines = [f"쇼핑커넥트: 후보 {self.candidates}개 중 "
                 f"{len(self.insertions)}개 배치"]
        for ins in self.insertions:
            lines.append(f"  - {ins.product.name} (점수 {ins.score}, "
                         f"매칭 {', '.join(ins.matched)}, "
                         f"블록 {ins.after_index + 1} 뒤) {ins.product.url}")
        lines.append(f"  표시 문구: {self.disclosure}")
        lines += [f"  ⚠ {w}" for w in self.warnings]
        lines += [f"  ✗ {e}" for e in self.errors]
        return "\n".join(lines)


def _norm(text: str) -> str:
    return re.sub(r"[\s\-_·,./()\[\]]+", "", str(text).lower())


def _load_catalog_file(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    suffix = path.suffix.lower()
    if suffix == ".json":
        data = json.loads(text)
    elif suffix == ".csv":
        rows = list(csv.DictReader(text.splitlines()))
        data = []
        for row in rows:
            item = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            for key in ("keywords", "blogs"):
                if item.get(key):
                    item[key] = [s.strip() for s in re.split(r"[;|]", item[key])
                                 if s.strip()]
            data.append(item)
    else:  # yaml
        data = yaml.safe_load(text)
    if isinstance(data, dict):
        data = data.get("products") or []
    if not isinstance(data, list):
        raise ValueError(f"카탈로그 형식이 잘못됐습니다 (목록이어야 함): {path}")
    return [d for d in data if isinstance(d, dict)]


def _raw_products(meta: dict, root: Path, cfg: dict) -> tuple[list[dict], str]:
    if isinstance(cfg.get("products"), list) and cfg["products"]:
        return cfg["products"], "meta.shopping.products"
    for name in ("shopping_products.yaml", "shopping_products.yml",
                 "shopping_products.json", "shopping_products.csv"):
        p = root / name
        if p.is_file():
            return _load_catalog_file(p), name
    catalog = cfg.get("catalog") or os.environ.get("DRAFT_SHOPPING_CATALOG", "")
    if catalog:
        p = Path(str(catalog))
        if not p.is_absolute():
            p = root / p
        if not p.is_file():
            raise ValueError(f"쇼핑 카탈로그 파일이 없습니다: {p}")
        return _load_catalog_file(p), str(p)
    return [], ""


def _to_product(raw: dict, errors: list[str], warnings: list[str]) -> Product | None:
    name = str(raw.get("name", "")).strip()
    url = str(raw.get("url", "")).strip()
    if not name or not url:
        errors.append(f"쇼핑 제품은 name과 url이 모두 필요합니다: {raw!r}")
        return None
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        errors.append(f"쇼핑 링크는 https 주소만 허용합니다: {name} {url!r}")
        return None
    if not any(d in parsed.netloc for d in KNOWN_DOMAINS):
        warnings.append(f"쇼핑 링크 도메인이 낯섭니다({parsed.netloc}) — "
                        f"쇼핑커넥트에서 발급받은 링크인지 확인: {name}")
    anchor = str(raw.get("anchor", "")).strip()
    for claim in FORBIDDEN_CLAIMS:
        if claim in anchor or claim in name:
            errors.append(f"쇼핑 제품명/앵커에 과장 표현 금지: {claim!r} ({name})")
            return None
    keywords = raw.get("keywords") or raw.get("keyword") or []
    if isinstance(keywords, str):
        keywords = [keywords]
    keywords = [str(k).strip() for k in keywords if str(k).strip()]
    if not keywords:
        keywords = [name]
    blogs = raw.get("blogs") or []
    if isinstance(blogs, str):
        blogs = [blogs]
    return Product(name=name, url=url, keywords=keywords, anchor=anchor,
                   blogs=[str(b).strip() for b in blogs if str(b).strip()])


def select_products(meta: dict, root: Path, post_text: str) -> ShoppingSelection:
    """글에 맞는 제품을 골라 배치 위치까지 정한다 (브라우저 없음, 결정론적)."""
    sel = ShoppingSelection()
    cfg = meta.get("shopping")
    if cfg is None:
        return sel
    if not isinstance(cfg, dict):
        sel.enabled = True
        sel.errors.append("meta.shopping 형식이 잘못됐습니다 (매핑이어야 함).")
        return sel
    if cfg.get("enabled", True) is False:
        return sel
    sel.enabled = True

    disclosure = str(cfg.get("disclosure", "")).strip()
    if disclosure:
        if not any(w in disclosure for w in ("수수료", "대가", "제휴")):
            sel.errors.append("shopping.disclosure에 수수료/대가 취지가 없습니다 — "
                              "표시 문구는 끌 수 없습니다.")
        sel.disclosure = disclosure

    try:
        raw_list, source = _raw_products(meta, root, cfg)
    except (ValueError, OSError, json.JSONDecodeError, yaml.YAMLError) as e:
        sel.errors.append(f"쇼핑 카탈로그를 읽지 못했습니다: {e}")
        return sel
    if not raw_list:
        sel.errors.append(
            "shopping.enabled인데 제품 목록이 없습니다. meta.shopping.products, "
            "원고 폴더 shopping_products.yaml, 또는 공유 카탈로그"
            "(meta.shopping.catalog / DRAFT_SHOPPING_CATALOG) 중 하나가 필요합니다.")
        return sel

    products: list[Product] = []
    seen_urls: set[str] = set()
    for raw in raw_list:
        p = _to_product(raw, sel.errors, sel.warnings)
        if p is None:
            continue
        if p.url in seen_urls:
            sel.warnings.append(f"중복 쇼핑 링크 제외: {p.name}")
            continue
        seen_urls.add(p.url)
        if p.blogs and str(meta.get("blog", "")) not in p.blogs:
            continue
        products.append(p)
    sel.candidates = len(products)

    try:
        max_links = int(cfg.get("max_links", 1))
    except (TypeError, ValueError):
        max_links = 1
        sel.warnings.append("shopping.max_links가 숫자가 아니라 1로 둡니다.")
    if max_links > MAX_LINKS_CAP:
        sel.warnings.append(f"shopping.max_links는 최대 {MAX_LINKS_CAP}개까지만 "
                            f"허용합니다 (요청 {max_links}).")
        max_links = MAX_LINKS_CAP
    max_links = max(1, max_links)
    try:
        min_score = int(cfg.get("min_score", DEFAULT_MIN_SCORE))
    except (TypeError, ValueError):
        min_score = DEFAULT_MIN_SCORE
    position = str(cfg.get("position", "auto")).strip()
    if position not in ("auto", "end"):
        sel.warnings.append(f"shopping.position {position!r} 모름 — auto로 둡니다.")
        position = "auto"

    blocks, _ = parse_post(post_text)
    title_n = _norm(meta.get("title", ""))
    tags_n = _norm(" ".join(str(t) for t in (meta.get("tags") or [])))
    headings = [(i, _norm(plain(b.text))) for i, b in enumerate(blocks)
                if b.kind == "heading"]
    body_n = _norm(post_text)

    scored: list[tuple[int, Product, list[str], int]] = []
    for p in products:
        score, matched, best_block = 0, [], -1
        for kw in p.keywords:
            k = _norm(kw)
            if not k:
                continue
            hit = False
            if k in title_n:
                score += 5
                hit = True
            if k in tags_n:
                score += 4
                hit = True
            for idx, h in headings:
                if k in h:
                    score += 3
                    hit = True
                    if best_block < 0:
                        best_block = idx
                    break
            if k in body_n:
                score += 1
                hit = True
                if best_block < 0:
                    for idx, b in enumerate(blocks):
                        if b.kind in ("paragraph", "bullets", "quote") and \
                                k in _norm(plain(b.text) + " ".join(b.items)):
                            best_block = idx
                            break
            if hit:
                matched.append(kw)
        if score >= min_score and matched:
            scored.append((score, p, matched, best_block))

    scored.sort(key=lambda x: -x[0])
    for score, p, matched, best_block in scored[:max_links]:
        if position == "end" or best_block < 0:
            after = len(blocks) - 1
        else:
            # 매칭된 소제목/문단 바로 뒤가 아니라, 그 구간의 첫 문단 뒤에
            # 넣어 읽는 흐름을 끊지 않는다. 다음 블록이 문단이면 그 뒤.
            after = best_block
            if after + 1 < len(blocks) and blocks[after + 1].kind == "paragraph":
                after += 1
        sel.insertions.append(Insertion(product=p, score=score,
                                        matched=matched, after_index=after))
    sel.insertions.sort(key=lambda i: i.after_index)

    if not sel.insertions and not sel.errors:
        sel.warnings.append(
            f"글과 맞는 쇼핑 제품이 없어 링크를 넣지 않습니다 "
            f"(후보 {sel.candidates}개, 기준 점수 {min_score}, 출처 {source}). "
            "억지로 넣지 않는 것이 기본입니다.")
    return sel


def apply_insertions(blocks: list[Block],
                     sel: ShoppingSelection) -> list[Block]:
    """배치 결과를 블록 리스트에 반영한다.

    첫 링크 앞에 수수료 표시 문단을 1회 넣고, 링크는 shopping_link
    블록(text=앵커, items=[url, 제품명])으로 넣는다. 에디터 모듈과
    html_render가 이 블록을 각 플랫폼 방식으로 입력한다.
    """
    if not sel.enabled or not sel.insertions:
        return list(blocks)
    out: list[Block] = []
    pending = list(sel.insertions)
    disclosure_done = False

    def emit(ins: Insertion) -> None:
        nonlocal disclosure_done
        if not disclosure_done:
            out.append(Block("shopping_disclosure", text=sel.disclosure))
            disclosure_done = True
        out.append(Block("shopping_link", text=ins.product.link_text,
                         items=[ins.product.url, ins.product.name]))

    for i, block in enumerate(blocks):
        while pending and pending[0].after_index < i:
            emit(pending.pop(0))
        out.append(block)
        while pending and pending[0].after_index == i:
            emit(pending.pop(0))
    while pending:
        emit(pending.pop(0))
    return out


def validate_shopping(meta: dict, root: Path,
                      post_text: str) -> tuple[list[str], list[str]]:
    """패키지 검증용 (오류, 경고). 꺼져 있으면 빈 목록."""
    sel = select_products(meta, root, post_text)
    warnings = list(sel.warnings)
    if sel.enabled and sel.insertions:
        names = ", ".join(i.product.name for i in sel.insertions)
        warnings.append(f"쇼핑커넥트 링크 {len(sel.insertions)}개 자동 배치 예정: "
                        f"{names} (수수료 표시 포함, 발행 전 확인)")
    return sel.errors, warnings
