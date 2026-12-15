"""Z51 one-shot pre2020 confirmation of frozen daily families (rules in z51_prereg.md).

Reuses unchanged: z37_portfolio (FAMILY, PROFILES, score_grid, target_book), z40_signals.scores,
z33_signal_ic.bootstrap_ic, ba2_eval.holm_adjust, k1_kernel.AccountingKernel, rm4_position.PositionTarget.
"""
import json
import os
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ba2_eval import holm_adjust
from k1_kernel import AccountingKernel
from k1_view import Panel
from rm4_position import PositionTarget
from z33_signal_ic import bootstrap_ic
from z37_portfolio import FAMILY as Z37_FAMILY, PROFILES, score_grid, target_book
from z40_signals import FAMILY as Z40_FAMILY, scores as z40_scores

HERE = Path(__file__).resolve().parent
TRADING = Path("/home/noroot/CODE/Coin_Trade/trading_data")
NPZ = TRADING / "external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz"
OUT = TRADING / "external/binance_vision_2017_2019/z51/z51_result.json"
PATHS = 19_999
SEED = 20261215
CUMULATIVE = (4_327_751, 5_205_418)
MIN_ASSETS = 10
Z37_SKIP = {"volume_change"}           # needs base-asset volume, absent from the pre2020 panel
Z40_SKIP = {"funding_level", "funding_change"}  # needs funding, absent from the spot panel
HALF_END = pd.Timestamp("2019-01-01", tz="UTC")
BTC = "BTCUSDT"


def fill(values):
    """Finite stand-in for NaN outside listing (never held: those days are untradable)."""
    out = pd.DataFrame(values).ffill().bfill().to_numpy(float)
    return np.where(np.isfinite(out), out, 1.0)


def build_source(tradable, eligible, closes, quote):
    """Frozen signal code reads eligible/qvol/funding/volume on the [:-1] decision rows (score row d = close d)."""
    rows, cols = closes.shape[0] - 1, closes.shape[1]
    return SimpleNamespace(tradable=tradable, eligible=eligible[:-1], closes=closes,
                           qvol_eff=quote[:-1], funding=np.full((rows, cols), np.nan),
                           volume=np.full((rows, cols), np.nan))


def load():
    if os.environ.get("TRADING_DATA_DIR") != str(TRADING):
        raise ValueError("TRADING_DATA_DIR must be the server trading_data path")
    raw = NPZ.read_bytes()
    z = np.load(NPZ, allow_pickle=False)
    meta = json.loads(z["meta"].tobytes())
    dates = pd.DatetimeIndex(meta["dates"], tz="UTC")
    if not np.array_equal(z["dates_ms"], dates.as_unit("ms").asi8):
        raise ValueError("panel date axis mismatch")
    if dates[-1] >= pd.Timestamp("2020-01-01", tz="UTC"):
        raise ValueError("pre2020 guard: post-2019 data present")
    symbols = tuple(meta["symbols"])
    shape = z["closes"].shape
    tradable, eligible = z["tradable"], z["eligible"]
    panel = Panel("coin_um", dates, symbols, fill(z["opens"]), fill(z["closes"]),
                  np.zeros((shape[0], 3, shape[1])), tradable, eligible,
                  np.zeros(shape, dtype=bool), 0.0)
    b = symbols.index(BTC)
    spot = Panel("coin_um", dates, (BTC,), fill(z["opens"])[:, [b]], fill(z["closes"])[:, [b]],
                 np.zeros((shape[0], 3, 1)), np.ones((shape[0], 1), bool),
                 np.ones((shape[0], 1), bool), np.zeros((shape[0], 1), bool), 0.0)
    # Raw (NaN-outside-listing) views for the frozen signal code; masks gate every use.
    source = build_source(tradable, eligible, z["closes"], z["view_quote_volume"])
    return dict(panel=panel, spot=spot, source=source, closes=z["closes"], btc=b,
                sha=sha256(raw).hexdigest(), symbols=symbols)


def first_start(score, panel):
    usable = panel.eligible[:-1] & panel.tradable[:-1] & np.isfinite(score)
    for t in range(1, len(panel.dates) - 2):
        vals = score[t][usable[t]]
        if len(vals) >= MIN_ASSETS and np.ptp(vals) > 0:
            return t
    return None


