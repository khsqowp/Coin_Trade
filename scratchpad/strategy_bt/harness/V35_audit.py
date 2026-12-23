#!/usr/bin/env python3
"""V35 independent audit of the V29/V30/V33/V34 TRAIN retests.

Only panels asserted <= 2023-11-05 and monthly zips dated <= 2023-10 are read.
Monthly zips dated 2023-11 or later are never opened. Nov 1-5 2023 funding for
the V29 slot-level replay uses the panel daily sum split in thirds (approximation).
No existing runner, result or registry row is edited.
Usage: V35_audit.py {check,universe,v34,v30,v29,bench}
"""
import csv, glob, io, json, os, re, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARN = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARN))
import V29_newi37 as V29
import V30_newi06_38 as V30
import V34_c12_c28 as V34

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v35_audit'
UM_DIR = TD / 'external/crypto/binance_um_klines_1d_all/zip'
FUND_DIR = TD / 'external/crypto/binance_um_funding_all/zip'
UTC = 'UTC'
LAST = pd.Timestamp('2023-11-05')
NOV1 = pd.Timestamp('2023-11-01')
ZIP_MAX = (2023, 10)
H8 = 8 * 3600_000
STUCK = {'n': 0}


def zip_ok(path):
    m = re.search(r'-(\d{4})-(\d{2})\.zip$', str(path))
    return bool(m) and (int(m[1]), int(m[2])) <= ZIP_MAX


def load_panels():
    p25 = pd.read_pickle(TD / 'cache/v25_train/panel.pkl')
    p26 = pd.read_pickle(TD / 'cache/v26_train/C/panel.pkl')
    assert p26['last'] == '2023-11-05'
    for k in ('O', 'C', 'Q', 'F', 'FO'):
        assert p25[k].index.max() <= LAST, k
    assert max(f.index.max() for f in p26['F'].values()) <= pd.Timestamp('2023-11-05', tz=UTC)
    assert p26['member'].index.max() <= pd.Timestamp('2023-11-05', tz=UTC)
    return p25, p26


