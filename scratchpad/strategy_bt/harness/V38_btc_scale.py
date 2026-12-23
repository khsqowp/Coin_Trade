"""V38 BTC exposure scaling (0..2x). Prereg: docs/research/V38_PREREG_btc_scaling.md"""
import hashlib, json, os, pickle, zipfile
import numpy as np
import pandas as pd

ROOT = '/home/noroot/CODE/Coin_Trade'
TD = os.environ['TRADING_DATA_DIR']
assert TD == ROOT + '/trading_data', TD
CUT = pd.Timestamp('2023-11-06')
OUT_DIR = os.path.join(TD, 'cache', 'v38_train')
OUT = os.path.join(OUT_DIR, 'results.json')
PREREG = os.path.join(ROOT, 'docs/research/V38_PREREG_btc_scaling.md')
BINANCE = os.path.join(TD, 'external/crypto/binance_spot_1d_all/zip')
COSTS = {'c10': 0.0010, 'c20': 0.0020}
LAGS = (1, 2)
PRIMARY = ('L2', 'c20')
BORROW = 0.10 / 365
BLOCK, B, SEED, K_BONF = 30, 5000, 20261224, 12
PERIODS = {'P1': ('2020-03-01', '2021-12-31'), 'P2': ('2022-01-01', '2023-11-05'),
           'P3': ('2017-08-17', '2019-12-31')}
# id -> (kind, parameter, cap). vt: clip(sigma*/sigma, 0, cap); gate: m*share; cmb: share*vt
CONFIGS = {
    'VT_40_c2': ('vt', 0.40, 2), 'VT_60_c2': ('vt', 0.60, 2), 'VT_80_c2': ('vt', 0.80, 2),
    'VT_40_c1': ('vt', 0.40, 1), 'VT_60_c1': ('vt', 0.60, 1), 'VT_80_c1': ('vt', 0.80, 1),
    'GATE_m1': ('gate', 1.0, 1), 'GATE_m2': ('gate', 2.0, 2),
    'CMB_60_c2': ('cmb', 0.60, 2), 'CMB_80_c2': ('cmb', 0.80, 2),
    'CMB_60_c1': ('cmb', 0.60, 1), 'CMB_80_c1': ('cmb', 0.80, 1),
}
NEIGH = {
    'VT_40_c2': ['VT_60_c2'], 'VT_60_c2': ['VT_40_c2', 'VT_80_c2'], 'VT_80_c2': ['VT_60_c2'],
    'VT_40_c1': ['VT_60_c1'], 'VT_60_c1': ['VT_40_c1', 'VT_80_c1'], 'VT_80_c1': ['VT_60_c1'],
    'GATE_m1': ['GATE_m2'], 'GATE_m2': ['GATE_m1'],
    'CMB_60_c2': ['CMB_80_c2'], 'CMB_80_c2': ['CMB_60_c2'],
    'CMB_60_c1': ['CMB_80_c1'], 'CMB_80_c1': ['CMB_60_c1'],
}


def load_panel():
    o = pickle.load(open(os.path.join(TD, 'cache/v25_train/panel.pkl'), 'rb'))
    c = o['C']['BTCUSDT'].astype(float)
    f = o['F']['BTCUSDT'].astype(float)
    c.index = pd.to_datetime(c.index)
    f.index = pd.to_datetime(f.index)
    del o
    m = c.index < CUT
    c = c[m].sort_index()
    f = f[m].reindex(c.index)
    assert c.notna().all() and f.notna().all() and c.index.max() < CUT
    return c, f


