# V8 prereg: the frozen funding-2d rule on 2023-11..2026-11 (2026-12-23, before any result on that window)

Rule. Exactly ir1_model.py (independent implementation of funding-2d): score is minus the 7-day mean funding rate, rank-residualized on 21-day volatility and quote volume, long the top third and short the bottom third, dollar and BTC-beta neutral, gross 1, new orders every second day at the next open, 6 bp per side. Same symbol list as the training panel (one symbol is not downloaded and is absent).

Why now. It is the one coin candidate that an independent implementation reproduced (+249 percent, 2020-11..2023-10) and it was never run after 2023-10. The user opened the post-2023-10 coin data for research on 2026-12-23; those prices were since loaded for other hypotheses, so a pass is a candidate only.

Data. Binance UM daily klines and funding records (U1 download). The training study used 1-minute data; here daily open and funding charged at the day's open price stand in.

Parity gates, before the new window is computed:
P1 the runner on the saved 1-minute panel with minute funding gives the reported +249.48 percent (within 0.1 point);
P2 the runner on a daily panel built from the new download over 2020-11..2023-10 has net return within 1.87..3.11 and daily-return correlation at least 0.97 with the saved series.
If either fails, stop.

New window 2023-11-01..2026-11-30, features warmed up from 2023-08, trading from 2023-11-01.
Criteria: G1 net above zero at 6 bp; G2 net above zero at 12 bp and with one extra day of delay; G3 circular-shift p below 0.05 on net return (1,000 shifts); G4 net positive in at least two of 2023-11..2024-10, 2024-11..2025-10, 2025-11..2026-11. All pass: FORWARD_CANDIDATE. Else REJECT.
Report only: maximum drawdown; BTC hold; BTC hold plus half a sleeve; the same rule on a point-in-time top 50 by 30-day quote volume.

## Amendment 2026-12-23, after the first P2 failed and before the new window was computed
The first runner gave P2 net 2.489 and correlation 0.962 (below 0.97) with 49 symbols and funding priced at the day open. The gate is unchanged. The data are made closer to the training study: all 50 symbols, and funding charged at the price of the settlement hour (hourly bars).