def run_nav(panel, orders, cost):
    fee = cost / 10_000
    return AccountingKernel(panel, (fee, fee)).run([orders]).nav[0]


def logs(nav, start):
    return np.diff(np.log(nav[start:]))


def ew_orders(panel, start):
    out = {}
    for d in range(start, len(panel.dates) - 2):
        members = [s for j, s in enumerate(panel.symbols) if panel.eligible[d, j] and panel.tradable[d, j]]
        out[d] = PositionTarget({s: 1. / len(members) for s in members})
    return out


def max_drawdown(values):
    values = np.asarray(values, float)
    return float(np.min(values / np.maximum.accumulate(values) - 1.)) if len(values) else None


def metrics(nav, start, bench, panel, seed):
    L = logs(nav, start)
    Lb = {k: logs(v, start) for k, v in bench.items()}
    dates = panel.dates[start + 1:]
    first = np.asarray(dates < HALF_END)
    years = dates.year.to_numpy()
    annual = np.array([L[years == y].sum() for y in sorted(set(years))])
    pos = np.maximum(annual, 0.)
    share = float(pos.max() / pos.sum()) if pos.sum() > 0 else 1.0
    excess = {k: L - Lb[k] for k in Lb}
    pvals = {}
    for i, k in enumerate(Lb):
        res = bootstrap_ic(excess[k], seed + i, PATHS) if np.isfinite(L).all() else None
        pvals[k] = res["p"] if res else 1.
    return dict(net=float(np.expm1(L.sum())),
                bench_net={k: float(np.expm1(Lb[k].sum())) for k in Lb},
                net_h1=float(np.expm1(L[first].sum())) if first.any() else None,
                net_h2=float(np.expm1(L[~first].sum())) if (~first).any() else None,
                year_share=share, p_bench=pvals, p=max(pvals.values()),
                years=sorted(set(int(y) for y in years)))


def dd2018(values, dates):
    j0 = int(np.searchsorted(dates.values, np.datetime64("2018-01-01")))
    j1 = int(np.searchsorted(dates.values, np.datetime64("2019-01-01")))
    return max_drawdown(values[j0:j1])


def evaluate_cell(seed, key, score, cost, env, orders_fn, label):
    panel, spot, btc = env["panel"], env["spot"], env["btc"]
    start = first_start(score, panel)
    if start is None:
        return dict(key=key, label=label, cost=cost, status="DATA_INSUFFICIENT")
    orders, turnover = orders_fn(start)
    nav = run_nav(panel, orders, cost)
    bench = {"btc_spot": run_nav(spot, {start: PositionTarget({BTC: 1.})}, cost),
             "btc_cash_50_50": run_nav(spot, {start: PositionTarget({BTC: .5})}, cost),
             "ew_daily": run_nav(panel, ew_orders(panel, start), cost)}
    if not all(np.isfinite(v).all() and (v > 0).all() for v in (nav, *bench.values())):
        return dict(key=key, label=label, cost=cost, status="INVALID_NAV", start=str(panel.dates[start].date()))
    m = metrics(nav, start, bench, panel, seed)
    active = int(sum(bool(t.weights) for t in orders.values()))
    btc_dd = dd2018(env["closes"][:, btc], panel.dates)
    return dict(key=key, label=label, cost=cost, status="OK", start=str(panel.dates[start].date()),
                turnover=float(turnover), active_targets=active, **m,
                dd2018=dd2018(nav, panel.dates), btc_dd2018=btc_dd)


def build_cells(env):
    cells = []
    grid37 = score_grid(env["source"])
    for signal, period, profile, cost in Z37_FAMILY:
        if signal[0] in Z37_SKIP:
            continue
        key = f"Z37/{signal[0]}-{signal[1]}/T{period}/{profile.name}/c{cost}"
        score = grid37[(signal, profile.name)]
        allowed = np.ones(len(env["symbols"]), dtype=bool)
        fn = lambda start, s=score, p=period, pr=profile: target_book(s, env["panel"], allowed, start, p, pr)
        cells.append(("Z37", key, score, cost, fn, f"{signal[0]} {period}d {profile.name}"))
    grid40 = z40_scores(env["source"], env["closes"][:-1, env["btc"]])
    allowed = np.ones(len(env["symbols"]), dtype=bool)
    for name, days in Z40_FAMILY:
        if name in Z40_SKIP:
            continue
        score = grid40[(name, days)]
        key = f"Z40/{name}-{days}/B/c6"
        fn = lambda start, s=score: target_book(s, env["panel"], allowed, start, 7, PROFILES[1])
        cells.append(("Z40", key, score, 6, fn, f"{name} {days}d B"))
    return cells