def load_early():
    frames = []
    for y, mo in [(y, mo) for y in (2017, 2018, 2019) for mo in range(1, 13) if (y, mo) >= (2017, 8)]:
        fn = f'{BINANCE}/BTCUSDT-1d-{y}-{mo:02d}.zip'
        with zipfile.ZipFile(fn) as z:
            with z.open(z.namelist()[0]) as fh:
                frames.append(pd.read_csv(fh, header=None, usecols=[0, 4]))
    raw = pd.concat(frames)
    raw[0] = pd.to_numeric(raw[0], errors='coerce')
    raw[4] = pd.to_numeric(raw[4], errors='coerce')
    raw = raw.dropna()
    idx = pd.to_datetime(raw[0].astype('int64'), unit='ms').dt.normalize()
    s = pd.Series(raw[4].values, index=idx).sort_index()
    s = s[~s.index.duplicated()]
    s = s[(s.index >= '2017-08-17') & (s.index <= '2019-12-31')].astype(float)
    assert s.index.max() <= pd.Timestamp('2019-12-31')
    return s


def signals(c):
    r = c.pct_change()
    sig = r.rolling(30).std() * np.sqrt(365)
    ind = []
    for n in (50, 100, 200):
        ma = c.rolling(n).mean()
        ind.append((c > ma).astype(float).where(ma.notna(), 1.0))
    mom = c.shift(30)
    ind.append((c > mom).astype(float).where(mom.notna(), 1.0))
    share = sum(ind) / 4.0
    return r, sig, share


def exposure(cfg, sig, share):
    kind, p, cap = CONFIGS[cfg]
    if kind == 'gate':
        e = p * share
    else:
        vs = (p / sig).clip(0, cap).where(sig.notna(), 1.0)
        e = vs if kind == 'vt' else share * vs
    return e.clip(0, cap)


def run(e, r, f, lag, cost):
    a = e.shift(lag).fillna(1.0)
    prev = a.shift(1).fillna(1.0)
    pnl = a * r - cost * (a - prev).abs() - (a - 1).clip(lower=0) * f
    return pnl.dropna(), a


def metr(ret):
    eq = (1 + ret).cumprod()
    days = (ret.index[-1] - ret.index[0]).days
    cagr = float(eq.iloc[-1] ** (365.0 / days) - 1)
    mdd = float((eq / eq.cummax() - 1).min())
    return cagr, mdd


def boot_p(d, rng):
    d = np.asarray(d, float)
    x = d - d.mean()
    n = len(x)
    nb = int(np.ceil(n / BLOCK))
    obs = float(d.mean())
    means = np.empty(B)
    for i in range(0, B, 500):
        k = min(500, B - i)
        st = rng.integers(0, n - BLOCK + 1, size=(k, nb))
        idx = (st[:, :, None] + np.arange(BLOCK)).reshape(k, -1)[:, :n]
        means[i:i + k] = x[idx].mean(axis=1)
    return float((means >= obs).mean())


def slice_p(s, pname):
    a, b = PERIODS[pname]
    return s[(s.index >= a) & (s.index <= b)]


