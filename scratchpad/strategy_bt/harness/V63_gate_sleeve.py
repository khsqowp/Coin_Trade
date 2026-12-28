#!/usr/bin/env python3
"""V63 runner. Frozen spec: docs/research/V63_PREREG_gate_plus_sleeve.md (committed before this file was run).
Core = F4 four-signal BTC/cash gate (perp, funding). Sleeve = V42 C_W28_K10_s+ (F17) at g in {1.0, 0.5}.
TRAIN only: Binance UM klines and funding with YYYY-MM <= 2023-10, chosen by file name."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V44_taker_attack as V44  # noqa: E402
import V49_overlay as V49  # noqa: E402
import V54_portfolio as V54  # noqa: E402  helpers: sharpe, cagr_n, boot_p, constants

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v63_train'
END = pd.Timestamp('2023-10-31')
ACC_END = pd.Timestamp('2023-10-30')
ANCHOR = V44.ANCHOR
BTC = 'BTCUSDT'
D2 = pd.Timedelta(days=2)
FEES = {'10bp': 0.001, '20bp': 0.002}
HEAD = '20bp'
GS = [0.0, 1.0, 0.5]
HC, IMR, MMR = V54.HC, V54.IMR, V54.MMR
ANN = 365.0


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    per, idx, um_opened = V49.load_um()
    dates = pd.DatetimeIndex(idx)
    assert dates.max() <= END and V44.max_ym(um_opened, V44.K_RE) <= 202310
    W_ = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx)
          for c in ('open', 'high', 'low', 'close', 'qv', 'tbqv')}
    O, Hh, Lo, C, Q, TB = (W_[k] for k in ('open', 'high', 'low', 'close', 'qv', 'tbqv'))
    cols = list(C.columns)
    bi = cols.index(BTC)
    T, n = len(idx), len(cols)
    Fdf, _, f_opened = V49.load_funding(cols, idx)
    assert V44.max_ym(f_opened, V44.F_RE) <= 202310
    Ov, Hv, Lv = O.to_numpy(float), Hh.to_numpy(float), Lo.to_numpy(float)
    Fv = Fdf.fillna(0.0).to_numpy(float)

    # sleeve A: identical to V54 section 2 (V42 C_W28_K10_s+, open-to-open, net of costs and funding)
    X = V44.signal((TB / Q).where(Q > 0))
    M, ADV = V44.pit(C, Q)
    SIG = np.log(C / C.shift(1)).rolling(V44.W, min_periods=V44.W).std()
    dec_w = [t for t in idx if t >= ANCHOR and t + D2 <= END and (t - ANCHOR).days % 7 == 0]
    schA = V44.make_sched(V44.targets(X, M, dec_w, cols), idx, 1, M, SIG, ADV)
    obA = V44.backtest(schA, Ov, Fv)
    turnA = obA['turn']
    sA_net = {fk: V44.net_of(obA, fee) for fk, fee in FEES.items()}
    WA = V49.weight_path(schA, T, n)
    ref = json.loads((TD / 'cache/v42_train/results.json').read_text(encoding='utf-8'))['configs']['C_W28_K10_s+']
    checks = {}
    for fk in FEES:
        for h in ('H1', 'H2'):
            mine = V44.comp(sA_net[fk], dates, V44.H1 if h == 'H1' else V44.H2)
            checks[f'sleeve|{fk}|{h}'] = bool(V44.close(mine, ref['cells'][f'{fk}|next_open'][h]['ret']))
    assert all(checks.values()), checks

    # core: F4 gate on BTC closes (perp), weight set at close t applies to return close t+1 -> t+2
    Cb = C[BTC]
    sig = pd.concat([Cb > Cb.rolling(k, min_periods=k).mean() for k in (50, 100, 200)] +
                    [Cb > Cb.shift(30)], axis=1).fillna(False).astype(float)
    w_t = sig.sum(axis=1).to_numpy(float) / 4.0
    w = np.zeros(T)
    w[2:] = w_t[:-2]
    cbv = Cb.to_numpy(float)
    r = np.zeros(T)
    r[1:] = cbv[1:] / cbv[:-1] - 1.0
    fB = Fv[:, bi]

    # quarterly regime labels from BTC close (ex post, descriptive only)
    cb_end = Cb[dates <= ACC_END].dropna()
    qk = cb_end.index.to_period('Q')
    qlast = cb_end.groupby(qk).last()
    qret = qlast / qlast.shift(1) - 1.0
    qlab = pd.Series(np.where(qret > 0.20, 'bull', np.where(qret < -0.20, 'bear', 'sideways')), index=qret.index)
    lab_all = pd.Series(dates.to_period('Q'), index=dates).map(qlab).fillna('none').to_numpy()

    win = np.where((dates >= ANCHOR) & (dates <= ACC_END))[0]
    Dw = dates[win]
    labw = lab_all[win]
    Ow, Hw, Lw = Ov[win], Hv[win], Lv[win]
    sA_w = {fk: sA_net[fk][win] for fk in FEES}
    wW = w[win]
    rB_w = r[win] - fB[win]
    btc_bench = {}
    for fk, fee in FEES.items():
        dwb = np.r_[1.0, np.zeros(len(win) - 1)]
        btc_bench[fk] = rB_w - fee * dwb  # entry cost at ANCHOR, then hold
    msk = {'FULL': np.ones(len(win), bool), 'H1': Dw <= V44.H1[1], 'H2': Dw >= V44.H2[0]}
    turn_btc = np.abs(np.diff(np.r_[0.0, wW]))

    def pack(g, fk):
        return wW * rB_w - FEES[fk] * turn_btc + g * sA_w[fk]

    def met(R, bench, m, g):
        Rm, bm = R[m], bench[m]
        yrs = m.sum() / ANN
        out = {'cagr': V54.cagr_n(Rm), 'mdd': V49.mdd(Rm), 'btc_cagr': V54.cagr_n(bm), 'btc_mdd': V49.mdd(bm),
               'sharpe': V54.sharpe(Rm)}
        out['excess_pp'] = 100 * (out['cagr'] - out['btc_cagr'])
        out['core_turn_yr'] = float(turn_btc[m].sum() / yrs)
        out['sleeve_turn_yr'] = float(g * turnA[win][m].sum() / yrs)
        out['p_excess'] = V54.boot_p(Rm - bm)
        return out

    def margin(R, g):
        E = np.ones(len(R))
        E[1:] = np.cumprod(1.0 + R[:-1])
        ok = np.isfinite(Ow) & (Ow > 0)
        lo_p = np.minimum(np.where(ok & np.isfinite(Lw), Lw / np.where(ok, Ow, 1.0) - 1.0, 0.0), 0.0)
        hi_p = np.maximum(np.where(ok & np.isfinite(Hw), Hw / np.where(ok, Ow, 1.0) - 1.0, 0.0), 0.0)
        Wsl = WA[win]
        adv_unit = np.where(Wsl > 0, Wsl * lo_p, np.where(Wsl < 0, Wsl * hi_p, 0.0)).sum(axis=1)
        coll = HC * wW * E * (1.0 + lo_p[:, bi]) + g * E * adv_unit
        has = np.full(len(R), g > 0)
        liq = int(((coll < MMR * g * E) & has).sum())
        im = int(((HC * wW * E < IMR * g * E) & has).sum())
        return {'liq_days': liq, 'im_fail_days': im,
                'min_margin_ratio': float((coll[has] / (g * E[has])).min()) if has.any() else None}

    results = {'checks': checks, 'configs': {}, 'regimes': {}, 'quarters': {str(k): float(v) for k, v in qret.items()},
               'quarter_labels': {str(k): v for k, v in qlab.items()}}
    for g in GS:
        for fk in FEES:
            R = pack(g, fk)
            bench = btc_bench[fk]
            key = f'g={g}|{fk}'
            cfg = {h: met(R, bench, msk[h], g) for h in ('FULL', 'H1', 'H2')}
            cfg['margin'] = margin(R, g)
            results['configs'][key] = cfg
            if g in (0.5, 1.0) and fk == HEAD:
                full, h1, h2 = cfg['FULL'], cfg['H1'], cfg['H2']
                bear = labw == 'bear'
                flags = {
                    'P1': full['excess_pp'] > 0,
                    'P2': (full['mdd'] - full['btc_mdd']) >= 0.10,
                    'P3': h1['excess_pp'] > 0 and h2['excess_pp'] > 0,
                    'P4': full['p_excess'] < 0.05,
                    'P5': full['core_turn_yr'] <= 12.0,
                    'P6': cfg['margin']['liq_days'] == 0 and float((wW + g).max()) <= 2.0,
                    'P7': float(np.prod(1 + R[bear]) - 1) > float(np.prod(1 + bench[bear]) - 1),
                }
                cfg['rule'] = flags
                cfg['PASS'] = bool(all(flags.values()))
    for g in GS:
        R = pack(g, HEAD)
        bench = btc_bench[HEAD]
        tab = {}
        for L in ('bull', 'bear', 'sideways'):
            m = labw == L
            if not m.any():
                continue
            tab[L] = {'days': int(m.sum()),
                      'acct_ret': float(np.prod(1 + R[m]) - 1), 'btc_ret': float(np.prod(1 + bench[m]) - 1),
                      'acct_mdd': V49.mdd(R[m]), 'btc_mdd': V49.mdd(bench[m]),
                      'share_long': float((wW[m] > 0).mean()),
                      'core_turn_yr': float(turn_btc[m].sum() / (m.sum() / ANN))}
        results['regimes'][f'g={g}'] = tab
    results['pass_candidates'] = [k for k, v in results['configs'].items() if v.get('PASS')]
    (OUT / 'results.json').write_text(json.dumps(results, indent=1, default=float), encoding='utf-8')
    print(json.dumps({k: v for k, v in results.items() if k not in ('quarters', 'quarter_labels')}, default=float)[:8000])


if __name__ == '__main__':
    main()
