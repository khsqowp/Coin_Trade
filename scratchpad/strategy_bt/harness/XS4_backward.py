"""Frozen last-50 M2 configs on 2017-08..2018-12 BTC-quoted pairs priced in USDT. Prereg: docs/research/M4_PREREG_backward_alt_season.md."""
import csv, json, os, sys, zipfile; sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H + "/m2_job")
import numpy as np, engine as E, engine2 as X
ROOT = os.environ["TRADING_DATA_DIR"]; W = os.environ["W"]; EXT = ROOT + "/external/crypto/binance_spot_1h_all"
D0 = int(np.datetime64("2017-08-17", "D").astype(int)); END = np.datetime64("2019-01-01"); T = int(END.astype(int)) - D0 + 1
STABLE = set("USDC BUSD TUSD USDP PAX USDS USDSB DAI SUSD UST USTC FDUSD AEUR EUR GBP AUD BIDR IDRT BRL TRY RUB UAH NGN ZAR PAXG WBTC WBETH BKRW BVND VAI".split()) | {"T" + "RX"}
def read(root, files):
    o, c, v = (np.full(T * 24, np.nan) for _ in range(3))
    for f in files:
        with zipfile.ZipFile(f"{root}/zip/{f}") as y:
            for ln in y.read(y.namelist()[0]).decode().splitlines():
                p = ln.split(",")
                if p[0].isdigit():
                    h = int(p[0]) // 3600000 - D0 * 24
                    if 0 <= h < (T - 1) * 24: o[h], c[h], v[h] = float(p[1]), float(p[4]), float(p[7])
    return o, c, v
def filesets(root, quote):
    man = list(csv.reader(open(f"{root}/MANIFEST.csv")))[1:]; assert all(m[1] == "OK" for m in man); out = {}
    for m in man:
        f = m[0].split("/")[-1]
        if f[-11:-4] <= "2018-12": out.setdefault(f.split(quote + "-1h-")[0], []).append(f)
    return out
