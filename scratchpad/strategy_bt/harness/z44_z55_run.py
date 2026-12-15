"""R13 isolated entry point. No network or account access."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
from time import monotonic
import numpy as np
from ba5_common import data, digest, encode, atomic
from rm0_contract import TrialLedger, TrialRecord, TrialState
from z44_z55_worker import GRID, K, KEYS, XS, returns, replay, difference, minimum, init_worker, draw

JOB = "cache/z44_20261214/job_r55"
PIN = "deee5a7e74d90c5466ca798644ec916d20bdefcc626109c5163f1ff6bcb7957a"
DATES = {"A": ("2017-08-17", "2020-01-01", 37), "B": ("2020-01-02", "2020-11-01", 61),
         "C": ("2020-11-02", "2023-11-01", 54)}


def snapshot(inputs, phase, spec):
    path = data(inputs/f"{phase}.npz")
    if digest(path.read_bytes()) != spec[phase]:
        raise ValueError("snapshot digest")
    with np.load(path, allow_pickle=False) as a:
        d = dict(a)
    start, stop, size = DATES[phase]
    dates = np.arange(start, stop, dtype="datetime64[D]")
    if not np.array_equal(d["dates"], dates) or len(set(d["names"])) != size:
        raise ValueError("snapshot calendar/cohort")
    order = np.argsort(d["names"])
    for key in ("o", "c", "ok", "eligible", "retire", "fund"):
        expected = (len(dates), 3, size) if key == "fund" else (len(dates), size)
        if d[key].shape != expected:
            raise ValueError(key)
        d[key] = d[key][..., order]
    if phase == "A" and d["fund"].any():
        raise ValueError("spot funding")
    return returns(d), d["names"][order].tolist(), dates.astype("datetime64[Y]").astype(int)+1970


def drawdown(log):
    curve = np.vstack((np.zeros(log.shape[1]), log.cumsum(0)))
    return -np.expm1(curve-np.maximum.accumulate(curve, axis=0)).min(0)


def metrics(r, years, phase):
    log = np.log1p(r)
    total = log.sum(0)
    best = len(total)-3+total[-3:].argmax()
    excess = np.expm1(total[:K])-np.expm1(total[best])
    halves = [h.sum(0) for h in np.array_split(log, 2)]
    time = np.stack([h[:K]-h[-3:].max() for h in halves], axis=1)
    peers = []
    for i, (n, mode, asset, alt) in enumerate(GRID):
        if i in XS:
            j = K+2*XS.index(i)
            peers.append(total[j:j+2])
        else:
            peers.append([total[GRID.index((n, mode, a, "cash"))] for a in ("BTC", "ETH")])
    peers = np.array(peers)-total[best]
    annual = {str(y): log[years == y].sum(0) for y in np.unique(years)}
    pos = np.maximum(0, np.stack([v[:K]-v[best] for v in annual.values()]))
    share = pos.max(0)/np.maximum(pos.sum(0), 1e-15)
    valid = (excess > 0) & (time > 0).all(1) & (peers > 0).all(1)
    dd = None
    if phase != "B":
        dd = drawdown(log[years == (2018 if phase == "A" else 2022)])
        valid &= (share <= .7) & (dd[-2]-dd[:K] >= .15)
    scale = r[:, :K].std(0)/r[:, -2].std()
    return dict(valid=valid.tolist(), net=np.expm1(total).tolist(), excess=excess.tolist(),
                time_log=time.tolist(), symbol_log=peers.tolist(), share=share.tolist(),
                annual_log={y: v.tolist() for y, v in annual.items()}, sharpe=difference(r).tolist(),
                bear_dd=None if dd is None else dd.tolist(), matched_btc_scale=scale.tolist())


def adjust(obs, null):
    n = len(null)
    maxima = null.max(1)
    crit = np.quantile(maxima, .95, method="higher")
    p = (1+(null >= obs).sum(0))/(1+n)
    fw = (1+(maxima[:, None] >= obs).sum(0))/(1+n)
    rank = p.argsort()
    holm = np.empty_like(p)
    holm[rank] = np.minimum(1, np.maximum.accumulate(p[rank]*np.arange(len(p), 0, -1)))
    return crit, p, fw, holm


def simulate(panels, obs, args):
    start = monotonic()
    batches = []
    size = 2 if args.smoke else 128
    with ProcessPoolExecutor(args.workers, initializer=init_worker, initargs=(panels, obs)) as pool:
        for i in range(0, 2 if args.smoke else 1000000, size):
            batches.append(np.stack(list(pool.map(draw, range(i, min(i+size, 1000000))))))
            elapsed = monotonic()-start
            if elapsed*(1+1/len(batches)) >= 18000:
                break
    return np.concatenate(batches), elapsed


def decide(records, obs, null):
    score = minimum(obs)
    crit, raw, fw, holm = adjust(score, null)
    good = np.all([r["valid"] for r in records], axis=0)
    good &= (score > max(0., crit)) & (fw <= .05) & (holm <= .05)
    objective = np.min([r["excess"] for r in records], axis=0)
    return dict(critical=float(crit), minimum=score.tolist(), raw=raw.tolist(), fwer=fw.tolist(),
                holm=holm.tolist(), cumulative={str(n): np.minimum(1, raw*n).tolist()
                                               for n in (4327751, 5205418)},
                objective=objective.tolist(), candidates=[int(i) for i in np.argsort(-objective) if good[i]],
                independent_B=records[1]["valid"])


def execute(args, output, spec):
    ledger = TrialLedger()
    panels, records = [], []
    for phase in "CBA":
        ids = [ledger.admit(digest(encode([PIN, phase, k]))).cell_id for k in KEYS]
        atomic(output/f"{phase}_admitted.json", encode(dict(ids=ids, keys=KEYS)))
        p, names, years = snapshot(args.inputs, phase, spec)
        panels.append((p, names))
        r = replay(p, names)
        record = metrics(r, years, phase)
        records.append(record)
        for cid in ids:
            ledger.update(TrialRecord(cid, TrialState.SCREENED))
        frozen = encode(record)
        atomic(output/f"{phase}_frozen.json", encode(dict(hash=digest(frozen))) if args.smoke else frozen)
    obs = np.array([r["sharpe"] for r in records])
    null, elapsed = simulate(panels, obs, args)
    if not args.smoke and len(null) < 1999:
        raise RuntimeError("insufficient draws")
    decision = decide(records, obs, null)
    if not args.smoke:
        atomic(output/"decision.json", encode(decision))
    atomic(output/"manifest.json", encode(dict(pin=PIN, ledger=ledger.summary(), smoke=args.smoke,
           paths=len(null), seconds=elapsed, g_pass=0, spec=spec, grid=GRID)))


def main():
    parser = argparse.ArgumentParser()
    for name in ("inputs", "batch", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--workers", required=True, type=int)
    parser.add_argument("--smoke", action="store_true")
    a = parser.parse_args()
    root = data(JOB if a.smoke else "z12/r55")
    output = data(root/("snapshot_smoke" if a.smoke else "results"))
    if (a.inputs, a.batch, a.output) != (data(root/"inputs"), data(root/"inputs/batch.json"), output):
        raise ValueError("paths")
    if not a.smoke and (os.getenv("Z55_CLOUD_RUNTIME") != "1" or os.getenv("Z12_JOB_ROOT") != str(root)):
        raise ValueError("cloud only")
    if not 1 <= a.workers <= (2 if a.smoke else 16):
        raise ValueError("workers")
    spec = json.loads(a.batch.read_bytes())
    if digest(data(a.inputs/"code.tar").read_bytes()) != spec["archive"]:
        raise ValueError("archive digest")
    if digest(Path(__file__).with_name("z55_prereg.md").read_bytes()) != PIN or spec["pin"] != PIN or len(set(GRID)) != K:
        raise ValueError("prereg")
    output.mkdir(exist_ok=True)
    if not a.smoke:
        data(output/"started").touch(exist_ok=False)
    execute(a, output, spec)


if __name__ == "__main__":
    main()
