# V15 prereg: design C on 2020-2021, backward out-of-sample (2026-12-24, before it was run)

Design C (registry 80) was built and picked on 2022-01..2026-10. 2020-2021 took no part. A pass is weaker than a forward pass.

- Rule, universe, costs, fill and offsets exactly as the final V14-B run, with non-crypto and TRADIFI contracts excluded. BTC regime averages may use Binance spot BTCUSDT closes for warm-up. No parameter change.
- Window 2020-03-01..2021-12-31, run once.
- FORWARD_CANDIDATE only if all hold: net > 0 at 10bp, at 20bp and with a one-day delay; one-sided p < 0.05 from 1,000 non-wrapping lag shifts (as in the V12 audit); and total at 10bp above the V12 base rule over the same window. Else REJECT for the overlay.
