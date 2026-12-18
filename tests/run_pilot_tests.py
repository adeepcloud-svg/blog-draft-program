"""파일럿 계획 테스트. 실행: python tests/run_pilot_tests.py

실제 네이버에 붙지 않는다. 계획(dry-run)이 안전한지만 검증한다:
발행 단계 없음, 계정 확인이 입력보다 먼저, 장수 계산, 대상 블로그 제한.
"""
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from draft_program.naver_pilot import dry_run
from draft_program.package import load_package
from draft_program.plan import PlanError, build_plan

ROOT = Path(__file__).parent.parent
SAMPLE = ROOT / "samples" / "buyi-canvas"
passed = 0


def check(name, cond):
    global passed
    assert cond, f"실패: {name}"
    passed += 1
    print(f"  ✓ {name}")


pkg = load_package(SAMPLE)
plan = build_plan(pkg)
kinds = plan.kinds()

check("발행 단계 없음", not any("publish" in k or k == "발행" for k in kinds))
check("임시저장 단계 있음", "save_draft" in kinds)
check("계정 확인이 제목 입력보다 먼저",
      kinds.index("check_account") < kinds.index("title"))
check("복원 팝업 확인이 에디터 입력보다 먼저",
      kinds.index("check_restore_popup") < kinds.index("title"))
check("이미지 총장수 = 대표1+본문1", plan.image_total == 2 and plan.body_image_count == 1)
check("표 1개 셀 구조 보존",
      plan.table_count == 1
      and [s for s in plan.steps if s.kind == "table"][0].payload["rows"]
      == [["구분", "내용"], ["항목", "값"]])
check("검증(다시 열기)이 임시저장 뒤",
      kinds.index("verify_reopen") > kinds.index("save_draft"))
check("태그 10개 payload",
      len([s for s in plan.steps if s.kind == "tags"][0].payload["tags"]) == 10)
check("dry_run은 브라우저 없이 계획 반환", dry_run(pkg).title == pkg.title)

# 파일럿 대상이 아닌 블로그는 거부
for other in ("wondercode", "nakchal", "body-revive"):
    try:
        build_plan(load_package(ROOT / "samples" / other))
        check(f"{other} 파일럿 거부", False)
    except PlanError:
        check(f"{other} 파일럿 거부", True)

# 검증 실패 패키지는 계획 자체를 만들지 않음
with tempfile.TemporaryDirectory() as tmp:
    dst = Path(tmp) / "pkg"
    shutil.copytree(SAMPLE, dst)
    meta = dst / "meta.yaml"
    meta.write_text(meta.read_text(encoding="utf-8").replace(
        'lines: ["2027 최저임금", "시급 10,700원", "1월 1일부터"]', "lines: []"),
        encoding="utf-8")
    # 멘트 없으면 제목에서 자동 생성해 계획까지 간다 (2026-12-18 변경)
    plan = build_plan(load_package(dst))
    check("멘트 없으면 자동 생성해 계획 진행", plan is not None)

print(f"전부 통과 ({passed}건)")
