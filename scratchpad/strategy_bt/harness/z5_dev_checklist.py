"""Generate the Z5 development inventory from local artifacts and regression receipts."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import require_trading_data_dir, require_within_repository, require_within_trading_data

STATUS_FILE = "Z5_DEV_STATUS_20261208.md"
PEERS = ("Z2", "Z4", "Z6")
PEER_REPORT = "REPORT_{}_20261208.md"


@dataclass(frozen=True)
class Item:
    phase: str
    label: str
    files: tuple[str, ...] = ()
    suites: tuple[str, ...] = ()
    limit: str = ""
    blocker: str = ""
    peer: str = ""


ITEMS = (
    Item("P0", "모듈 계약·TrialLedger",
         ("rm0_contract.py", "rm0_test.py", "RM0_CONTRACT_20261207.md", "REPORT_RM0_20261207.md"),
         ("rm0_test",)),
    Item("P1", "공통 회계·원자 모듈",
         ("k1_kernel.py", "k1_parity.py", "k2_executor.py", "k2_test.py",
          "REPORT_K1_20261207.md", "REPORT_K2_20261207.md"), ("k2_test",)),
    Item("P1", "벤치마크·체제 재채점",
         ("rm1_benchmark.py", "rm1b_nav.py", "rm1b_test.py", "REPORT_RM1B_20261207.md"), ("rm1b_test",)),
    Item("P1", "한국 총수익 기준", ("REPORT_RM1B_20261207.md",),
         blocker="데이터 · KOSPI200 총수익 TRAIN 경로 부족"),
    Item("P2", "통계 확증 퍼널", ("rm2_funnel.py", "rm2_null.py", "rm2_smoke.py", "REPORT_RM2_20261207.md"),
         limit="합성 시험만 보고됨. 실자료 확증 확인 안 됨"),
    Item("P2", "K3 통합·미국 및 코인 TRAIN 전수 재검증",
         ("k3_evaluate.py", "k3_integration_test.py", "REPORT_K3_20261207.md",
          "z1_run.py", "z1_test.py", "REPORT_Z1_20261208.md"), ("k3_integration_test", "z1_test")),
    Item("P3", "탐색·민감도·레지스트리",
         ("s1_search.py", "s1_test.py", "rm3_registry.py", "rm3_test.py",
          "REPORT_S1_20261207.md", "REPORT_RM3_20261207.md"), ("s1_test", "rm3_test")),
    Item("P3", "지식 저장소·백필", ("y2_store.py", "y2_test.py", "REPORT_Y2_20261208.md"), ("y2_test",)),
    Item("P3", "분모·체제·재조합 통합",
         ("z2_backfill_y3.py", "z2_enrich_ingest.py", "z2_ledger_report.py", "z2_test.py",
          PEER_REPORT.format("Z2"), "z7_backfill_z1.py", "z7_test.py", PEER_REPORT.format("Z7")),
         ("z2_test", "z7_test"), limit="Z7 신규 446셀의 체제별 근거 미평가", peer="Z2"),
    Item("P3", "샤드·재개·조건부 축", ("y3_batch.py", "y3_axes.py", "y3_test.py", "REPORT_Y3_20261208.md"), ("y3_test",)),
    Item("P3", "예산 제한 탐색·고원 감사",
         ("z4_search_policy.py", "z4_test.py", PEER_REPORT.format("Z4")), ("z4_test",), peer="Z4"),
    Item("P4", "사이징·타임프레임·체제 슬리브",
         ("rm4_position.py", "REPORT_RM4_20261207.md", "y5_sizing.py", "y5_timeframe.py",
          "y5_test.py", "REPORT_Y5_20261208.md"), ("y5_test",), limit="Y5 실데이터 회계 패리티 차이 잔존"),
    Item("P4", "레거시 회계 라우팅",
         ("y1_route.py", "y1_test.py", "y1_MIGRATION.md", "REPORT_Y1_20261208.md",
          "z3_cli.py", "z3_test.py", "REPORT_Z3_20261208.md"),
         ("y1_test", "z3_test"), limit="Z3의 등록 BA3 플러그인·워크포워드 및 실데이터 패리티 미검증"),
    Item("P4", "코인 단기 봉 데이터 경로",
         ("z6_archive.py", "z6_bars.py", "z6_test.py", PEER_REPORT.format("Z6")), ("z6_test",), peer="Z6"),
    Item("P4", "Z5 제안서·자동 점검",
         ("Z5_AWS_PROPOSAL_20261208.md", "z5_dev_checklist.py", "z5_regression.py", "z5_test.py"), ("z5_test",)),
    Item("P4", "AWS 실행 연결",
         limit="K3 운반 + BA1 후보 평가 + Parquet 전용 원장 + 공유 비용 차단의 통합 증거 없음"),
    Item("P4", "AWS 운영 준비·사용자 승인",
         ("y4_signer.py", "y4_ami_manifest.py", "y4_setup_aws.py", "y4_test.py", "REPORT_Y4_20261208.md"),
         blocker="사용자 결정 · 키/AMI/리전/예산/명시 승인 및 인프라 검증"),
)


def artifact(path):
    return path.is_file() and not path.is_symlink() and path.stat().st_size > 0


def peer_done(root, lane):
    report = root / PEER_REPORT.format(lane)
    if not artifact(report):
        return False
    return report.read_text().rstrip().endswith("\nLANE_DONE " + lane)


def classify(item, root, regression):
    missing = [name for name in item.files if not artifact(root / name)]
    notes = ["누락 " + ", ".join(missing)] if missing else []
    if item.peer and not peer_done(root, item.peer):
        return "PENDING", ["완료 표식 대기", *notes]
    if item.blocker:
        return "차단", [item.blocker, *notes]
    if not item.files or len(missing) == len(item.files):
        return "미완", [*notes, item.limit] if item.limit else notes
    if item.limit:
        notes.append(item.limit)
    for suite in item.suites:
        evidence = regression.get(suite, {})
        if evidence.get("status") != "통과" or not evidence.get("ran"):
            notes.append(f"{suite} {evidence.get('status', '미실행')}")
    return ("부분", notes) if notes else ("완료", [])


def table_cell(value):
    return str(value).replace("|", "&#124;").replace("\n", " ")


def render(root, rows):
    rows = [check_receipt(root, row) for row in rows]
    regression = {row["module"]: row for row in rows}
    assessed = [(item, *classify(item, root, regression)) for item in ITEMS]
    counts = Counter(status for _, status, _ in assessed)
    total = len(assessed)
    done = counts["완료"]
    lines = [
        "# Z5 개발 점검표 · 2026-12-08",
        "",
        f"**개발 완료 {done}/{total} ({done/total:.1%}). AWS 실행 준비 안 됨.**",
        "",
        "완료율은 동일 가중 점검 항목의 완료 비율이다. 부분·미완·차단·PENDING 모두 분모에 포함한다.",
        "기존 레인 지시의 P0 계약, P1 회계, P2 통합을 따랐다. P3 탐색·저장소와 P4 확장·운영은 Z5 통합 분류다.",
        "완료 표시는 나열한 산출물과 유효한 로컬 회귀 범위에 적용된다.",
        "",
        " · ".join(f"{name} {counts[name]}" for name in ("완료", "부분", "미완", "차단", "PENDING")),
        "",
        "| 단계 | 항목 | 상태 | 근거 파일 | 남은 검증 |",
        "|---|---|---|---|---|",
    ]
    for item, status, notes in assessed:
        files = ", ".join(f"[{name}]({name})" if artifact(root / name) else name for name in item.files)
        lines.append(f"| {item.phase} | {item.label} | {status} | {files or '—'} | {table_cell(', '.join(notes) or '—')} |")
    suite_counts = Counter(row["status"] for row in rows)
    lines.extend((
        "", "## 전체 회귀", "",
        f"{len(rows)}개 모듈, 총 {sum(row['ran'] for row in rows)}개 unittest 실행. "
        + " · ".join(f"{name} {suite_counts[name]}" for name in ("통과", "부분", "실패", "차단", "PENDING", "미수집"))
        + ". 어댑터는 하위 시험 묶음당 unittest 1개로 집계한다.",
        "",
        "| 모듈 | 상태 | 실행 | 통과 | 실패·오류 | 건너뜀 | 범위·사유 |",
        "|---|---|---:|---:|---:|---:|---|",
    ))
    for row in rows:
        path = row["module"] + ".py"
        ran, failed, skipped = (row["ran"], row.get("failed", 0), row.get("skipped", 0))
        passed = max(0, ran - failed - skipped)
        if row["status"] == "실패" and not failed:
            passed = "—"
        lines.append(f"| [{path}]({path}) | {row['status']} | {ran} | {passed} | {failed} | {skipped} | {table_cell(row['note'] or '—')} |")
    if not rows:
        lines.append("| 회귀 영수증 없음 | 미실행 | 0 | 0 | 0 | 0 | 로컬 회귀 실행 필요 |")
    lines.append("")
    return "\n".join(lines)


def check_receipt(root, row):
    digest = row.get("test_sha256")
    module = row["module"]
    if not isinstance(module, str) or not module.isidentifier():
        raise ValueError("invalid module name in regression receipt")
    source = root / (module + ".py")
    if digest and (not artifact(source) or sha256(source.read_bytes()).hexdigest() != digest):
        return dict(row, status="PENDING", ran=0, failed=0, skipped=0, note="시험 소스 변경 후 재실행 필요")
    return row


def main():
    data = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    receipt = require_within_trading_data(data / "cache/z5_regression_20261208/receipt.json")
    out = require_within_repository(HERE / STATUS_FILE)
    rows = json.loads(receipt.read_text()) if artifact(receipt) else []
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=HERE, prefix=".z5_status_", delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(render(HERE, rows))
            stream.close()
            pending.replace(out)
        finally:
            pending.unlink(missing_ok=True)
    print(out)


if __name__ == "__main__":
    main()
