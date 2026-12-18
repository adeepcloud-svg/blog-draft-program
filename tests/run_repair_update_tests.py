"""표 줄바꿈 자동수정 + 자동 업데이트 테스트."""
import hashlib, json, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.markdown_parse import parse_post, parse_post_detailed
from draft_program import updater

passed = 0
def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1; print(f"✓ {name}")

# 사용자 실제 오류 모양: 셀 줄바꿈으로 행 쪼개짐 + 셀 부족
t = ("| 구분 | 청년도약계좌 | 청년미래적금 |\n|---|---|---|\n"
     "| 일반형 소득요건 | 총급여 7,500만 원 이하 +\n"
     "건강보험료 기준 충족 | 총급여 6,000만 원 이하 |\n"
     "| 정부기여금 | 소득구간별 6.0%·4.6%·3.7%·3.0% |\n")
b, w, r = parse_post_detailed(t)
check("줄바꿈 행 복원", b[0].rows[1] == ["일반형 소득요건",
      "총급여 7,500만 원 이하 + 건강보험료 기준 충족", "총급여 6,000만 원 이하"])
check("셀 부족 행 채움", b[0].rows[2][2] == "—" and len(b[0].rows[2]) == 3)
check("경고 없음(중단 안 함)", w == [])
check("자동수정 내역 있음", len(r) >= 2)

b, w = parse_post("| a | b |\n|---|---|\n| 1<br>2 | x \\| y |\n| 3 | 4 | 5 |\n")
check("<br>·이스케이프 파이프", b[0].rows[1] == ["1 2", "x | y"])
check("셀 초과 합침", b[0].rows[2] == ["3", "4 / 5"])

# 표 뒤 문단이 표에 먹히지 않음
b, w = parse_post("| a |\n|---|\n| 1 |\n\n## 소제목\n\n문단.\n")
check("표 뒤 블록 분리", [x.kind for x in b] == ["table", "heading", "subtitle"])

# 업데이트: 버전 비교
check("버전 비교", updater.is_newer("1.2.0", "1.1.0")
      and not updater.is_newer("1.1.0", "1.1.0")
      and updater.is_newer("v2.0", "1.9.9"))

# 로컬 서버로 manifest 확인 + 다운로드 검증
payload = b"FAKE-EXE" * 1000
manifest = {"version": "9.9.9", "url": "", "sha256": hashlib.sha256(payload).hexdigest(),
            "notes": "테스트"}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/version.json":
            body = json.dumps(manifest).encode()
        elif self.path == "/app.exe":
            body = payload
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H)
port = srv.server_address[1]
manifest["url"] = f"http://127.0.0.1:{port}/app.exe"
threading.Thread(target=srv.serve_forever, daemon=True).start()
import os, tempfile
os.environ["BLOG_DRAFT_UPDATE_URL"] = f"http://127.0.0.1:{port}/version.json"
m = updater.check_update()
check("새 버전 감지", m and m["version"] == "9.9.9")
with tempfile.TemporaryDirectory() as td:
    dest = updater.download_and_verify(m, Path(td))
    check("다운로드+sha256 검증", dest.read_bytes() == payload)
    bad = dict(m, sha256="0" * 64)
    try:
        updater.download_and_verify(bad, Path(td)); check("sha 불일치 중단", False)
    except ValueError:
        check("sha 불일치 중단", True)
srv.shutdown()
print(f"전부 통과 ({passed}건)")