def holm_all(rows):
    ok = [r for r in rows if r["status"] == "OK"]
    K = len(rows)
    p = [r["p"] for r in ok]
    main = holm_adjust(p, K) if ok else []
    sens = [holm_adjust(p, base + K) if ok else [] for base in CUMULATIVE]
    for r, a, s1, s2 in zip(ok, main, *sens, strict=True):
        r.update(holm=a, holm_sens=[s1, s2])
    for r in rows:
        if r["status"] != "OK":
            r.update(holm=1., holm_sens=[1., 1.])
    return K


def gates(r, net_12=None):
    out = {}
    out["P1_beats_all_benchmarks"] = bool(r["net"] > max(r["bench_net"].values()))
    out["P2_both_halves_positive"] = bool(r["net_h1"] is not None and r["net_h2"] is not None
                                          and r["net_h1"] > 0 and r["net_h2"] > 0)
    out["P3_year_share_le_70"] = bool(r["year_share"] <= .70)
    out["P4_holm_K_le_05"] = bool(r["holm"] <= .05)
    r["gates"] = out
    r["pass"] = all(out.values())
    r["pass_sens"] = bool(out["P1_beats_all_benchmarks"] and out["P2_both_halves_positive"]
                          and out["P3_year_share_le_70"] and max(r["holm_sens"]) <= .05)
    r["funding_flag"] = "funding-optimistic upper bound" if ("/B/" in r["key"]) else "long-only (no funding)"
    return r


def main(smoke=False):
    global PATHS
    env = load()
    cells = build_cells(env)
    if smoke:  # wiring check only: few cells, few paths, nothing written, metrics not printed
        PATHS = 199
        cells = cells[:3] + cells[-2:]
        ok = 0
        for fam, key, score, cost, fn, label in cells:
            r = evaluate_cell(SEED, key, score, cost, env, fn, label)
            ok += r['status'] in ('OK', 'DATA_INSUFFICIENT', 'INVALID_NAV')
        print('smoke cells wired', len(cells), 'ok', ok)
        return
    rows = []
    for fam, key, score, cost, fn, label in cells:
        rows.append(dict(family=fam, **evaluate_cell(SEED + 3 * len(rows), key, score, cost, env, fn, label)))
    # Z40 12bp stress: reported only, not in K.
    stress = []
    for fam, key, score, cost, fn, label in cells:
        if fam == "Z40":
            r = evaluate_cell(SEED + 3 * (1000 + len(stress)), key.replace("c6", "c12"), score, 12, env, fn, label)
            stress.append(dict(key=r["key"], net=r.get("net"), status=r["status"]))
    K = holm_all(rows)
    for r in rows:
        gates(r)
    summary = {}
    for fam in ("Z37", "Z40"):
        sub = [r for r in rows if r["family"] == fam]
        summary[fam] = dict(K_frozen=64 if fam == "Z37" else 18, K_evaluable=len(sub),
                            evaluated=sum(r["status"] == "OK" for r in sub),
                            pass_all=sum(r["pass"] for r in sub),
                            pass_sensitivity=sum(r["pass_sens"] for r in sub),
                            pass_long_only=sum(r["pass"] and "/B/" not in r["key"] for r in sub))
    result = dict(K=K, npz_sha256=env["sha"], cumulative_denominators=[c + K for c in CUMULATIVE],
                  summary=summary, rows=rows, z40_12bp_stress=stress,
                  excluded=dict(Z34="58 candidates: K3 r20 snapshot pipeline, no spot adapter",
                                Z47="18 cells: BTC/ETH UM ledger with funding, not reproducible on spot panel",
                                Z37_volume_change="16 cells: base-asset volume absent",
                                Z40_funding="4 cells: funding absent"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "x") as handle:  # one-shot: refuse to overwrite
        json.dump(result, handle, default=float, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    print(OUT)


if __name__ == "__main__":
    import sys
    main(smoke="--smoke" in sys.argv)
