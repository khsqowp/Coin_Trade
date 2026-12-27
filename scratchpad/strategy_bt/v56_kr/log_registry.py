import sys
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade")
from scripts.research.registry import log_experiment
rid = log_experiment(
    track="stock", phase="V56",
    title="KR survivorship-aware daily panel check (adjusted returns from exchange change column)",
    method="data audit only, no strategy run; split/limit checks, coverage counts",
    scope="KRX current + delisted daily, TRAIN <= 2018-10-26",
    headline_metric="change column is unadjusted (max diff 0.0); 63 listed names missing (69% cap); 2156 of 2853 delistings without prices",
    verdict="BLOCKED",
    bar="usable adjusted panel with delisting coverage",
    artifacts=["scratchpad/strategy_bt/v56_kr/check_splits.py", "scratchpad/strategy_bt/v56_kr/inspect_events2.py", "scratchpad/strategy_bt/v56_kr/inspect_delist.py"],
    doc_ref="docs/research/V56_KR_PANEL_CHECK.md",
    note="V32 blockers stand; no prereg written",
)
print("registry id", rid)
