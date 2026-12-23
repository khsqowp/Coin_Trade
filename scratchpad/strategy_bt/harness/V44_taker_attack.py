#!/usr/bin/env python3
"""V44 attack runner. Frozen spec: docs/research/V44_PREREG_taker_attack.md (2026-12-24).
Own loaders and backtest. Only shared code: forward_score_rot.excluded (exclusion rule).
Opens only files whose YYYY-MM (file name) is inside the prereg window. Writes trading_data/cache/v44_train/results.json."""
import json
import math
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
from forward_score_rot import excluded  # noqa: E402  exclusion rule only

TD = Path(os.environ['TRADING_DATA_DIR'])
UM_K = TD / 'external/crypto/binance_um_klines_1d_all/zip'
UM_F = TD / 'external/crypto/binance_um_funding_all/zip'
SP_K = TD / 'external/crypto/binance_spot_1d_all/zip'
V42_RES = TD / 'cache/v42_train/results.json'
OUT = TD / 'cache/v44_train'

END = pd.Timestamp('2023-10-31')
ANCHOR = pd.Timestamp('2020-03-01')
K, W, NTOP, LB = 10, 28, 45, 30
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), pd.Timestamp('2023-10-30'))
FULL = (ANCHOR, H2[1])
SP_START = pd.Timestamp('2018-02-01')
SP_END = pd.Timestamp('2019-12-31')
SH1 = (SP_START, pd.Timestamp('2018-12-31'))
SH2 = (pd.Timestamp('2019-01-01'), SP_END)
SFULL = (SP_START, SP_END)
FEES = {'10bp': 0.001, '20bp': 0.002}
K_RE = re.compile(r'^(.+)-1d-(\d{4})-(\d{2})\.zip$')
F_RE = re.compile(r'^(.+)-fundingRate-(\d{4})-(\d{2})\.zip$')
STABLE = {'USDC', 'TUSD', 'PAX', 'BUSD', 'USDS', 'DAI', 'USDP', 'EUR', 'GBP', 'AUD', 'TRY',
          'BRL', 'RUB', 'UAH', 'NGN', 'BIDR', 'IDRT', 'ZAR', 'BVND'}
LEV_RE = re.compile(r'(UP|DOWN|BULL|BEAR)$')
D1, D2, D90 = pd.Timedelta(days=1), pd.Timedelta(days=2), pd.Timedelta(days=90)


def files_in(folder, rx, lo, hi):
    """Names only: a file is opened later only if its YYYY-MM is inside [lo, hi]."""
    out = []
    for f in sorted(folder.iterdir()):
        m = rx.match(f.name)
        if m and lo <= (int(m.group(2)), int(m.group(3))) <= hi:
            out.append((m.group(1), f))
    return out


def read_kline(path):
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None, usecols=[0, 1, 4, 7, 10])
    raw.columns = ['ts', 'open', 'close', 'qv', 'tbqv']
    raw = raw.apply(pd.to_numeric, errors='coerce').dropna(subset=['ts'])
    ts = raw['ts'].to_numpy(float)
    ts = np.where(ts > 1e14, ts / 1000.0, ts)
    raw.index = pd.to_datetime(ts.astype('int64'), unit='ms').normalize()
    return raw.drop(columns='ts')


def stack(frames):
    d = pd.concat(frames)
    return d[~d.index.duplicated(keep='last')].sort_index()


def wide(per, idx):
    return {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx)
            for c in ('open', 'close', 'qv', 'tbqv')}


def pit(C, Q, n=NTOP, floor=None):
    have = C.notna() & (C.notna().cumsum() >= LB)
    med = Q.where(have).rolling(LB, min_periods=LB).median().where(have)
    if floor is not None:
        med = med.where(med >= floor)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= n) & med.notna()), med


def signal(S):
    return S.rolling(W, min_periods=W).mean()


def targets(score, M, dec, cols):
    pos = {c: i for i, c in enumerate(cols)}
    out = {}
    for t in dec:
        x = score.loc[t]
        xs = x[M.loc[t] & x.notna()]
        tg = np.zeros(len(cols))
        if len(xs) >= 2 * K:
            srt = xs.sort_values(kind='mergesort')
            lo = [pos[c] for c in srt.index[:K]]
            hi = [pos[c] for c in srt.index[-K:]]
            tg[hi] = 0.5 / K
            tg[lo] = -0.5 / K
        out[t] = tg
    return out


