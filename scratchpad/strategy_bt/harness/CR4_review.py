"""Read completed CR4 results and summarize matched comparisons."""
import json

import numpy as np
import pandas as pd

from CR4_diagnostics import performance
from CR4_inputs import load_panel
from CR4_run import OUT
from ir1_data import DAYS, data_path, write_new


def beta_diagnostics(panel, btc, ret):
    """Contemporaneous return regression; the small-alt proxy uses lagged ADV."""
    price = pd.DataFrame(panel["close"]).ffill(limit=1)
    market = price.pct_change(fill_method=None)
    liquidity = pd.DataFrame(panel["volume"]).where(lambda x: x > 0)
    adv = liquidity.rolling(21, min_periods=10).median().shift()
    adv.iloc[:, btc] = np.nan
    ranks = adv.rank(axis=1, pct=True)
    small = market.where(ranks <= .2).mean(axis=1)
    large = market.where(ranks > .8).mean(axis=1)
    factors = pd.DataFrame({"strategy": ret, "btc": market[btc], "small_minus_large": small - large}).dropna()
    x = np.column_stack([np.ones(len(factors)), factors[["btc", "small_minus_large"]]])
    y = factors["strategy"].to_numpy()
    fit = np.linalg.lstsq(x, y, rcond=None)[0]
    return dict(days=len(factors), intercept_day=float(fit[0]), btc_beta=float(fit[1]),
                liquidity_size_beta=float(fit[2]), r_squared=float(1 - np.var(y - x @ fit) / np.var(y)),
                btc_contribution=float(fit[1] * factors["btc"].sum()),
                liquidity_size_contribution=float(fit[2] * factors["small_minus_large"].sum()),
                btc_2022=performance(market.loc[DAYS.year == 2022, btc].dropna().to_numpy()))


def main():
    panel, names, digest = load_panel()
    result = json.loads(data_path(OUT).read_text())
    if result["panel_sha256"] != digest or result["dates"][-1] != "2023-10-31":
        raise ValueError("Unexpected results or panel provenance")
    ret = np.array(result["base_daily_returns"])
    static = np.array(result["signal_static_total_returns"])
    benchmark_start = 91  # First scheduled fill after the 90-day ranking estimate.
    matched = {"dynamic": performance(ret[benchmark_start:]), "static": performance(static[benchmark_start:]),
               "pearson": float(np.corrcoef(ret[benchmark_start:], static[benchmark_start:])[0, 1])}
    monthly = pd.Series(np.log1p(ret), index=DAYS).groupby(DAYS.to_period("M")).sum()
    rolling = monthly.rolling(3).sum().dropna()
    worst = rolling.nsmallest(3)
    reference = result["cells"]["base"]["base"]
    neighbors = ["window_5", "window_14", "step_1", "step_3", "tail_4", "tail_2",
                 "control_vol", "control_volume"]
    summary = {}
    for key in ("net", "sharpe"):
        threshold = .5 * reference[key]
        summary[key] = {"neighbors": neighbors,
                        "at_least_half": sum(result["cells"][k]["base"][key] >= threshold for k in neighbors)}
    early = json.loads(data_path("CR4_early_20261206.json").read_text())
    if early["dates"] != ["2020-01-01", "2020-10-31"]:
        raise ValueError("Unexpected early result dates")
    tally = {"main": result["cells_counted_in_denominator"],
             "early": early["cells_counted_in_denominator"], "aborted_null_base": 1}
    output = {"cells_counted_in_denominator": sum(tally.values()), "breakdown": tally, "fixed_basket_matched": matched,
              "rolling_3_month_definition": "Overlapping 3-calendar-month windows ending in the named month",
              "worst_rolling_three": {str(k): float(np.expm1(v)) for k, v in worst.items()},
              "local_plateau": summary, "factor_exposure": beta_diagnostics(panel, names.index("BTCUSDT"), ret)}
    write_new("CR4_review_20261206.json", lambda fh: fh.write(
        (json.dumps(output, allow_nan=False, indent=2) + "\n").encode()))


if __name__ == "__main__":
    main()
