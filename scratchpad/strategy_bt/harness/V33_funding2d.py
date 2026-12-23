"""V33: PIT retest of frozen CR2 funding-2d and drawdown-2d (TRAIN only).
Prereg: docs/research/V33_PREREG_funding2d_pit.md. Nothing on or after 2023-11-06 is loaded."""
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
import CR2_factors as CF  # frozen residual() and CR2 neutral portfolio (reference check only)
import ROT_orderlevel as RO  # non-crypto exclusion, as V25_panel.py

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT_DIR = TD / 'cache/v33_train'
START = pd.Timestamp('2020-03-01')
END = pd.Timestamp('2023-11-05')
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), END)
BTC = 'BTCUSDT'
TOP = 45
SCEN = {'base': (0.0006, 1), 'fee12': (0.0012, 1), 'delay': (0.0006, 2), 'stress': (0.0012, 2)}
SCHEDULES = {'2d': 2, '7d': 7}
CR2_RESULTS = TD / 'CR2_results_btcfix_20261206.json'


def load():
    v25 = pickle.load(open(TD / 'cache/v25_train/panel.pkl', 'rb'))
    v26 = pickle.load(open(TD / 'cache/v26_train/C/panel.pkl', 'rb'))
    frames = {k: v25[k].sort_index() for k in ('O', 'C', 'Q', 'F', 'FO')}
    for k, df in frames.items():
        assert df.index.max() == END, (k, df.index.max())
        assert df.index.equals(frames['C'].index) and df.columns.equals(frames['C'].columns), k
    assert v26['last'] == '2023-11-05'
    assert v26['member'].index.max() == pd.Timestamp('2023-11-05', tz='UTC')
    ohlcv_max = max(f.index.max() for f in v26['F'].values())
    assert ohlcv_max <= pd.Timestamp('2023-11-05', tz='UTC'), ohlcv_max
    assert all({'High', 'Low', 'Volume'} <= set(f.columns) for f in v26['F'].values())
    maxes = {k: str(df.index.max().date()) for k, df in frames.items()}
    maxes['v26_member'] = str(v26['member'].index.max().date())
    maxes['v26_ohlcv'] = str(ohlcv_max.date())
    return frames, v26, maxes


def pit_members(Q, excl):
    q = Q.where(Q > 0)
    med = q.rolling(30, min_periods=30).median().where(q.rolling(30, min_periods=30).count() == 30)
    drop = [c for c in med.columns if c in excl or c == BTC]
    med[drop] = np.nan
    arr = med.to_numpy()
    member = np.zeros(arr.shape, dtype=bool)
    for i in range(arr.shape[0]):
        ok = np.flatnonzero(np.isfinite(arr[i]))
        if ok.size:
            member[i, ok[np.argsort(-arr[i, ok], kind='stable')[:TOP]]] = True
    return pd.DataFrame(member, index=Q.index, columns=Q.columns)


