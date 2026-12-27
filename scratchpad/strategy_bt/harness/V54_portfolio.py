#!/usr/bin/env python3
"""V54 runner. Frozen spec: docs/research/V54_PREREG_vol_core.md (2026-12-27).
Helpers reused from V44_taker_attack and V49_overlay (loaders, sleeve A engine, weight path).
TRAIN only: UM klines and funding zips with YYYY-MM <= 2023-10, chosen by file name. No panel pickle, no 1h data.
Writes trading_data/cache/v54_train/results.json."""
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V44_taker_attack as V44  # noqa: E402  helpers only
import V49_overlay as V49  # noqa: E402  loaders, weight_path, mdd

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v54_train'
PREREG = TD.parent / 'docs/research/V54_PREREG_vol_core.md'
END = pd.Timestamp('2023-10-31')
ANCHOR = V44.ANCHOR
BTC = 'BTCUSDT'
D2 = pd.Timedelta(days=2)
WIN = {
    'FULL': (ANCHOR, pd.Timestamp('2023-10-30')),
    'OOS': (pd.Timestamp('2020-09-01'), pd.Timestamp('2023-10-30')),
    'H1': V44.H1,
    'H2': V44.H2,
}
FEES = {'10bp': 0.001, '20bp': 0.002}
HEAD = '20bp'
SIGS = [0.50, 0.75, 1.00, None]
GS = [0.0, 0.5, 1.0]
VOL_D = 60
HC, IMR, MMR = 0.80, 0.50, 0.05
SEED, BLOCK, NBOOT = 54, 7, 5000
ANN = 365.0


def sharpe(x):
    s = x.std(ddof=1)
    return float(x.mean() / s * np.sqrt(ANN)) if s > 0 else 0.0


def cagr_n(x):
    return float(np.prod(1.0 + x) ** (ANN / len(x)) - 1.0)


