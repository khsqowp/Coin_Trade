# V27 RESULT: is trading cost what kills the rules on TRAIN?

Scope: TRAIN only (data to 2023-11-05). Prereg: docs/research/V27_PREREG_cost_diagnosis.md. Runner: scratchpad/strategy_bt/harness/V27_cost.py. Raw: trading_data/cache/v27_train/results.json, run.log. Validation: carry net at 10 bp matches the stored V26 totals with max abs diff 0.0.

Definitions: gross = compounded return at 0 cost (funding included). turnover_ann = mean daily sum |delta position| x 365. breakeven_bp = arithmetic sum(gross daily) / sum(turnover) x 1e4. Net = compounded at the stated one-way cost. Column L1 = lag 1 (base), L2 = lag 2 (one-day delay). Returns below are shown in percent.

Deviation: the plain rotation (ROT14_L8S8_R3) is a panel-based approximation of the F12 rule (no V12 exclusion list, universe = top 45 by 30-day median Q, fixed notional between 3-day rebalances, not drifting). Its numbers are not identical to the published V12/ROT runs.

## Reading

Cost is the binding problem for the carry grid on CHECK, but not for the rotation. On CHECK, 22 of 24 carry configs have positive gross, and 9 of them (B00, B01, B02, B04, B05, B11, B13, B15, B19) turn negative once a 10 bp one-way cost and a one-day delay are applied. Their CHECK break-even costs (lag 1) are 3 to 15 bp, so cost explains the sign flip. The drop from SELECT to CHECK in gross return is much larger than the cost effect, which points to weaker gross edge on CHECK, not only to cost. The rotation has CHECK break-even 21 bp (lag 1) and 18 bp (lag 2) at about 98 turns a year, and stays positive at 10 bp with delay (+8.4%), so trading cost does not explain its CHECK result. SELECT break-evens are large for all strategies (roughly 50 to 190 bp), so cost is not the limit there. To keep the carry configs positive on CHECK with a one-day delay, one-way all-in execution cost (fee plus slippage) must stay below each config's break-even, which is 3 to 47 bp. Binance USDT-M fees are not fetched here; as an assumption, taker is about 5 bp and maker about 2 bp per side on the base tier. At 5 bp with delay, 15 of 24 carry configs stay positive on CHECK and 9 do not, so the carry grid needs near-taker-fee all-in cost or better (mostly maker fills, no slippage) to be positive, and that is tight for the high-turnover names. The rotation needs about 18 bp all-in, which is a realistic budget for a 45-name book at taker fees plus modest slippage, so it is not the cost-limited case.

## Tables (percent; break-even in bp)