def portfolio_d(scores, beta, eligible, d):
    """CR2_factors.portfolio(mode='neutral') with tail size count//d; d=3 is the frozen centre."""
    valid = np.isfinite(scores) & eligible & np.isfinite(beta)
    count = valid.sum(axis=-1, keepdims=True)
    order = np.argsort(np.where(valid, scores, np.inf), axis=-1, kind='stable')
    rank = np.argsort(order, axis=-1)
    k = np.maximum(count // d, 1)
    top = valid & (rank >= count - k) & (count >= CF.MIN_NAMES)
    bottom = valid & (rank < k) & (count >= CF.MIN_NAMES)
    selected = top | bottom
    raw = top.astype(float) - bottom
    b = np.where(selected, beta, 0)
    centered = np.where(selected, b - b.sum(axis=-1, keepdims=True) / (2 * k), 0)
    var = (centered ** 2).sum(axis=-1, keepdims=True)
    slope = (raw * centered).sum(axis=-1, keepdims=True) / np.maximum(var, 1e-12)
    weights = raw - slope * centered
    gross = np.abs(weights).sum(axis=-1, keepdims=True)
    return np.divide(weights, gross, out=np.zeros_like(weights), where=gross > 1e-10)


def simulate(Ov, Cv, Fv, Cf, W, s0, lag, fee, sig_rows):
    T, N = Cv.shape
    exec_map = {t + lag: t for t in sig_rows if t + lag <= T - 1}
    units = np.zeros(N)
    nav = 1.0
    rets = np.zeros(T - s0 - 1)
    st = {'rebalances': 0, 'trades': 0, 'untradable_skips': 0, 'forced_exits': 0, 'cost': 0.0}
    for d in range(s0 + 1, T):
        prev = np.nan_to_num(Cf[d - 1])
        op = Ov[d]
        opx = np.where(np.isfinite(op) & (op > 0), op, prev)
        start = nav + float(np.sum(units * (opx - prev)))
        dead = (units != 0) & ~np.isfinite(Cv[d])
        if dead.any():
            cost = fee * float(np.sum(np.abs(units[dead]) * opx[dead]))
            start -= cost
            st['cost'] += cost
            st['forced_exits'] += int(dead.sum())
            units = np.where(dead, 0.0, units)
        if d in exec_map:
            tgt = W[exec_map[d]]
            tradable = np.isfinite(op) & (op > 0)
            desired = np.where(tradable, tgt * start / opx, units)
            diff = desired - units
            cost = fee * float(np.sum(np.abs(diff) * opx))
            start -= cost
            st['cost'] += cost
            st['trades'] += int(np.sum(np.abs(diff) > 1e-12))
            st['untradable_skips'] += int(np.sum((tgt != 0) & ~tradable))
            st['rebalances'] += 1
            units = desired
        clos = np.where(np.isfinite(Cv[d]), Cv[d], opx)
        intraday = float(np.sum(units * (clos - opx)))
        fund = np.where(np.isfinite(Fv[d]), Fv[d], 0.0)  # missing funding counted as zero (documented)
        funding = -float(np.sum(units * opx * fund))
        end = start + intraday + funding
        if d == T - 1:
            cost = fee * float(np.sum(np.abs(units) * clos))
            end -= cost
            st['cost'] += cost
            units = np.zeros(N)
        rets[d - s0 - 1] = end / nav - 1
        nav = end
    return rets, st


def stats(r):
    net = float(np.prod(1 + r) - 1)
    sd = float(r.std(ddof=1))
    sharpe = float(r.mean() / sd * np.sqrt(365)) if sd > 0 else 0.0
    nav = np.cumprod(1 + r)
    peak = np.maximum.accumulate(np.r_[1.0, nav])[1:]
    return {'net': net, 'sharpe': sharpe, 'mdd': float(np.max(1 - nav / peak))}


def btc_hold(Ov, Cv, bcol, start, end, fee):
    e, x = Ov[start, bcol], Cv[end, bcol]
    assert np.isfinite(e) and np.isfinite(x)
    return float(x / (e * (1 + fee)) * (1 - fee) - 1)


def main():
    frames, v26, maxes = load()
    O, C, Q, F, FO = (frames[k] for k in ('O', 'C', 'Q', 'F', 'FO'))
    dates = C.index
    T = len(dates)
    s0 = int(dates.get_loc(START))
    bcol = list(C.columns).index(BTC)
    excl = {c for c in C.columns if RO.why_excluded(c) is not None}
    member = pit_members(Q, excl)
    fixed_names = set(json.loads(CR2_RESULTS.read_text())['symbols'])
    fixed = pd.DataFrame(np.tile(C.columns.isin(sorted(fixed_names)), (T, 1)), index=dates, columns=C.columns)
    qq = Q.where(Q > 0)
    base_ok = C.notna() & (qq.rolling(7).count() >= 6)
    base_ok[BTC] = False
    avail = {'PIT': base_ok & member, 'FIXED': base_ok & fixed}
    ret = np.log(C).diff()
    btc_ret = ret[BTC]
    beta = ret.rolling(28).cov(btc_ret).div(btc_ret.rolling(28).var(), axis=0).to_numpy(float)
    vol = ret.rolling(21).std()
    liq = np.log(qq).rolling(21).median()
    fund = F.where(FO > 0).where(C.notna())
    raw = {
        'funding': {'7d_c': -fund.rolling(7).mean(), '5d': -fund.rolling(5).mean(), '10d': -fund.rolling(10).mean()},
        'drawdown': {'42d_c': C / C.rolling(42).max(), '28d': C / C.rolling(28).max(), '56d': C / C.rolling(56).max()},
    }
    variants = {  # label -> (raw key, tail denominator); centre is '<rule>' with den 3
        'funding': [('centre', '7d_c', 3), ('win5', '5d', 3), ('win10', '10d', 3), ('tail4', '7d_c', 4), ('tail5', '7d_c', 5)],
        'drawdown': [('centre', '42d_c', 3), ('win28', '28d', 3), ('win56', '56d', 3), ('tail4', '42d_c', 4), ('tail5', '42d_c', 5)],
    }
    # Reference check: the centre must reproduce CR2_factors.portfolio exactly.
    av_pit = avail['PIT'].to_numpy(bool)
    sc = CF.residual(raw['funding']['7d_c'].where(avail['PIT']), (vol.where(avail['PIT']), liq.where(avail['PIT'])))
    diff_ref = float(np.nanmax(np.abs(portfolio_d(sc, beta, av_pit, 3) - CF.portfolio(sc, beta, av_pit, 'neutral'))))
    assert diff_ref < 1e-12, diff_ref
    cells, weights_info = [], {}
    rule_scores = {}
    for u in ('PIT', 'FIXED'):
        av = avail[u]
        av_arr = av.to_numpy(bool)
        for rule, vs in variants.items():
            for label, key, den in vs:
                score = CF.residual(raw[rule][key].where(av), (vol.where(av), liq.where(av)))
                W = portfolio_d(score, beta, av_arr, den)
                rule_scores[(u, rule, label)] = W
                for sname, step in SCHEDULES.items():
                    sig = list(range(s0, T - 1, step))
                    active = np.count_nonzero(W[sig], axis=1)
                    res = {}
                    for scen, (fee, lag) in SCEN.items():
                        rets, st = simulate(O.to_numpy(float), C.to_numpy(float),
                                            fund.to_numpy(float), C.ffill().to_numpy(float),
                                            W, s0, lag, fee, sig)
                        full = stats(rets)
                        rd = pd.DatetimeIndex(dates[s0 + 1:])
                        halves = {h: stats(rets[(rd >= a) & (rd <= b)]) for h, (a, b) in (('H1', H1), ('H2', H2))}
                        res[scen] = {'full': full, 'halves': halves, 'exec': st}
                    btc = {}
                    for scen, (fee, lag) in SCEN.items():
                        btc[scen] = {'full': btc_hold(O.to_numpy(float), C.to_numpy(float), bcol, s0 + lag, T - 1, fee),
                                     'H1': btc_hold(O.to_numpy(float), C.to_numpy(float), bcol, int(dates.get_loc(H1[0])), int(dates.get_loc(H1[1])), fee),
                                     'H2': btc_hold(O.to_numpy(float), C.to_numpy(float), bcol, int(dates.get_loc(H2[0])), T - 1, fee)}
                    p1 = (res['base']['full']['net'] > 0 and res['base']['full']['net'] > btc['base']['full']
                          and all(res['base']['halves'][h]['net'] > 0 and res['base']['halves'][h]['net'] > btc['base'][h] for h in ('H1', 'H2')))
                    p2 = res['stress']['full']['net'] > 0 and res['stress']['full']['sharpe'] > 0
                    cells.append({'universe': u, 'rule': rule, 'variant': label, 'schedule': sname,
                                  'avg_active_names': float(active.mean()), 'flat_signal_rows': int((active == 0).sum()),
                                  'signals': len(sig), 'scenarios': res, 'btc_hold': btc,
                                  'P1': bool(p1), 'P2': bool(p2), 'PASS': bool(p1 and p2)})
                    print(u, rule, label, sname, 'PASS' if (p1 and p2) else '-', round(res['base']['full']['net'], 4), flush=True)
    # Universe diagnostics (PIT).
    mc = member.sum(axis=1)[START:]
    delisted_members = [c for c in C.columns if member[c].any() and C[c].last_valid_index() is not None and C[c].last_valid_index() < END]
    # Membership agreement with the V26 C panel (base names, same days).
    m26 = v26['member'].copy()
    if m26.index.tz is not None:
        m26.index = m26.index.tz_localize(None)
    overlap = []
    for day in m26.index.intersection(dates):
        a = {c[:-4] for c in member.columns[member.loc[day].to_numpy()]}
        b = set(m26.columns[m26.loc[day].to_numpy()])
        if len(b) == 45:
            overlap.append(len(a & b) / 45)
    verdict = {}
    for rule in variants:
        v = {}
        for u in ('PIT', 'FIXED'):
            ok = {s: [c for c in cells if c['universe'] == u and c['rule'] == rule and c['variant'] == 'centre' and c['schedule'] == s][0]['PASS'] for s in SCHEDULES}
            v[u] = {s: ('PASS' if x else 'FAIL') for s, x in ok.items()}
            v[u]['verdict'] = ('SURVIVES_PIT_TRAIN' if all(ok.values()) else ('PARTIAL' if any(ok.values()) else 'FAILS')) if u == 'PIT' else 'LIST_EFFECT_REPORT_ONLY'
        verdict[rule] = v
    payload = {
        'status': 'TRAIN_ONLY_NOT_G', 'prereg': 'docs/research/V33_PREREG_funding2d_pit.md',
        'panel_max_dates': maxes, 'centre_reproduces_CR2_max_abs_diff': diff_ref,
        'pit_members_per_day': {'min': int(mc.min()), 'max': int(mc.max()), 'mean': float(mc.mean())},
        'pit_delisted_members_ever': len(delisted_members), 'pit_delisted_examples': delisted_members[:15],
        'pit_vs_v26_member_overlap_mean': float(np.mean(overlap)) if overlap else None, 'overlap_days': len(overlap),
        'fixed_symbols_in_panel': int(fixed.iloc[0].sum()),
        'denominator_cells': len(cells), 'verdicts': verdict, 'cells': cells,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'results.json').write_text(json.dumps(payload, indent=2, allow_nan=False, default=float) + '\n')
    print('WROTE', OUT_DIR / 'results.json', 'cells', len(cells))


if __name__ == '__main__':
    main()