def fund_zip_daily(base):
    rows = []
    for z in sorted(glob.glob(str(FUND_DIR / f'{base}USDT-fundingRate-*.zip'))):
        if not zip_ok(z):
            continue
        with zipfile.ZipFile(z) as zf:
            df = pd.read_csv(zf.open(zf.namelist()[0]))
        rows.append(df[['calc_time', 'last_funding_rate']])
    df = pd.concat(rows)
    t = df['calc_time'].astype('int64').to_numpy()
    assert ((t > 1.5e12) & (t < 2.0e12)).all(), 'calc_time is not milliseconds'
    day = pd.to_datetime((t // 86_400_000) * 86_400_000, unit='ms')
    g = pd.Series(df['last_funding_rate'].to_numpy(float)).groupby(day.values)
    return g.sum()


def qv_zip_daily(base):
    rows = []
    for z in sorted(glob.glob(str(UM_DIR / f'{base}USDT-1d-*.zip'))):
        if not zip_ok(z):
            continue
        with zipfile.ZipFile(z) as zf:
            raw = pd.read_csv(zf.open(zf.namelist()[0]), header=None, usecols=[0, 7])
        t = pd.to_numeric(raw[0], errors='coerce')
        keep = t.notna().to_numpy()
        ts = t[keep].astype('int64').to_numpy()
        ts = np.where(ts > 10 ** 14, ts // 1000, ts)
        rows.append(pd.DataFrame({'t': ts, 'qv': pd.to_numeric(raw[7][keep], errors='coerce').to_numpy(float)}))
    df = pd.concat(rows)
    day = pd.to_datetime((df['t'] // 86_400_000) * 86_400_000, unit='ms')
    return df.groupby(day.values)['qv'].last()


def v26_rule_on_q(Q):
    has = Q.notna()
    med = Q.where(has).rolling(30, min_periods=1).median()
    elig = (has.astype(int).cumsum() >= 200) & med.notna() & has
    rank = med.where(elig).rank(axis=1, ascending=False, method='first')
    return (rank <= 45).to_numpy(bool)


def map_member(m26, cols):
    cset = set(cols)
    m = m26.rename(columns=lambda s: s if s in cset else s + 'USDT')
    return m.reindex(columns=cols).fillna(0).astype(bool).to_numpy()


# ---------------------------------------------------------------- check
def part_check(p25, p26):
    out = {'funding_zip_vs_panel': {}, 'quote_volume_zip_vs_panelQ': {}}
    F25, FO25, Q25 = p25['F'], p25['FO'], p25['Q']
    idx = F25.index[F25.index < NOV1]
    for s in ['BTC', 'ETH', 'UNI', 'KNC', 'ZEC', 'LUNA', '1000LUNC']:
        col = s + 'USDT'
        if col not in F25.columns:
            continue
        zs = fund_zip_daily(s).reindex(idx)
        pv = F25[col].reindex(idx)
        both = zs.notna() & pv.notna()
        d = (zs[both] - pv[both]).abs()
        out['funding_zip_vs_panel'][s] = dict(
            both=int(both.sum()), max_abs_diff=float(d.max()) if both.any() else None,
            exact_share=float((d < 1e-12).mean()) if both.any() else None,
            F_q_0001_05_50_95_9999=[float(x) for x in np.nanquantile(F25[col].to_numpy(float), [0.001, 0.05, 0.5, 0.95, 0.999])],
            settlements_per_day_median=float(FO25[col][FO25[col] > 0].median()))
        qz = qv_zip_daily(s).reindex(idx)
        qp = Q25[col].reindex(idx)
        bq = qz.notna() & qp.notna()
        rel = ((qz[bq] - qp[bq]).abs() / qz[bq].abs().clip(lower=1.0))
        out['quote_volume_zip_vs_panelQ'][s] = dict(both=int(bq.sum()), max_rel_diff=float(rel.max()) if bq.any() else None)
    print('CHECK', json.dumps(out, ensure_ascii=False, indent=1), flush=True)
    return out


# ---------------------------------------------------------------- universe
def part_universe(p25, p26):
    cols = list(p25['C'].columns)
    cal = p25['C'].index
    Q = p25['Q'].reindex(index=cal, columns=cols)
    M34 = V34.universe(p25['C'], Q)
    m26 = p26['member'].copy()
    m26.index = m26.index.tz_localize(None)
    M26 = map_member(m26.reindex(cal), cols)
    Mrule = v26_rule_on_q(Q)
    age = Q.notna().to_numpy().cumsum(axis=0)
    only34, only26 = M34 & ~M26, M26 & ~M34
    bi = cols.index('BTCUSDT')
    res = dict(
        agree_V34rule_vs_V26member=float((M34 == M26).mean()),
        agree_V26rule_on_panelQ_vs_V26member=float((Mrule == M26).mean()),
        mean_size=dict(V34=float(M34.sum(1).mean()), V26=float(M26.sum(1).mean())),
        BTC_days=dict(V34=int(M34[:, bi].sum()), V26=int(M26[:, bi].sum())),
        V34_only_cells=int(only34.sum()), V26_only_cells=int(only26.sum()),
        V34_only_share_age_lt200=float((age[only34] < 200).mean()) if only34.any() else None,
        V26_only_share_age_lt200=float((age[only26] < 200).mean()) if only26.any() else None,
        V34_only_top_names=dict(pd.Series(only34.sum(0), index=cols).sort_values(ascending=False).head(8).astype(int)),
    )
    res['V34_only_top_names'] = {k: int(v) for k, v in res['V34_only_top_names'].items()}
    print('UNIVERSE', json.dumps(res, indent=1), flush=True)
    return M26, res


# ---------------------------------------------------------------- V34
def v34_rules(D, label):
    cal = D['cal']
    s0 = int(np.flatnonzero(cal == V34.START)[0])
    k2 = int(np.flatnonzero(cal[s0:] == V34.H2START)[0])
    btc = V34.btc_stats(D, s0, k2)
    out = {'btc': btc}
    for name, R in V34.RULES.items():
        cells = {'centre': R['centre']}
        cells.update({f'n{j + 1}': nb for j, nb in enumerate(R['nb'])})
        cres = {}
        for cname, par in cells.items():
            lb, p = par
            W = V34.weights(R['kind'], lb, p, D['Craw'], D['elig'])
            combos = [(f, l) for f in V34.FEES for l in V34.LAGS] if cname == 'centre' else [('10bp', 1)]
            cres[cname] = {}
            for f, l in combos:
                summ, _ = V34.run_cell(W, R['long_only'], V34.FEES[f], l, D, s0, k2, btc)
                cres[cname][f'{f}_lag{l}'] = {k: summ[k] for k in ('net', 'h1', 'h2', 'A_h1', 'A_h2', 'mdd', 'ok_all_offsets')}
        cen = cres['centre']
        nbk = [f'n{j + 1}' for j in range(len(R['nb']))]
        base = cen['10bp_lag1']['net']
        frac = float(np.mean([cres[n]['10bp_lag1']['net'] >= 0.5 * base for n in nbk])) if base > 0 else 0.0
        ok20 = [cen[f'20bp_lag{l}'] for l in V34.LAGS]
        checks = {
            'P1_net_each_half': all(x['ok_all_offsets'] and x['h1'] > 0 and x['h2'] > 0 for x in ok20),
            'P2_orig_benchmark': all(x['ok_all_offsets'] and x['h1'] > x['A_h1'] and x['h2'] > x['A_h2'] for x in ok20),
            'P3_beats_BTC_hold': all(x['ok_all_offsets'] and x['h1'] > btc['h1'] and x['h2'] > btc['h2'] for x in ok20),
            'P4_flatness': bool(base > 0 and frac >= 0.7),
        }
        out[name] = dict(cells=cres, flatness=frac, base_net=base, checks=checks,
                         verdict='PASS' if all(checks.values()) else 'FAIL',
                         failed=[k for k, v in checks.items() if not v])
        print('V34', label, name, out[name]['verdict'], out[name]['failed'], round(base, 4), flush=True)
    return out


def part_v34(p25, p26, M26):
    D = V34.load()
    res = {'rebuilt_universe_V34_rule': v34_rules(D, 'V34rule')}
    D['elig'] = M26 & np.isfinite(D['Craw'])
    res['V26_membership'] = v34_rules(D, 'V26member')
    return res


# ---------------------------------------------------------------- V30
def prep_v30(p25, p26):
    F26, member, pad = p26['F'], p26['member'], p26['pad_info']
    cal = member.index
    syms = sorted(F26)
    real = np.column_stack([cal.isin(F26[s].index) & (cal <= pad.get(s, F26[s].index.max())) for s in syms])
    alive = np.column_stack([cal <= pad.get(s, F26[s].index.max()) for s in syms])
    cal_n = cal.tz_localize(None)
    qcols = [s + 'USDT' for s in syms]
    assert all(c in p25['Q'].columns for c in qcols)
    QV = p25['Q'].reindex(columns=qcols).reindex(index=cal_n).to_numpy(float)
    FR = np.nan_to_num(p25['F'].reindex(columns=qcols).reindex(index=cal_n).to_numpy(float), nan=0.0)
    col = lambda c: np.column_stack([F26[s].reindex(cal)[c].to_numpy(float) for s in syms])
    O0, C0 = col('Open'), col('Close')
    Cff = pd.DataFrame(C0, index=cal).ffill().to_numpy()
    mem = member.reindex(columns=syms).fillna(False).astype(bool).to_numpy()
    return dict(syms=syms, cal=cal, real=real, alive=alive, Cff=Cff, Ofill=np.where(np.isfinite(O0), O0, Cff),
                mem=mem, O=O0, H=col('High'), L=col('Low'), C=C0, QV=QV, FR=FR)


def events06_x(I, D, start, final, va, am, atr_stop, fix):
    C, A, acc, rat, chan, low10 = I['close'], I['atr'], I['accel'], I['ratio'], I['chan'], I['low10']
    mem, real, syms = D['mem'], D['real'], D['syms']
    n = C.shape[1]
    in_sig, stop = np.zeros(n, bool), np.full(n, np.nan)
    ev = {}
    with np.errstate(invalid='ignore'):
        for t in range(start, final + 1):
            evs, exited = [], np.zeros(n, bool)
            for i in np.flatnonzero(in_sig):
                if not real[t, i]:
                    STUCK['n'] += 1
                c, a = C[t, i], A[t, i]
                hit = bool(np.isfinite(low10[t, i]) and c < low10[t, i])
                if atr_stop and np.isfinite(stop[i]) and c <= stop[i]:
                    hit = True
                if fix and not real[t, i]:
                    hit = True
                if hit:
                    evs.append(('EXIT', i)); in_sig[i] = False; stop[i] = np.nan; exited[i] = True
                elif atr_stop and np.isfinite(a) and a > 0:
                    lvl = c - 3 * a
                    stop[i] = max(stop[i], lvl) if np.isfinite(stop[i]) else lvl
            slots = min(V30.MAX_DAILY, V30.K06 - int(in_sig.sum()))
            if slots > 0:
                ok = (mem[t] & real[t] & ~in_sig & ~exited & np.isfinite(A[t]) & (A[t] > 0)
                      & (acc[t] >= va) & (rat[t] <= am) & (C[t] > chan[t]))
                cand = sorted((-((C[t, i] - chan[t, i]) / A[t, i]), syms[i], i) for i in np.flatnonzero(ok))
                for _, _, i in cand[:slots]:
                    evs.append(('ENTER', i)); in_sig[i] = True
                    if atr_stop:
                        stop[i] = C[t, i] - 3 * A[t, i]
            if evs:
                ev[t] = evs
    return ev


def events38_x(blk, D, start, final, mult, fix):
    mem, syms, real = D['mem'], D['syms'], D['real']
    n = blk['C'].shape[1]
    in_sig, peak = np.zeros(n, bool), np.full(n, np.nan)
    ev = {}
    with np.errstate(invalid='ignore'):
        for k in range(len(blk['end'])):
            e = blk['end'][k]
            if e < start or e > final or not blk['full'][k]:
                continue
            C, A, ch = blk['C'][k], blk['ATR'][k], blk['chan'][k]
            evs = []
            for i in np.flatnonzero(in_sig):
                if not real[e, i]:
                    STUCK['n'] += 1
                if np.isfinite(C[i]):
                    peak[i] = max(peak[i], C[i])
                    if np.isfinite(A[i]) and C[i] < peak[i] - mult * A[i]:
                        evs.append(('EXIT', i)); in_sig[i] = False
                elif fix and not real[e, i]:
                    evs.append(('EXIT', i)); in_sig[i] = False
            slots = V30.K38 - int(in_sig.sum())
            if slots > 0:
                ok = mem[e] & np.isfinite(C) & np.isfinite(ch) & (C > ch) & np.isfinite(A) & (A > 0) & ~in_sig
                cand = sorted((-((C[i] - ch[i]) / A[i]), syms[i], i) for i in np.flatnonzero(ok))
                for _, _, i in cand[:slots]:
                    evs.append(('ENTER', i)); in_sig[i] = True; peak[i] = C[i]
            if evs:
                ev[e] = evs
    return ev


def run_cell30(rule, cell, D, I, blk, start, final, fix):
    if rule['kind'] == 38:
        ev = events38_x(blk[cell[0]], D, start, final, cell[1], fix)
        K = V30.K38
    else:
        ev = events06_x(I, D, start, final, cell[0], cell[1], rule['atr'], fix)
        K = V30.K06
    res = {}
    for name, (fee, lag) in V30.SCEN.items():
        navs, trades = V30.simulate(D, ev, start, final, fee, lag, K)
        res[name] = V30.stats(navs, trades, start, final, D)
        if name == 'base':
            res[name]['n_signal_enter'] = int(sum(1 for v in ev.values() for k, _ in v if k == 'ENTER'))
            res[name]['_navs'] = navs
    return res


def v30_rules(D, fix, label):
    I = V30.ind06(D)
    blk = {B: V30.blocks38(B, D) for B in (3, 5, 7)}
    cal = D['cal']
    out = {}
    for rname, rule in V30.RULES.items():
        cells_out = []
        for ci, cell in enumerate(rule['cells']):
            cr = {'cell': list(cell), 'centre': ci == 0, 'halves': {}}
            for h, (s, e) in V30.HALVES.items():
                cr['halves'][h] = run_cell30(rule, cell, D, I, blk, cal.get_loc(s), cal.get_loc(e), fix)
            cells_out.append(cr)
        cen = cells_out[0]
        for h in V30.HALVES:
            c_net = cen['halves'][h]['base']['net_return']
            nb = [x['halves'][h]['base']['net_return'] for x in cells_out[1:]]
            cen.setdefault('flat', {})[h] = (None if (c_net is None or c_net <= 0) else
                                            sum(1 for v in nb if v is not None and v >= 0.5 * c_net) / len(nb))
        navs_h2 = cen['halves']['H2']['base']['_navs']
        c22 = cal.get_loc(pd.Timestamp('2022-12-31', tz=UTC))
        btc = D['syms'].index('BTC')
        btc22 = dict(strat_2022=(navs_h2[c22] - 1.0) if navs_h2 and c22 in navs_h2 else None,
                     btc_2022=float(D['C'][c22, btc] / D['O'][cal.get_loc(pd.Timestamp('2022-01-01', tz=UTC)), btc] - 1.0))
        for c in cells_out:
            for h in V30.HALVES:
                for s in c['halves'][h]:
                    c['halves'][h][s].pop('_navs', None)
        verdict = V30.judge(cells_out, btc22)
        out[rname] = dict(cells=[V30.clean(c) for c in cells_out], btc22=btc22, verdict=V30.clean(verdict))
        out[rname]['verdict']['pass_'] = bool(verdict['pass_'])
        print('V30', label, rname, 'PASS' if verdict['pass_'] else 'FAIL', 'failed', [k for k, v in verdict['checks'].items() if not v], flush=True)
    return out


def part_v30(p25, p26):
    D = prep_v30(p25, p26)
    STUCK['n'] = 0
    orig = v30_rules(D, fix=False, label='original_logic')
    stuck = STUCK['n']
    STUCK['n'] = 0
    fixed = v30_rules(D, fix=True, label='delist_exit_fix')
    return dict(original_logic=orig, held_while_unlisted_days_original=stuck, delist_fix=fixed)


# ---------------------------------------------------------------- V29
def build_fund_tbl(base):
    tbl = {}
    for z in sorted(glob.glob(str(FUND_DIR / f'{base}USDT-fundingRate-*.zip'))):
        if not zip_ok(z):
            continue
        with zipfile.ZipFile(z) as zf, zf.open(zf.namelist()[0]) as fh:
            rd = csv.reader(io.TextIOWrapper(fh, encoding='utf-8'))
            head = next(rd)
            ic, ir = head.index('calc_time'), head.index('last_funding_rate')
            for row in rd:
                tbl[int(row[ic]) // 60000 * 60000] = float(row[ir])
    return tbl


def prep_v29(p25, p26):
    F26, member, pad = p26['F'], p26['member'], p26['pad_info']
    days = pd.date_range('2020-03-01', LAST, freq='D', tz=UTC)
    n = len(days)
    mem = member.reindex(days).fillna(False).astype(bool)
    alts = [s for s in sorted(F26) if s != 'BTC' and mem[s].any()]
    cols = ['BTC'] + alts
    arr = lambda c: np.column_stack([F26[s][c].reindex(days).ffill().to_numpy(float) for s in cols])
    O, H, L, C = arr('Open'), arr('High'), arr('Low'), arr('Close')
    ms = np.array([int(round(t.timestamp() * 1000)) for t in days], dtype=np.int64)
    nov = np.asarray(days >= pd.Timestamp('2023-11-01', tz=UTC))
    Fd = p25['F'].reindex(columns=[s + 'USDT' for s in cols]).reindex(index=days.tz_localize(None)).to_numpy(float)
    S = np.zeros((n, 3, len(cols)))
    for j, s in enumerate(cols):
        tbl = build_fund_tbl(s)
        for step in range(3):
            rate = np.array([tbl.get(int(k), np.nan) for k in ms + step * H8])
            good = np.isfinite(rate) & np.isfinite(O[:, j])
            S[:, step, j] = np.where(good, np.nan_to_num(O[:, j]) * np.nan_to_num(rate), 0.0)
        S[nov, :, j] = (O[nov, j] * np.nan_to_num(Fd[nov, j]) / 3.0)[:, None]
    C2 = C.copy(); C2[-1] = O[-1]
    kill = np.zeros((n - 1, len(cols)), bool)
    for j, s in enumerate(cols):
        if s in pad:
            d = pad[s] + pd.Timedelta('1D')
            if d in days and j > 0 and int(days.get_loc(d)) <= n - 2:
                kill[int(days.get_loc(d)), j - 1] = True
    return dict(days=days, n=n, mem=mem, alts=alts, cols=cols, O=O, H=H, L=L, C2=C2, S=S, kill=kill)


def signals_x(highs, lows, closes, breakout, exit_d, alt_cols, btc_col, names, ok, kill, apply):
    """Copy of V29.signals plus a delisting-kill mask. apply=False reproduces the runner (exit only set externally)."""
    n_days, n_alts = closes.shape[0], len(alt_cols)
    alt_arr = np.asarray(alt_cols, dtype=int)
    ret = np.empty_like(closes, dtype=float); ret[0] = np.nan
    ret[1:] = closes[1:] / closes[:-1] - 1.0
    tr = V29.true_range(highs, lows, closes)
    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig = np.zeros(n_alts, dtype=np.int8)
    for t in range(V29.BETA_WIN, n_days):
        exited_today = np.zeros(n_alts, dtype=bool)
        ex_low = lows[t - exit_d: t, alt_arr].min(axis=0)
        ex_high = highs[t - exit_d: t, alt_arr].max(axis=0)
        cur = closes[t, alt_arr]
        for a in range(n_alts):
            if in_sig[a] == 1 and cur[a] < ex_low[a]:
                exits[t, a] = True; in_sig[a] = 0; exited_today[a] = True
            elif in_sig[a] == -1 and cur[a] > ex_high[a]:
                exits[t, a] = True; in_sig[a] = 0; exited_today[a] = True
            elif kill[t, a] and in_sig[a] != 0:
                if apply:
                    exits[t, a] = True; in_sig[a] = 0; exited_today[a] = True
                else:
                    STUCK['n'] += 1
        x = ret[t - V29.BETA_WIN + 1: t + 1, btc_col]
        var_x = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if not np.isfinite(var_x) or var_x <= 0:
            continue
        y = ret[t - V29.BETA_WIN + 1: t + 1, alt_arr]
        xc, yc = x - x.mean(), y - y.mean(axis=0)
        raw = (xc[:, None] * yc).sum(axis=0) / ((V29.BETA_WIN - 1) * var_x)
        beta = np.where(np.isfinite(raw), np.clip(raw, -V29.BETA_CLIP, V29.BETA_CLIP), np.nan)
        slots = min(V29.MAX_DAILY, V29.K_MAX - int(np.count_nonzero(in_sig)))
        if slots <= 0:
            continue
        atr20 = tr[t - V29.ATR_WIN + 1: t + 1, alt_arr].mean(axis=0)
        ch_high = highs[t - breakout: t, alt_arr].max(axis=0)
        ch_low = lows[t - breakout: t, alt_arr].min(axis=0)
        cands = []
        for a in range(n_alts):
            if in_sig[a] != 0 or exited_today[a]:
                continue
            if ok is not None and not ok[t, a]:
                continue
            if not (np.isfinite(atr20[a]) and atr20[a] > 0 and np.isfinite(beta[a])):
                continue
            if cur[a] > ch_high[a]:
                cands.append((-float((cur[a] - ch_high[a]) / atr20[a]), names[a], a, 1))
            elif cur[a] < ch_low[a]:
                cands.append((-float((ch_low[a] - cur[a]) / atr20[a]), names[a], a, -1))
        cands.sort()
        for _, _, a, d in cands[:slots]:
            entries[t, a] = d; entry_betas[t, a] = float(beta[a]); in_sig[a] = d
    return exits, entries, entry_betas


def part_v29(p25, p26):
    P = prep_v29(p25, p26)
    n, alts, cols = P['n'], P['alts'], P['cols']
    alt_cols = list(range(1, len(cols)))
    ok = P['mem'][alts].to_numpy()[:-1]
    k2 = int(P['days'].get_loc(pd.Timestamp('2022-01-01', tz=UTC)))
    k23 = int(P['days'].get_loc(pd.Timestamp('2023-01-01', tz=UTC)))
    bo = P['O'][:, 0]
    btc = dict(h1=float(bo[k2] / bo[0] - 1), h2=float(bo[n - 1] / bo[k2] - 1), y2022=float(bo[k23] / bo[k2] - 1))
    out = {'btc_open_open': btc}
    for mode in ('runner_logic', 'delist_fix'):
        apply = mode == 'delist_fix'
        STUCK['n'] = 0
        cells = {}
        for name, bo_, ex_d in V29.CELLS:
            kill_alt = P['kill'][:, :len(alt_cols)]
            ex, en, eb = signals_x(P['H'][:-1], P['L'][:-1], P['C2'][:-1], bo_, ex_d, alt_cols, 0, alts, ok, kill_alt, apply)
            if not apply:
                ex = ex | kill_alt
            res = dict(breakout=bo_, exit=ex_d, entries=int(np.count_nonzero(en)))
            for lag in V29.LAGS:
                for bp, fee in V29.FEES.items():
                    rr = V29.simulate(P['O'], P['C2'], ex, en, eb, P['S'], fee, lag, alt_cols, 0)
                    res[f'lag{lag}_{bp}'] = V29.stat(rr, n, k2, k23, btc)
            cells[name] = res
            print('V29', mode, name, {k: (round(v['net'], 4) if isinstance(v, dict) and 'net' in v else None) for k, v in res.items() if k.startswith('lag')}, flush=True)
        cen = cells['centre']
        nb = ['n_breakout15', 'n_breakout40', 'n_exit5', 'n_exit14']
        base_c = cen['lag1_10bp']['net']
        frac = float(np.mean([cells[x]['lag1_10bp']['net'] >= 0.5 * base_c for x in nb])) if base_c > 0 else 0.0
        allok = all(cen[f'lag{l}_20bp']['status'] == 'OK' for l in V29.LAGS)
        checks = {
            'P1': allok and all(cen[f'lag{l}_20bp']['h1_net'] > 0 and cen[f'lag{l}_20bp']['h2_net'] > 0 for l in V29.LAGS),
            'P2': allok and all(cen[f'lag{l}_20bp']['rel2022'] > 0 for l in V29.LAGS),
            'P3': allok and all(cen[f'lag{l}_20bp']['h1_net'] > btc['h1'] and cen[f'lag{l}_20bp']['h2_net'] > btc['h2'] for l in V29.LAGS),
            'P4': bool(base_c > 0 and frac >= 0.7),
        }
        out[mode] = dict(cells=cells, flatness=frac, checks=checks,
                         verdict='PASS' if all(checks.values()) else 'FAIL', failed=[k for k, v in checks.items() if not v],
                         stuck_or_kill_days=STUCK['n'])
        print('V29 VERDICT', mode, out[mode]['verdict'], out[mode]['failed'], flush=True)
    return out


# ---------------------------------------------------------------- bench
def bh(O, C, s, e, fee):
    return float(C[e] / (O[s] * (1 + fee)) * (1 - fee) - 1)


def part_bench(p25):
    O, C = p25['O']['BTCUSDT'].to_numpy(float), p25['C']['BTCUSDT'].to_numpy(float)
    ix = p25['O'].index
    g = lambda s: int(ix.get_loc(pd.Timestamp(s)))
    s0, k2, k23, e = g('2020-03-01'), g('2022-01-01'), g('2023-01-01'), len(ix) - 1
    out = {}
    for fee in (0.0, 0.0006, 0.0010, 0.0020):
        out[str(fee)] = dict(H1_open_open=float(O[k2] / O[s0] - 1) if fee == 0 else None,
                             H1=bh(O, C, s0, k2 - 1, fee), H2=bh(O, C, k2, e, fee), full=bh(O, C, s0, e, fee),
                             y2022_close_to_open_open=float(O[k23] / O[k2] - 1),
                             y2022_open_to_close=bh(O, C, k2, k23 - 1, fee))
    out['v30_style_2022'] = float(C[k23 - 1] / O[k2] - 1)
    out['v34_style_H1_open_to_open'] = float(O[k2] / O[s0] - 1)
    out['v34_style_H2_close_to_close_end'] = float(C[e] / O[k2] - 1)
    print('BENCH', json.dumps(out, indent=1), flush=True)
    return out


def main():
    part = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    p25, p26 = load_panels()
    if part == 'bench':
        res = part_bench(p25)
    elif part == 'check':
        res = part_check(p25, p26)
    elif part == 'universe':
        _, res = part_universe(p25, p26)
    elif part == 'v34':
        M26, _ = part_universe(p25, p26)
        res = part_v34(p25, p26, M26)
    elif part == 'v30':
        res = part_v30(p25, p26)
    elif part == 'v30ov':
        res = part_v30ov(p25, p26)
    elif part == 'v29':
        res = part_v29(p25, p26)
    else:
        raise SystemExit('unknown part')
    (OUT / f'part_{part}.json').write_text(json.dumps(res, indent=1, default=float), encoding='utf-8')
    print('WROTE', OUT / f'part_{part}.json', flush=True)




# ---------------------------------------------------------------- V30 R288 overlay-faithful (A9 semantics)
def events06_overlay(I, D, start, final, va, am):
    """NEWI-06 base state is kept separately from the ATR overlay state, as in a9_crypto_drawdown.overlays:
    an ATR stop-out does not clear the base position, so the name cannot re-enter until the base exits.
    Base exits and delisting exits (real mask) are applied as in the base rule."""
    C, A, acc, rat, chan, low10 = I['close'], I['atr'], I['accel'], I['ratio'], I['chan'], I['low10']
    mem, real, syms = D['mem'], D['real'], D['syms']
    n = C.shape[1]
    in_base, act = np.zeros(n, bool), np.zeros(n, bool)
    stop = np.full(n, np.nan)
    ev = {}
    with np.errstate(invalid='ignore'):
        for t in range(start, final + 1):
            evs, exited = [], np.zeros(n, bool)
            c, a = C[t], A[t]
            for i in np.flatnonzero(in_base):
                base_exit = (np.isfinite(low10[t, i]) and c[i] < low10[t, i]) or (not real[t, i])
                if base_exit:
                    in_base[i] = False; exited[i] = True
                    if act[i]:
                        evs.append(('EXIT', i)); act[i] = False; stop[i] = np.nan
            for i in np.flatnonzero(act):
                if c[i] <= stop[i]:
                    evs.append(('EXIT', i)); act[i] = False; stop[i] = np.nan
                elif np.isfinite(a[i]) and a[i] > 0:
                    lvl = c[i] - 3 * a[i]
                    stop[i] = max(stop[i], lvl)
            slots = min(V30.MAX_DAILY, V30.K06 - int(in_base.sum()))
            if slots > 0:
                ok = (mem[t] & real[t] & ~in_base & ~exited & np.isfinite(A[t]) & (A[t] > 0)
                      & (acc[t] >= va) & (rat[t] <= am) & (C[t] > chan[t]))
                cand = sorted((-((C[t, i] - chan[t, i]) / A[t, i]), syms[i], i) for i in np.flatnonzero(ok))
                for _, _, i in cand[:slots]:
                    in_base[i] = True
                    if (not act[i]) and (not exited[i]) and np.isfinite(A[t, i]) and A[t, i] > 0:
                        act[i] = True; stop[i] = C[t, i] - 3 * A[t, i]
                        evs.append(('ENTER', i))
            if evs:
                ev[t] = evs
    return ev


def part_v30ov(p25, p26):
    D = prep_v30(p25, p26)
    I = V30.ind06(D)
    cal = D['cal']
    rule = V30.RULES['R288_NEWI06_ATR']
    cells_out = []
    for ci, cell in enumerate(rule['cells']):
        cr = {'cell': list(cell), 'centre': ci == 0, 'halves': {}}
        for h, (s, e) in V30.HALVES.items():
            start, final = cal.get_loc(s), cal.get_loc(e)
            ev = events06_overlay(I, D, start, final, cell[0], cell[1])
            cr['halves'][h] = {}
            for name, (fee, lag) in V30.SCEN.items():
                navs, trades = V30.simulate(D, ev, start, final, fee, lag, V30.K06)
                cr['halves'][h][name] = V30.stats(navs, trades, start, final, D)
                if name == 'base':
                    cr['halves'][h][name]['_navs'] = navs
                    cr['halves'][h][name]['n_signal_enter'] = int(sum(1 for v in ev.values() for k, _ in v if k == 'ENTER'))
        cells_out.append(cr)
        print('V30ov', cell, {h: (cr['halves'][h]['base']['trades'], round(cr['halves'][h]['base']['net_return'], 4)) for h in V30.HALVES}, flush=True)
    cen = cells_out[0]
    for h in V30.HALVES:
        c_net = cen['halves'][h]['base']['net_return']
        nb = [x['halves'][h]['base']['net_return'] for x in cells_out[1:]]
        cen.setdefault('flat', {})[h] = (None if (c_net is None or c_net <= 0) else
                                        sum(1 for v in nb if v is not None and v >= 0.5 * c_net) / len(nb))
    navs_h2 = cen['halves']['H2']['base']['_navs']
    c22 = cal.get_loc(pd.Timestamp('2022-12-31', tz=UTC))
    btc = D['syms'].index('BTC')
    btc22 = dict(strat_2022=(navs_h2[c22] - 1.0) if navs_h2 and c22 in navs_h2 else None,
                 btc_2022=float(D['C'][c22, btc] / D['O'][cal.get_loc(pd.Timestamp('2022-01-01', tz=UTC)), btc] - 1.0))
    for c in cells_out:
        for h in V30.HALVES:
            for s in c['halves'][h]:
                c['halves'][h][s].pop('_navs', None)
    verdict = V30.judge(cells_out, btc22)
    return dict(cells=[V30.clean(c) for c in cells_out], btc22=btc22, verdict=V30.clean(verdict),
                failed=[k for k, v in verdict['checks'].items() if not v])


if __name__ == '__main__':
    main()
