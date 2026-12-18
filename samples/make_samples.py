"""블로그 4종 톤 샘플 패키지 생성 + 썸네일 검증용 배경 제작.

실제 원고가 아니라 톤 확인용이다. 배경은 각 블로그 썸네일 구도를 흉내 낸
단순 도형이며, 문구 여백 위치(position)를 비워 둔다.
실행: python samples/make_samples.py  → samples/<blog>/ 패키지 생성
그다음: python -m draft_program thumb samples/<blog>
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parent
W, H = 1200, 630

SAMPLES = {
    "buyi-canvas": {
        "bg": "#0B1B33", "accent": "#FACC15", "shape": "right",
        "meta": """blog: buyi-canvas
title: "2027년 최저임금 10,700원 — 알바 주휴수당·월급, 1월부터 이렇게 달라집니다"
category: "생활 경제 팔렛트"
topic: "비즈니스·경제"
tags: [2027최저임금, 최저임금10700원, 주휴수당, 주휴수당계산, 알바시급, 알바월급, 최저임금월급, 4대보험공제, 실수령액, 알바꿀팁]
thumbnail:
  image: thumb.png
  lines: ["2027 최저임금", "시급 10,700원", "1월 1일부터"]
  highlight: "시급 10,700원"
  position: left
related:
  - {title: "청년미래적금 조건 정리", url: "https://blog.naver.com/bbanghoon2/"}
publish_date: 2026-12-20
""",
    },
    "wondercode": {
        "bg": "#101A2E", "accent": "#FACC15", "shape": "right",
        "meta": """blog: wondercode
title: "스마트스토어 정산내역, 파이썬으로 10분 만에 정리하는 법"
category: "AI 자동화"
topic: "IT·컴퓨터"
tags: [스마트스토어, 정산내역, 파이썬자동화, 엑셀자동화, 셀러, 온라인판매, 부업, 자동화, 데이터정리, 원더코드]
thumbnail:
  image: thumb.png
  lines: ["정산내역 정리", "파이썬으로", "10분 컷"]
  highlight: "10분 컷"
  position: left
publish_date: 2026-12-20
""",
    },
    "nakchal": {
        "bg": "#0A1428", "accent": "#E3B341", "shape": "right",
        "meta": """blog: nakchal
title: "경매 낙찰 후 순서 — 잔금부터 명도까지 한 번에 정리"
category: "부동산"
tags: [부동산경매, 낙찰후순서, 명도, 잔금납부, 경매초보]
thumbnail:
  image: thumb.png
  lines: ["낙찰 후 순서", "잔금 → 명도", "한 번에 정리"]
  highlight: "잔금 → 명도"
  position: left
publish_date: 2026-12-20
""",
    },
    "body-revive": {
        "bg": "#E6F4F1", "accent": "#0E7C86", "shape": "right",
        "meta": """blog: body-revive
title: "장요근 스트레칭 — 오래 앉으면 허리가 아픈 이유"
category: "해부학"
tags: [장요근, 스트레칭, 허리통증, 자세교정, 물리치료공부]
thumbnail:
  image: thumb.png
  lines: ["장요근 스트레칭", "오래 앉으면", "허리가 아픈 이유"]
  highlight: "장요근 스트레칭"
  position: left
publish_date: 2026-12-20
""",
    },
}

POST = """부제 한 줄 — 핵심 변화를 한 문장으로.

서론 문단.

- 요약 1
- 요약 2

![body_1](body_1.png)

## 1. 소제목

본문 문단.

| 구분 | 내용 |
|---|---|
| 항목 | 값 |

출처 한 줄.
"""


def make_bg(path: Path, bg: str, accent: str) -> None:
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    # 오른쪽 피사체 자리 흉내 (문구 여백은 왼쪽)
    d.ellipse([W * 0.68, H * 0.18, W * 0.95, H * 0.82], fill=accent)
    d.rectangle([W * 0.62, H * 0.78, W * 0.98, H * 0.88], fill=accent)
    img.save(path)


def main() -> None:
    for blog, cfg in SAMPLES.items():
        pkg = ROOT / blog
        pkg.mkdir(exist_ok=True)
        make_bg(pkg / "thumb.png", cfg["bg"], cfg["accent"])
        # 본문 이미지는 썸네일 원본과 달라야 한다 (중복 제거 대상 아님)
        make_bg(pkg / "body_1.png", cfg["accent"], cfg["bg"])
        (pkg / "meta.yaml").write_text(cfg["meta"], encoding="utf-8")
        (pkg / "post.md").write_text(POST, encoding="utf-8")
        print(f"샘플 생성: {pkg}")


if __name__ == "__main__":
    main()