def make_sched(tg, idx, lag, M, SIG, ADV):
    pos_of = {t: i for i, t in enumerate(idx)}
    sched = {}
    for t, e in tg.items():
        k = pos_of[t] + lag
        if k <= len(idx) - 2:
            sched[k] = (e, M.loc[t].to_numpy(bool), SIG.loc[t].to_numpy(float), ADV.loc[t].to_numpy(float))
    return sched


def backtest(sched, P, Fv):
    T, n = P.shape
    w = np.zeros(n)
    keys = ('gross', 'fund', 'turn', 'miss', 'stress', 'gL', 'gS', 'fL', 'fS', 'tL', 'tS',
            'mkt', 'expL', 'expS', 'active')
    o = {key: np.zeros(T) for key in keys}
    contrib = np.zeros((T, n))
    dwd, decinfo = {}, {}
    charged = np.zeros(n, dtype=bool)
    mask = np.zeros(n, dtype=bool)
    for k in range(T - 1):
        if k in sched:
            e, msk, sg, av = sched[k]
            dw = np.abs(e - w)
            o['turn'][k] = dw.sum()
            o['tL'][k] = np.abs(np.maximum(e, 0) - np.maximum(w, 0)).sum()
            o['tS'][k] = np.abs(np.minimum(e, 0) - np.minimum(w, 0)).sum()
            dwd[k] = dw
            decinfo[k] = (sg, av)
            mask = msk
            w = e.copy()
        p0, p1 = P[k], P[k + 1]
        ok = np.isfinite(p0) & np.isfinite(p1) & (p0 > 0)
        ret = np.where(ok, p1 / np.where(ok, p0, 1.0) - 1.0, 0.0)
        miss = (w != 0) & ~ok
        o['miss'][k] = miss.sum()
        o['stress'][k] = 0.5 * np.abs(w[miss & ~charged]).sum()
        charged = (charged | miss) & (w != 0)
        cw = w * ret
        contrib[k] = cw
        o['gross'][k] = cw.sum()
        o['fund'][k] = -(w @ Fv[k])
        pos, neg = w > 0, w < 0
        o['gL'][k] = cw[pos].sum()
        o['gS'][k] = cw[neg].sum()
        o['fL'][k] = -(w[pos] @ Fv[k][pos])
        o['fS'][k] = -(w[neg] @ Fv[k][neg])
        o['expL'][k] = w[pos].sum()
        o['expS'][k] = w[neg].sum()
        mm = mask & ok
        o['mkt'][k] = ret[mm].mean() if mm.any() else 0.0
        o['active'][k] = float((w != 0).any())
    o['contrib'], o['dwd'], o['decinfo'] = contrib, dwd, decinfo
    return o


def net_of(o, fee):
    return o['gross'] + o['fund'] - fee * o['turn']


def comp(x, dates, rng):
    m = (dates >= rng[0]) & (dates <= rng[1])
    return float(np.prod(1.0 + x[m]) - 1.0)


def block_test(x, dates, rng):
    m = (dates >= rng[0]) & (dates <= rng[1])
    bid = np.asarray((dates[m] - ANCHOR).days) // 7
    blocks = pd.Series(x[m]).groupby(bid).sum().to_numpy()
    t = blocks.mean() / (blocks.std(ddof=1) / math.sqrt(len(blocks)))
    return float(t), float(stats.t.sf(t, len(blocks) - 1)), int(len(blocks))


def close(a, b):
    return abs(a - b) <= max(1e-9, 1e-6 * abs(b))


def impact_series(o, A, T):
    imp, bad = np.zeros(T), 0
    for k, dw in o['dwd'].items():
        sg, av = o['decinfo'][k]
        held = dw > 0
        with np.errstate(all='ignore'):
            term = dw * sg * np.sqrt(A * dw / av)
        good = held & np.isfinite(term)
        bad += int((held & ~np.isfinite(term)).sum())
        imp[k] = term[good].sum()
    return imp, bad


