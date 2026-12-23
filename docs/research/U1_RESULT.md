# U1 result: short new perps against BTC, on top of holding BTC (2026-12-23)

REJECT. DEV passed all six criteria; CONFIRM failed two of four (placebo and drawdown). Not to be traded.

| primary cell k=7, H=30, after costs and funding | DEV 2020-01..2023-10 | CONFIRM 2023-11..2026-11 |
|---|---|---|
| Portfolio vs BTC hold | 11.30x vs 4.81x | 2.59x vs 1.72x |
| Mean overlay per year (30 bp alt side plus 10 percent early-end loss) | +22.9% (+20.6%) | +18.2% (+14.2%) |
| Maximum drawdown, portfolio vs BTC | -75% vs -77% | -73% vs -53% |
| Bootstrap p, overlay above zero | 0.032 | 0.17 |
| Share of placebo draws (old perps) below the real overlay | 100% | 88.6% (needs 95%) |
| Events | 195 trades of 224 | 443 of 443 |

Reading. New perps lagged BTC in both windows and the portfolio ended above BTC in both. In 2023-11 onward, shorting old perps did almost as well (placebo median +0.19 log against +0.41 real), so most of the gain is alts lagging BTC and not something special about new listings. The overlay adds its own risk: from July 2025 to June 2026 it lost 52 points while BTC fell 51 percent, giving a portfolio drawdown of 73 percent. All six cells were positive in CONFIRM, H=30 cells near k=7 strongest; no cell is picked from this.

Separate per-event check on DEV (U1_check_dev.py): BTC minus coin plus funding minus 0.3 percent, 30 days from day 7: mean +11.6 percent, median +15.8, positive in 70 to 78 percent of events each year, +8.4 without the best ten. Events overlap, so no t-statistic is quoted as evidence.

Limits. CONFIRM prices had been loaded for M5 and the 2024-2025 listing slump is public knowledge. Renamed contracts may remain. Funding is approximated from daily closes. A plain daily-bar stop cannot show intraday squeezes and margin calls. No rule was tuned after DEV.
