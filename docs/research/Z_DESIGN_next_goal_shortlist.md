# Z design: shortlist of hypotheses for a FUTURE goal (DESCRIPTIVE, DESIGN ONLY)

Status: DESCRIPTIVE and PROVISIONAL. Design note only. No pass claims, no new trial cells, no AWS, no data read. Inputs were four documents only: `D5_DATA_INVENTORY.md`, `D5_NONE.md`, `E3_APPROACHES.md`, `scratchpad/strategy_bt/harness/L1R3_Z_next.md`. Nothing dated 2026-12-01 or later was opened. Every number below is copied from those documents; anything not in them is marked unknown. G pass count 0.

## Ordering criteria

Wanted: (i) beat buy and hold (B&H) after costs in a bull, (ii) cut bear loss, (iii) trade little in sideways markets. The documents give one hard fact for (i): break-even edge versus B&H in a bull is 150.7% per year (BTC, T=1), 133.7% (ETH), 16.0% (SPY), against carry streams of 7-9%/yr (E3 section 1, 4). So no entry below has a stored path to beating B&H in a bull. The ranking is therefore by "least bad on (ii) and (iii), with data that exists and a power number that is not already a miss". Entry order is judgement, not a result.

## Shortlist

### 1. Delta-neutral funding carry as a sideways/bear sleeve, with maker fees and collateral yield (A4 structure, L about 0.56)
- Data needed: perp funding, spot and perp 1m klines, margin parameters.
- Exists today: yes (um_fundingRate, spot/um klines; D5 rows 1, 2, 5). A regime not yet consumed does not exist: the 2023-11+ holdout is closed, so a test needs forward accumulation or a new pre-registered window (E3 ranked item 1).
- N_eff / MDE: unknown. Stored sample has one high-funding regime (2020H2-2021 carries 81% of BTC funding in the trade window), so effective independent regimes is about 1 (E3). No MDE is stored for it.
- Cost hurdle: stored total cost 0.67%/yr (A4 C1); funding per unit notional 2021 30.6%, 2022 4.2%, 2023 6.2%/yr; A4 C1 net 7.42%/yr, A4 HG (2022-23) 2.00% versus a 3.0% floor. Levers on A4: maker 2 bp +0.44 pt, maker 0 bp +0.67 pt, collateral yield +0.50 pt per 1% (about 2.0% yield lifts HG to 3.0%, arithmetic only).
- Kill: forward funding stays at the 2022-23 level and net stays under the 3.0% floor after levers; collateral yield turns out zero or margin-ineligible (buying it needs approval); maker fills adverse (fill logs are not stored). It never beats B&H in a bull (7-9% vs 150%).
- Fit: sideways yes (low turnover, about 5.6 equity-units/yr implied), bear partly (market neutral), bull no.

### 2. Spot-perp basis dislocation, 60-minute reversion (L1R3 class b)
- Data needed: DEV spot bars and perp bars at fine resolution, event list by burst cluster.
- Exists today: partly. Perp side exists; full-DEV spot bars were never built (only 2026-11-01..02 for parity). Needs a DEV-only spot rebuild from archive hours with the same builder (compute only), per L1R3_Z_next.
- N_eff / MDE: iid count 560 events (|z| > 10 bp); iid MDE 12.4 bp is NOT a valid power number. Cluster N_eff is not computed (unknown). For scale only: the neighbouring L1R3 C1 result had N_eff 125 and clustered MDE 7.6 bp.
- Cost hurdle: D5 uses 4-10 bp for tick-scale trades and 10 bp round trip for perp. An iid MDE of 12.4 bp already exceeds that, and clustering can only raise it.
- Kill: cluster N_eff leads to MDE above the cost-adjusted plausible effect (not stored); events too clustered; reversion gross at or below cost. L1R3 NULL (C1 gross +0.5 bp) is the closest stored evidence and is not favourable.
- Fit: trades only on dislocation events (little in sideways), market neutral (bear loss small), no bull edge.