def J(o):
    if isinstance(o, dict):
        return {str(k): J(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [J(v) for v in o]
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (np.floating, float)):
        return float(o)
    if isinstance(o, pd.Timestamp):
        return str(o.date())
    return o


def spot_ok(sym):
    if not sym.endswith('USDT'):
        return False
    b = sym[:-4]
    return bool(b) and b != 'USDT' and b not in STABLE and not LEV_RE.search(b)


def load_um():
    frames, opened = {}, []
    for sym, f in files_in(UM_K, K_RE, (0, 0), (2023, 10)):
        if not sym.endswith('USDT') or excluded(sym, 'f12'):
            continue
        opened.append(f.name)
        frames.setdefault(sym, []).append(read_kline(f))
    per = {}
    for s, lst in frames.items():
        d = stack(lst)
        per[s] = d[d.index <= END]
    idx = pd.date_range(min(d.index.min() for d in per.values()), END, freq='D')
    return per, idx, opened


def load_funding(cols, idx):
    per, opened = {}, []
    for sym, f in files_in(UM_F, F_RE, (0, 0), (2023, 10)):
        if sym not in cols:
            continue
        opened.append(f.name)
        with zipfile.ZipFile(f) as z:
            with z.open(z.namelist()[0]) as fh:
                df = pd.read_csv(fh)
        day = pd.DatetimeIndex(pd.to_datetime(df['calc_time'].astype('int64'), unit='ms').dt.normalize())
        s = pd.Series(df['last_funding_rate'].astype(float).to_numpy(), index=day)
        per.setdefault(sym, []).append(s.groupby(level=0).sum())
    out = {s: pd.concat(lst).groupby(level=0).sum() for s, lst in per.items()}
    F = pd.DataFrame(out).reindex(index=idx, columns=cols).fillna(0.0)
    return F, opened


def max_ym(names, rx):
    yms = [int(m.group(2)) * 100 + int(m.group(3)) for m in (rx.match(n) for n in names) if m]
    return max(yms) if yms else None


def main():
    per, idx, um_opened = load_um()
    dates = pd.DatetimeIndex(idx)
    WD = wide(per, idx)
    O, C, Q, TB = WD['open'], WD['close'], WD['qv'], WD['tbqv']
    cols = list(C.columns)
    Fdf, f_opened = load_funding(cols, idx)
    assert idx.max() <= END
    Ov, Cv, Fv = O.to_numpy(float), C.to_numpy(float), Fdf.to_numpy(float)
    S = (TB / Q).where(Q > 0)
    X = signal(S)
    M, ADV = pit(C, Q)
    SIG = np.log(C / C.shift(1)).rolling(W, min_periods=W).std()
    MOM = C / C.shift(W) - 1
    dec_all = [t for t in idx if t >= ANCHOR and t + D2 <= END]
    dec0 = [t for t in dec_all if (t - ANCHOR).days % 7 == 0]
    T = len(idx)

    def hv(x):
        return {'H1': comp(x, dates, H1), 'H2': comp(x, dates, H2)}

    def broke_halves(hh):
        return hh['H1'] <= 0 or hh['H2'] <= 0

    tg0 = targets(X, M, dec0, cols)
    base = backtest(make_sched(tg0, idx, 1, M, SIG, ADV), Ov, Fv)
    base2 = backtest(make_sched(tg0, idx, 2, M, SIG, ADV), Ov, Fv)
    base0 = backtest(make_sched(tg0, idx, 0, M, SIG, ADV), Cv, Fv)
    x20 = net_of(base, FEES['20bp'])
    mF = (dates >= FULL[0]) & (dates <= FULL[1])
    tests = {}

    # T1 reproduction of V42 C_W28_K10_s+
    ref_all = json.loads(V42_RES.read_text(encoding='utf-8'))
    ref = ref_all['configs']['C_W28_K10_s+']
    diffs = []
    for lag_name, o in (('next_open', base), ('plus1d', base2)):
        for fk, fee in FEES.items():
            x = net_of(o, fee)
            for h, rng in (('H1', H1), ('H2', H2)):
                mine = comp(x, dates, rng)
                r = ref['cells'][f'{fk}|{lag_name}'][h]['ret']
                if not close(mine, r):
                    diffs.append([f'{fk}|{lag_name}', h, mine, r])
    bt, bp, nb = block_test(net_of(base, FEES['10bp']), dates, FULL)
    tu = base['turn'][mF]
    checks = {'block_t': (bt, ref['block_t']), 'block_p': (bp, ref['block_p']),
              'gross_full': (comp(base['gross'], dates, FULL), ref['gross_full']),
              'funding_full_sum': (float(base['fund'][mF].sum()), ref['funding_full_sum']),
              'avg_turnover': (float(tu.sum() / max(1, (tu > 0).sum())), ref['avg_turnover_per_reb'])}
    for name, (a, b) in checks.items():
        if not close(a, b):
            diffs.append([name, a, b])
    if int(base['miss'].sum()) != ref['missing_opens']:
        diffs.append(['missing_opens', int(base['miss'].sum()), ref['missing_opens']])
    if nb != ref['n_blocks']:
        diffs.append(['n_blocks', nb, ref['n_blocks']])
    tests['T1'] = {'verdict': 'BROKEN' if diffs else 'SURVIVES', 'diffs': diffs,
                   'symbols_um': len(cols), 'ref_symbols': ref_all['n_symbols']}

    # T2 look-ahead and fill timing
    rng44 = np.random.default_rng(44)
    picks = sorted(rng44.choice(len(dec_all), size=50, replace=False).tolist())
    leak_bad = []
    for p in picks:
        t = dec_all[p]
        xt = signal(S.loc[:t]).loc[t].to_numpy(float)
        mt = pit(C.loc[:t], Q.loc[:t])[0].loc[t].to_numpy(bool)
        if not (np.allclose(xt, X.loc[t].to_numpy(float), atol=1e-12, equal_nan=True)
                and (mt == M.loc[t].to_numpy(bool)).all()):
            leak_bad.append(str(t.date()))
    h2_l1, h2_l2 = hv(x20), hv(net_of(base2, FEES['20bp']))
    tests['T2'] = {'verdict': 'BROKEN' if (leak_bad or broke_halves(h2_l1) or broke_halves(h2_l2)) else 'SURVIVES',
                   'leak_mismatch_dates': leak_bad, 'L1_20bp': h2_l1, 'L2_20bp': h2_l2,
                   'L0_close_fill_reference': hv(net_of(base0, FEES['20bp']))}

    # T3 rebalance offsets
    off_net = {}
    for k in range(7):
        dk = [t for t in dec_all if (t - ANCHOR).days % 7 == k]
        ob = backtest(make_sched(targets(X, M, dk, cols), idx, 1, M, SIG, ADV), Ov, Fv)
        off_net[k] = {f: net_of(ob, fee) for f, fee in FEES.items()}
    avg7 = np.mean([off_net[k]['20bp'] for k in range(7)], axis=0)
    avg3 = np.mean([off_net[k]['20bp'] for k in (0, 2, 4)], axis=0)
    per_off = {k: {f: hv(off_net[k][f]) for f in FEES} for k in range(7)}
    b3 = (any(broke_halves(per_off[k]['20bp']) for k in range(7))
          or broke_halves(hv(avg7)) or broke_halves(hv(avg3)))
    tests['T3'] = {'verdict': 'BROKEN' if b3 else 'SURVIVES', 'per_offset': per_off,
                   'avg7_20bp': hv(avg7), 'avg3_offsets_0_2_4_20bp': hv(avg3)}

    # T4 delisting and exit losses
    h4a = hv(x20 - base['stress'])
    last_bar = pd.Series({c: (C[c].dropna().index.max() if C[c].notna().any() else pd.NaT) for c in cols})
    ended = last_bar < (END - D1)
    M4 = M.copy()
    for t in dec0:
        M4.loc[t] = M.loc[t] & ~(ended & (last_bar <= t + D90))
    o4 = backtest(make_sched(targets(X, M4, dec0, cols), idx, 1, M4, SIG, ADV), Ov, Fv)
    h4b = hv(net_of(o4, FEES['20bp']))
    share_ended = float(base['contrib'][:, ended.to_numpy()].sum() / base['contrib'].sum())
    tests['T4'] = {'verdict': 'BROKEN' if (broke_halves(h4a) or broke_halves(h4b)) else 'SURVIVES',
                   'stress_50pct_terminal_loss_20bp': h4a, 'drop_soon_delisted_20bp': h4b,
                   'missing_open_name_days': int(base['miss'].sum()), 'n_names_ended_before_END': int(ended.sum()),
                   'gross_pnl_share_from_ended_names': share_ended}

    # T5 concentration
    tot = base['contrib'].sum(axis=0)
    drop = [cols[i] for i in np.argsort(-tot)[:3]]
    M5 = M.copy()
    M5.loc[:, drop] = False
    h5a = hv(net_of(backtest(make_sched(targets(X, M5, dec0, cols), idx, 1, M5, SIG, ADV), Ov, Fv), FEES['20bp']))
    cand = np.where(mF)[0]
    best10 = cand[np.argsort(-x20[cand])][:10]
    xb = x20.copy()
    xb[best10] = 0.0
    comp_wo10 = comp(xb, dates, FULL)
    legL = base['gL'] + base['fL'] - FEES['20bp'] * base['tL'] - base['expL'] * base['mkt']
    legS = base['gS'] + base['fS'] - FEES['20bp'] * base['tS'] - base['expS'] * base['mkt']
    sumL, sumS = float(legL[mF].sum()), float(legS[mF].sum())
    gross_hv = hv(base['gross'])
    b5 = (broke_halves(h5a) or comp_wo10 <= 0 or sumL <= 0 or sumS <= 0
          or gross_hv['H1'] <= 0 or gross_hv['H2'] <= 0 or comp(base['gross'], dates, FULL) <= 0)
    tests['T5'] = {'verdict': 'BROKEN' if b5 else 'SURVIVES', 'drop_top3_names': drop, 'drop_top3_20bp': h5a,
                   'drop_best10_days_full_20bp': comp_wo10,
                   'leg_market_adj_sum_full_20bp': {'long': sumL, 'short': sumS},
                   'gross_price_only': gross_hv,
                   'funding_total_full': float(base['fund'][mF].sum()),
                   'gross_total_full': float(base['gross'][mF].sum())}

    # T6 liquidity and capacity
    Mf1, _ = pit(C, Q, floor=1e6)
    Mf2, _ = pit(C, Q, floor=1e7)
    M30, _ = pit(C, Q, n=30)
    res6 = {}
    for name, Mx in (('floor_1M', Mf1), ('floor_10M', Mf2), ('top30', M30)):
        ox = backtest(make_sched(targets(X, Mx, dec0, cols), idx, 1, Mx, SIG, ADV), Ov, Fv)
        res6[name] = hv(net_of(ox, FEES['20bp']))
    cap = {}
    for A in (1e4, 1e5, 1e6):
        imp, bad = impact_series(base, A, T)
        cap[str(int(A))] = {**hv(x20 - imp), 'bad_impact_terms': bad}
    b6 = any(broke_halves(v) for v in res6.values()) or broke_halves(cap['100000'])
    tests['T6'] = {'verdict': 'BROKEN' if b6 else 'SURVIVES', 'variants_20bp': res6, 'capacity_20bp_impact': cap}

    # T7 cheap explanations
    rh = {'momentum': [], 'size': [], 'lowvol': []}
    R = pd.DataFrame(np.nan, index=X.index, columns=X.columns)
    for t in dec0:
        D = pd.DataFrame({'x': X.loc[t], 'mom': MOM.loc[t], 'size': np.log(ADV.loc[t]),
                          'lowvol': -SIG.loc[t]}).replace([np.inf, -np.inf], np.nan)
        D = D[M.loc[t]].dropna()
        if len(D) >= 10:
            rh['momentum'].append(D['x'].corr(D['mom'], method='spearman'))
            rh['size'].append(D['x'].corr(D['size'], method='spearman'))
            rh['lowvol'].append(D['x'].corr(D['lowvol'], method='spearman'))
            Z = np.column_stack([np.ones(len(D)), D['mom'], D['size'], D['lowvol']])
            beta, *_ = np.linalg.lstsq(Z, D['x'].to_numpy(), rcond=None)
            R.loc[t, D.index] = D['x'].to_numpy() - Z @ beta
    rho = {k: float(np.nanmean(v)) for k, v in rh.items()}
    res_o = backtest(make_sched(targets(R, M, dec0, cols), idx, 1, M, SIG, ADV), Ov, Fv)
    h7a = hv(net_of(res_o, FEES['20bp']))
    fac = {'momentum': MOM, 'size': np.log(ADV.replace(0, np.nan)), 'lowvol': -SIG}
    fret = {}
    for name, frame in fac.items():
        of = backtest(make_sched(targets(frame, M, dec0, cols), idx, 1, M, SIG, ADV), Ov, np.zeros_like(Fv))
        fret[name] = of['gross']
    Y = x20[mF]
    Zf = np.column_stack([np.ones(int(mF.sum()))] + [fret[k][mF] for k in ('momentum', 'size', 'lowvol')])
    coef, *_ = np.linalg.lstsq(Zf, Y, rcond=None)
    resid = Y - Zf @ coef
    s2 = resid @ resid / (len(Y) - Zf.shape[1])
    se = np.sqrt(np.diag(s2 * np.linalg.inv(Zf.T @ Zf)))
    alpha, alpha_t = float(coef[0]), float(coef[0] / se[0])
    b7 = broke_halves(h7a) or alpha <= 0
    tests['T7'] = {'verdict': 'BROKEN' if b7 else 'SURVIVES', 'mean_spearman': rho,
                   'residual_signal_20bp': h7a,
                   'factor_regression_alpha_daily': alpha, 'alpha_t_ols': alpha_t,
                   'factor_betas': [float(c) for c in coef[1:]]}

    # T8 out-of-sample backward test, Binance SPOT, 2018-02..2019-12, run once
    sp_frames, sp_opened = {}, []
    for sym, f in files_in(SP_K, K_RE, (2018, 1), (2019, 12)):
        if not spot_ok(sym):
            continue
        sp_opened.append(f.name)
        sp_frames.setdefault(sym, []).append(read_kline(f))
    sper = {}
    for s, lst in sp_frames.items():
        d = stack(lst)
        sper[s] = d[d.index <= SP_END]
    sidx = pd.date_range(pd.Timestamp('2018-01-01'), SP_END, freq='D')
    SW = wide(sper, sidx)
    SO, SC, SQ, STB = SW['open'], SW['close'], SW['qv'], SW['tbqv']
    scols = list(SC.columns)
    SX = signal((STB / SQ).where(SQ > 0))
    SM, SADV = pit(SC, SQ)
    SSIG = np.log(SC / SC.shift(1)).rolling(W, min_periods=W).std()
    sdec = [t for t in sidx if t >= SP_START and (t - ANCHOR).days % 7 == 0 and t + D2 <= SP_END]
    stg = targets(SX, SM, sdec, scols)
    so = backtest(make_sched(stg, sidx, 1, SM, SSIG, SADV), SO.to_numpy(float),
                  np.zeros((len(sidx), len(scols))))
    sd = pd.DatetimeIndex(sidx)

    def snet(o, fee, r):
        return o['gross'] - fee * o['turn'] - (r / 365.0) * 0.5 * o['active']

    def shv(x):
        return {'H1': comp(x, sd, SH1), 'H2': comp(x, sd, SH2)}

    main_x = snet(so, FEES['10bp'], 0.30)
    bt8, bp8, nb8 = block_test(main_x, sd, SFULL)
    h8 = shv(main_x)
    b8 = (comp(main_x, sd, SFULL) <= 0 or broke_halves(h8) or bp8 >= 0.05)
    act = np.where(so['active'] > 0)[0]
    tests['T8'] = {'verdict': 'BROKEN' if b8 else 'SURVIVES', 'main_10bp_borrow30': h8,
                   'full_10bp_borrow30': comp(main_x, sd, SFULL), 'block_t': bt8, 'block_p': bp8, 'n_blocks': nb8,
                   'diag_10bp_borrow10': shv(snet(so, FEES['10bp'], 0.10)),
                   'diag_20bp_borrow30': shv(snet(so, FEES['20bp'], 0.30)),
                   'first_active_date': str(sd[act[0]].date()) if len(act) else None,
                   'n_decisions_with_positions': int(sum(1 for t in sdec if np.any(stg[t] != 0))),
                   'symbols_spot': len(scols), 'spot_files_opened': len(sp_opened),
                   'spot_max_ym': max_ym(sp_opened, K_RE)}

    broken = [k for k, v in tests.items() if v['verdict'] == 'BROKEN']
    res = {'prereg': 'docs/research/V44_PREREG_taker_attack.md', 'max_date_um': str(idx.max().date()),
           'files': {'um_klines_opened': len(um_opened), 'um_klines_max_ym': max_ym(um_opened, K_RE),
                     'um_funding_opened': len(f_opened), 'um_funding_max_ym': max_ym(f_opened, F_RE),
                     'spot_opened': len(sp_opened), 'spot_max_ym': max_ym(sp_opened, K_RE)},
           'symbols_um': len(cols), 'tests': tests, 'broken_tests': broken,
           'survives_attack': len(broken) == 0}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(J(res), indent=1, ensure_ascii=False), encoding='utf-8')
    for k, v in tests.items():
        print(k, v['verdict'])
    print('broken', broken, 'survives_attack', len(broken) == 0, 'max_date', idx.max().date())


if __name__ == '__main__':
    main()
