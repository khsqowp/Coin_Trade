#!/usr/bin/env python3
"""V50 execution realism runner (TRAIN only). Frozen spec: docs/research/V50_PREREG_execution.md.
Sleeve A (V42 C_W28_K10_s+) and mix M1 come from the V44 and V49 helpers. No panel pickles.
1h klines are read only for MANIFEST months <= 2023-10. Writes trading_data/cache/v50_train/results.json."""
import csv
import hashlib
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V44_taker_attack as V44  # noqa: E402  helpers only
import V49_overlay as V49  # noqa: E402  helpers only

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v50_train'
K1 = TD / 'external/crypto/binance_um_1h_train'
PREREG = TD.parent / 'docs/research/V50_PREREG_execution.md'
END = pd.Timestamp('2023-10-31')
ANCHOR = V44.ANCHOR
H1, H2, FULL = V44.H1, V44.H2, V44.FULL
BTC = 'BTCUSDT'
HC, IMR, MMR, G = 0.80, 0.50, 0.05, 1.0
Y_IMP = 1.0
LOOK = 168
ACCTS = {'10k': 1e4, '100k': 1e5, '1m': 1e6}
WINS = {'1h': 1, '4h': 4, '24h': 24}
MONTH_MAX = '2023-10'
FEE = 0.002
RNG = {'H1': H1, 'H2': H2, 'full': FULL}


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def load_1h(cols, D0, NH):
    n = len(cols)
    col_of = {c: i for i, c in enumerate(cols)}
    A = {k: np.full((NH, n), np.nan, dtype=np.float32) for k in ('open', 'high', 'low', 'close', 'vol', 'qv')}
    base_ms = int(D0.value // 10 ** 6)
    st = {'files': 0, 'rows': 0, 'off_grid': 0, 'past_grid_dropped': 0, 'missing_file': 0}
    with open(K1 / 'MANIFEST.csv', newline='') as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        if r['month'] > MONTH_MAX:
            continue
        s = r['symbol']
        i = col_of.get(s)
        if i is None:
            continue
        p = K1 / 'data/futures/um/monthly/klines' / s / '1h' / f"{s}-1h-{r['month']}.zip"
        if not p.is_file():
            st['missing_file'] += 1
            continue
        with zipfile.ZipFile(p) as z:
            with z.open(z.namelist()[0]) as fh:
                df = pd.read_csv(fh, header=None, usecols=[0, 1, 2, 3, 4, 5, 7])
        df.columns = ['ot', 'open', 'high', 'low', 'close', 'vol', 'qv']
        df = df.apply(pd.to_numeric, errors='coerce').dropna(subset=['ot'])
        ms = df['ot'].to_numpy(float)
        ms = np.where(ms > 1e14, ms / 1000.0, ms).astype('int64')
        d = ms - base_ms
        on = (d % 3600000) == 0
        h = d // 3600000
        ok = on & (h >= 0) & (h < NH)
        st['files'] += 1
        st['rows'] += int(ok.sum())
        st['off_grid'] += int((~on).sum())
        st['past_grid_dropped'] += int(((h >= NH) & on).sum())
        hh = h[ok]
        for k in A:
            A[k][hh, i] = df[k].to_numpy(float)[ok]
    return A, st


def stats(x, dates):
    out = {}
    for name, rng in RNG.items():
        m = np.asarray((dates >= rng[0]) & (dates <= rng[1]))
        out[name] = {'cagr': V49.cagr(x[m], rng), 'mdd': V49.mdd(x[m])}
    return out


def fill_test(A1, net, trades, Ov, dates, T):
    qv, vol = A1['qv'], A1['vol']
    res, nets = {}, {}
    total = sum(abs(d) for _, _, d in trades)
    for wname, wn in WINS.items():
        adj = np.zeros(T)
        costs, wts, miss = [], [], 0.0
        for k, i, dlt in trades:
            o = Ov[k, i]
            h0 = k * 24
            qq = qv[h0:h0 + wn, i].astype(float)
            vv = vol[h0:h0 + wn, i].astype(float)
            if not (np.isfinite(qq).all() and np.isfinite(vv).all() and vv.sum() > 0 and np.isfinite(o) and o > 0):
                miss += abs(dlt)
                continue
            P = qq.sum() / vv.sum()
            r = P / o - 1.0
            adj[k] -= dlt * r
            costs.append(np.sign(dlt) * r * 1e4)
            wts.append(abs(dlt))
        costs, wts = np.array(costs), np.array(wts)
        nets[wname] = net + adj
        res[wname] = {
            'trades_priced': int(len(costs)), 'trades_missing': int(len(trades) - len(costs)),
            'missing_weight_share': float(miss / total),
            'wmean_cost_bp': float((costs * wts).sum() / wts.sum()),
            'p50_cost_bp': float(np.percentile(costs, 50)), 'p90_cost_bp': float(np.percentile(costs, 90)),
            'max_cost_bp': float(costs.max()), 'min_cost_bp': float(costs.min()),
            'sleeve_A_20bp': stats(nets[wname], dates),
        }
    return res, nets


def excursions(A1, Ov, Wa, keys, T, cols, dates):
    recs = []
    for pk, k in enumerate(keys):
        k2 = keys[pk + 1] if pk + 1 < len(keys) else T - 1
        w = Wa[k]
        act = np.nonzero(w != 0)[0]
        if act.size == 0:
            continue
        h0, h1 = k * 24, k2 * 24
        o_in = Ov[k, act].astype(float)
        ww = w[act]
        ok_px = np.isfinite(o_in) & (o_in > 0)
        with np.errstate(all='ignore'):
            rh = A1['high'][h0:h1, act].astype(float) / o_in - 1.0
            rl = A1['low'][h0:h1, act].astype(float) / o_in - 1.0
        rh[:, ~ok_px] = np.nan
        rl[:, ~ok_px] = np.nan
        has = np.isfinite(rh).any(0) & np.isfinite(rl).any(0)
        is_s = ww < 0
        absw = np.abs(ww)
        up = np.where(np.isfinite(rh), rh, -np.inf).max(0)
        dn = np.where(np.isfinite(rl), rl, np.inf).min(0)
        short_worst = np.maximum(up, 0.0)
        long_worst = np.maximum(-dn, 0.0)
        loss_name = np.where(has, absw * np.where(is_s, short_worst, long_worst), 0.0)
        rh0 = np.where(np.isfinite(rh), rh, 0.0)
        rl0 = np.where(np.isfinite(rl), rl, 0.0)
        short_h = (absw[is_s] * rh0[:, is_s]).sum(1)
        long_h = (absw[~is_s] * (-rl0[:, ~is_s])).sum(1)
        book_h = short_h + long_h
        missing_share = float(absw[~has].sum() / absw.sum())
        s_idx = np.nonzero(is_s)[0]
        rec = {
            'date': dates[k], 'hold_days': int(k2 - k),
            'n_short': int(is_s.sum()), 'n_long': int((~is_s).sum()),
            'short_leg_upper': float(loss_name[is_s].sum()), 'long_leg_upper': float(loss_name[~is_s].sum()),
            'book_upper': float(loss_name.sum()),
            'short_leg_same_hour': float(short_h.max()) if short_h.size else 0.0,
            'long_leg_same_hour': float(long_h.max()) if long_h.size else 0.0,
            'book_same_hour': float(book_h.max()) if book_h.size else 0.0,
            'missing_weight_share': missing_share,
            'sum_short_w': float(absw[is_s].sum()), 'max_short_w': float(absw[is_s].max()) if is_s.any() else 0.0,
            'worst_short_name': cols[act[s_idx[np.argmax(up[s_idx])]]] if is_s.any() else None,
            'worst_short_exc': float(up[s_idx].max()) if is_s.any() else 0.0,
            'doubled_shorts': [cols[act[j]] for j in s_idx if up[j] >= 1.0],
            'doubled_realized_loss': float(sum(loss_name[j] for j in s_idx if up[j] >= 1.0)),
        }
        recs.append(rec)
    return recs


def summarize_book(recs, key, dates_all):
    v = np.array([r[key] for r in recs])
    top = sorted(recs, key=lambda r: -r[key])[:3]
    return {'max': float(v.max()), 'median': float(np.median(v)), 'p90': float(np.percentile(v, 90)),
            'top3': [{'date': r['date'], key: r[key]} for r in top]}


def margin_hourly(A1, Ov, Wa, net, dates, T, bi, mask_full):
    r_m1 = np.zeros(T)
    rB = np.zeros(T)
    rB[:-1] = Ov[1:, bi] / Ov[:-1, bi] - 1.0
    r_m1 = rB + G * net
    E = np.ones(T)
    E[1:] = np.cumprod(1.0 + r_m1[:-1])
    Lb = A1['low'][:, bi].astype(float).reshape(T, 24)
    Lnm = A1['low'].reshape(T, 24, -1)
    Hnm = A1['high'].reshape(T, 24, -1)
    best = (np.inf, None, None)
    n_liq = 0
    n_hours = 0
    miss_btc = 0
    worst_daily = (np.inf, None)
    Lo_d, Hi_d = None, None
    for k in np.nonzero(mask_full)[0]:
        if k >= T - 1:
            continue
        w = Wa[k]
        Ok = Ov[k]
        pos, neg = w > 0, w < 0
        rl = Lnm[k].astype(float) / Ok - 1.0
        rh = Hnm[k].astype(float) / Ok - 1.0
        adv_h = (np.nan_to_num(rl[:, pos]) * w[pos]).sum(1) + (np.nan_to_num(rh[:, neg]) * w[neg]).sum(1)
        b_h = Lb[k] / Ov[k, bi]
        miss_btc += int((~np.isfinite(b_h)).sum())
        b_h = np.where(np.isfinite(b_h), b_h, 1.0)
        ratio = (HC / G) * b_h + adv_h
        n_hours += 24
        n_liq += int((ratio < MMR).sum())
        j = int(np.argmin(ratio))
        if ratio[j] < best[0]:
            best = (float(ratio[j]), str(dates[k].date()), int(j))
    return {'hours_checked': n_hours, 'liquidation_hours': n_liq,
            'min_margin_ratio_hourly': best[0], 'worst_hour_day': best[1], 'worst_hour_of_day': best[2],
            'btc_missing_hours_treated_as_flat': miss_btc,
            'E_path_check_end': float(E[-1])}, E


def daily_margin(Ov, Wa, Old, Ohd, E, mask_full, bi, T):
    lo_p = np.minimum(np.where(np.isfinite(Old) & np.isfinite(Ov) & (Ov > 0), Old / Ov - 1.0, 0.0), 0.0)
    hi_p = np.maximum(np.where(np.isfinite(Ohd) & np.isfinite(Ov) & (Ov > 0), Ohd / Ov - 1.0, 0.0), 0.0)
    ratio = np.full(T, np.nan)
    for k in np.nonzero(mask_full)[0]:
        if k >= T - 1:
            continue
        w = Wa[k]
        adv = (w[w > 0] * lo_p[k, w > 0]).sum() + (w[w < 0] * hi_p[k, w < 0]).sum()
        ratio[k] = (HC / G) * (1.0 + lo_p[k, bi]) + adv
    return float(np.nanmin(ratio)), int(np.nanargmin(ratio))


def slippage(A1, cols, trades, dates, ob, T):
    closeA, qvA = A1['close'], A1['qv']
    rows = []
    for k, i, dlt in trades:
        h0 = k * 24
        if h0 < LOOK:
            continue
        cl = np.log(closeA[h0 - LOOK:h0, i].astype(float))
        qq = qvA[h0 - LOOK:h0, i].astype(float)
        if not (np.isfinite(cl).all() and np.isfinite(qq).all()):
            continue
        V = float(np.median(qq))
        if not V > 0:
            continue
        sig = float(np.std(np.diff(cl), ddof=1))
        rows.append((k, i, abs(dlt), sig, V))
    kk = np.array([r[0] for r in rows])
    ii = np.array([r[1] for r in rows])
    dd = np.array([r[2] for r in rows])
    ss = np.array([r[3] for r in rows])
    vv = np.array([r[4] for r in rows])
    out = {'trades_total': len(trades), 'trades_priced': int(len(rows)),
           'priced_share': float(len(rows) / len(trades)), 'coef_Y': Y_IMP, 'lookback_hours': LOOK,
           'accounts': {}}
    yrs = {h: ((r[1] - r[0]).days + 1) / 365.0 for h, r in RNG.items()}
    fee_turn = ob['turn']
    for name, A_usd in ACCTS.items():
        Q = A_usd * dd
        part = Q / vv
        imp = Y_IMP * ss * np.sqrt(part)
        bp = imp * 1e4
        cost = dd * imp
        order = np.argsort(-bp)[:5]
        per_name = {}
        for j in range(len(bp)):
            per_name.setdefault(cols[ii[j]], []).append(bp[j])
        name_mean = sorted(((float(np.mean(v)), s) for s, v in per_name.items()), reverse=True)[:5]
        drag = {}
        for h in ('H1', 'H2'):
            rng = RNG[h]
            mtr = np.asarray((dates[kk] >= rng[0]) & (dates[kk] <= rng[1]))
            mdy = np.asarray((dates >= rng[0]) & (dates <= rng[1]))
            drag[h] = {'impact_pct_per_year': float(100 * cost[mtr].sum() / yrs[h]),
                       'fee20bp_pct_per_year': float(100 * FEE * fee_turn[mdy].sum() / yrs[h])}
        out['accounts'][name] = {
            'mean_bp': float(bp.mean()), 'median_bp': float(np.median(bp)), 'p90_bp': float(np.percentile(bp, 90)),
            'max_bp': float(bp.max()), 'wmean_bp': float((bp * dd).sum() / dd.sum()),
            'share_participation_over_10pct': float((part > 0.10).mean()),
            'share_participation_over_100pct': float((part > 1.0).mean()),
            'top5_trades': [{'name': cols[ii[j]], 'date': dates[kk[j]], 'bp': float(bp[j]),
                             'participation': float(part[j]), 'abs_dw': float(dd[j])} for j in order],
            'top5_names_by_mean_bp': [{'name': s, 'mean_bp': m} for m, s in name_mean],
            'drag': drag,
        }
    return out


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    per, idx, um_opened = V49.load_um()
    dates = pd.DatetimeIndex(idx)
    assert dates.max() <= END and V44.max_ym(um_opened, V44.K_RE) <= 202310
    W_ = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx)
          for c in ('open', 'high', 'low', 'close', 'qv', 'tbqv')}
    O, Hd, Ld, C, Q, TB = (W_[k] for k in ('open', 'high', 'low', 'close', 'qv', 'tbqv'))
    cols = list(C.columns)
    bi = cols.index(BTC)
    Fdf, Ndf, f_opened = V49.load_funding(cols, idx)
    assert V44.max_ym(f_opened, V44.F_RE) <= 202310
    Ov, Ohd, Old = O.to_numpy(float), Hd.to_numpy(float), Ld.to_numpy(float)
    Fv = Fdf.fillna(0.0).to_numpy(float)
    T, n = len(idx), len(cols)
    log(f'daily loaded T={T} n={n} t={time.time()-t0:.0f}s')

    S = (TB / Q).where(Q > 0)
    X = V44.signal(S)
    M, ADV = V44.pit(C, Q)
    SIG = np.log(C / C.shift(1)).rolling(V44.W, min_periods=V44.W).std()
    dec_all = [t for t in idx if t >= ANCHOR and t + pd.Timedelta(days=2) <= END]
    tg = V44.targets(X, M, [t for t in dec_all if (t - ANCHOR).days % 7 == 0], cols)
    sch = V44.make_sched(tg, idx, 1, M, SIG, ADV)
    ob = V44.backtest(sch, Ov, Fv)
    net = V44.net_of(ob, FEE)

    ref = json.loads((TD / 'cache/v42_train/results.json').read_text(encoding='utf-8'))['configs']['C_W28_K10_s+']
    rep = {}
    for h, rng in (('H1', H1), ('H2', H2)):
        mine = V44.comp(net, dates, rng)
        v42 = ref['cells']['20bp|next_open'][h]['ret']
        rep[h] = {'mine': float(mine), 'v42': float(v42), 'match': bool(V44.close(mine, v42))}
    log(f'reproduction {rep}')
    if not all(v['match'] for v in rep.values()):
        raise SystemExit('reproduction failed')

    Wa = V49.weight_path(sch, T, n)
    keys = sorted(sch)
    trades, w = [], np.zeros(n)
    for k in keys:
        e = sch[k][0]
        dlt = e - w
        for i in np.nonzero(np.abs(dlt) > 1e-12)[0]:
            trades.append((k, int(i), float(dlt[i])))
        w = e
    log(f'rebalances {len(keys)} trades {len(trades)}')

    D0 = idx[0]
    NH = T * 24
    A1, st1h = load_1h(cols, D0, NH)
    have1h = np.isfinite(A1['open']).any(0)
    log(f'1h loaded {st1h} names_with_1h={int(have1h.sum())}/{n} t={time.time()-t0:.0f}s')

    mask_full = np.asarray((dates >= FULL[0]) & (dates <= FULL[1]))
    fills, nets_adj = fill_test(A1, net, trades, Ov, dates, T)
    rB = np.zeros(T)
    rB[:-1] = Ov[1:, bi] / Ov[:-1, bi] - 1.0
    m1_base = stats(rB + G * net, dates)
    m1_fill = {wn: stats(rB + G * nets_adj[wn], dates) for wn in WINS}
    log('Q1 fills done')

    recs = excursions(A1, Ov, Wa, keys, T, cols, dates)
    short_leg = summarize_book(recs, 'short_leg_upper', dates)
    book = {'upper': summarize_book(recs, 'book_upper', dates), 'same_hour': summarize_book(recs, 'book_same_hour', dates)}
    doubled = [r for r in recs if r['doubled_shorts']]
    log(f'Q2 excursions holdings={len(recs)} t={time.time()-t0:.0f}s')

    m1_hourly, E = margin_hourly(A1, Ov, Wa, net, dates, T, bi, mask_full)
    d_min, d_idx = daily_margin(Ov, Wa, Old, Ohd, E, mask_full, bi, T)
    m1_hourly['daily_min_margin_ratio_v49_method'] = d_min
    m1_hourly['daily_min_day'] = str(dates[d_idx].date())
    m1_hourly['analytic_btc_drop_to_liquidate_pct'] = float(100 * ((MMR / (HC / G)) - 1.0))
    m1_hourly['im_check_HC_ge_IMR'] = bool(HC >= IMR * G)
    v49 = json.loads((TD / 'cache/v49_train/results.json').read_text(encoding='utf-8'))
    m1_hourly['v49_M1_20bp_L1_min_margin_ratio'] = v49['mixes']['M1']['cells']['20bp|L1']['min_margin_ratio']
    log(f'Q2 margin done t={time.time()-t0:.0f}s')

    slip = slippage(A1, cols, trades, dates, ob, T)
    log(f'Q3 slippage done t={time.time()-t0:.0f}s')

    max_sw = max(recs, key=lambda r: r['max_short_w'])
    sum_sw = max(recs, key=lambda r: r['sum_short_w'])
    stress = {
        'single_short_double': {
            'max_short_weight': max_sw['max_short_w'], 'date': max_sw['date'], 'loss_pct_equity': 100 * max_sw['max_short_w'] * G,
            'post_shock_margin_ratio': float(HC / G - max_sw['max_short_w']), 'maintenance': MMR,
            'liquidated': bool(HC / G - max_sw['max_short_w'] < MMR)},
        'all_shorts_double_same_day_bound': {
            'short_gross': sum_sw['sum_short_w'], 'date': sum_sw['date'], 'loss_pct_equity': 100 * sum_sw['sum_short_w'] * G,
            'post_shock_margin_ratio': float(HC / G - sum_sw['sum_short_w']),
            'liquidated': bool(HC / G - sum_sw['sum_short_w'] < MMR)},
        'realized_doublings_in_sample': {'holdings_with_doubled_short': len(doubled),
                                         'worst_realized_loss_pct_equity': 100 * max((r['doubled_realized_loss'] for r in recs), default=0.0),
                                         'examples': [{'date': r['date'], 'names': r['doubled_shorts'], 'loss_pct': 100 * r['doubled_realized_loss']} for r in doubled[:8]]},
    }

    res = {
        'prereg': 'docs/research/V50_PREREG_execution.md',
        'prereg_sha256_16': hashlib.sha256(PREREG.read_bytes()).hexdigest()[:16],
        'end': str(END.date()), 'return_end': str(H2[1].date()),
        'files': {'um_klines_opened': len(um_opened), 'um_klines_max_ym': V44.max_ym(um_opened, V44.K_RE),
                  'um_funding_opened': len(f_opened), 'um_funding_max_ym': V44.max_ym(f_opened, V44.F_RE),
                  '1h': st1h, '1h_manifest_month_filter': MONTH_MAX, 'panel_pickles_opened': 0},
        'universe': {'daily_names': n, 'names_with_1h': int(have1h.sum()), 'btc_index': bi},
        'reproduction_A_vs_V42_20bp_next_open': rep,
        'rebalances': len(keys), 'trades': len(trades),
        'sleeve_A_20bp_baseline': stats(net, dates),
        'M1_baseline': stats(rB + G * net, dates),
        'Q1_fills': {'windows': fills, 'M1_with_fill_adjusted_sleeve': m1_fill, 'M1_baseline': m1_base},
        'Q2_short_leg_excursions': {'holdings': len(recs), 'short_leg': short_leg, 'book': book,
                                    'holdings_with_missing_1h_weight': int(sum(1 for r in recs if r['missing_weight_share'] > 0))},
        'Q2_M1_margin_1h': m1_hourly,
        'Q3_slippage': slip,
        'Q4_stress': stress,
        'verdict': 'DIAGNOSTIC (no pass rule)',
    }
    (OUT / 'results.json').write_text(json.dumps(V44.J(res), indent=1, ensure_ascii=False), encoding='utf-8')
    log(f'written {OUT / "results.json"} t={time.time()-t0:.0f}s')


if __name__ == '__main__':
    main()
