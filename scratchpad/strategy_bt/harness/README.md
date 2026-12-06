# harness (exploratory triage)
- hx_us.py: US ETF engine (reuses frozen lane_t_us_etf.py). Add a Plugin in plugins_us.py (axes + causal weights fn), run: 
  TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data .venv/bin/python -B scratchpad/strategy_bt/harness/hx_us.py --out $TRADING_DATA_DIR/<new>.json [--only NAME]
- report_us.py <json>: leaderboard + FLAG (beats SPY net, MDD<=0.8*SPY, 2x-cost & delay >0, bear years >=0).
- test_hx_us.py: causality + weight-sum test for every plugin (must pass before running).
- Rules: every cell counts in the denominator (JSON cells_counted_in_denominator); results are TRAIN triage only, never G.
  FLAG cells need the full protocol (prereg, review, freeze, one TRAIN) before any claim. Do not edit frozen runners; import them.
