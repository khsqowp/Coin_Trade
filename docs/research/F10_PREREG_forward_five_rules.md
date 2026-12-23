# F10 forward prereg: the five V9 rules together, on top of BTC (frozen 2026-12-23, evidence starts 2026-12-24)

All five rules are included, the losing one too, so nothing is selected on the V9 window. Each gets one fifth of a sleeve of total size 0.5, held on top of 1.0 BTC, daily rebalanced; funding-2d uses both schedules (F9). Costs 6 and 12 bp per side. No orders are placed; recomputed from the archive at review (2027-12-31, then yearly).
Claim: BTC plus sleeve beats BTC alone at 12 bp with no larger maximum drawdown. One year cannot establish significance.

## A1 (2026-12-23 UTC, before any forward day)
A frozen-universe symbol that Binance no longer lists and whose last bar predates 2023-11-01 (for example 1000BTTCUSDT, April 2022) is not tradable and is treated as absent, as it effectively was in V9. The record lists such symbols. Any other missing data still blocks the record.

## A2 (2026-12-23 UTC, before any forward day), replaces the date in A1
A frozen-universe symbol delisted before the forward window (absent from exchangeInfo and with no bar from 2026-12-24 on) cannot be traded in that window and is absent, whatever its delisting date (1000BTTCUSDT 2022, BTSUSDT 2025). A delisting inside the window closes the position at its last price. The record lists the absent symbols.

## A3 (2026-12-23 UTC, before any forward day)
"Cannot be traded in the window" means: the contract is not in TRADING status on Binance when the window starts (absent, SETTLING, closed). All such frozen-universe symbols (for example FTTUSDT) are absent. The list is taken once at the first write and kept. A delisting that happens inside the window is not handled by the frozen runners; the scorer then refuses and the closure rule must be added before that record continues.

## A4 (2026-12-23 UTC, before any forward day)
Some contracts now settle funding every 4 hours or less. All actual settlements are paid: they are summed into the 8-hour slot (00, 08, 16 UTC) that closes them, so the frozen runners receive the 8-hour series they expect. No settlement is dropped or invented. Slot timing can differ by a few hours.
