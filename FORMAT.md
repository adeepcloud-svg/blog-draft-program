# 원고 패키지 형식 (노을이 합의용)

> **노을이는 지금 쓰던 형식 그대로 쓰면 된다 (2026-12-18 결정).**
> 마크다운·docx·txt·html 원고, 원고 맨 위 머리말(블로그:/제목:/태그:/
> 썸네일 문구:), 발행 안내 문서, [이미지1] 자리표시, 탭 표, 하위 폴더
> 묶음까지 프로그램이 내부 마크다운으로 변환해 처리한다.
> 아래 패키지 형식은 프로그램이 내부에서 만드는 최종 형태다.

글 1편 = 폴더 1개. 예: `원고/2026-12-20_부의캔버스_연말정산/`

```
post.md          원고 본문 (마크다운)
meta.yaml        제목·태그·카테고리·썸네일 멘트 (최종본)
thumb.png        썸네일 원본 (문구 없음)
body_1.png       본문 이미지 (순서대로)
body_2.png
clip.mp4         네이버 클립 영상 (네이버 블로그만, 있을 때만)
clip_cover.png   클립 커버 (선택)
```

## 규칙

- **meta.yaml이 있으면 그 값이 최종본이다.** 없으면 front matter > 원고
  머리말 > 안내 문서 순으로 채우고, 그래도 없으면 폴더명·본문 첫 제목·
  핵심어에서 추정해 경고로 남긴다.
- 썸네일 멘트가 없으면 제목에서 나눠 자동 생성하고 경고로 남긴다 (2026-12-18부터). 원본 이미지가 없으면 단색 배경으로 만든다.
- 멘트는 2~3줄, 한 줄 12자 이내 권장, 숫자·핵심 변화 포함, 제목 그대로 복사 금지.
- `thumbnail.position`: 문구를 얹을 여백 위치 (`left` | `center` | `bottom`).
  원본 이미지는 그쪽 여백을 비워서 만들어준다.
- post.md: 첫 줄 부제 한 줄, 소제목 `## 1. ...`, 불릿 `-`, 표는 마크다운 표.
- 본문 이미지 위치는 `![body_1](body_1.png)` 로 표시. 대표 이미지는 본문에 넣지 않는다.
- 관련글 링크 카드는 `meta.related` 2개. 본문 하단에 프로그램이 붙인다.
- 클립이 있으면 `meta.clip` 필수 (제목·설명·해시태그). `ai_generated` 기본 true.
  clip.mp4만 있고 meta.clip이 없으면 중단한다.
- 블로그 값: `buyi-canvas` | `wondercode` | `nakchal` | `body-revive`
  (한글 블로그명·도메인으로 써도 되고, 비어 있으면 폴더명에서 자동 감지한다)

## 마크다운 원고 (티스토리)

티스토리 원고는 마크다운 파일 하나로 와도 된다. 본문 파일명이
`post.md`가 아니어도 폴더 안 .md를 본문으로 읽고, 맨 앞 YAML
front matter(`---` 블록)에 blog/title/category/tags를 넣을 수 있다.
meta.yaml이 있으면 그쪽이 우선한다.

## 키워드 최적화 (업리카 판정 데이터, 선택)

앞으로 작성할 글은 업리카 네이버 키워드 도구로 먼저 측정하고, 그 판정값을
패키지에 넣어 제목·태그를 점검한다. 프로그램이 업리카에 자동 로그인하거나
대량 조회하지 않는다 — 측정값을 사람이 옮겨 적는다.

- 입력: meta.yaml `keywords:` (source·measured_at·primary·candidates) 또는
  폴더의 `keywords.json` / `keywords.csv` (한글 헤더 키워드·검색량·문서수·비율·판정 가능).
  candidates 항목: `keyword`, `search_volume`(월간 검색량),
  `document_count`(문서수), `ratio`(검색량÷문서수, 생략 시 자동 계산),
  `verdict`(candidate|wall|saturated).
- 점검 내용 (`keyword` 명령, `validate`에도 경고로 반영):
  대표 키워드가 제목 앞부분에 있는지, 태그에 있는지, 대표 키워드가
  포화 판정(wall·비율 0.01 미만)인지, 비율이 3배 이상 좋은 후보가 있는지,
  포화 키워드가 태그 자리를 차지하는지, ratio 옮겨 적기 오류.
- 등급: 비율 0.10↑ 좋음 / 0.03↑ 보통 / 0.01↑ 어려움 / 0.01 미만 포화
  (2026-12-16 실측: 청년 월세 지원 0.22, 도수치료 실비 0.13, 청년 적금 0.07).
- 최적화 경고는 임시저장을 막지 않는다. 제목·태그는 프로그램이 바꾸지 않고
  제안만 한다. 데이터 숫자 형식이 깨졌을 때만 오류로 중단한다.

## 실행 (현재 단계)

```
python -m draft_program validate <폴더>   # 형식 검증
python -m draft_program inspect  <폴더>   # 표·이미지 장수 요약
python -m draft_program thumb    <폴더>   # thumb_final.png 생성
python -m draft_program keyword  <폴더>   # 업리카 판정 데이터로 제목·태그 점검
```

임시저장 자동 입력은 다음 단계(부의 캔버스 파일럿). 발행은 사용자가 직접 누른다.

## 쇼핑커넥트 제품 링크 (선택)

글과 맞는 제품 링크를 임시저장 때 자동으로 배치한다. 링크는 쇼핑커넥트에서
직접 발급받아 카탈로그에 넣어둔 것만 쓴다 (프로그램이 만들거나 클릭하지 않음).

- 켜기: meta.yaml에 `shopping: {enabled: true, catalog: "../shopping_catalog.yaml"}`
  (공유 카탈로그 재사용 권장. 예시 `shopping_catalog.example.yaml`)
  또는 원고 폴더 `shopping_products.yaml/csv`, 또는 `shopping.products` 인라인.
- 제품 항목: `name`, `url`(https만), `keywords`(글과 맞출 단어),
  `anchor`(선택), `blogs`(선택, 특정 블로그만).
- 매칭: 제목 5점·태그 4점·소제목 3점·본문 1점, 기준 3점 미만이면 넣지
  않고 경고만 남긴다. 글 1편 기본 1개·최대 2개.
- 배치: 맞는 소제목/문단 뒤 (position: end면 글 끝). 링크 앞에 수수료
  표시 문구가 자동으로 함께 들어가며 끌 수 없다.
- 미리보기: `python -m draft_program shopping <폴더>`