def build():
    bo, bc, bv = read(EXT, filesets(EXT, "USDT")["BTC"]); src = {"BTC": (bo, bc, bv)}
    root = ROOT + "/external/crypto/binance_spot_1h_all_BTC"
    for s, fs in sorted(filesets(root, "BTC").items()):
        if s in STABLE or s == "BTC": continue
        o, c, v = read(root, fs); src[s] = (o * bo, c * bc, v * bc)
    names, C, PX, Q = [], [], [], []
    for s, (o, c, v) in src.items():
        ok = np.flatnonzero(~np.isnan(c) & ~np.isnan(o))
        if not len(ok): continue
        for seg, part in enumerate(np.split(ok, np.flatnonzero(np.diff(ok) > 72) + 1)):
            a, z = part[0], part[-1]; ks = np.arange(-(-a // 4), z // 4 + 1)
            if not len(ks): continue
            cc, px, q = np.full(T * 6, np.nan), np.full((3, T * 6), np.nan), np.full(T, np.nan)
            cc[ks] = c[part[np.searchsorted(part, np.minimum(4 * ks + 3, z), "right") - 1]]; cc[ks[-1]] = c[z]
            for j in range(3):
                t = 4 * ks + j; i = np.searchsorted(part, t); px[j, ks] = np.where(i < len(part), o[part[np.minimum(i, len(part) - 1)]], c[z])
            day = part // 24; q[np.unique(day)] = 0; np.add.at(q, day, v[part])
            names.append(f"{s}#{seg}"); C.append(cc); PX.append(px); Q.append(q)
    return names, np.array(C).T, np.array(PX).transpose(1, 2, 0), np.array(Q).T
if __name__ == "__main__":
    A, c, px, q = build(); B = A.index("BTC#0"); days = np.datetime64("1970-01-01", "D") + D0 + np.arange(T)
    m2 = np.load(W + "/m2_panel.npz"); mb = [str(a) for a in m2["assets"]].index("BTC#0"); n = (T - 1) * 6; off = D0 - int(m2["day0"]); assert off >= 0
    ref = m2["c"][off * 6: off * 6 + n, mb]; g = ~np.isnan(ref) & ~np.isnan(c[:n, B]); diff = float(np.abs(c[:n, B][g] / ref[g] - 1).max()); print("BTC parity max diff", diff, "bars", int(g.sum())); assert diff < 1e-6 and g.sum() > 2900
    picks = np.load(W + "/results_m2/oos.npz")["picks"][-1]; cfg = X.CFG[picks]
    a1 = np.load(W + "/m1_panel.npz"); names1 = [str(a) for a in a1["assets"]]; cut = int(END.astype(int)) - int(a1["day0"])
    overlap = {a.split("#")[0] for k, a in enumerate(names1) if not np.isnan(a1["c"][:cut, k]).all()} - {"BTC"}
    keep = np.array([a.split("#")[0] not in overlap for a in A]); print("assets", len(A), "without USDT-pair overlap", int(keep.sum()))
    bd = np.repeat(days, 6); t = np.flatnonzero((bd >= np.datetime64("2017-10-15")) & (bd <= np.datetime64("2018-12-31")))
    def run(h=1, cost=.002, rng=None, sel=slice(None), detail=False):
        cs, ps, qs = c[:, sel], px[:, :, sel], q[:, sel]; b = [a for a in np.array(A)[sel]].index("BTC#0")
        F = X.features(X.lagpx(ps, cs, h), cs, qs, b, days, rng); _, D, Ex, _ = E.sim(F, cfg, cost, 0, 0., True)
        nav = np.exp(np.cumsum(D[:, t].astype(float), 1)).mean(0); x = np.diff(np.log(np.r_[1., nav])); x[0] += np.log(1 - cost * Ex[:, t[0]].mean())
        bt = np.log1p(F["ret"][t, b].astype(float)); bt[0] += np.log(1 - cost)
        return (x, bt, Ex[:, t].mean(0), F) if detail else (x, bt)
    x, bt, ex, F = run(detail=True); e = x - bt; p = E.boot_p(X.daily(e), np.random.default_rng(41))
    null = [float(run(rng=np.random.default_rng([42, r]))[0].sum()) for r in range(500)]; pn = float((1 + sum(v >= x.sum() for v in null)) / 501)
    st = {k: float((lambda r: (r[0] - r[1]).sum())(run(**kw))) for k, kw in dict(cost40=dict(cost=.004), lag4h=dict(h=4), no_overlap=dict(sel=keep)).items()}
    yr = bd[t].astype("datetime64[Y]").astype(int) + 1970; yl = lambda v: {int(y): float(np.expm1(v[yr == y].sum())) for y in np.unique(yr)}
    mdd = lambda v: float(np.exp((np.r_[0, np.cumsum(v)] - np.maximum.accumulate(np.r_[0, np.cumsum(v)])).min()) - 1)
    elig = F["cnt"].max(0)[t[::6]]
    cr = {"1_growth": p <= .05, "2_selection_null": pn <= .05, "3_stress": st["cost40"] > 0 and st["lag4h"] > 0, "4_no_overlap": st["no_overlap"] > 0, "5_bear2018": yl(x)[2018] - yl(bt)[2018] >= .15}
    res = dict(strategy_total=float(np.exp(x.sum())), btc_total=float(np.exp(bt.sum())), mdd=mdd(x), btc_mdd=mdd(bt), p_growth=p, p_selection=pn, excess_log=float(e.sum()), stress=st, year_strategy=yl(x), year_btc=yl(bt), mean_exposure=float(ex.mean()), eligible_median=float(np.median(elig)), null_q=np.quantile(null, [.05, .5, .95]).tolist(), criteria={k: bool(v) for k, v in cr.items()}, verdict="PASS" if all(cr.values()) else "FAIL")
    json.dump(res, open(W + "/m4_results.json", "w"), indent=1); print(json.dumps(res))
