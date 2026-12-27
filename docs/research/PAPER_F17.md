# F17 paper signal: how to run weekly

Rule: `F17_PREREG_forward_taker.md` (frozen), config C_W28_K10_s+ from V42. Tool: `scratchpad/strategy_bt/harness/paper_f17.py`
(imports the scorer `forward_score_taker.py`; does not reimplement the signal, universe or calendar). Ledger: `docs/research/paper/F17_ledger.jsonl`.
Manual only: no orders, no API keys, no cron, no service. Public Binance endpoints, generic User-Agent, stops on 403/429.

## Timing rule (why the entry is not written on the day it is picked)

- Rebalance dates are every 7 days from 2020-03-01 (Sundays in 2026). For rebalance date R, the signal uses the completed day R
  (28-day mean aggressive-buy share, PIT top 45), and the fill is the open of R+1 (00:00 UTC).
- `--write` works only from R+1 00:00 UTC until R+1 12:00 UTC (the write lag is recorded). Before R+1 00:00 the day is not complete.
- Each run refuses a second entry for R, a back-dated R, a late write, uncommitted harness code, or a fetch that is not clean.

## Weekly steps (Monday, after 00:00 UTC, before 12:00 UTC)

```
ssh linuxserver
cd /home/noroot/CODE/Coin_Trade
git add -- scratchpad/strategy_bt/harness/paper_f17.py docs/research/PAPER_F17.md && git commit -m "research: F17 paper tool" -- scratchpad/strategy_bt/harness/paper_f17.py docs/research/PAPER_F17.md   # only if changed
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONIOENCODING=utf-8
/home/noroot/bin/safe_run --mem 2G .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/paper_f17.py --write
git add -- docs/research/paper/F17_ledger.jsonl && git commit -m "research: F17 paper entry R=YYYY-MM-DD" -- docs/research/paper/F17_ledger.jsonl
/home/noroot/bin/safe_run --mem 2G .venv/bin/python -X utf8 scratchpad/strategy_bt/harness/paper_f17.py --show
```

Other modes: `--selftest` (TRAIN only, scorer picks vs as-of picks on two historical dates; must print PASS),
`--constraints` (public min notional, funding, status, depth for the latest entry's 20 names),
`--pit-snapshot` (same for the PIT top 45 on the last completed day; no signal).

The ledger line stores: R, fill date, written UTC and lag, the fetch manifest time and through-day, universe size, the 10 long and
10 short names with weight (+0.05 / -0.05), 28-day share and 30-day median quote volume, last bar date, git HEAD, harness file hashes,
and the sha256 of the previous line. The git commit of the ledger line is the timestamp evidence.

## Status

- Self-test on TRAIN: PASS (2021-06-06 and 2023-03-05, 20 of 20 names equal to the scorer's own run).
- Current week, R = 2026-12-27: not written yet. Day 2026-12-27 closes at 2026-12-28 00:00 UTC, so the run must be on 2026-12-28 UTC.
- Forward store fetched through 2026-12-26 (the scorer's own fetch). No performance computed for December 2026 or later.

## Fetch exception (decision for the user)

The scorer refuses any fetch error. Binance returns HTTP 400 for GAIBUSDT (status PENDING_TRADING, no bars). `--write` accepts
errors only for symbols that exchangeInfo reports as not TRADING, and records them as `fetch_errors_nontrading`. Errors on a
trading or unlisted symbol still refuse. Reject this exception if the protocol must stay literal.

## Practical constraints (public data, PIT top 45 on 2026-12-26; the 20 picks are checked by `--constraints` at write time)

- All 45 names: status TRADING, PERPETUAL. Delisting is handled by the scorer: exit at the last close with cost.
- Min notional (exchangeInfo): 5 USDT for most names, 20 for BCH, ETH, LINK, LTC, 50 for BTC. Per leg at 0.5 gross: 500 USD at a 10k account and 5000 USD at 100k (each name 0.05 of capital). The notional filter is not binding, but lot step and quantity rounding are not checked.
- Funding: intervals of 8h, 4h or 1h. Last 21 prints (about 7 days) sum to -1.2% (BTW) to +0.45% (POWER) and -0.68% (OU). Funding is charged by the scorer.
- Liquidity (USD bid or ask depth within 20 bp of mark, smaller side): most large names above 100k. Thin names: SKYAI 154, OU 5.3k, MMT 8.9k, 1000PEPE/POWER/FIGHT/PIEVERSE 7.7k to 7.9k, EVAA 12.7k, INIT 9.2k. A 500 USD leg is 1 to 324 percent of that depth, and at 100k most mid caps exceed 20 bp depth. Expect slippage above the 10 and 20 bp fee assumptions for thin names.
- Taker fee assumptions in the rule: 10 bp and 20 bp one way.
