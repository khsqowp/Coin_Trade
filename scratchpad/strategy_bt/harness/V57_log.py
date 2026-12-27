import sys
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade")
from scripts.research.registry import log_experiment
rid = log_experiment(
    track="stock", phase="V57", ts="2026-12-27",
    title="V57 US ETF vol-managed exposure (leverage with financing) and trend risk budget vs SPY, TRAIN only",
    method="prereg docs/research/V57_PREREG_us_volmanaged_leverage.md: 20 SPY vol-target cells (N, tv, Lmax) + 4 SPY/TLT trend risk-budget cells + past-only yearly WF; base/stress costs, 1-day fill, RF financing",
    scope="US ETF TRAIN 2002-07-30..2018-10-26; SPY, TLT; SSO real-2x descriptive",
    headline_metric="best cell CAGR 12.05% vs SPY 8.69%, MDD -44.5% vs -55.3%, block-bootstrap Holm 0.33 (fails P3); WF OOS CAGR 7.49% vs 7.88%; 0/24 cells pass P1-P5",
    verdict="REJECT",
    bar="P1 CAGR>SPY both halves; P2 MDD and bear DD smaller; P3 bootstrap Holm<=0.05; P4 stress>SPY; P5 turnover limits; P6 WF path",
    artifacts=["scratchpad/strategy_bt/harness/V57_runner.py", "trading_data/v57_us_volmanaged/V57_results.json"],
    doc_ref="docs/research/V57_RESULT.md",
)
print("registry id", rid)