### 3. Regime-conditional partial hedge or trend exposure on BTC (bear-loss cut)
- Data needed: daily BTC/ETH, optionally a regime signal; a fresh window.
- Exists today: yes for DEV daily to 2023-10-31 (consumed, TRAIN used by about 376 cells in the shared denominator); a fresh window does not exist.
- N_eff / MDE: unknown for the signal. Descriptive anchors only: BTC regime shares bull 37.7%, bear 22.9%, sideways 39.4%; required edge for a partial hedge h = 0.25/0.50/0.75 is BTC sideways 1.7/3.5/5.2, BTC bull 37.6/75.3/112.9 pt/yr.
- Cost hurdle: turnover cost T x c at 6 bp: T=14 gives about 0.8%/yr, T=52 gives 3.12%/yr. Binary 90-day trend sim had turnover 14.1/yr.
- Kill: sign instability. Binary trend was +1.8 pt vs B&H on BTC but -18.1 pt on ETH (E3 3a); MDD saved is return forgone (const 0.5: CAGR 28.5 vs 49.1, MDD -48.8 vs -76.6). Dies if a fresh window shows underperformance of B&H by more than the MDD benefit is worth. Regime labels are ex-post.
- Fit: bear loss yes, sideways modest, bull cost positive (opportunity cost).

### 4. Volatility-target exposure on SPY as a drawdown reducer
- Data needed: SPY daily and a vol estimate; a fresh US window.
- Exists today: DEV 2002-07..2018-10-26 yes (consumed); post-cut US data is holdout and not read here.
- N_eff / MDE: D3 figure quoted in E3: about 17 years at 5% vol for a 3%/yr edge, so the DEV range is too short to prove a return edge (unknown for a drawdown claim).
- Cost hurdle: 5 bp/side in the sim; turnover 5.0/yr; stored result CAGR 5.7% vs B&H 8.3% (-2.6 pt), MDD -20.7% vs -55.2%.
- Kill: it is a drawdown reducer and by design gives up bull return (SPY bull rate 15.9%/yr); it fails criterion (i) by construction. Dies if the goal requires beating B&H return.
- Fit: bear yes, sideways modest, bull no.

### 5. Perp depth imbalance predicting 4h return (nearest D5 power miss; lowest-ranked)
- Data needed: um_bookDepth (top 5 levels), perp klines, 6 symbols.
- Exists today: yes for 2023-01..2026-11 by file name; DEV window used in D5 is 2023-01..2023-10 (about 300 d). Registry: 234 BLOCKED, 260 gate only.
- N_eff / MDE (D5): N_eff about 5,400; MDE 3.8 bp gross, about 13.8 bp net per flip; plausible effect 1-3 bp per 4h. Misses by about a factor of 4. Sigma assumed (1.0% for 4h), not measured.
- Cost hurdle: 10 bp round trip perp.
- Kill: measured sigma does not reverse a factor-4 miss (D5 caveat); effect under 3 bp against 13.8 bp net MDE.
- Fit: signal-driven turnover; no bull edge; included only because it is the closest miss.

## Not shortlisted (stated in the inputs)
Short-volume ratio, BVOL variance premium, SEC accruals, House PTR drift, trade-flow imbalance at 5 min, and Binance-Kraken lead-lag all fail the D5 power screen by a stated margin. Liquidation and on-chain signals are not testable (no feed on server). Session drift and funding-window variants are closed per L1R3_Z_next (clustered MDE 61 bp, about 5x cost).

## What this note does not say
- It does not claim any hypothesis passes. No hypothesis in the inputs has a stored path to beat B&H in a bull after costs.
- sigma and effect values quoted from D5 are assumed magnitudes, not DEV measurements.
- No cost, N_eff, or MDE was computed for this note; unknowns are marked unknown.
- Any real test needs a window not already consumed and a pre-registered criterion, per the shared denominator (7,263,586 as of 2026-12-16 plus later L1 cells).

## Update 2026-12-23 13:55 KST (main thread)

Hypothesis 2 (spot-perp basis dislocation) is no longer blocked: the DEV spot rebuild and the cluster N_eff were computed after this note was written, see L1R3B_NEFF.md (commit 0d5744c). Result NOT_POWERED: 563 events in K = 16 burst clusters (BNB 518, concentrated on 11-02 and 11-03), clustered MDE 73 bp against a 12 bp cost hurdle, 595 clusters would be needed. Rank 2 should be read as closed on the current DEV window, reopened only by a longer spot history or forward collection.

## Corrections 2026-12-23 (from Z_DESIGN_FACTCHECK_A.md, main thread)

1. The leverage figure L about 0.56 is carried over from E3 and is overstated; E8 gives 0.36 for the A3-style structure and A4 spot notional is about 0.497 of equity (D2). Equity returns derived from it are about 0.55 to 0.64 times the E3 figures. 2. ETH binary trend: -18.1 in the E3 text, -18.0 in the E3 table (rounding). 3. Maker lever sizes here are for both legs; fee_levers covers the perp leg only. 4. The statement that buying data needs approval comes from E3 only; the ranking is a judgement, not a result.