def boot_p(x):
    """One-sided block bootstrap p: share of resampled means (centred) >= observed mean."""
    obs = float(x.mean())
    xc = x - obs
    n = len(x)
    rng = np.random.default_rng(SEED)
    nb = -(-n // BLOCK)
    starts = rng.integers(0, n, size=(NBOOT, nb))
    ix = ((starts[:, :, None] + np.arange(BLOCK)) % n).reshape(NBOOT, -1)[:, :n]
    return float((xc[ix].mean(axis=1) >= obs).mean())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    per, idx, um_opened = V49.load_um()
    dates = pd.DatetimeIndex(idx)
    assert dates.max() <= END and V44.max_ym(um_opened, V44.K_RE) <= 202310
    W_ = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx)
          for c in ('open', 'high', 'low', 'close', 'qv', 'tbqv')}
    O, Hh, Lo, C, Q, TB = (W_[k] for k in ('open', 'high', 'low', 'close', 'qv', 'tbqv'))
    cols = list(C.columns)
    assert BTC in cols
    bi = cols.index(BTC)
    T, n = len(idx), len(cols)
    Fdf, _, f_opened = V49.load_funding(cols, idx)
    assert V44.max_ym(f_opened, V44.F_RE) <= 202310
    Ov, Hv, Lv = O.to_numpy(float), Hh.to_numpy(float), Lo.to_numpy(float)
    Fv = Fdf.fillna(0.0).to_numpy(float)
    msk = {k: np.asarray((dates >= a) & (dates <= b)) for k, (a, b) in WIN.items()}

    # sleeve A: V42 C_W28_K10_s+ engine (V44 helpers, same as V49 section 2)
    X = V44.signal((TB / Q).where(Q > 0))
    M, ADV = V44.pit(C, Q)
    SIG = np.log(C / C.shift(1)).rolling(V44.W, min_periods=V44.W).std()
    dec_all = [t for t in idx if t >= ANCHOR and t + D2 <= END]
    dec_w = [t for t in dec_all if (t - ANCHOR).days % 7 == 0]
    schA = V44.make_sched(V44.targets(X, M, dec_w, cols), idx, 1, M, SIG, ADV)
    obA = V44.backtest(schA, Ov, Fv)
    sleeve_gross = obA['gross'] + obA['fund']   # fee-free unit-gross sleeve return incl. funding
    turnA = obA['turn']                          # unit-gross turnover per day
    WA = V49.weight_path(schA, T, n)
    sA_net = {fk: V44.net_of(obA, fee) for fk, fee in FEES.items()}

    ref = json.loads((TD / 'cache/v42_train/results.json').read_text(encoding='utf-8'))['configs']['C_W28_K10_s+']
    rep = {}
    for fk in FEES:
        for h in ('H1', 'H2'):
            mine = V44.comp(sA_net[fk], dates, WIN[h])
            ref_v = ref['cells'][f'{fk}|next_open'][h]['ret']
            rep[f'{fk}|{h}'] = {'mine': mine, 'v42': ref_v, 'match': bool(V44.close(mine, ref_v))}

    # BTC leg: open-to-open price return and daily funding (long pays)
    rB = np.zeros(T)
    rB[:-1] = Ov[1:, bi] / Ov[:-1, bi] - 1.0
    fB = Fv[:, bi]
    sig60 = np.log(C[BTC]).diff().rolling(VOL_D, min_periods=VOL_D).std() * np.sqrt(ANN)
    K_eff = [i + 1 for i in (list(idx).index(t) for t in dec_w)]

    def b_path(S):
        vals = []
        for t in dec_w:
            if S is None:
                vals.append(1.0)
                continue
            s = sig60.loc[t]
            vals.append(min(1.0, S / float(s)) if np.isfinite(s) and s > 0 else 1.0)
        arr = np.zeros(T)
        for i, k in enumerate(K_eff):
            arr[k:(K_eff[i + 1] if i + 1 < len(K_eff) else T)] = vals[i]
        return arr

    Bs = {S: b_path(S) for S in SIGS}

    # adverse 1-day excursions (V49 method) for margin check
    ok = np.isfinite(Ov) & (Ov > 0)
    lo_p = np.minimum(np.where(ok & np.isfinite(Lv), Lv / np.where(ok, Ov, 1.0) - 1.0, 0.0), 0.0)
    hi_p = np.maximum(np.where(ok & np.isfinite(Hv), Hv / np.where(ok, Ov, 1.0) - 1.0, 0.0), 0.0)
    btc_lo = lo_p[:, bi]
    adv_unit = np.where(WA > 0, WA * lo_p, np.where(WA < 0, WA * hi_p, 0.0)).sum(axis=1)

    def pack(b, g):
        db = np.abs(np.diff(np.r_[0.0, b]))
        dg = np.abs(np.diff(np.r_[0.0, g]))
        slt = np.maximum(g * turnA, dg)          # sleeve trade units per day (no double count at entry)
        R = {fk: b * (rB - fB) + g * sleeve_gross - fee * (db + slt) for fk, fee in FEES.items()}
        return {'b': b, 'g': g, 'db': db, 'slt': slt, 'R': R}

    pk = {(S, g): pack(Bs[S], np.full(T, g)) for S in SIGS for g in GS}
    BENCH = pk[(None, 0.0)]

    def metrics(P, fk, win):
        m = msk[win]
        R = P['R'][fk][m]
        bench = BENCH['R'][fk][m]
        yrs = len(R) / ANN
        out = {'cagr': cagr_n(R), 'mdd': V49.mdd(R), 'sharpe': sharpe(R),
               'btc_cagr': cagr_n(bench), 'btc_mdd': V49.mdd(bench)}
        out['excess_pp'] = 100 * (out['cagr'] - out['btc_cagr'])
        out['turn_btc_yr'] = float(P['db'][m].sum() / yrs)
        out['turn_sleeve_yr'] = float(P['slt'][m].sum() / yrs)
        out['p_excess'] = boot_p(R - bench)
        return out

    def margin(P):
        b, g = P['b'], P['g']
        E = np.ones(T)
        E[1:] = np.cumprod(1.0 + P['R'][HEAD][:-1])
        has = (g > 0) & msk['FULL']
        coll = HC * b * E * (1.0 + btc_lo) + g * E * adv_unit
        return {'liq_days': int(((coll < MMR * g * E) & has).sum()),
                'im_fail_days': int(((HC * b * E < IMR * g * E) & has).sum()),
                'min_margin_ratio': float((coll[has] / (g[has] * E[has])).min()) if has.any() else None}

    def rule(P, win):
        mh = metrics(P, HEAD, win)
        h2 = metrics(P, HEAD, 'H2')
        mg = margin(P)
        flags = {'P1': mh['excess_pp'] > 0,
                 'P2': (mh['mdd'] - mh['btc_mdd']) >= 0.10,
                 'P3': h2['excess_pp'] > 0,
                 'P4': mh['p_excess'] < 0.05,
                 'P5': mh['turn_btc_yr'] <= 12.0,
                 'P6': mg['liq_days'] == 0}
        return flags, all(flags.values()), mg

    grid = [(S, g) for S in SIGS for g in GS]
    fixed = {}
    for key in grid:
        S, g = key
        name = f"S={'none' if S is None else S}|g={g}"
        flags, ok_all, mg = rule(pk[key], 'FULL')
        fixed[name] = {'key': [S, g], 'FULL': {fk: metrics(pk[key], fk, 'FULL') for fk in FEES},
                       'OOS': {fk: metrics(pk[key], fk, 'OOS') for fk in FEES},
                       'H1': {fk: metrics(pk[key], fk, 'H1') for fk in FEES},
                       'H2': {fk: metrics(pk[key], fk, 'H2') for fk in FEES},
                       'margin': mg, 'rule_FULL': flags, 'pass_FULL': bool(ok_all)}
    oracle_key = max(grid, key=lambda k: metrics(pk[k], HEAD, 'FULL')['cagr'] / max(abs(metrics(pk[k], HEAD, 'FULL')['mdd']), 1e-9))

    # walk-forward: quarterly reselection by trailing 365-day CAGR/|MDD| at 20bp, data before the decision day only
    reselect = []
    for q in pd.date_range('2020-07-01', END, freq='QS'):
        cand = [d for d in dates if d >= q]
        if cand:
            reselect.append(cand[0])
    rs = set(reselect)
    chosen, choice_day, log = (None, 0.0), [], []
    for d in dates:
        if d in rs and (d - ANCHOR).days >= 180:
            lo = max(ANCHOR, d - pd.Timedelta(days=365))
            w = np.asarray((dates >= lo) & (dates < d))
            best, best_s, info = None, -np.inf, None
            for key in grid:
                x = pk[key]['R'][HEAD][w]
                cg, md = cagr_n(x), V49.mdd(x)
                s = cg / max(abs(md), 1e-9)
                if s > best_s:
                    best, best_s, info = key, s, (cg, md)
            chosen = best
            log.append({'date': str(d.date()), 'S': best[0], 'g': best[1], 'score': best_s,
                        'hist_cagr': info[0], 'hist_mdd': info[1]})
        choice_day.append(chosen)
    b_wf = np.array([Bs[k[0]][i] for i, k in enumerate(choice_day)])
    g_wf = np.array([k[1] for k in choice_day])
    wf = pack(b_wf, g_wf)
    wf_flags, wf_ok, wf_mg = rule(wf, 'OOS')
    wf_res = {fk: metrics(wf, fk, 'OOS') for fk in FEES}
    wf_res.update({'H2_' + fk: metrics(wf, fk, 'H2') for fk in FEES})
    oracle = {'key': [oracle_key[0], oracle_key[1]], 'OOS': {fk: metrics(pk[oracle_key], fk, 'OOS') for fk in FEES}}
    fixed_oos_mean = float(np.mean([v['OOS'][HEAD]['cagr'] for v in fixed.values()]))

    res = {
        'prereg': 'docs/research/V54_PREREG_vol_core.md',
        'prereg_sha256_16': hashlib.sha256(PREREG.read_bytes()).hexdigest()[:16],
        'end': str(END.date()), 'return_end': str(WIN['FULL'][1].date()),
        'files': {'um_klines_opened': len(um_opened), 'um_klines_max_ym': V44.max_ym(um_opened, V44.K_RE),
                  'um_funding_opened': len(f_opened), 'um_funding_max_ym': V44.max_ym(f_opened, V44.F_RE),
                  'panel_pickles_opened': 0, 'one_hour_files_opened': 0},
        'symbols_um': n,
        'btc_price_only_FULL': {'cagr': cagr_n(rB[msk['FULL']]), 'mdd': V49.mdd(rB[msk['FULL']])},
        'reproduction_A_vs_V42': {'all_match': all(v['match'] for v in rep.values()), 'cells': rep},
        'benchmark_BTC_with_funding_and_entry': {fk: metrics(BENCH, fk, 'FULL') for fk in FEES},
        'fixed': fixed, 'oracle_in_hindsight': oracle, 'fixed_OOS_mean_20bp_cagr': fixed_oos_mean,
        'walk_forward': {'choices': log, 'OOS': wf_res, 'rule_OOS': wf_flags, 'margin': wf_mg,
                         'pass': bool(wf_ok)},
        'verdict': 'PASS' if wf_ok else 'NO_PASS',
        'fixed_pass_count': int(sum(v['pass_FULL'] for v in fixed.values())),
    }
    (OUT / 'results.json').write_text(json.dumps(V44.J(res), indent=1, ensure_ascii=False), encoding='utf-8')
    print('written', OUT / 'results.json', 'repro', res['reproduction_A_vs_V42']['all_match'],
          'verdict', res['verdict'], 'fixed_pass', res['fixed_pass_count'])
    print('btc_price_only_FULL cagr %.4f mdd %.4f' % (res['btc_price_only_FULL']['cagr'], res['btc_price_only_FULL']['mdd']))


if __name__ == '__main__':
    main()
