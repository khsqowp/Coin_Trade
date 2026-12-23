# F4 forward prereg: BTC/cash by four daily signals (frozen 2026-12-23, evidence starts 2026-12-24)

Rule. Daily BTCUSDT spot closes (Binance). Four signals at each close: close above the 50, 100 and 200 day simple average, and close above the close 30 days earlier. Weight in BTC = share of signals on, rest cash at 0 percent. The weight from the close of day t applies to the return from the close of t+1 to t+2. Cost 20 bp per unit of weight traded. No leverage, no short, no orders are placed by this research.

Evidence window starts 2026-12-24. Nothing before that date counts. The rule is deterministic from public daily closes, so no logger is needed: the record is recomputed from the archive at review time with XS6_gate4.py's formulas.
Review 2027-12-31 and then yearly. Claim tested: a smaller maximum drawdown than BTC (at least 15 points) in any review period where BTC's own drawdown exceeds 40 percent, without giving up more than 25 percent of BTC's final value in the others. It is a drawdown reducer. It is not claimed to raise return.

What is known and why it is weak (all on consumed data, chosen after seeing M5): 2018-03 to 2026-11 13.5x against 5.2x for BTC, drawdown -50 against -77 percent; bootstrap p 0.20 for growth above BTC, so not distinguishable from chance; it trailed BTC in 2019, 2020, 2023 and 2024. A five-gate 4-hour version of the same idea gave 1.58x against 1.72x on 2023-11..2026-11, so the number depends on details. The defensive trend family was already rejected in rows 332-346.
