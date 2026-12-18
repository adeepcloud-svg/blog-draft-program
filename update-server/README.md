# 자동 업데이트 서버 올리기 (한 번만 설정)

프로그램은 시작할 때와 [업데이트 확인] 버튼을 누를 때 아래 주소에서
`version.json`을 확인합니다 (기본값, draft_program/updater.py):

https://github.com/adeepcloud-svg/blog-draft-program/releases/latest/download/version.json

## 설정 방법 (GitHub Releases, 무료)
1. GitHub에 **공개** 저장소 `blog-draft-program`을 만듭니다.
2. 새 버전을 낼 때마다 Release를 만들고 두 파일을 첨부합니다.
   - `blog-draft-program.exe`
   - `version.json` (이 폴더의 파일을 버전·sha256에 맞게 수정)
3. 사용자는 압축파일을 다시 받지 않아도 됩니다. 프로그램이 새 버전을
   감지해 내려받고, 창을 닫으면 자동으로 교체·재실행합니다.
   (옛 exe는 `blog-draft-program.exe.bak`으로 남습니다.)

## version.json 형식
```json
{
  "version": "1.1.0",
  "url": "https://github.com/adeepcloud-svg/blog-draft-program/releases/download/v1.1.0/blog-draft-program.exe",
  "sha256": "<exe 파일의 sha256>",
  "notes": "표 줄바꿈 자동수정, 자동 업데이트 추가"
}
```
sha256은 빌드 후 `sha256sum dist/blog-draft-program.exe`로 구합니다.
검증에 실패하면 프로그램이 업데이트를 중단하므로 안전합니다.

다른 서버를 쓰려면 exe 옆 `blog-draft-gui-settings.json`에
`"update_url": "https://.../version.json"`을 넣으면 됩니다.
