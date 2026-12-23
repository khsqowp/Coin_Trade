#!/usr/bin/env python3
"""V9 preregistered OOS test of candidate I06-05 (NEWI-06), docs/research/V9_PREREG_frozen_candidates_oos.md.

Usage: V9_I06.py parity | window
The frozen engine is imported unchanged from aws_sprint/i_crypto_lane_s.py (signals, simulator,
scoring, benchmark helper). Only the loader differs: 1d klines as bars, 1h closes as the
pre-settlement mark (identical to the 1m close at :59), funding records. Every archive zip is
checked against its MANIFEST.csv sha256 before it is read.
"""
import argparse, csv, importlib.util, io, json, os, sys, zipfile
from pathlib import Path

import numpy as np
import pandas as pd


def ms(text):
    return int(pd.Timestamp(text, tz="UTC").value // 1_000_000)


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ENGINE = HERE.parent / "aws_sprint" / "i_crypto_lane_s.py"
TRAIN_REPORT = REPO / "trading_data" / "newi05_06_train_server_20261206.json"
DATA = Path(os.environ["TRADING_DATA_DIR"]) / "external" / "crypto"
CACHE = Path(os.environ["TRADING_DATA_DIR"]) / "cache" / "v9_20261223" / "I06"
ZIP_1D, MAN_1D = DATA / "binance_um_klines_1d_all" / "zip", DATA / "binance_um_klines_1d_all" / "MANIFEST.csv"
ZIP_1H, MAN_1H = DATA / "binance_um_v8" / "1h", DATA / "binance_um_v8" / "MANIFEST.csv"
ZIP_FD, MAN_FD = DATA / "binance_um_funding_all" / "zip", DATA / "binance_um_funding_all" / "MANIFEST.csv"


def load_engine():
    spec = importlib.util.spec_from_file_location("i_crypto_lane_s", ENGINE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


eng = load_engine()
DAY, HOUR, MIN, FS, START = eng.DAY, 3_600_000, eng.MINUTE, eng.FUNDING_STEP, eng.START_06
UM, BTC = list(eng.UM_SYMBOLS), eng.BTC_SYMBOL
VOL_AXIS, AMI_AXIS = eng.GRIDS["NEWI-06"]
CAND_VOL, CAND_AMI = VOL_AXIS[1], AMI_AXIS[1]  # I06-05 is the centre cell (1, 1)
assert (CAND_VOL, CAND_AMI) == (1.25, 0.85)
W_START, W_FINAL = ms("2023-11-01"), ms("2026-12-01")
PERIOD_STARTS = [ms("2024-11-01"), ms("2025-11-01")]
TRAIN_FINAL = eng.LAST_OPEN
BOOT, SEED = 1000, 20261223


KLINE_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume",
              "count", "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
FUND_COLS = ["calc_time", "funding_interval_hours", "last_funding_rate"]


class Archive:
    def __init__(self, zip_dir, manifest):
        self.dir = zip_dir
        with open(manifest, newline="") as f:
            self.man = {Path(r["key"]).name: (r["status"], r["sha256"]) for r in csv.DictReader(f)}
        self.verified = 0

    def read(self, name):
        status, want = self.man.get(name, (None, None))
        if status != "OK":
            raise ValueError(f"{name} not OK in manifest")
        path = self.dir / name
        if eng.digest(path) != want:
            raise ValueError(f"{name} sha256 mismatch")
        self.verified += 1
        with zipfile.ZipFile(path) as z:
            members = z.namelist()
            if len(members) != 1:
                raise ValueError(f"{name} has {len(members)} members")
            text = z.read(members[0]).decode("utf-8")
        first = text.split("\n", 1)[0]
        if first.startswith(KLINE_COLS[0]) or first.startswith(FUND_COLS[0]):
            return pd.read_csv(io.StringIO(text))  # header row present
        ncols = len(first.split(","))
        cols = KLINE_COLS if ncols == len(KLINE_COLS) else FUND_COLS[:ncols]
        return pd.read_csv(io.StringIO(text), header=None, names=cols)  # archive files without header


def months_upto(end):
    return [f"{p.year:04d}-{p.month:02d}" for p in pd.period_range("2020-11", end, freq="M")]


def frame(arc, names):
    return pd.concat([arc.read(n) for n in names], ignore_index=True)


def load_daily(arc, sym, months, final):
    df = frame(arc, [f"{sym}-1d-{m}.zip" for m in months])
    idx = df["open_time"].to_numpy(np.int64)
    if (np.diff(idx) <= 0).any() or (idx % DAY).any():
        raise ValueError(f"{sym} 1d order/grid")
    if not np.array_equal(idx[(idx >= START) & (idx < final)], np.arange(START, final, DAY)):
        raise ValueError(f"{sym} 1d gap before {final}")
    out = df[["open", "high", "low", "close", "volume", "quote_volume"]].astype(float)
    out.index = idx
    if not np.isfinite(out.to_numpy()).all() or (out[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError(f"{sym} 1d value check")
    if (out[["volume", "quote_volume"]] < 0).any().any():
        raise ValueError(f"{sym} 1d negative volume")
    return out


def load_marks(arc, sym, months, final):
    df = frame(arc, [f"{sym}-1h-{m}.zip" for m in months])
    idx = df["open_time"].to_numpy(np.int64)
    if (np.diff(idx) <= 0).any() or (idx % HOUR).any():
        raise ValueError(f"{sym} 1h order/grid")
    if not np.array_equal(idx[(idx >= START) & (idx < final)], np.arange(START, final, HOUR)):
        raise ValueError(f"{sym} 1h gap before {final}")
    close = df["close"].to_numpy(float)
    if not np.isfinite(close).all() or (close <= 0).any():
        raise ValueError(f"{sym} 1h close check")
    t = idx + HOUR  # the candle close is the :59 minute close, i.e. the mark for settlement t
    sel = (t % FS == 0) & (t <= final)
    return pd.Series(close[sel], index=t[sel])


def load_funding(arc, sym, months, final):
    df = frame(arc, [f"{sym}-fundingRate-{m}.zip" for m in months])
    raw = df["calc_time"].to_numpy(np.int64)
    df = df[raw < final + 1001]
    raw = df["calc_time"].to_numpy(np.int64)
    t = raw // MIN * MIN
    if ((df["funding_interval_hours"] != 8).any() or (raw - t < 0).any() or (raw - t > 1000).any()
            or (np.diff(t) <= 0).any()):
        raise ValueError(f"{sym} funding format")
    rates = df["last_funding_rate"].to_numpy(float)
    if not np.isfinite(rates).all() or (np.abs(rates) >= 1).any():
        raise ValueError(f"{sym} funding rate check")
    return pd.Series(rates, index=t)


def funding_cf(rates, marks, final):
    t = rates.index.to_numpy(np.int64)
    mask = t != START
    tt, rr = t[mask], rates.to_numpy(float)[mask]
    expected = np.arange(START + FS, final + 1, FS)
    keep = np.isin(expected, tt)
    if not np.array_equal(tt, expected[keep]):
        raise ValueError("unexpected funding settlement")
    missing = [int(x) for x in expected[~keep]]
    if missing not in ([], [final]):
        raise ValueError(f"missing funding settlements: {missing[:3]}")
    settle = expected[keep]
    aligned = marks.reindex(settle).to_numpy(float)
    if not np.isfinite(aligned).all():
        raise ValueError("missing pre-settlement mark")
    return pd.Series(aligned * rr, index=settle), missing


def build_um(bars, marks, rates, final):
    panel, cfs = {}, {}
    qa = {"zero_volume_daily_bars": 0, "zero_quote_volume_daily_bars": 0,
          "final_missing_funding": {}, "final_price_proxy": False}
    grid = np.append(np.arange(START, final, DAY), final)
    for s in UM:
        d = bars[s]
        comp = d[(d.index >= START) & (d.index < final)]
        vol, qv = comp["volume"].to_numpy(float), comp["quote_volume"].to_numpy(float)
        qa["zero_volume_daily_bars"] += int((vol <= 0).sum())
        qa["zero_quote_volume_daily_bars"] += int((qv <= 0).sum())
        if final in d.index:
            final_open = float(d.loc[final, "open"])
        else:  # window end 2026-12-01 is not in the archive: last complete close stands in
            final_open = float(d.loc[final - DAY, "close"])
            qa["final_price_proxy"] = True
        p = comp[["open", "high", "low", "close"]].copy()
        p["quote_volume_eff"] = np.where((vol > 0) & (qv > 0), qv, np.nan)
        p.loc[final] = [final_open, np.nan, np.nan, np.nan, np.nan]
        if not np.array_equal(p.index.to_numpy(np.int64), grid):
            raise ValueError(f"{s} panel grid")
        panel[s] = p
        cfs[s], missing = funding_cf(rates[s], marks[s], final)
        if missing:
            qa["final_missing_funding"][s] = missing
    return panel, cfs, qa


def arrays(panel, cfs, index):
    def col(c):
        return np.column_stack([panel[s][c].to_numpy(float) for s in UM])
    opens, highs, lows, closes, qv = (col(c) for c in ["open", "high", "low", "close", "quote_volume_eff"])
    settle = np.stack([
        np.column_stack([cfs[s].reindex(index + k * FS, fill_value=0.0).to_numpy(float) for s in UM])
        for k in range(3)], axis=1)
    return opens, highs, lows, closes, qv, settle


def checks():
    train = json.loads(TRAIN_REPORT.read_text())
    eng_sha = eng.digest(ENGINE)
    prereg = ENGINE.with_name(eng.FROZEN)
    assert eng_sha == train["code_sha256"], "frozen engine changed since training"
    assert eng.digest(prereg) == train["prereg_sha256"], "frozen prereg changed since training"
    return train, eng_sha, eng.digest(prereg)


def stage_parity():
    train, eng_sha, pre_sha = checks()
    months = months_upto("2023-11")
    arc_d, arc_h, arc_f = Archive(ZIP_1D, MAN_1D), Archive(ZIP_1H, MAN_1H), Archive(ZIP_FD, MAN_FD)
    bars = {s: load_daily(arc_d, s, months, TRAIN_FINAL) for s in UM}
    marks = {s: load_marks(arc_h, s, months, TRAIN_FINAL) for s in UM}
    rates = {s: load_funding(arc_f, s, months, TRAIN_FINAL) for s in UM}
    panel, cfs, qa = build_um(bars, marks, rates, TRAIN_FINAL)
    cells, btc_2022 = eng.evaluate_newi06(panel, cfs)
    got = {c["id"]: c for c in cells}
    trained = {c["id"]: c for c in train["cells"]}
    ref, new = trained["I06-05"]["base"], got["I06-05"]["base"]
    rel = new["net_return"] / ref["net_return"] - 1.0
    result = {
        "candidate": "I06-05", "span": "2020-11-01..2023-11-06 (training span, frozen engine)",
        "gate": "net return within 25 percent (relative) of reported training value",
        "reference_net": ref["net_return"], "rebuilt_net": new["net_return"], "relative_diff": rel,
        "rebuilt_pf": new["pf"], "reference_pf": ref["pf"], "rebuilt_trades": new["trades"],
        "reference_trades": ref["trades"], "rebuilt_mdd": new["mdd"], "reference_mdd": ref["mdd"],
        "correlation_gate": "not applicable: training report holds no saved daily NAV series",
        "pass": bool(abs(rel) <= 0.25),
        "all_cells_base_net_reference_vs_rebuilt": {k: [trained[k]["base"]["net_return"], got[k]["base"]["net_return"]] for k in got},
        "data_qa": qa, "verified_archive_files": arc_d.verified + arc_h.verified + arc_f.verified,
        "engine_sha256": eng_sha, "prereg_sha256": pre_sha,
    }
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "parity.json").write_text(json.dumps(result, indent=2, default=float) + "\n")
    print(f"PARITY {'PASS' if result['pass'] else 'FAIL'} ref={ref['net_return']:.6f} rebuilt={new['net_return']:.6f} rel={rel:+.4%}")


def stage_window():
    parity = json.loads((CACHE / "parity.json").read_text())
    if not parity["pass"]:
        print("NOT_EVALUABLE: parity gate failed; new window not computed")
        sys.exit(3)
    out = CACHE / "result.json"
    if out.exists():
        raise SystemExit("result.json exists: the new window was already run once")
    _, eng_sha, pre_sha = checks()
    months = months_upto("2026-11")
    arc_d, arc_h, arc_f = Archive(ZIP_1D, MAN_1D), Archive(ZIP_1H, MAN_1H), Archive(ZIP_FD, MAN_FD)
    bars = {s: load_daily(arc_d, s, months, W_FINAL) for s in UM}
    marks = {s: load_marks(arc_h, s, months, W_FINAL) for s in UM}
    rates = {s: load_funding(arc_f, s, months, W_FINAL) for s in UM}
    panel, cfs, qa = build_um(bars, marks, rates, W_FINAL)
    index = panel[UM[0]].index.to_numpy(np.int64)
    n = len(index)
    dates = pd.to_datetime(index, unit="ms", utc=True)
    opens, highs, lows, closes, qv, settle = arrays(panel, cfs, index)
    closes[-1] = opens[-1]
    exits, entries = eng.signals_newi06(highs[:-1], lows[:-1], closes[:-1], qv[:-1], CAND_VOL, CAND_AMI)
    c = int(np.searchsorted(index, W_START))
    assert index[c] == W_START
    entries_w = entries.copy()
    entries_w[:c] = False  # warm-up from 2020-11 on signals; no entries before 2023-11-01

    def sim(e, x, fee, lag):
        return eng.simulate_newi06(opens, closes, x, e, settle, fee, lag)

    btc_2022 = eng._year_btc_return(panel[BTC], dates, 2022)
    paths = {name: sim(entries_w, exits, fee, lag) for name, (fee, lag) in eng.SCENARIOS.items()}
    base = paths["base"]
    if base.failed or len(base.nav) != n:
        raise RuntimeError("base path failed or truncated")
    scen = {name: eng.score(p, dates, UM, btc_2022, None) for name, p in paths.items()}
    nav = np.asarray(base.nav, float)
    assert abs(nav[c - 1] - 1.0) < 1e-9

    bnd = [c, int(np.searchsorted(index, PERIOD_STARTS[0])), int(np.searchsorted(index, PERIOD_STARTS[1])), n]
    periods = []
    for k in range(3):
        periods.append({"from": str(dates[bnd[k]].date()), "to": str(dates[bnd[k + 1] - 1].date()),
                        "ret": float(nav[bnd[k + 1] - 1] / nav[bnd[k] - 1] - 1.0)})

    T = (n - 1) - c
    rng = np.random.default_rng(SEED)
    shifts = rng.choice(np.arange(1, T), size=BOOT, replace=False)
    obs = float(scen["base"]["net_return"])
    nulls = np.empty(BOOT)
    for j, k in enumerate(shifts):
        e2, x2 = entries_w.copy(), exits.copy()
        e2[c:] = np.roll(entries_w[c:], int(k), axis=0)
        x2[c:] = np.roll(exits[c:], int(k), axis=0)
        p = sim(e2, x2, *eng.SCENARIOS["base"])
        nulls[j] = -1.0 if p.failed else float(p.nav[-1] - 1.0)
    p_value = (1 + int(np.sum(nulls >= obs))) / (BOOT + 1)

    bi = UM.index(BTC)
    btc_open_c = float(panel[BTC]["open"].iloc[c])
    btc_close = panel[BTC]["close"].to_numpy(float)
    btc = np.concatenate([[1.0], btc_close[c:n - 1] / btc_open_c, [float(opens[-1, bi]) / btc_open_c]])
    sleeve = nav[c - 1:]
    combo = 0.5 * btc + 0.5 * sleeve

    def mdd(x):
        return float(np.max(1 - x / np.maximum.accumulate(x)))

    g1 = scen["base"]["net_return"] > 0
    g2 = scen["cost_2x"]["net_return"] > 0 and scen["delay_1bar"]["net_return"] > 0
    positive = sum(p["ret"] > 0 for p in periods)
    g4 = positive >= 2
    result = {
        "candidate": "I06-05", "family": "NEWI-06",
        "rule": {"vol_accel_min": CAND_VOL, "ami_ratio_max": CAND_AMI, "fast": 7, "slow": 30,
                 "breakout_days": 20, "exit_days": 10, "atr_window": 20, "k_max": 6, "max_daily_entries": 2},
        "window": {"warmup_from": "2020-11-01", "trade_from": "2023-11-01", "to": "2026-11-30",
                   "final_liquidation_open_proxy": qa["final_price_proxy"]},
        "scenarios": scen, "periods_base": periods,
        "G1_base_net_gt0": bool(g1),
        "G2_cost_2x_and_delay_1bar_net_gt0": bool(g2),
        "G3": {"p_one_sided": p_value, "obs_net": obs, "B": BOOT, "seed": SEED,
               "null": "circular roll of entry and exit signals within [2023-11-01, final); T-1 unique shifts",
               "null_median_net": float(np.median(nulls))},
        "G4": {"positive_periods": positive, "pass": bool(g4)},
        "btc_hold": {"net": float(btc[-1] - 1), "mdd": mdd(btc)},
        "btc_plus_half_sleeve": {"net": float(combo[-1] - 1), "mdd": mdd(combo), "mix": "50/50 daily rebalanced"},
        "decision_per_candidate": "REJECT" if not (g1 and g2 and g4) else "HOLM_PENDING",
        "holm": "family Holm across the five G3 p-values not computed here: the other family members are not in this run",
        "data_qa": qa, "verified_archive_files": arc_d.verified + arc_h.verified + arc_f.verified,
        "engine_sha256": eng_sha, "prereg_sha256": pre_sha,
    }
    out.write_text(json.dumps(result, indent=2, default=float) + "\n")
    print(f"WINDOW net6={scen['base']['net_return']:.4f} net12={scen['cost_2x']['net_return']:.4f} "
          f"delay={scen['delay_1bar']['net_return']:.4f} p={p_value:.4f} pos_periods={positive} "
          f"decision={result['decision_per_candidate']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["parity", "window"])
    stage = ap.parse_args().stage
    stage_parity() if stage == "parity" else stage_window()
