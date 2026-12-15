"""Z63 local runner: pinned Z41 top-20 cells on spot hourly 2017-2019 (A) and 2020 reference (B).

Run: TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data safe_run .venv/bin/python -B z63_run.py [--preflight]
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

import z63_model as m
from ba2_eval import holm_adjust
from ba5_common import atomic, data, digest, encode
from z41_model import describe, excess_positive
from z60_run import archive

PIN = "c1199314e7ee067f58c48c407db04de3594d44c7918a50d3f84c84e3fa7d9c8a"
AMEND_PIN = "1ddf0b194de9fb3d24313ccdea44d372642bf8825950828a96ff8322178cf927"
TRAIN_VERDICT_SHA = "5c1f728648a153ea3cf3cfd74367b37617e168c76609711bf92939c22fe261c1"
TRAIN_LEDGER_SHA = "c46914915965c2180cba2ac0bb2672fe687eba258a3153a9f68a13fa97a075b5"
TRAIN_VERDICT = "cache/z41_20261214/train_verdict.json"
TRAIN_LEDGER = "cache/z41_20261214/trial_ledger.json"
OUT = "cache/z63_20261215"
MANIFEST = "external/binance_vision_2017_2019/manifest.json"
WINDOWS = {"A": ("2017-08-17 00:00", "2019-12-31 23:00", "2017-08-17 00:00"),
           "B": ("2020-01-01 00:00", "2020-10-31 23:00", "2020-01-02 00:00")}
SCENARIOS = (("full", 6, 0), ("full", 12, 0), ("full", 6, 1), ("a", 6, 0), ("b", 6, 0))
DENOMINATORS = (4_327_751, 5_205_418)


def ms(text):
    return pd.Timestamp(text, tz="UTC").value // 1_000_000


def select():
    """Rank the 33 Z41 TRAIN cells by (-passed checks, raw p, label); keep the first 20."""
    raw_verdict = data(TRAIN_VERDICT).read_bytes()
    raw_ledger = data(TRAIN_LEDGER).read_bytes()
    if hashlib.sha256(raw_verdict).hexdigest() != TRAIN_VERDICT_SHA:
        raise ValueError("Z41 TRAIN verdict changed")
    if hashlib.sha256(raw_ledger).hexdigest() != TRAIN_LEDGER_SHA:
        raise ValueError("Z41 TRAIN ledger changed")
    verdict = json.loads(raw_verdict)
    rows = json.loads(raw_ledger)["rows"]
    scored = []
    for item in verdict:
        cell = item["cell"]
        row = next(r for r in rows if r["key"] == ["train", "full", 6, 0, cell])
        passed = sum(bool(v) for v in item["checks"].values())
        scored.append((-passed, row["metrics"]["p"], str(tuple(cell)), tuple(cell), row["metrics"]))
    scored.sort(key=lambda x: x[:3])
    top = [s[3] for s in scored[:20]]
    if tuple(top) != m.PINNED:
        raise ValueError("selection differs from preregistered list")
    trace = {s[3]: dict(n_pass=-s[0], p_raw=s[1], train_full_6_excess_btc=s[4]["full"]["excess"]["btc"])
             for s in scored}
    return top, trace


def load_frames(start, end, manifest):
    months = pd.period_range(start, end, freq="M").astype(str)
    frames = {}
    for sym in m.SYMBOLS:
        parts = [f for f in (archive(sym, month, manifest) for month in months) if f is not None]
        frames[sym] = pd.concat(parts) if parts else pd.DataFrame(
            columns=[1, 4], index=pd.DatetimeIndex([], tz="UTC"), dtype=float)
    return frames


def build_panel(frames, start, end):
    axis = pd.date_range(start, end, freq="h", tz="UTC")
    opens = np.full((len(axis), len(m.SYMBOLS)), np.nan)
    closes = np.full_like(opens, np.nan)
    audit = {}
    for j, sym in enumerate(m.SYMBOLS):
        df = frames[sym]
        if df.index.has_duplicates:
            raise ValueError(f"duplicate bars {sym}")
        ix = axis.get_indexer(df.index)
        keep = ix >= 0
        opens[ix[keep], j] = df[1].to_numpy(float)[keep]
        closes[ix[keep], j] = df[4].to_numpy(float)[keep]
        present = np.flatnonzero(np.isfinite(opens[:, j]))
        if present.size == 0:
            audit[sym] = None
            continue
        first = present[0]
        audit[sym] = dict(first_bar=str(axis[first]), bars=int(present.size),
                          missing_open=int((~np.isfinite(opens[first:, j])).sum()),
                          missing_close=int((~np.isfinite(closes[first:, j])).sum()))
    opens_f, closes_f, gap = m.fill_gaps(opens, closes)
    audit["gap_bars"] = int(gap.sum())
    panel = dict(axis=axis.as_unit("ms").asi8, opens=opens_f, closes=closes_f, gap=gap)
    return panel, audit


def scenario_key(group, cost, delay):
    return f"{group}_{cost}_{delay}"


def window_results(panel, eval_from):
    cells = list(m.PINNED)
    out = {}
    for group, cost, delay in SCENARIOS:
        refs = {}
        for name in m.BENCHMARKS:
            ax, r, _ = m.run(panel, name, "full", cost, 0, eval_from, kind="bench")
            refs[name] = (ax, r)
        axis = refs["btc"][0]
        block = {}
        for cell in cells:
            ax, r, turnover = m.run(panel, cell, group, cost, delay, eval_from)
            if not np.array_equal(ax, axis):
                raise ValueError("benchmark dates differ")
            stats = describe(axis, r, {k: v[1] for k, v in refs.items()})
            stats["turnover"] = turnover
            block[str(cell)] = stats
        out[scenario_key(group, cost, delay)] = block
        print("done", scenario_key(group, cost, delay), flush=True)
    return out


def verdict(results, trace):
    base = results[scenario_key("full", 6, 0)]
    keys = [str(c) for c in m.PINNED]
    adjusted = holm_adjust([base[k]["p"] for k in keys], len(keys))
    rows = []
    for i, cell in enumerate(keys):
        f = base[cell]
        cost12 = results[scenario_key("full", 12, 0)][cell]
        delay1 = results[scenario_key("full", 6, 1)][cell]
        ga = results[scenario_key("a", 6, 0)][cell]
        gb = results[scenario_key("b", 6, 0)][cell]
        checks = dict(
            same_sign_net_advantage=excess_positive(f),
            half_split=all(all(x > 0 for x in half["excess"].values()) for half in f["time"]),
            symbol_halves=excess_positive(ga, False) and excess_positive(gb, False),
            year_concentration=(f["concentration"] is not None and f["concentration"] <= .70
                                and f["without_top"]["excess"]["btc"] > 0),
            cost_12bp=excess_positive(cost12),
            delay_1h=excess_positive(delay1),
            holm_k20=adjusted[i] <= .05,
        )
        t = trace[m.PINNED[i]]["train_full_6_excess_btc"]
        rows.append(dict(cell=cell, checks=checks, passed=all(checks.values()),
                         holm_k20=float(adjusted[i]),
                         cumulative={str(d): min(1., f["p"] * d) for d in DENOMINATORS},
                         train_excess_btc=t, a_excess_btc=f["full"]["excess"]["btc"],
                         direction_replicated=bool(np.sign(f["full"]["excess"]["btc"]) == np.sign(t))))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if digest(Path(__file__).with_name("z63_prereg.md").read_bytes()) != PIN:
        raise ValueError("preregistration changed")
    if digest(Path(__file__).with_name("z63_prereg_amend1.md").read_bytes()) != AMEND_PIN:
        raise ValueError("amendment changed")
    top, trace = select()
    print(f"Z63 preflight: pin ok, {len(top)} cells selected from Z41 TRAIN", flush=True)
    if args.preflight:
        return
    manifest = json.loads(data(MANIFEST).read_bytes())["files"]
    root = data(OUT)
    root.mkdir(parents=True, exist_ok=True)
    for window, (start, end, eval_from) in WINDOWS.items():
        frames = load_frames(start, end, manifest)
        panel, audit = build_panel(frames, start, end)
        results = window_results(panel, ms(eval_from))
        if not any(v["turnover"] > 0 for block in results.values() for v in block.values()):
            raise ValueError("zero-activity run: check units and masks")
        atomic(root / f"{window}_results.json", encode(dict(window=window, audit=audit, results=results)))
        if window == "A":
            rows = verdict(results, trace)
            atomic(root / "A_verdict.json", encode(dict(
                pin=PIN, selection=[str(c) for c in top], rows=rows,
                passed=sum(r["passed"] for r in rows), G_pass=0)))
            print("A passed:", sum(r["passed"] for r in rows), flush=True)
    cells = [dict(window=w, scenario=scenario_key(*s), cell=str(c), state="SCREENED")
             for w in WINDOWS for s in SCENARIOS for c in (*m.PINNED, *m.BENCHMARKS)]
    atomic(root / "ledger.json", encode(dict(prereg=PIN, scope="Z63_LOCAL_NOT_G", cells=cells)))
    print("Z63 read both windows.", flush=True)


if __name__ == "__main__":
    main()
