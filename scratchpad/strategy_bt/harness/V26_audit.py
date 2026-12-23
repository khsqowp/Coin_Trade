#!/usr/bin/env python3
"""V26 independent audit (TRAIN only: panel and C frames cut at 2023-11-05; no TEST row is read).
Re-implements one or two configurations per family from scratch and checks: funding scale and sign against raw
Binance funding files, fill lag and funding accounting on synthetic series (equivalence with V26_A.simulate),
delisting treatment, the C benchmark convention (gross BTC vs net BTC), and the pass rule as written vs as coded.
Writes trading_data/cache/v26_audit/results.json only. Edits no runner, result, registry or doc."""
import importlib.util, json, math, os, pickle, zipfile
from pathlib import Path
import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
HARNESS = Path(__file__).resolve().parent
OUT = TD / 'cache/v26_audit'
PANEL = TD / 'cache/v25_train/panel.pkl'
CPANEL = TD / 'cache/v26_train/C/panel.pkl'
FUND = TD / 'external/crypto/binance_um_funding_all/zip'
CUT = pd.Timestamp('2023-11-05')
WIN = {'select': (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31')),
       'check': (pd.Timestamp('2022-01-01'), pd.Timestamp('2023-11-05'))}
A_HALF = {'H1': 'select', 'H2': 'check'}
COST_FRAC = {'10bp': 0.001, '20bp': 0.002}
S = {}


def cagr365(r):
    r = np.asarray(r, float)
    if len(r) == 0:
        return float('nan')
    g = float(np.prod(1 + r))
    return -1.0 if g <= 0 else g ** (365.0 / len(r)) - 1.0


def cagr_c(s):  # V26_C convention: years from calendar span
    years = (s.index[-1] - s.index[0]).days / 365.25
    return float((s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1)


def panel():
    raw = pickle.load(open(PANEL, 'rb'))
    return {k: raw[k].loc[raw[k].index <= CUT] for k in ('O', 'C', 'Q', 'F', 'FO')}


def naive(ts):
    ts = pd.Timestamp(ts)
    return ts.tz_localize(None) if ts.tzinfo is not None else ts


# ---------- 1. funding: panel F vs raw Binance settlements, sign and scale ----------
def check_funding(P):
    rows = []
    for base, ym in [('BTC', '2021-01'), ('BTC', '2023-05'), ('ETH', '2022-06')]:
        with zipfile.ZipFile(FUND / f'{base}USDT-fundingRate-{ym}.zip') as zf:
            raw = pd.read_csv(zf.open(zf.namelist()[0]))
        day = pd.to_datetime(raw['calc_time'], unit='ms').dt.normalize()
        g = raw.groupby(day)['last_funding_rate'].agg(['sum', 'count'])
        col = base + 'USDT'
        idx = g.index.intersection(P['F'].index)
        pf = P['F'].loc[idx, col].to_numpy(float)
        rows.append(dict(sym=col, month=ym, days=int(len(idx)),
                         max_abs_F_diff=float(np.max(np.abs(pf - g.loc[idx, 'sum'].to_numpy()))),
                         FO_equal_count=bool(np.all(P['FO'].loc[idx, col].to_numpy(float) == g.loc[idx, 'count'].to_numpy())),
                         raw_sum_median_nonzero=float(np.median(g['sum'][g['sum'] != 0])),
                         raw_prints_per_day_median=float(np.median(g['count']))))
    fo = P['FO'].to_numpy(float)
    listed = P['C'].notna().to_numpy()
    zero_fo = (fo == 0) & listed
    yr = np.repeat(P['C'].index.year.to_numpy()[:, None], fo.shape[1], axis=1)
    by_year = {int(y): round(float(zero_fo[(yr == y) & listed].mean()), 4) for y in np.unique(yr[listed])}
    units, op, f = 1.0, 100.0, 0.0003
    cash = -units * op * f  # long pays when F > 0
    return dict(raw_vs_panel=rows, listed_days_with_zero_FO_by_year=by_year,
                sign_test=dict(long_cash_change=cash, expected=-0.03, ok=bool(abs(cash + 0.03) < 1e-12)))


# ---------- 3. family A from scratch ----------
def a_targets(P, L, V, mode):
    C, Q = P['C'], P['Q']
    have = C.notna() & (C.notna().cumsum() >= 30)
    medq = Q.where(have).rolling(30, min_periods=30).median().where(have)
    uni = (medq.rank(axis=1, ascending=False, method='first') <= 45) & medq.notna()
    sig = C / C.shift(L) - 1
    vol = C.pct_change(fill_method=None).rolling(V, min_periods=V).std()
    ok = uni & sig.notna() & vol.notna() & (vol > 0)
    inv = (1.0 / vol).where(ok, 0.0)
    lw = inv.where(ok & (sig > 0), 0.0)
    sw = inv.where(ok & (sig < 0), 0.0)
    ls, ss = lw.sum(axis=1), sw.sum(axis=1)
    lw = lw.div(ls.where(ls > 0), axis=0).fillna(0.0)
    sw = sw.div(ss.where(ss > 0), axis=0).fillna(0.0)
    return (lw if mode == 'LF' else 0.5 * lw - 0.5 * sw).to_numpy(float).copy()


def sim_scratch(W, dec, O, Cl, F, fee, lag, i0):
    """Decision on row d (close), executed at open d+lag; delisted holdings sold at the last close before the
    first missing open; funding = units x open x F[t] (F = daily sum, long pays when positive)."""
    T, N = O.shape
    lastC = pd.DataFrame(Cl).ffill().to_numpy(float)
    units, cash = np.zeros(N), 1.0
    nav = np.ones(T)
    for t in range(i0, T):
        op = O[t]
        has = np.isfinite(op)
        opz = np.where(has, op, 0.0)
        if t > 0:
            for j in np.flatnonzero((units != 0) & ~has):
                px = units[j] * lastC[t - 1, j]
                cash += px - fee * abs(px)  # short covers cost fee on both signs, as V26_A
                units[j] = 0.0
        d = t - lag
        if d >= i0 and dec[d]:
            E = cash + float(np.sum(units * opz))
            w = np.where(has, W[d], 0.0)
            new = np.where(w != 0, w * E / np.where(has, op, 1.0), 0.0)
            cost = fee * float(np.sum(np.abs(new - units) * opz))
            cash = E - float(np.sum(new * opz)) - cost
            units = new
        cash -= float(np.sum(units * opz * np.nan_to_num(F[t])))
        pc = np.where(np.isfinite(Cl[t]), Cl[t], lastC[t])
        nav[t] = cash + float(np.sum(np.where(units != 0, units * pc, 0.0)))
    return nav


def check_A(P, stored):
    O, Cl, F = P['O'].to_numpy(float), P['C'].to_numpy(float), P['F'].to_numpy(float)
    dates = P['C'].index
    T, N = O.shape
    i0 = int(np.flatnonzero(dates >= pd.Timestamp('2020-03-01'))[0])
    btc = list(P['C'].columns).index('BTCUSDT')
    Wb = np.zeros((T, N)); Wb[i0, btc] = 1.0
    decb = np.zeros(T, bool); decb[i0] = True
    res = {}
    for L, mode in [(60, 'LF'), (14, 'LS')]:
        cid = f'A_L{L}_{mode}_V30'
        W = a_targets(P, L, 30, mode); W[:i0] = 0.0
        dec = np.zeros(T, bool); dec[i0:] = True
        cells = {}
        for cn, fee in COST_FRAC.items():
            for ln, lag in (('base', 1), ('delay', 2)):
                nav = sim_scratch(W, dec, O, Cl, F, fee, lag, i0)
                navb = sim_scratch(Wb, decb, O, Cl, F, fee, lag, i0)
                r = nav[i0:] / nav[i0 - 1:-1] - 1
                rb = navb[i0:] / navb[i0 - 1:-1] - 1
                dd = dates[i0:]
                for h, hn in A_HALF.items():
                    a, b = WIN[{'H1': 'select', 'H2': 'check'}[h]]
                    m = (dd >= a) & (dd <= b)
                    mine = dict(strat=cagr365(r[m]), bench=cagr365(rb[m]) if mode == 'LF' else 0.0)
                    st = stored[cid]['costs'][cn][ln][h]
                    cells[f'{cn}_{ln}_{h}'] = dict(mine=mine, stored=dict(strat=st['strat'], bench=st['bench']),
                                                   diff=max(abs(mine['strat'] - st['strat']), abs(mine['bench'] - st['bench'])))
        res[cid] = dict(max_abs_cagr_diff=max(c['diff'] for c in cells.values()), cells=cells)
    return res


# ---------- 4. family B from scratch ----------
def b_run(P, cfg):
    Ov = P['O'].to_numpy(float)
    Qn = np.nan_to_num(P['Q'].to_numpy(float))
    Fn = np.nan_to_num(P['F'].to_numpy(float))
    Off = P['O'].ffill().to_numpy(float)
    L, K, a, R = cfg['L_funding_days'], cfg['leg_frac'], cfg['alpha_turnover_smoothing'], cfg['rebalance_days']
    T, N = Ov.shape
    pos, Pm = np.zeros(N), np.zeros((T, N))
    for t in range(T):
        if t % R == 0:
            tgt = np.zeros(N)
            el = np.flatnonzero(np.isfinite(Ov[t]) & (Qn[max(0, t - 29):t + 1].mean(0) >= 1e6))
            if len(el) >= 10:
                sc = Fn[max(0, t - L + 1):t + 1][:, el].mean(0)
                order = el[np.argsort(sc, kind='stable')]
                k = max(1, int(math.floor(K * len(el))))
                tgt[order[:k]] = 0.5 / k
                tgt[order[-k:]] = -0.5 / k
            pos = pos + a * (tgt - pos)
        Pm[t] = pos
    with np.errstate(invalid='ignore', divide='ignore'):
        r = np.nan_to_num(Off[1:] / Off[:-1] - 1)
    dates = P['O'].index[:T - 1]
    res = {}
    for lag in (1, 2):
        H = np.zeros((T, N)); H[lag:] = Pm[:T - lag]          # holding earned over open k -> open k+1
        Hk = H[:T - 1]
        gross = (Hk * r).sum(1)
        fund = -(Hk * Fn[:T - 1]).sum(1)                      # long pays when F > 0
        turn = np.abs(np.diff(np.vstack([np.zeros((1, N)), H]), axis=0))[:T - 1].sum(1)
        for bp in (10, 20):
            net = gross + fund - bp / 1e4 * turn
            for hn, (a0, b0) in WIN.items():
                m = (dates >= a0) & (dates <= b0)
                res[f'lag{lag}_bp{bp}_{hn}'] = float(np.prod(1 + net[m]) - 1)
    return res, Pm, Off, Ov


def b_dead(Pm, Off, Ov, lag=1):
    T, N = Ov.shape
    H = np.zeros((T, N)); H[lag:] = Pm[:T - lag]
    longs, shorts, frozen = [], [], 0
    for j in range(N):
        fin = np.flatnonzero(np.isfinite(Ov[:, j]))
        if len(fin) == 0 or fin[-1] >= T - 1:
            continue
        Lj = fin[-1]
        post = np.count_nonzero(H[Lj + 1:, j])
        if H[Lj, j] != 0 or post:
            pre = Off[Lj, j] / Off[max(0, Lj - 5), j] - 1
            frozen += int(post)
            (longs if H[Lj, j] > 0 else shorts).append(float(pre) if H[Lj, j] != 0 else float('nan'))
    med = lambda x: float(np.nanmedian(x)) if len(x) else None
    return dict(dead_long_events=len(longs), dead_short_events=len(shorts), frozen_position_days=frozen,
                median_pre_death_5d_move_longs=med(longs), median_pre_death_5d_move_shorts=med(shorts))


# ---------- 5. family C: don_h30 from scratch (own signal, own engine, daily panel funding) ----------
def c_load():
    cp = pickle.load(open(CPANEL, 'rb'))
    F = {}
    for s, f in cp['F'].items():
        g = f.copy()
        g.index = pd.DatetimeIndex([naive(t) for t in g.index])
        F[s] = g
    member = cp['member'].copy()
    member.index = pd.DatetimeIndex([naive(t) for t in member.index])
    pads = {s: naive(v) for s, v in cp['pad_info'].items()}
    return F, member, pads, cp


def btc_regime(close, w):
    ma = close.rolling(200).mean().to_numpy()
    c = close.to_numpy()
    st, state = np.zeros(len(c), bool), False
    for i in range(len(c)):
        if np.isfinite(ma[i]):
            if c[i] > ma[i] * (1 + w):
                state = True
            elif c[i] < ma[i] * (1 - w):
                state = False
        st[i] = state
    return pd.Series(st, index=close.index)


def don_signals(F, member, lb, hyst):
    reg = btc_regime(F['BTC'].Close, hyst)
    out = {}
    for s, f in F.items():
        h, l, c = f.High, f.Low, f.Close
        upper = h.shift(1).rolling(lb).max()
        ma = c.rolling(200).mean()
        tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        rg = reg.reindex(f.index, method='ffill').fillna(False).astype(bool)
        warm = pd.Series(np.arange(len(f)) >= 210, index=f.index)
        sig = (c > upper) & (c >= ma) & rg & warm & upper.notna() & ma.notna()
        sig = sig.fillna(False).astype(bool) & member[s].reindex(f.index).fillna(False).astype(bool)
        vr = ((c - upper) / atr).clip(lower=0).fillna(0.0)
        out[s] = (sig, vr)
    return out


def c_engine(F, pads, sigs, P, hold, delay, fee_pct, win, topk=8):
    syms = sorted(F)
    idx = pd.DatetimeIndex(sorted(set().union(*[set(F[s].index) for s in syms])))
    Om = pd.DataFrame({s: F[s].Open for s in syms}).reindex(idx).to_numpy(float)
    Cm = pd.DataFrame({s: F[s].Close for s in syms}).reindex(idx).to_numpy(float)
    Sm = pd.DataFrame({s: sigs[s][0] for s in syms}).reindex(idx).fillna(False).astype(bool)
    if delay:
        Sm = Sm.shift(1, fill_value=False).astype(bool)
    Sm = Sm.to_numpy(bool)
    Vm = pd.DataFrame({s: sigs[s][1] for s in syms}).reindex(idx).fillna(0.0).to_numpy(float)
    exit_on = np.zeros(Om.shape, bool)
    for j, s in enumerate(syms):
        if s in pads and pads[s] in idx:
            exit_on[idx.get_loc(pads[s]), j] = True
    FF = np.zeros(Om.shape)
    for j, s in enumerate(syms):
        col = s + 'USDT'
        if col in P['F'].columns:
            FF[:, j] = P['F'][col].reindex(idx).fillna(0.0).to_numpy(float)
    keep = np.flatnonzero((idx >= win[0]) & (idx <= win[1]))
    fee = fee_pct / 100
    first, last = keep[0], keep[-1]
    pos, marks, cash, eq = {}, np.zeros(len(syms)), 1.0, []
    for i in keep:
        op, cl = Om[i], Cm[i]
        for j in list(pos):
            if i > first and exit_on[i - 1, j] and np.isfinite(op[j]):
                cash += pos[j][0] * op[j] * (1 - fee)
                del pos[j]
        mtm = cash + sum(u * (op[j] if np.isfinite(op[j]) else marks[j]) for j, (u, _) in pos.items())
        if i > first:
            cands = [j for j in range(len(syms)) if j not in pos and Sm[i - 1, j] and np.isfinite(op[j]) and op[j] > 0]
            cands.sort(key=lambda j: (-Vm[i - 1, j], syms[j]))
            for j in cands[:max(0, topk - len(pos))]:
                alloc = min(cash, mtm / topk)
                if alloc <= 1e-12:
                    break
                pos[j] = [alloc * (1 - fee) / op[j], i]
                cash -= alloc
        for j, (u, _) in pos.items():
            if np.isfinite(op[j]):
                cash -= u * op[j] * FF[i, j]
        for j in list(pos):
            if np.isfinite(cl[j]) and (i >= pos[j][1] + hold or i == last):
                cash += pos[j][0] * cl[j] * (1 - fee)
                del pos[j]
        valid = np.isfinite(cl)
        marks[valid] = cl[valid]
        eq.append(cash + sum(u * marks[j] for j, (u, _) in pos.items()))
    return pd.Series(eq, index=idx[keep])


def btc_gross(F, win):
    b = F['BTC'].loc[win[0]:win[1]]
    return b.Close / b.Open.iloc[0]


def btc_net(P, win, fee):
    sl = slice(win[0], win[1])
    o = P['O']['BTCUSDT'].loc[sl].to_numpy(float)
    c = P['C']['BTCUSDT'].loc[sl].to_numpy(float)
    f = np.nan_to_num(P['F']['BTCUSDT'].loc[sl].to_numpy(float))
    u = (1 - fee) / o[0]
    cash, nav = 0.0, []
    for i in range(len(o)):
        cash -= u * o[i] * f[i]
        nav.append(cash + u * c[i])
    nav[-1] = nav[-1] * (1 - fee)
    return pd.Series(nav, index=P['O'].loc[sl].index)


def check_C(F, member, pads, cp, P, grid, stored):
    """Re-runs every don_* configuration with the from-scratch engine (funding in cash, daily panel F)."""
    dons = [c for c in grid['configs'] if c['id'].startswith('don_')]
    out = {}
    for cfg in dons:
        sigs = don_signals(F, member, cfg['params']['lb'], cfg['params']['hyst'])
        cells = {}
        for hn, win in WIN.items():
            for cn, fp in (('10bp', 0.10), ('20bp', 0.20)):
                base = c_engine(F, pads, sigs, P, cfg['params']['hold'], False, fp, win)
                dl = c_engine(F, pads, sigs, P, cfg['params']['hold'], True, fp, win)
                st = stored['configs'][cfg['id']]['cells'][f'{hn}_{cn}']
                cells[f'{hn}_{cn}'] = dict(mine_cagr=cagr_c(base), mine_delay=cagr_c(dl),
                                           mine_btc_gross=cagr_c(btc_gross(F, win)), btc_net=cagr_c(btc_net(P, win, fp / 100)),
                                           stored_cagr=st['cagr'], stored_delay=st['delay_cagr'], stored_btc_gross=st['btc_cagr'])
        out[cfg['id']] = dict(params=cfg['params'], neighbours=cfg['neighbours'], cells=cells)
        print('C', cfg['id'], {k: round(v['mine_cagr'], 3) for k, v in cells.items()}, flush=True)
    res = {}
    for bench in ('mine_btc_gross', 'btc_net'):
        ok = {}
        for cid, r in out.items():
            ok[cid] = all(c['mine_cagr'] > c[bench] and c['mine_delay'] > c[bench] for c in r['cells'].values())
        surv = []
        for cid, r in out.items():
            nb = r['neighbours']
            frac = sum(ok[n] for n in nb) / len(nb) if nb else 0.0
            if ok[cid] and frac >= 0.7:
                surv.append(cid)
        res[bench] = dict(pass_per_config=ok, survivors=surv)
    return dict(configs=out, rule=res)


# ---------- 7. pass rule as written vs as coded ----------
def rule_A(stored):
    surv = {}
    for c in stored['configs']:
        ok = all(c['costs'][k][ln][h]['beats'] == (c['costs'][k][ln][h]['strat'] > c['costs'][k][ln][h]['bench'])
                 for k in COST_FRAC for ln in ('base', 'delay') for h in ('H1', 'H2'))
        surv[c['id']] = all(c['costs'][k][ln][h]['strat'] > c['costs'][k][ln][h]['bench']
                            for k in COST_FRAC for ln in ('base', 'delay') for h in ('H1', 'H2'))
        assert ok
    nb = {c['id']: [] for c in stored['configs']}
    gl = {c['id']: c for c in stored['configs']}
    gridnb = stored['neighbour_map'] if 'neighbour_map' in stored else None
    return surv, gridnb


def rule_C_summary(stored, net):
    out = {}
    for cid, r in stored['configs'].items():
        cells = r['cells']
        def passes(bench_key):
            return all(cells[f'{h}_{c}']['cagr'] > (cells[f'{h}_{c}'][bench_key]) and
                       cells[f'{h}_{c}']['delay_cagr'] > (cells[f'{h}_{c}'][bench_key])
                       for h in ('select', 'check') for c in ('10bp', '20bp'))
        out[cid] = dict(stored_pass=r['pass_all'], pass_gross=passes('btc_cagr'),
                        pass_net=all(cells[f'{h}_{c}']['cagr'] > net[f'{h}_{c}'] and
                                     cells[f'{h}_{c}']['delay_cagr'] > net[f'{h}_{c}']
                                     for h in ('select', 'check') for c in ('10bp', '20bp')),
                        neighbours=r['neighbours'])
    surv = {}
    for name in ('pass_gross', 'pass_net'):
        pm = {k: v[name] for k, v in out.items()}
        s = []
        for cid in out:
            nbs = out[cid]['neighbours']
            frac = (sum(pm[n] for n in nbs) / len(nbs)) if nbs else 0.0
            if pm[cid] and frac >= 0.7:
                s.append(cid)
        surv[name] = s
    return out, surv


# ---------- 9. synthetic equivalence and semantics ----------
def synthetic_checks():
    spec = importlib.util.spec_from_file_location('v26a', HARNESS / 'V26_A.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rng = np.random.default_rng(7)
    T, N, i0 = 400, 8, 50
    O = 100 * np.exp(np.cumsum(rng.normal(0, 0.05, (T, N)), axis=0))
    Cl = O * np.exp(rng.normal(0, 0.02, (T, N)))
    O[250:, 0] = np.nan
    Cl[250:, 0] = np.nan
    F = rng.normal(0.0001, 0.0003, (T, N))
    F[rng.random((T, N)) < 0.1] = np.nan
    W = rng.normal(0, 1, (T, N))
    W[rng.random((T, N)) < 0.6] = 0.0
    W /= np.abs(W).sum(1, keepdims=True) + 1e-12
    dec = rng.random(T) < 0.5
    eq = {}
    for lag in (1, 2):
        mine = sim_scratch(W, np.r_[np.zeros(i0, bool), dec[i0:]], O, Cl, F, 0.001, lag, i0)
        theirs, _, _ = mod.simulate(W, np.r_[np.zeros(i0, bool), dec[i0:]], O, Cl, F, 0.001, lag, i0)
        eq[f'lag{lag}_max_abs_nav_diff'] = float(np.nanmax(np.abs(mine - theirs)))
    # open-fill semantics: decision at close of day 100 must fill at open of day 101
    O2 = np.full((T, 2), 100.0); C2 = np.full((T, 2), 100.0); F2 = np.zeros((T, 2))
    O2[101, 1] = 200.0
    W2 = np.zeros((T, 2)); W2[100, 1] = 1.0
    dec2 = np.zeros(T, bool); dec2[100] = True
    n1 = sim_scratch(W2, dec2, O2, C2, F2, 0.0, 1, 50)
    n2 = sim_scratch(W2, dec2, O2, C2, F2, 0.0, 2, 50)
    # funding sign: flat price, long, F=+0.001/day -> nav falls about 0.1%/day
    O3 = np.full((T, 1), 100.0); C3 = np.full((T, 1), 100.0); F3 = np.full((T, 1), 0.001)
    W3 = np.zeros((T, 1)); W3[100, 0] = 1.0
    n3 = sim_scratch(W3, dec2, O3, C3, F3, 0.0, 1, 50)
    eq.update(spike_lag1_nav_at_101=float(n1[101]), spike_lag2_nav_at_101=float(n2[101]),
              spike_lag2_nav_at_102=float(n2[102]),
              funding_long_daily_change=float(n3[102] / n3[101] - 1))
    return eq


def main():
    P = panel()
    grid_A = json.loads((TD / 'cache/v26_train/A/results.json').read_text(encoding='utf-8'))
    grid_Bc = json.loads((TD / 'cache/v26_train/B/results.json').read_text(encoding='utf-8'))
    gB = json.loads((TD / 'cache/v26_train/B/grid.json').read_text(encoding='utf-8'))
    gC = json.loads((TD / 'cache/v26_train/C/grid.json').read_text(encoding='utf-8'))
    sC = json.loads((TD / 'cache/v26_train/C/results.json').read_text(encoding='utf-8'))
    S['fee_units'] = dict(A_fee=COST_FRAC['10bp'], B_fee=10 / 1e4, C_fee=0.10 / 100)
    S['funding'] = check_funding(P)
    print('funding', json.dumps(S['funding'], default=float)[:900], flush=True)
    S['synthetic'] = synthetic_checks()
    print('synthetic', S['synthetic'], flush=True)
    S['A'] = check_A(P, grid_A_by_id := {c['id']: c for c in grid_A['configs']})
    print('A max diff', {k: v['max_abs_cagr_diff'] for k, v in S['A'].items()}, flush=True)
    S['B'] = {}
    for cid in ('B00', max(grid_Bc['configs'], key=lambda c: c['metrics']['lag1_bp10_check']['total_return'])['id']):
        cfg = next(c for c in gB['configs'] if c['id'] == cid)
        mine, Pm, Off, Ov = b_run(P, cfg)
        st = next(c for c in grid_Bc['configs'] if c['id'] == cid)['metrics']
        diffs = {k: abs(mine[k] - st[k]['total_return']) for k in mine}
        S['B'][cid] = dict(max_abs_total_return_diff=max(diffs.values()), mine=mine,
                           stored={k: st[k]['total_return'] for k in mine}, dead=b_dead(Pm, Off, Ov))
        print('B', cid, 'max diff', S['B'][cid]['max_abs_total_return_diff'], S['B'][cid]['dead'], flush=True)
    F, member, pads, cp = c_load()
    S['C'] = check_C(F, member, pads, cp, P, gC, sC)
    net = {k: v['btc_net'] for k, v in S['C']['configs']['don_h30']['cells'].items()}
    S['C_rule'], S['C_survivors'] = rule_C_summary(sC, net)
    print('C survivors gross/net', S['C_survivors'], flush=True)
    S['multiplicity'] = dict(V25_C_trials_run=json.loads((TD / 'cache/v25_train/C/results.json').read_text(encoding='utf-8')).get('trials_run'),
                             V25_C_n_bonf=json.loads((TD / 'cache/v25_train/C/results.json').read_text(encoding='utf-8')).get('n_bonf'))
    n25_coded = 24 + 24 + 0 + 17
    n25_true = 24 + 24 + S['multiplicity']['V25_C_trials_run'] + 17
    S['multiplicity'].update(coded_total=n25_coded + 24, corrected_total=n25_true + 24)
    S['multiplicity']['A_LS_bonf_corrected'] = {c['id']: round(min(1.0, c['boot_p'] * (n25_true + 24)), 4)
                                                  for c in grid_A['configs'] if c['mode'] == 'LS' and c['boot_p'] < 0.05}
    print('multiplicity', S['multiplicity'], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(S, indent=1, default=float, ensure_ascii=False), encoding='utf-8')
    print('written', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    main()
