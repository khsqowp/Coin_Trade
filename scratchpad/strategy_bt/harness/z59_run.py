from z59_data import DATES, OUT, PIN, path, np, pd, json, hashlib
from rm0_contract import TrialLedger, TrialRecord, TrialState
from time import process_time
from math import erfc, sqrt


def weights(a):
    o, c, q = a.transpose(2, 0, 1)
    ok = np.isfinite(a).all(2) & (a > 0).all(2)
    assert ok[:, 0].all()
    prior = np.vstack([np.zeros_like(ok[:1]), ok[:-1]])
    prior[:, 0] = True
    alt = prior.copy()
    alt[:, 0] = False
    btc = np.zeros_like(o)
    btc[:, 0] = 1
    def equal(mask):
        return mask / mask.sum(1, keepdims=True).clip(1)
    return ok, btc, equal(alt), equal(prior)


def signals(a, L, vote, lag=1, sign=1):
    ok, btc, alt, ew = weights(a)
    c = pd.DataFrame(np.where(ok, a[:, :, 1], np.nan))
    q = np.where(ok, a[:, :, 2], 0)
    b = c[0]
    ret = c.pct_change(fill_method=None).fillna(-1)
    idx = (1 + (alt * ret.to_numpy()).sum(1)).cumprod()
    idx = pd.Series(idx)
    ratio = idx / b
    dom = pd.Series(q[:, 0] / q.sum(1))
    votes = [sign * ratio.diff(L) > 0, ratio > ratio.rolling(L).mean(), dom.diff(L) < 0]
    for k in (20, 50):
        x = c.iloc[:, 1:]
        ma = x.rolling(k).mean()
        votes.append(2 * (x > ma).sum(axis=1) > ma.count(axis=1))
    choose = 2 * (sum(v.astype(int) for v in votes) + (votes[vote].astype(int) if vote < 5 else 0)) > (6 if vote < 5 else 5)
    calm = b.pct_change().rolling(L).std() * sqrt(365) < .8
    on = calm & idx.diff(L).where(choose, b.diff(L)).gt(0)
    return pd.Series(np.where(on, 1 + choose.astype(int), 0)).shift(lag, fill_value=0).to_numpy()


def daily(a, w, fee=.0006):
    ok, *_ = weights(a)
    o, c = [np.where(ok, v, 1.) for v in a.transpose(2, 0, 1)[:2]]
    # Missing opening execution leaves that allocation in cash.
    w = w * (np.isfinite(a[:, :, 0]) & (a[:, :, 0] > 0))
    intra = np.where(ok, c / o, 0.)
    cash = (1 - w.sum(1)).clip(0)
    end = w * intra
    nav = cash + end.sum(1)
    old = np.zeros_like(end)
    old[1:] = w[:-1] * np.where(ok[1:], o[1:] / o[:-1], 0)
    start = np.r_[1., cash[:-1]] + old.sum(1)
    denom = np.r_[1., nav[:-1]]
    gap = np.divide(start, denom, out=np.ones_like(start), where=denom > 0)
    drift = old / np.where(start > 0, start, 1)[:, None]
    net = gap * (1 - fee * abs(w - drift).sum(1)) * nav
    net[-1] -= gap[-1] * (1 - fee * abs(w[-1] - drift[-1]).sum()) * fee * end[-1].sum()
    return net - 1


def total(x):
    return float(np.prod(1+x) - 1)


def sharpe(x):
    return float(sqrt(365)*x.mean()/x.std()) if x.std() else 0.


def compare(x, y):
    z = x-y
    u = z-z.mean()
    v = u@u + sum(2*(1-k/8)*(u[k:]@u[:-k]) for k in range(1,8))
    h = len(z)//2
    return dict(excess=total(x)-total(y), ds=sharpe(x)-sharpe(y),
                halves=[total(x[:h])-total(y[:h]), total(x[h:])-total(y[h:])],
                p=.5*erfc(z.sum()/sqrt(2*v)) if v > 0 else 1.)


def run():
    if path(OUT / "ledger.json").exists():
        raise FileExistsError("one-shot ledger already exists")
    ledger = TrialLedger()
    rows = {}
    audit = []
    for i, d in enumerate(DATES):
        raw = path(OUT / f"{i}.npz").read_bytes()
        import io
        z = np.load(io.BytesIO(raw), allow_pickle=False)
        a = z["bars"]
        assert str(z["pin"]) == PIN and len(a) == len(d)
        ok, btc, alt, ew = weights(a)
        bench = [daily(a, w) for w in (btc, ew, .6*btc)]
        n = ok.sum(1)-1
        audit.append(dict(hash=hashlib.sha256(raw).hexdigest(), days=len(d),
                          breadth=[int(n.min()), float(np.median(n)), int(n.max())],
                          lost=int((ok[:-1] & ~ok[1:]).sum()), bench=list(map(total, bench))))
        for L in (7,14,21,35,60):
            for j in range(6):
                t = process_time()
                key = f"{L}-{j}"
                cid = hashlib.sha256(f"{PIN}:{key}:{i}".encode()).hexdigest()
                ledger.admit(cid)
                state = signals(a,L,j)
                w = btc*(state==1)[:,None] + alt*(state==2)[:,None]
                x = daily(a,w)
                annual = {}
                for year in d.year.unique():
                    m = d.year == year
                    annual[str(year)] = [float((x-bench[0])[m].sum()), total(x[m])-total(bench[0][m])]
                cell = dict(net=total(x), sr=sharpe(x), annual=annual,
                            tests=[compare(x,y) for y in bench], counts=np.bincount(state,minlength=3).tolist())
                rec = TrialRecord(cid, TrialState.SCREENED, cpu_seconds=process_time()-t)
                ledger.update(rec)
                cell.update(id=cid, state=rec.state.value, cpu=rec.cpu_seconds)
                rows.setdefault(key,[]).append(cell)
    assert ledger.summary()["cells_counted_in_denominator"] == 90
    with path(OUT / "ledger.json").open("x") as f:
        json.dump(dict(pin=PIN, audit=audit, rows=rows, summary=ledger.summary()), f, allow_nan=False)


if __name__ == "__main__":
    run()
