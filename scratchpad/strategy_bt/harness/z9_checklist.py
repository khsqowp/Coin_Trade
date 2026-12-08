"""Regenerate Z5's inventory with Z9 receipts without editing the Z5 lane."""
from dataclasses import replace
import argparse
import json
import os
import re

import z5_dev_checklist as z5
from research_paths import require_trading_data_dir, require_within_repository, require_within_trading_data
from z3_cli import with_binding

TESTS = {
    1: ("z9_regression_test", "z9_boundary_test"),
    2: ("z9_rm1b_test",),
    4: ("z9_accounting_test",),
    5: ("z9_walk_test",),
}
NOTES = {
    1: "FX8/Y4 대체 시험 및 H6/H7/X1/X2 안전 범위 재실행",
    2: "RM1B 보관 점수와 hx_nav 필드 전체 일치",
    3: "RM2 코인 4·미국 3셀 TRAIN 진단, 통계 통과 0",
    4: "Y5 잠긴 보유분 주문 정책 차이 분리, 실자료 완전 일치 미검증",
    5: "BA3 코인·미국 각 50셀 NAV 검증, 실제 외부 폴드 미선택",
}


def test_row(root, name):
    log = require_within_trading_data(root / f"{name}.log").read_text()
    ran = re.search(r"^Ran (\d+) tests?", log, re.MULTILINE)
    if not ran or not re.search(r"^OK$", log, re.MULTILINE):
        raise ValueError(f"no passing test receipt for {name}")
    return dict(module=name, ran=int(ran[1]), status="통과", note="Z9")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", type=int, choices=range(1, 6))
    args = parser.parse_args()
    data = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    root = require_within_trading_data(data / "cache/z9_development_20261208")
    receipt = require_within_trading_data(data / "cache/z5_regression_20261208/receipt.json")
    rows = json.loads(receipt.read_text())
    for row in rows:
        if row["module"] in {"FX8_test", "y4_test"} and row.get("failed") == 2:
            row.update(status="부분", ran=row["ran"] - 2, failed=0,
                       note="Z5 기존 통과분. 실패 2건은 z9_regression_test에서 대체 검증")
        if row["module"] in {"h6_test", "h7_test", "x1_test", "x2_test"}:
            row.update(status="부분", note="z9_boundary_test에서 안전 범위 재검증. H7 3건 제외")
    for phase, tests in TESTS.items():
        if phase <= args.phase:
            rows.extend(test_row(root, name) for name in tests)
    items = list(z5.ITEMS)
    if args.phase >= 2:
        items[2] = replace(items[2], files=items[2].files + ("z9_rm1b_test.py",),
                           suites=("z9_rm1b_test",))
    if args.phase >= 3:
        items[4] = replace(items[4], limit=NOTES[3] + " · 실자료 확증 미실행",
                           files=items[4].files + ("z9_funnel.py",))
    if args.phase >= 4:
        items[11] = replace(items[11], limit=NOTES[4],
                            files=items[11].files + ("z9_accounting_test.py",))
    if args.phase >= 5:
        items[12] = replace(items[12], limit=NOTES[5] + " · 원본 CLI·샤드 통합 미검증",
                            files=items[12].files + ("z9_walk.py", "z9_registered.py"))
    render = with_binding(z5.render, ITEMS=items)
    body = render(z5.HERE, rows).replace("# Z5 개발 점검표", "# Z9 갱신 · Z5 개발 점검표", 1)
    body += "\n## Z9 추가 확인\n\n" + "\n".join(
        f"- {note}" for phase, note in NOTES.items() if phase <= args.phase) + "\n"
    out = require_within_repository(z5.HERE / "z9_checklist_20261208.md")
    out.write_text(body)


if __name__ == "__main__":
    main()
