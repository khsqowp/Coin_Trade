# V25: improving the rotation on the TRAIN span (2020-01..2023-11-05 data only)

89 configurations (A 24, B 24, C 24, D 17). Base F12 at 10bp: 2020-21 +71.9% CAGR, 2022..2023-11 -4.5%; BTC hold +150.8% / -13.9%.

- A turnover, B sizing, C signal, D BTC-short leg: no survivor. More gross exposure only adds leverage.
- Six "BTC core plus rotation sleeve" mixes pass the survival rules. None is significant (raw p 0.135-0.23, Bonferroni 1.0), the gain over the base is mostly BTC exposure, and the second half was used to choose them.
- The prereg gave no tie-break for more than three survivors. Chosen after seeing the results, by position and not by performance: the middle sleeve weight 0.5 of each of the two types (F15, F16).

| 10bp | 2020-21 | 2022..2023-11 | MDD second half |
|---|---|---|---|
| ws0.5 core (F4-gated BTC half + rotation half) | +128.5% | +0.9% | -33.1% |
| ws0.5 sleeve long gate (BTC half + rotation with gated longs) | +115.8% | +8.3% | -31.0% |
| BTC hold | +150.8% | -13.9% | -66.9% |

## Independent audit of F15 and F16 (TRAIN data only)
- Reproduces exactly; truncation test passes. The core gate is lagged one day more than necessary (conservative).
- The BTC core and the BTC benchmark carry no funding: they mean a spot holding. Holding perpetuals instead would lower the core mixes from 51.7/52.7% to 43.1/42.5% full-span CAGR and BTC hold from 46.7% to 27.8% (funding assumed daily).
- One-day delay: 51.7 to 39.7% and 52.7 to 44.2%; the rotation sleeve alone 28.0 to 11.1%.
- Against the same gate with no sleeve (32.2%), the rotation adds about 19 points; gated BTC at full weight (67.0%, MDD -49.7%) beats the mix on return with a deeper drawdown.
