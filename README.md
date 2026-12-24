# 블로그 자동 임시저장 프로그램

설계: `SPEC.md` / 원고 형식: `FORMAT.md` / 템플릿: `template/`

노을이 원고 패키지(글 1편 = 폴더 1개)를 사용자 노트북에서
네이버·티스토리 **임시저장까지** 자동으로 넣는 프로그램.
발행·클립 공개는 사용자가 직접 누른다. 프로그램은 발행 버튼을 누르지 않는다.

## 현재 단계 (2026-12-16 완성, 실화면 셀렉터 확정만 남음)

- [x] 원고 패키지 형식 확정 (`FORMAT.md`, `template/`)
- [x] 패키지 검증 모듈 — 멘트 누락·파일 누락·클립 메타 누락 시 중단
- [x] post.md 파싱 — 문단/소제목/불릿/표(셀 구조)/이미지 블록
- [x] 썸네일 합성 모듈 — 블로그 4종 톤, 자동 축소, 안 들어가면 중단
- [x] 샘플 4종 검증 (`samples/`, `samples/contact-sheet.png`)
- [x] 중단 규칙 테스트 8건 (`tests/run_tests.py`)
- [x] 부의 캔버스 파일럿 계획(dry-run) — `plan.py`: 계정 확인→제목→대표 이미지→
      본문(표 셀 입력·이미지 장수)→카테고리·태그→임시저장→다시 열어 검증.
      발행 단계 없음, 중단 조건 명시. 테스트 13건 (`tests/run_pilot_tests.py`)
- [x] 파일럿 드라이버 골격 — `naver_pilot.py`: 기본 dry-run, `--execute`는
      사용자 노트북에서만. 계정·복원 팝업·캡챠 확인 후, 에디터 셀렉터
      미확정이라 입력 전에 안전 중단 (런북 `PILOT.md`)
- [x] 업리카 키워드 최적화 점검 — `keyword_opt.py`: 판정 데이터(검색량·문서수·
      비율·verdict)를 meta.yaml `keywords:` 또는 `keywords.json/csv`로 받아
      대표 키워드 제목 앞배치·태그 포함·포화 판정·더 좋은 후보를 경고/제안.
      `validate`에도 경고 반영, 최적화 경고는 임시저장을 막지 않음.
      테스트 23건 (`tests/run_keyword_tests.py`, 2026-12-16 실측값 기준)
- [x] 네이버 입력 모듈 (`naver_editor.py`) — 부의 캔버스·원더코드, 계정 확인,
      대표+본문 이미지 장수 검증, 표 셀 입력, 카테고리·주제·태그, 임시저장
- [x] 네이버 클립 임시저장 (`clip.py`) — AI 활용 ON 확인 안 되면 중단,
      공개 버튼 없음, 글 링크 체크리스트
- [x] 티스토리 입력 모듈 (`tistory_editor.py`+`html_render.py`) — 새 글만,
      저장 후 에디터 재진입 없음(재저장 이미지 소실 방지), 장수는 저장 전 검증
- [x] 실행기 (`runner.py`) — run/run-day, 기본 dry-run, 중단 시 전체 멈춤,
      발행/공개 클릭은 browser_common이 코드 차원에서 차단
- [x] probe (`probe.py`) — 화면 덤프(읽기만)로 셀렉터 확정 자료 수집
- [x] 통계 대시보드 (`stats.py`+`dashboard.py`) — 한 페이지 HTML, 유입경로·
      인기 글·추이, 수집 실패 표시, 데모/가져오기/화면 수집/Search Console 골격
- [x] 쇼핑커넥트 링크 자동 배치 (`shopping.py`) — 공유 카탈로그/인라인,
      키워드 점수 매칭(안 맞으면 안 넣음), 수수료 표시 자동·강제, 최대 2개,
      네이버 링크 도구/티스토리 sponsored 링크, `shopping` 미리보기 명령
- [x] 오프라인 통합 테스트 39건 + 쇼핑 20건 (`tests/run_editor_tests.py`, 가짜 페이지)
      전체 테스트 83건 통과
- [x] GUI 로그인·드라이브 가져오기 (`drive_import.py`, 2026-12-16 밤) —
      [네이버 로그인] 버튼이 전용 크롬 프로필(exe 옆 chrome-profile)을 자동
      생성하고 그 프로필로 로그인 창을 연다 (비밀번호 안 받음, 로그인 후
      창 닫으면 상태 유지). [드라이브에서 원고 가져오기]: 동기화/내려받은
      폴더·zip·공유 링크에서 docx/md/txt+이미지+안내 문서를 패키지 형식으로
      변환 (제목·썸네일 문구·태그는 안내 문서에서 추출, 추정 항목은 경고+
      _import_report.txt). 테스트 28건 (`tests/run_drive_import_tests.py`)
- [x] Google Docs 복사·붙여넣기 모드 (`doc_paste.py`, v2.1.0, 2026-12-24) —
      Doc을 열어 전체 복사→네이버 본문 그대로 붙여넣기(본문 타이핑 없음),
      번호 소제목을 인용구(왼쪽 세로 바) 형식으로 자동 변환 시도
      (문단 서식 드롭다운 quotation→버티컬 라인 스타일, 폴백
      sectionTitle→굵게+19px→원문 유지+체크리스트), 임시저장 개수
      증가로 저장 확인. GUI 버튼+CLI `doc-paste`. 테스트 35건
      (`tests/run_doc_paste_tests.py`). 인용구 스타일 버튼 라벨과
      Doc 이미지·표 붙여넣기는 실화면 미검증 (로그에 후보 라벨·개수 기록)
- [ ] **남은 것: 노트북 첫 실행에서 실화면 셀렉터 확정** (probe 덤프 대조).
      안 맞으면 입력하지 않고 중단하는 fail-closed 설계라, 첫 실행은
      부의 캔버스 1편으로 확인하는 것을 권장 (MANUAL.md)

## 실행

```
pip install -r requirements.txt
python -m draft_program validate <원고폴더>
python -m draft_program inspect  <원고폴더>
python -m draft_program thumb    <원고폴더>   # thumb_final.png 생성
python -m draft_program plan     <원고폴더>   # 파일럿 실행 계획 (dry-run)
python -m draft_program keyword  <원고폴더>   # 업리카 판정 데이터로 제목·태그 점검
python -m draft_program shopping <원고폴더>   # 쇼핑커넥트 매칭·배치 미리보기
python -m draft_program run      <원고폴더> [--execute]  # 4곳+클립 임시저장
python -m draft_program doc-paste <Doc링크> --blog buyi-canvas [--execute]
                                             # Doc 복사·붙여넣기 임시저장 (네이버만)
python -m draft_program run-day  <날짜폴더> [--execute]  # 하루치 순차
python -m draft_program probe    <블로그> [write|clip|stats|drafts]
python -m draft_program stats    collect <블로그> | dashboard | demo | import <파일>
```

사용 설명서: `MANUAL.md`

- 램 4GB 노트북 기준: 기본 의존성은 Pillow + PyYAML, 브라우저 실행 시에만
  playwright 추가 (`requirements-browser.txt`, 브라우저 다운로드 없음).
  크롬 창 1개·탭 1개 순차 처리.
- 폰트: 윈도우 맑은 고딕 Bold 자동 사용. 다른 폰트는 `DRAFT_FONT` 환경변수로 지정
  (예: Pretendard ExtraBold 파일 경로).
- 비밀번호는 프로그램에 넣지 않는다. 사용자가 로그인해 둔 크롬 프로필을 그대로 쓴다.