| id | half | gross 0bp (L1) | turnover/yr (x) | BE L1 | BE L2 | L1 5bp | L1 10bp | L2 5bp | L2 10bp |
|---|---|---|---|---|---|---|---|---|---|
| B00 | select | +310.0 | 313.1 | +25.7 | +26.9 | +207.6 | +130.8 | +234.5 | +150.8 |
| B00 | check | +19.9 | 294.7 | +3.6 | +5.6 | -8.6 | -30.4 | +1.3 | -22.8 |
| B01 | select | +359.2 | 62.9 | +136.9 | +94.1 | +333.5 | +309.2 | +165.9 | +150.9 |
| B01 | check | +12.6 | 59.8 | +12.2 | +3.2 | +6.6 | +0.9 | -3.5 | -8.7 |
| B02 | select | +223.6 | 89.3 | +73.2 | +67.5 | +198.1 | +174.7 | +172.6 | +151.1 |
| B02 | check | +17.3 | 84.7 | +10.8 | +10.2 | +8.4 | +0.3 | +7.4 | -0.7 |
| B03 | select | +57.1 | 15.2 | +166.9 | +125.6 | +54.9 | +52.8 | +37.9 | +36.0 |
| B03 | check | -9.1 | 14.4 | -33.5 | -40.9 | -10.3 | -11.5 | -12.0 | -13.2 |
| B04 | select | +279.3 | 260.5 | +28.7 | +31.0 | +198.7 | +135.2 | +235.4 | +164.0 |
| B04 | check | +31.7 | 260.9 | +5.9 | +4.0 | +3.6 | -18.6 | -5.6 | -25.8 |
| B05 | select | +260.6 | 56.0 | +128.2 | +98.4 | +242.6 | +225.4 | +153.1 | +140.4 |
| B05 | check | +6.2 | 53.5 | +7.1 | +2.8 | +1.1 | -3.8 | -3.1 | -7.8 |
| B06 | select | +200.5 | 74.7 | +81.5 | +75.2 | +180.6 | +162.0 | +158.1 | +141.0 |
| B06 | check | +18.9 | 73.5 | +13.2 | +10.6 | +11.1 | +3.8 | +7.3 | +0.2 |
| B07 | select | +58.9 | 13.2 | +194.6 | +166.3 | +57.0 | +55.1 | +46.5 | +44.8 |
| B07 | check | -6.8 | 12.6 | -28.1 | -33.1 | -7.8 | -8.9 | -8.9 | -9.9 |
| B08 | select | +237.0 | 104.9 | +66.3 | +63.7 | +206.1 | +178.0 | +195.6 | +168.5 |
| B08 | check | +23.9 | 96.6 | +12.9 | +13.3 | +13.3 | +3.7 | +14.0 | +4.3 |
| B09 | select | +155.3 | 53.5 | +101.2 | +70.1 | +143.1 | +131.4 | +80.8 | +72.1 |
| B09 | check | +15.5 | 53.1 | +16.3 | +13.6 | +9.9 | +4.7 | +7.0 | +1.9 |
| B10 | select | +148.9 | 56.8 | +90.7 | +80.1 | +136.2 | +124.2 | +112.0 | +101.3 |
| B10 | check | +19.1 | 55.7 | +18.2 | +16.7 | +13.2 | +7.5 | +11.6 | +6.0 |
| B11 | select | +35.3 | 14.6 | +119.8 | +94.5 | +33.5 | +31.7 | +24.7 | +23.0 |
| B11 | check | +0.1 | 14.2 | +2.7 | +0.4 | -1.2 | -2.5 | -1.8 | -3.1 |
| B12 | select | +241.0 | 87.2 | +78.9 | +73.8 | +214.8 | +190.5 | +190.7 | +168.3 |
| B12 | check | +22.8 | 81.8 | +14.3 | +10.9 | +13.8 | +5.6 | +8.3 | +0.4 |
| B13 | select | +126.2 | 45.8 | +101.3 | +73.8 | +116.9 | +108.0 | +72.6 | +65.5 |
| B13 | check | +7.7 | 45.1 | +10.1 | +5.3 | +3.4 | -0.9 | -0.7 | -4.7 |
| B14 | select | +124.1 | 47.6 | +95.1 | +78.6 | +114.5 | +105.4 | +85.9 | +77.9 |
| B14 | check | +14.2 | 46.7 | +16.3 | +13.3 | +9.4 | +4.8 | +6.7 | +2.2 |
| B15 | select | +36.5 | 12.5 | +141.8 | +121.0 | +34.9 | +33.4 | +28.6 | +27.2 |
| B15 | check | +1.8 | 12.0 | +9.8 | +6.1 | +0.7 | -0.5 | -0.2 | -1.3 |
| B16 | select | +72.3 | 54.0 | +60.2 | +65.7 | +64.0 | +56.1 | +73.3 | +65.0 |
| B16 | check | +21.9 | 49.1 | +23.5 | +16.7 | +16.5 | +11.3 | +9.6 | +4.7 |
| B17 | select | +37.3 | 31.6 | +62.9 | +44.3 | +33.4 | +29.6 | +19.6 | +16.2 |
| B17 | check | +23.5 | 29.1 | +42.2 | +31.1 | +20.3 | +17.1 | +13.5 | +10.5 |
| B18 | select | +54.5 | 33.4 | +77.8 | +71.2 | +49.9 | +45.3 | +44.0 | +39.7 |
| B18 | check | +14.0 | 31.6 | +24.4 | +20.4 | +10.7 | +7.6 | +8.2 | +5.1 |
| B19 | select | +9.4 | 13.0 | +47.3 | +38.5 | +8.1 | +6.8 | +5.8 | +4.6 |
| B19 | check | +2.6 | 12.4 | +15.4 | +8.9 | +1.4 | +0.3 | -0.1 | -1.2 |
| B20 | select | +57.5 | 46.4 | +58.3 | +45.8 | +51.0 | +44.7 | +36.2 | +30.5 |
| B20 | check | +26.4 | 39.0 | +33.9 | +30.6 | +22.0 | +17.7 | +19.1 | +14.9 |
| B21 | select | +33.9 | 26.9 | +66.8 | +43.6 | +30.6 | +27.4 | +16.5 | +13.7 |
| B21 | check | +21.5 | 23.8 | +46.5 | +47.0 | +18.9 | +16.3 | +19.2 | +16.6 |
| B22 | select | +32.9 | 28.5 | +61.1 | +49.8 | +29.5 | +26.1 | +22.1 | +18.9 |
| B22 | check | +20.6 | 25.5 | +41.3 | +37.9 | +17.8 | +15.1 | +15.9 | +13.2 |
| B23 | select | +8.7 | 11.1 | +51.0 | +38.2 | +7.6 | +6.6 | +5.0 | +3.9 |
| B23 | check | +2.6 | 10.1 | +17.1 | +14.0 | +1.6 | +0.7 | +1.0 | +0.1 |
| ROT14_L8S8_R3 | select | +302.0 | 89.3 | +94.0 | +77.4 | +270.4 | +241.2 | +182.9 | +160.6 |
| ROT14_L8S8_R3 | check | +35.3 | 97.7 | +20.9 | +18.3 | +23.7 | +13.0 | +18.6 | +8.4 |
