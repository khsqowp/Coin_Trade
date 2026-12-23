# V5 result: BTC short weekly straddle on top of holding BTC (2026-12-23)

REJECT (C2, C3, C5 fail; six weeks lost more than 15 percent in USD). 105 weekly holds, 2024-11-22..2026-11-20, real Deribit trade prints.

| | Account | BTC hold | Excess per year | Maximum drawdown |
|---|---|---|---|---|
| 20 percent haircut (the test) | 0.39x | 0.60x | -16.4% | -69% vs -50% |
| 10 percent haircut | 0.53x | 0.60x | -2.1% | -61% vs -50% |

Descriptive, after the fact: mean premium of the straddle was 4.47 percent of BTC and mean payoff 4.16 percent. The premium exists but is so thin that a haircut of about 6 percent removes it. The real half spread of at-the-money weekly options may well be narrower than 10 percent; no quotes are stored, so that is not measured, and even without any haircut the sample could not show the mean is above zero. The window overlaps the period that suggested the idea, and Deribit's public history has no option prints before 2024-11-22. Code V5_run.py, numbers trading_data/cache/v5_20261223/v5_results.json.
