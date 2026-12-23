# V10 and V11 results (2026-12-23)

## V10: four more frozen rules on 2023-11..2026-11

| Rule | Window result | BTC hold | p (bound 0.0056) | Verdict |
|---|---|---|---|---|
| D1 donchian70 hysteresis (kill test, A1) | CAGR +68.3%, MDD 24.4% | CAGR +18.4%, MDD 53.0% | not computed | FORWARD_ONLY, then REJECT by V11 |
| D2 dual thrust long-short (kill test, A1) | CAGR +17.3%, MDD 39.5% | CAGR +19.2% | 0.128 | REJECT |
| D3 NEWI-38 (I38-01) | total +50.9%, MDD 35.3% | total +73.3% | 0.251 | REJECT |
| D4 drawdown-2d (both offsets) | total +18.2% at 6bp, -2.3% at 12bp | total +72.0% | 0.044 | REJECT |

- D1 audit (independent implementation): arithmetic reproduces, no look-ahead or leverage. About 80% of pre-cost profit is from three coins; without them CAGR 29.3%. Per year against BTC: +34/+103, +269/+56, +0.4/-46 percent.
- D2: the first agent used a stricter parity tolerance than the prereg; the preregistered 25% gate passes (18.81x against 21.05x). 304 funding settlements have no archive rate and count as zero.
- D3, D4 not independently audited. D3 uses 8 coins listed today.

## V11: donchian70 on a point-in-time universe (V11_PREREG)

| 2023-11..2026-11 | fixed 45 (alive today) | point-in-time top 45, delisted included |
|---|---|---|
| CAGR | +68.3% | -12.1% (-15.6% at twice the cost) |
| MDD | 24.4% | 57.0% |
| Sharpe | 1.46 | -0.11 |

Verdict REJECT. The D1 result depends on a coin list chosen after the fact. The gap mixes survivorship with a different mix of coins; the split is being audited. Round 1-16 long-only studies use the same fixed list, so their figures are suspect; only donchian70 has been tested here (V13 tests the champion).

## V11 audit (independent) and correction
- The REJECT reproduces (CAGR -12.1%, 131 trades). No bug found: archive and API closes agree, no look-ahead, excluded list holds no crypto.
- Correction: the fixed-list figure is overstated. One of the 45 coins has no funding file in the archive, so 518 settlements were charged as zero. On the 44 coins with complete data the fixed list gives CAGR +59.7%, not +68.3%.
- Gap split on 2023-11..2026-11: fixed 44 +59.7%; point-in-time among coins still trading at the end -5.1%; full point-in-time -12.1%. So about 90% of the gap comes from which coins were on the list and about 10% (7 points) from delisted coins. The first part mixes the hindsight list with monthly turnover of the universe; separating them would need another run.

## V13: volume-surge champion on a point-in-time universe (V13_PREREG)
| 2023-11..2026-11 | fixed 45 | point-in-time | BTC hold |
|---|---|---|---|
| CAGR | +38.0% | -8.5% (-10.5% at twice the cost) | +18.4% |
| MDD | 54.8% | 88.2% | |

Verdict REJECT. Parity passed on the fixed list (CAGR 62.6 against 62.4). Not independently audited.

## V13 audit
No bug found; -8.5% reproduces with independent data and universe loading (same portfolio engine). Fixed-45 members alone on the point-in-time run +24.6%, other coins alone -5.9%.
