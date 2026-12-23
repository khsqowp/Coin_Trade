#!/usr/bin/env python3
"""V30: PIT TRAIN retest of frozen NEWI-38 (#271), NEWI-06 (#277) and NEWI-06 + ATR stop (#288).
Prereg: docs/research/V30_PREREG_newi06_38_pit.md. Rows at/after 2023-11-06 are dropped at parse time."""
import hashlib, json, os, re, zipfile
from pathlib import Path
import numpy as np, pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
PANEL = TD / 'cache/v26_train/C/panel.pkl'
UM_DIR = TD / 'external/crypto/binance_um_klines_1d_all/zip'
FUND_DIR = TD / 'external/crypto/binance_um_funding_all/zip'
OUT = TD / 'cache/v30_train'
UTC = 'UTC'
CUT = pd.Timestamp('2023-11-06', tz=UTC)
CUT_MS = int(CUT.value // 1_000_000)
LAST = pd.Timestamp('2023-11-05', tz=UTC)
ORIGIN = pd.Timestamp('2018-07-01', tz=UTC)
HALVES = {'H1': (pd.Timestamp('2020-03-01', tz=UTC), pd.Timestamp('2021-12-31', tz=UTC)),
          'H2': (pd.Timestamp('2022-01-01', tz=UTC), LAST)}
SCEN = {'base': (0.0010, 1), 'cost_2x': (0.0020, 1), 'delay_1bar': (0.0010, 2), 'cost_2x_delay': (0.0020, 2)}
K38, K06, MAX_DAILY = 8, 6, 2
Q_CELLS = [(1.25, 0.85), (1.10, 0.85), (1.50, 0.85), (1.25, 0.70), (1.25, 1.00)]
RULES = {
    'R271_NEWI38': dict(kind=38, cells=[(5, 3.0), (3, 3.0), (7, 3.0), (5, 2.0), (5, 4.0)]),
    'R277_NEWI06': dict(kind=6, atr=False, cells=Q_CELLS),
    'R288_NEWI06_ATR': dict(kind=6, atr=True, cells=Q_CELLS),
}


def month_ok(name):  # keep monthly zips up to 2023-11; rows are cut again below
    m = re.search(r'-(\d{4})-(\d{2})\.zip$', name)
    return bool(m) and (int(m[1]), int(m[2])) <= (2023, 11)


def read_panel():
    p = pd.read_pickle(PANEL)
    assert p['last'] == '2023-11-05', p['last']
    mx = max([f.index.max() for f in p['F'].values()] + [p['member'].index.max()])
    assert mx <= LAST, mx
    print('panel max date', mx.date(), 'symbols', len(p['F']), flush=True)
    return p


def read_qv(paths):
    if not paths:
        return pd.Series(dtype=float)
    parts = []
    for path in sorted(paths):
        with zipfile.ZipFile(path) as z:
            raw = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 7])
        t = pd.to_numeric(raw[0], errors='coerce')
        raw = raw.loc[t.notna()]
        ts = t.loc[t.notna()].astype('int64').to_numpy()
        ts = np.where(ts > 10**14, ts // 1000, ts)
        idx = pd.to_datetime(ts, unit='ms', utc=True)
        s = pd.Series(pd.to_numeric(raw[7], errors='coerce').to_numpy(float), index=idx)
        parts.append(s[idx < CUT])
    s = pd.concat(parts)
    s = s[~s.index.duplicated(keep='first')].sort_index()
    return s.groupby(s.index.normalize()).last()


def read_fund(paths):
    if not paths:
        return pd.Series(dtype=float)
    rows = []
    for path in sorted(paths):
        with zipfile.ZipFile(path) as z:
            raw = pd.read_csv(z.open(z.namelist()[0]))
        t = raw['calc_time'].to_numpy(np.int64)
        keep = t < CUT_MS
        rows.append(pd.DataFrame({'t': t[keep], 'r': raw['last_funding_rate'].to_numpy(float)[keep]}))
    df = pd.concat(rows)
    day = pd.to_datetime((df['t'] // 86_400_000) * 86_400_000, unit='ms', utc=True)
    return df.groupby(day)['r'].sum()


def group_paths(folder, marker):
    out = {}
    for p in folder.iterdir():
        if p.name.endswith('.zip') and marker in p.name and month_ok(p.name):
            out.setdefault(p.name.split(marker)[0], []).append(p)
    return out


def dense(p):
    F, pads = p['F'], p['pad_info']
    syms = sorted(F)
    cal = p['member'].index
    assert (np.diff(cal.values).astype('timedelta64[D]').astype(int) == 1).all(), 'calendar not daily'
    real = np.column_stack([cal.isin(F[s].index) & (cal <= pads.get(s, F[s].index.max())) for s in syms])
    col = lambda c: np.column_stack([F[s].reindex(cal)[c].to_numpy(float) for s in syms])
    qv_paths, fund_paths = group_paths(UM_DIR, '-1d-'), group_paths(FUND_DIR, '-fundingRate-')
    qv = pd.DataFrame({s: read_qv(qv_paths.get(s + 'USDT', [])).reindex(cal) for s in syms}, index=cal)
    fr = pd.DataFrame({s: read_fund(fund_paths.get(s + 'USDT', [])).reindex(cal) for s in syms}, index=cal)
    print('qv symbols with data', int(qv.notna().any().sum()), 'funding symbols', int(fr.notna().any().sum()), flush=True)
    mem = p['member'].reindex(columns=syms).fillna(False).astype(bool).to_numpy()
    O0, C0 = col('Open'), col('Close')
    Cff = pd.DataFrame(C0, index=cal).ffill().to_numpy()
    alive = np.column_stack([cal <= pads.get(s, F[s].index.max()) for s in syms])
    return dict(syms=syms, cal=cal, real=real, alive=alive, Cff=Cff, Ofill=np.where(np.isfinite(O0), O0, Cff), mem=mem,
                O=O0, H=col('High'), L=col('Low'), C=C0, QV=qv.to_numpy(float), FR=np.nan_to_num(fr.to_numpy(float), nan=0.0))


def ind06(D):
    cols = D['syms']; idx = D['cal']
    df = lambda a: pd.DataFrame(a, index=idx, columns=cols)
    real = D['real']
    C = df(np.where(real, D['C'], np.nan)); H = df(np.where(real, D['H'], np.nan)); L = df(np.where(real, D['L'], np.nan))
    Q = df(np.where(real & (D['QV'] > 0), D['QV'], np.nan))
    ret = C / C.shift(1) - 1
    ami = ret.abs() / Q
    prev = C.shift(1)
    tr = pd.DataFrame(np.fmax(np.fmax((H - L).to_numpy(), (H - prev).abs().to_numpy()), (L - prev).abs().to_numpy()),
                      index=idx, columns=cols)
    q7, q30 = Q.rolling(7).mean(), Q.rolling(30).mean()
    a7, a30 = ami.rolling(7).mean(), ami.rolling(30).mean()
    return dict(close=C.to_numpy(), atr=tr.rolling(20).mean().to_numpy(), accel=(q7 / q30).where(q30 > 0).to_numpy(),
                ratio=(a7 / a30).where(a30 > 0).to_numpy(), chan=H.shift(1).rolling(20).max().to_numpy(),
                low10=L.shift(1).rolling(10).min().to_numpy())


def events06(I, D, start, final, va, am, atr_stop):
    C, A, acc, rat, chan, low10 = I['close'], I['atr'], I['accel'], I['ratio'], I['chan'], I['low10']
    mem, real, syms = D['mem'], D['real'], D['syms']
    n = C.shape[1]
    in_sig, stop = np.zeros(n, bool), np.full(n, np.nan)
    ev = {}
    with np.errstate(invalid='ignore'):
        for t in range(start, final + 1):
            evs, exited = [], np.zeros(n, bool)
            for i in np.flatnonzero(in_sig):
                c, a = C[t, i], A[t, i]
                hit = bool(np.isfinite(low10[t, i]) and c < low10[t, i])
                if atr_stop and np.isfinite(stop[i]) and c <= stop[i]:
                    hit = True
                if hit:
                    evs.append(('EXIT', i)); in_sig[i] = False; stop[i] = np.nan; exited[i] = True
                elif atr_stop and np.isfinite(a) and a > 0:
                    lvl = c - 3 * a
                    stop[i] = max(stop[i], lvl) if np.isfinite(stop[i]) else lvl
            slots = min(MAX_DAILY, K06 - int(in_sig.sum()))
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


def blocks38(B, D):
    cal, real, O, H, L, C = D['cal'], D['real'], D['O'], D['H'], D['L'], D['C']
    days = np.asarray((cal - ORIGIN) // pd.Timedelta(days=1)).astype(int)
    bid = days // B
    ids = np.unique(bid)
    K, N = len(ids), C.shape[1]
    Ob, Hb, Lb, Cb = (np.full((K, N), np.nan) for _ in range(4))
    end, full = np.full(K, -1), np.zeros(K, bool)
    for k, b in enumerate(ids):
        pos = np.flatnonzero(bid == b)
        full[k] = len(pos) == B
        end[k] = pos[-1]
        ok = real[pos].all(axis=0) & full[k]
        Ob[k] = np.where(ok, O[pos[0]], np.nan); Hb[k] = np.where(ok, H[pos].max(axis=0), np.nan)
        Lb[k] = np.where(ok, L[pos].min(axis=0), np.nan); Cb[k] = np.where(ok, C[pos[-1]], np.nan)
    prevC = np.vstack([np.full((1, N), np.nan), Cb[:-1]])
    tr = np.fmax(np.fmax(Hb - Lb, np.abs(Hb - prevC)), np.abs(Lb - prevC))
    atr = pd.DataFrame(tr).rolling(14).mean().to_numpy()
    chan = pd.DataFrame(Hb).shift(1).rolling(10).max().to_numpy()
    return dict(end=end, full=full, C=Cb, ATR=atr, chan=chan)


def events38(blk, D, start, final, mult):
    mem, syms = D['mem'], D['syms']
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
                if np.isfinite(C[i]):
                    peak[i] = max(peak[i], C[i])
                    if np.isfinite(A[i]) and C[i] < peak[i] - mult * A[i]:
                        evs.append(('EXIT', i)); in_sig[i] = False
            slots = K38 - int(in_sig.sum())
            if slots > 0:
                ok = mem[e] & np.isfinite(C) & np.isfinite(ch) & (C > ch) & np.isfinite(A) & (A > 0) & ~in_sig
                cand = sorted((-((C[i] - ch[i]) / A[i]), syms[i], i) for i in np.flatnonzero(ok))
                for _, _, i in cand[:slots]:
                    evs.append(('ENTER', i)); in_sig[i] = True; peak[i] = C[i]
            if evs:
                ev[e] = evs
    return ev


def simulate(D, ev, start, final, fee, lag, K):
    O, C, FR, real, alive = D['Ofill'], D['Cff'], D['FR'], D['real'], D['alive']
    exec_map = {}
    for sig, evs in ev.items():
        for kind, i in evs:
            if sig + lag <= final:
                exec_map.setdefault(sig + lag, []).append((kind, i))
    cash, pos, trades, navs = 1.0, {}, [], {}

    def close(i, px):
        q = pos.pop(i)
        proceeds = q['margin'] + q['qty'] * (px - q['entry']) - abs(q['qty']) * px * fee
        trades.append((q['qty'] * (px - q['entry']) - q['fund'] - q['margin'] * fee - abs(q['qty']) * px * fee, q['margin']))
        return proceeds

    def value(i, px):
        q = pos[i]
        return q['margin'] + q['qty'] * (px - q['entry'])

    for d in range(start, final + 1):
        if d > start:
            for i in list(pos):
                if alive[d, i] and np.isfinite(C[d - 1, i]):
                    pay = pos[i]['qty'] * C[d - 1, i] * FR[d, i]
                    cash -= pay; pos[i]['fund'] += pay
        if d == final:
            for i in list(pos):
                cash += close(i, O[d, i])
            navs[d] = cash
            break
        for kind, i in exec_map.get(d, []):
            if kind == 'EXIT' and i in pos:
                cash += close(i, O[d, i])
        for i in list(pos):
            if not alive[d, i]:
                cash += close(i, O[d, i])
        nav_open = cash + sum(value(i, O[d, i]) for i in pos)
        if not np.isfinite(nav_open) or nav_open <= 0:
            print('NAV_FAIL day', d, 'cash', round(cash,4), 'npos', len(pos), 'nav_open', locals().get('nav_open'), 'nav_close', locals().get('nav_close'), flush=True); return None, trades
        enters = [i for kind, i in exec_map.get(d, []) if kind == 'ENTER' and i not in pos and real[d, i] and np.isfinite(O[d, i])]
        if enters:
            target = nav_open / K
            total = len(enters) * target
            scale = min(1.0, max(0.0, cash / (1 + fee)) / total) if total > 0 else 0.0
            margin = target * scale
            if margin > 1e-12:
                for i in enters:
                    cash -= margin * (1 + fee)
                    pos[i] = dict(qty=margin / O[d, i], margin=margin, entry=O[d, i], fund=0.0)
        nav_close = cash + sum(value(i, C[d, i]) for i in pos)
        if not np.isfinite(nav_close) or nav_close <= 0:
            print('NAV_FAIL day', d, 'cash', round(cash,4), 'npos', len(pos), 'nav_open', locals().get('nav_open'), 'nav_close', locals().get('nav_close'), flush=True); return None, trades
        navs[d] = nav_close
    return navs, trades


def stats(navs, trades, start, final, D):
    if navs is None:
        return dict(status='NAV_FAIL', trades=None, pf=None, ev_bp=None, mdd=None, net_return=None)
    pnl = np.array([t[0] for t in trades], float); mar = np.array([t[1] for t in trades], float)
    series = np.array([1.0] + [navs[d] for d in range(start, final + 1)])
    assert abs((series[-1] - 1.0) - pnl.sum()) < 1e-9, 'NAV identity broken'
    pf = float(pnl[pnl > 0].sum() / -pnl[pnl < 0].sum()) if (pnl < 0).any() else None
    ev_bp = float(np.mean(pnl / mar) * 1e4) if len(pnl) else None
    mdd = float((1 - series / np.maximum.accumulate(series)).max())
    btc = D['syms'].index('BTC')
    out = dict(status='OK', trades=int(len(pnl)), pf=pf, ev_bp=ev_bp, mdd=mdd, net_return=float(series[-1] - 1.0),
               btc_hold=float(D['O'][final, btc] / D['O'][start, btc] - 1.0),
               _pnl_sum=float(pnl.sum()), _n=int(len(pnl)), _ev_sum=float((pnl / mar).sum()) if len(pnl) else 0.0)
    return out


def run_cell(rule, cell, D, I, blk, start, final):
    if rule['kind'] == 38:
        B, mult = cell
        ev = events38(blk[B], D, start, final, mult)
    else:
        va, am = cell
        ev = events06(I, D, start, final, va, am, rule['atr'])
    K = K38 if rule['kind'] == 38 else K06
    res = {}
    for name, (fee, lag) in SCEN.items():
        navs, trades = simulate(D, ev, start, final, fee, lag, K)
        res[name] = stats(navs, trades, start, final, D)
        if name == 'base':
            res[name]['n_signal_enter'] = int(sum(1 for v in ev.values() for k, _ in v if k == 'ENTER'))
            res[name]['_navs'] = navs
    return res


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items() if not k.startswith('_')}
    if isinstance(o, float) and not np.isfinite(o):
        return None
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def judge(cells, btc22):
    c = cells[0]
    H = c['halves']
    flat = {h: c['flat'][h] for h in H}
    tot_n = H['H1']['base']['trades'] + H['H2']['base']['trades'] if None not in (H['H1']['base']['trades'], H['H2']['base']['trades']) else 0
    pool_ev = None
    if tot_n:
        pool_ev = (H['H1']['base']['_ev_sum'] + H['H2']['base']['_ev_sum']) / tot_n * 1e4
    checks = {
        'a_beats_btc_hold_each_half': all(H[h]['base']['net_return'] is not None and H[h]['base']['net_return'] > H[h]['base']['btc_hold'] for h in H),
        'b_2022_beats_btc': btc22['strat_2022'] is not None and btc22['strat_2022'] > btc22['btc_2022'],
        'c_trades_pf_ev': all((H[h]['base']['trades'] or 0) >= 20 and (H[h]['base']['pf'] or 0) >= 1.3 for h in H)
                          and tot_n >= 60 and pool_ev is not None and pool_ev >= 15,
        'd_mdd_each_half': all(H[h]['base']['mdd'] is not None and H[h]['base']['mdd'] <= 0.40 for h in H),
        'e_cost_stress_positive': all(H[h][s]['net_return'] is not None and H[h][s]['net_return'] > 0
                                      for h in H for s in ('cost_2x', 'delay_1bar', 'cost_2x_delay')),
        'f_neighbour_flat_each_half': all(flat[h] is not None and flat[h] >= 0.70 for h in H),
    }
    return dict(checks=checks, pass_=all(checks.values()), pooled_trades=tot_n, pooled_ev_bp=pool_ev)


def main():
    p = read_panel()
    D = dense(p)
    I = ind06(D)
    blk = {B: blocks38(B, D) for B in (3, 5, 7)}
    out = dict(scope='TRAIN_ONLY_NOT_G', panel_sha256=hashlib.sha256(PANEL.read_bytes()).hexdigest(),
               panel_max_date='2023-11-05', runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               universe='PIT top45 by 30d median QV (V26_C panel), delisted included, UM funding signed', rules={})
    cal = D['cal']
    for rname, rule in RULES.items():
        cells_out = []
        for ci, cell in enumerate(rule['cells']):
            cell_res = {'cell': list(cell), 'centre': ci == 0, 'halves': {}}
            for h, (s, e) in HALVES.items():
                start, final = cal.get_loc(s), cal.get_loc(e)
                cell_res['halves'][h] = run_cell(rule, cell, D, I, blk, start, final)
            cells_out.append(cell_res)
            print(rname, cell, 'base', {h: (cell_res['halves'][h]['base']['status'], cell_res['halves'][h]['base']['trades'],
                  None if cell_res['halves'][h]['base']['net_return'] is None else round(cell_res['halves'][h]['base']['net_return'], 3))
                  for h in HALVES}, flush=True)
        # per-half flatness over the centre's grid neighbours (base scenario)
        cen = cells_out[0]
        for h in HALVES:
            c_net = cen['halves'][h]['base']['net_return']
            nb = [x['halves'][h]['base']['net_return'] for x in cells_out[1:]]
            cen['flat'] = cen.get('flat', {})
            cen['flat'][h] = (None if (c_net is None or c_net <= 0) else
                              sum(1 for v in nb if v is not None and v >= 0.5 * c_net) / len(nb))
        strat22 = cen['halves']['H2']['base'].get('_navs')
        navs_h2 = cen['halves']['H2']['base']['_navs']
        btc = D['syms'].index('BTC')
        c22 = cal.get_loc(pd.Timestamp('2022-12-31', tz=UTC))
        btc22 = dict(strat_2022=(navs_h2[c22] - 1.0) if navs_h2 and c22 in navs_h2 else None,
                     btc_2022=float(D['C'][c22, btc] / D['O'][cal.get_loc(pd.Timestamp('2022-01-01', tz=UTC)), btc] - 1.0))
        for cell_res in cells_out:
            for h in HALVES:
                for s in cell_res['halves'][h]:
                    cell_res['halves'][h][s].pop('_navs', None)
        verdict = judge(cells_out, btc22)
        out['rules'][rname] = dict(cells=[clean(c) for c in cells_out], btc_2022_check=btc22, verdict=verdict)
        out['rules'][rname]['verdict']['pass_'] = bool(verdict['pass_'])
        print(rname, 'PASS' if verdict['pass_'] else 'FAIL', verdict['checks'], flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(clean(out), indent=1, ensure_ascii=False), encoding='utf-8')
    print('wrote', OUT / 'results.json', flush=True)


if __name__ == '__main__':
    main()
