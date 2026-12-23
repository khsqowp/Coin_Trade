# V6 Preregistration: Korea premium (Upbit KRW vs Binance USDT), Phase 1

Status: PHASE 1 = data collection and descriptive coverage only. No strategy return was computed and no premium-vs-price relationship was examined. Dated 2026-12-23. Any Phase 2 test must use this file's frozen parameters.

## 0. Legal finding (read first)

**The primary rule below cannot be executed lawfully by a Korean individual as specified.** Reason: it moves BTC and KRW between Upbit and Binance. Binance is reported in Korean regulatory news as an unregistered overseas exchange serving Korean users, which the FIU has acted against. The cross-border money and crypto movement is governed by the Foreign Exchange Transactions Act and the Travel Rule. This is not legal advice. Phase 2 may proceed only as a historical simulation. Live execution needs a Korean-licensed legal review first.

Verified (sources searched 2026-12-23):
- Korea Times, 2022-08-18: authorities moved to ban access to unauthorized foreign crypto exchanges.
- Reports on FIU action against 27 unregistered overseas exchanges (reported 2026-10-13, Binance and OKX named). Single secondary source, not checked against the FIU release.
- BKL legal update (Dec 2025): FIU press release on unregistered VASPs; operator liability under Art. 17(1) of the Financial Transaction Reports Act.
- FSC 2026-08-11 rules change: crypto transfers of KRW 10 million or more to an overseas VASP or personal wallet must be reported to KoFIU regardless of risk level. Confirmed from the FSC release title and search summary only.

Unverified (must be checked before any execution):
- Whether the KRW 10m reporting duty and the Travel Rule apply to individuals or only to registered VASPs.
- Travel Rule threshold: currently KRW 1 million (about USD 680-700); removal approved 2026-08-11, effective six months after promulgation. Promulgation date not found.
- Annual individual overseas remittance cap (USD 50,000 per year appears only as a 2021 bank policy).
- Whether a Korean individual may hold an account at a foreign exchange and what the amended Foreign Exchange Transactions Act says about crypto moved abroad.
- Upbit rules on KRW deposits and withdrawals to non-own-name accounts; current withdrawal limits.

## 1. Data (frozen)

| Series | Source | Coverage (UTC) |
|---|---|---|
| Upbit KRW-BTC, KRW-ETH, KRW-XRP | Upbit public candle API, daily and 60m | 2017-09-25 to 2026-11-30 |
| Upbit KRW-USDT | same | 2024-06-07 to 2026-11-30 |
| USD/KRW | Frankfurter (ECB reference rate, no key; KRW confirmed in the list) | 2017-08-01 to 2026-11-30, business days only |
| Binance BTCUSDT, ETHUSDT, XRPUSDT spot | server archive, trading_data/external/crypto/binance/spot_klines_1m, aggregated to 1h and 1d | BTC/ETH 2017-08-17 to 2026-11-19 23:59; XRP 2018-05-04 to 2026-11-19 23:59 |

Cutoff: every row at or after 2026-12-01T00:00:00Z is dropped. The Upbit "KST" timestamp is not used.

Files: trading_data/external/crypto/upbit_premium/raw/ (Upbit and FX), processed/ (Binance 1h and 1d), coverage.json, MANIFEST.sha256 (sha256 for all 16 files). Collector: scratchpad/strategy_bt/harness/V6_upbit.py.

## 2. Phase 1 coverage (descriptive)

- Upbit 60m: BTC 80,351 bars (142 missing hours inside span); ETH 80,242 (251 missing); XRP 80,226 (257 missing); USDT 21,714 (45 missing). No duplicate timestamps.
- Upbit daily: BTC 3,354 (0 missing); ETH 3,351 (3 missing); XRP 3,351 (3 missing); USDT 907 (0 missing).
- Binance 1h bars: BTC 81,037 (81,006 with full 60 minutes); ETH the same; XRP 74,833 (74,811 full). Binance ends 2026-11-19, so 2026-11-20 to 2026-11-30 has Upbit data and no Binance data.
- FX: 2,389 ECB daily rows, zero weekend rows. Intraday FX is not available from this source. Intraday premium would need forward-filled daily FX, which is a known limitation.

## 3. Primary rule (fixed before Phase 2 data look)

Notation: U_t = Upbit KRW-BTC price (60m close, KRW). B_t = Binance BTCUSDT close (USDT). X_t = USD/KRW (ECB daily, forward-filled to the hour). Premium p_t = ln(U_t / (B_t * X_t)).

Exposure: always about 1x BTC, no leverage, no short. Inventory is either all BTC on Upbit (state U) or all BTC on Binance (state B). Settlement in USDT and KRW only.

Switch rule with hysteresis:
- If state = U and p_t > +θ, sell BTC on Upbit, transfer, buy on Binance, state = B.
- If state = B and p_t < -θ, sell on Binance, transfer, buy on Upbit, state = U.
- Otherwise keep the state.

Threshold θ is set from stated economic costs only, not from data:
- Assumed one-way switch cost C = Upbit fee 0.05% + Binance fee 0.10% + spreads 0.04% + FX conversion 0.20% + transfer fee 0.02% = 0.41%.
- θ = 2 × C = 0.82%, rounded and frozen at 0.8%.
- Every fee, spread, transfer and FX value above is an assumption. Verifying them is part of the Phase 2 prerequisites. No parameter may be tuned on Phase 2 results.

Execution timing: decisions at the close of the 60m bar; trades at the next bar's open, with a 60-minute transfer delay simulated.

## 4. Benchmarks

- B1: buy-and-hold BTC on Upbit in KRW, from the first common date.
- B2: buy-and-hold BTC on Binance in USDT.
- Both carry the same entry cost and no switch cost.

## 5. Pass criteria (Phase 2 only)

- Holdout: 2025-01-01 to 2026-11-19, the period where both venues have data. Development data before that may only be used to check the code.
- Stationary block bootstrap of daily net excess return vs B1, block length 30 days, 10,000 resamples, seed 20261223.
- Pass only if all hold:
  1. Lower 95% bound of annualized net excess return > 0.
  2. Net of every cost in section 3, with a 1.5x cost stress also positive at the point estimate.
  3. Number of switches in the holdout is at least 10, to rule out a single lucky move.
  4. Missing-data share in the holdout below 2%.
  5. The legal section 0 is resolved, or the result is reported as "simulated only, not executable".

## 6. Rejection conditions

Any one rejects the rule:
- Lower bound at or below zero.
- Excess return positive only before costs, or only at the base-case cost and not at 1.5x.
- Result depends on a θ other than the frozen 0.8%.
- Holdout or any segment is used to change a parameter after this file is committed.
- Binance gap (2026-11-20 to 2026-11-30) is filled from another source without a new preregistration.

## 7. Open risks

- Legal: section 0. Primary rule is not executable by an individual as specified.
- Cost assumptions are unverified. A 0.2% FX spread is an assumption.
- FX is daily ECB reference, not an executable quote; intraday premium is approximate.
- Binance archive ends 2026-11-19; Upbit runs to 2026-11-30. The overlap is shorter than the Upbit history.
- Upbit KRW-USDT starts in 2024, so any USDT-premium check covers only about 2.5 years.
- No Phase 2 results exist yet, so no statistical claim is made.
