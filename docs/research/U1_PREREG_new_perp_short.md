# U1 prereg: short newly listed perps against BTC, as an overlay on holding BTC (written 2026-12-23, before any result)

Question. Holding BTC plus a small short basket of newly listed perps hedged by long BTC: does it beat holding BTC after costs and funding?

Data. Binance USDT-margined perpetuals, daily bars and funding records, monthly archive to 2026-11 (delisted included, sha256 checked). December 2026 is not downloaded.

Event. First daily bar of a perp, from 2020-01-01. BTCUSDT, contracts with a name suffix, and stablecoin, index, metal, equity and commodity underlyings are excluded (list written to the result). A renamed or re-listed symbol counts once.

Trade. Short at the close of day E+k, exit at the close of day E+k+H. Stop: if a daily high reaches twice the entry price, the position is closed at the larger of that level and the day's open. A symbol whose bars end early exits at its last close. Each open position targets 5 percent of equity; total short gross is capped at 50 percent. The same notional is long BTC perp. Weights are rebalanced daily.

Costs. Alt leg 10 bp per side, BTC leg 5 bp per side, on every change of weight. Funding from the actual records on both legs, charged on position value.

Cells. Primary k=7, H=30. Sensitivity k in {1, 30} with H=30, and H=90 with k in {1, 7, 30}. Six cells; only the primary decides.

Windows. DEV 2020-01-01 to 2023-10-31. CONFIRM 2023-11-01 to 2026-11-30, computed only if DEV passes. CONFIRM prices were loaded before for momentum work (M5) and it is public knowledge that 2024-2025 listings fell hard, so a CONFIRM pass is VALIDATION_REQUIRED, never confirmed.

DEV criteria, all on the primary cell, overlay return = portfolio minus BTC hold.
D1 mean daily overlay return above zero, one-sided stationary bootstrap p below 0.05 (30-day mean block, 20,000 draws).
D2 still above zero at 30 bp per alt side.
D3 still above zero without its best calendar year.
D4 placebo: the same entry dates with random perps older than 180 days in place of the new one (500 draws); the real overlay total is above 95 percent of them. This separates a listing effect from alts lagging BTC.
D5 maximum drawdown of the combined portfolio no worse than BTC hold.
Any failure: REJECT and CONFIRM is not computed.

CONFIRM criteria: C1 mean above zero, C2 above zero at 30 bp, C3 placebo above 95 percent, C4 drawdown no worse than BTC.

Forbidden: changing the primary cell, stop, sizing, costs or universe after seeing a result.

## Amendments 2026-12-23, after code review, before any result
A1 Entry uses only the entry-day close. A missing later bar settles the position at the last close. D2 and C2 add a 10 percent loss on every such early end.
A2 Events without a non-empty pool of perps older than 180 days are dropped from both the real and the placebo side.
A3 Funding is charged on the average of opening and closing position value. On a stop day only the unfavourable funding and BTC hedge move are counted.
A4 Turnover is measured against current equity, with one netted BTC position.
A5 Renamed contracts are excluded: POL S A SKY RENDER KAIA G BEAMX LUNA2 DODOX ELIZAOS. Other renames may remain and count as new listings; non-crypto underlyings are taken from the current exchange metadata plus a fixed list.
A6 CONFIRM code refuses to run unless DEV passed.
A7 After listing the event names (no returns): DOTECO (index contract), BTTC and LUNC (redenomination or old coin) are excluded.