def main():
    panel_c, panel_f = load_panel()
    early_c = load_early()
    src = {'panel': (panel_c, panel_f), 'early': (early_c, pd.Series(BORROW, index=early_c.index))}
    sig_src = {k: signals(c) for k, (c, _) in src.items()}
    # self-checks: hold path equals BTC returns; exposure bounds hold
    for k, (c, f) in src.items():
        r, _, _ = sig_src[k]
        pnl, _ = run(pd.Series(1.0, index=c.index), r, f, 2, 0.0)
        assert np.allclose(pnl.values, r.dropna().values), k
    btc = {}
    for pname in PERIODS:
        sname = 'early' if pname == 'P3' else 'panel'
        r = sig_src[sname][0]
        btc[pname] = metr(slice_p(r, pname).dropna())
    results = {'prereg_sha256': hashlib.sha256(open(PREREG, 'rb').read()).hexdigest(),
               'n_panel_rows': int(len(panel_c)), 'panel_first': str(panel_c.index.min().date()),
               'n_early_rows': int(len(early_c)), 'early_first': str(early_c.index.min().date()),
               'early_last': str(early_c.index.max().date()), 'btc_hold': {}, 'configs': {}}
    for pname, (cg, mg) in btc.items():
        results['btc_hold'][pname] = {'cagr': cg, 'mdd': mg}
    crit_all = {}
    boot_all = {}
    for cfg in CONFIGS:
        results['configs'][cfg] = {'cells': {}}
        for lag in LAGS:
            for cname, cost in COSTS.items():
                key = f'L{lag}_{cname}'
                cell = {}
                for sname, (c, f) in src.items():
                    r, sig, share = sig_src[sname]
                    e = exposure(cfg, sig, share)
                    assert e.dropna().between(0, CONFIGS[cfg][2]).all()
                    pnl, a = run(e, r, f, lag, cost)
                    pers = [p for p in PERIODS if (p == 'P3') == (sname == 'early')]
                    for pname in pers:
                        sp, sb = slice_p(pnl, pname), slice_p(r, pname).dropna()
                        cs, ms = metr(sp)
                        cb, mb = btc[pname]
                        cell[pname] = {'cagr': cs, 'mdd': ms, 'btc_cagr': cb, 'btc_mdd': mb,
                                       'crit': bool(cs > cb and ms >= mb),
                                       'mean_exposure': float(a[sp.index].mean()),
                                       'share_above_1': float((a[sp.index] > 1).mean())}
                    if sname == 'panel':
                        d = pd.concat([slice_p(pnl - r, "P1"), slice_p(pnl - r, "P2")])
                        d = d[(d.index >= '2020-03-01') & (d.index <= '2023-11-05')]
                        pv = boot_p(d.values, np.random.default_rng(SEED))
                        cell['p_boot_P1P2'] = pv
                        cell['p_adj_P1P2'] = min(1.0, K_BONF * pv)
                    else:
                        d = slice_p(pnl - r, 'P3')
                        cell['p_boot_P3'] = boot_p(d.values, np.random.default_rng(SEED))
                results['configs'][cfg]['cells'][key] = cell
    # verdict on primary cell
    pk = f'L{PRIMARY[0][1]}_{PRIMARY[1]}'
    crit = {cfg: all(results['configs'][cfg]['cells'][pk][p]['crit'] for p in PERIODS) for cfg in CONFIGS}
    verdict_rows = {}
    any_pass = False
    for cfg in CONFIGS:
        cell = results['configs'][cfg]['cells'][pk]
        nb = NEIGH[cfg]
        nb_frac = sum(crit[n] for n in nb) / len(nb)
        passed = bool(crit[cfg] and nb_frac >= 0.7 and cell['p_adj_P1P2'] < 0.05)
        any_pass = any_pass or passed
        verdict_rows[cfg] = {'crit_all_periods': crit[cfg], 'neighbour_frac': nb_frac,
                             'p_adj_P1P2': cell['p_adj_P1P2'], 'pass': passed}
    results['primary_cell'] = pk
    results['pass_table'] = verdict_rows
    results['verdict'] = 'PASS' if any_pass else 'REJECT'
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(results, fh, indent=1, ensure_ascii=False)
    print('verdict', results['verdict'], 'rows panel', len(panel_c), 'early', len(early_c))
    for cfg, v in verdict_rows.items():
        c_ = results['configs'][cfg]['cells'][pk]
        print(f"{cfg:10s} crit={int(v['crit_all_periods'])} nb={v['neighbour_frac']:.2f} "
              f"p_adj={v['p_adj_P1P2']:.3f} pass={int(v['pass'])} "
              f"P1 cagr={c_['P1']['cagr']:.3f}/{c_['P1']['btc_cagr']:.3f} mdd={c_['P1']['mdd']:.3f}/{c_['P1']['btc_mdd']:.3f} "
              f"P2 cagr={c_['P2']['cagr']:.3f}/{c_['P2']['btc_cagr']:.3f} mdd={c_['P2']['mdd']:.3f}/{c_['P2']['btc_mdd']:.3f} "
              f"P3 cagr={c_['P3']['cagr']:.3f}/{c_['P3']['btc_cagr']:.3f} mdd={c_['P3']['mdd']:.3f}/{c_['P3']['btc_mdd']:.3f}")


if __name__ == '__main__':
    main()
