#!/usr/bin/env python3
"""V69 runner. Frozen spec: docs/research/V69_PREREG_levered_gate.md (committed before this file was run).
Core = F4 four-signal BTC gate, position 1.5 x F4 share (perp, funding). Sleeve = V42 C_W28_K10_s+ at g=0.5 (g=0 reference).
Margin: cash-as-collateral, MMR 5%, BTC UM 1h path (file names YYYY-MM 2020-03..2023-10); daily bound cross-check. TRAIN only."""
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V44_taker_attack as V44  # noqa: E402
import V49_overlay as V49  # noqa: E402
import V54_portfolio as V54  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v69_train'
H1_DIR = TD / 'external/crypto/binance_um_1h_train/data/futures/um/monthly/klines/BTCUSDT/1h'
H1_RE = re.compile(r'^BTCUSDT-1h-(\d{4})-(\d{2})\.zip$')
END = pd.Timestamp('2023-10-31')
ACC_END = pd.Timestamp('2023-10-30')
ANCHOR = V44.ANCHOR
BTC = 'BTCUSDT'
D2 = pd.Timedelta(days=2)
FEES = {'10bp': 0.001, '20bp': 0.002}
HEAD = '20bp'
LEV = 1.5
GS = [0.0, 0.5]
IMR, MMR = V54.IMR, V54.MMR
ANN = 365.0


def load_1h_lows():
    """Low per UTC day from BTC UM 1h zips, file name YYYY-MM in [2020-03, 2023-10] only."""
    parts = []
    for p in sorted(H1_DIR.iterdir()):
        m = H1_RE.match(p.name)
        if not m:
            continue
        ym = int(m.group(1)) * 100 + int(m.group(2))
        if not (202003 <= ym <= 202310):
            continue
        with zipfile.ZipFile(p) as z:
            with z.open(z.namelist()[0]) as f:
                df = pd.read_csv(f, header=None, usecols=[0, 3], names=['ts', 'low'], dtype=str)
        parts.append(df)
    h = pd.concat(parts, ignore_index=True)
    h['ts'] = pd.to_numeric(h['ts'], errors='coerce')
    h['low'] = pd.to_numeric(h['low'], errors='coerce')
    h = h.dropna()
    h['day'] = pd.to_datetime(h['ts'].astype('int64'), unit='ms').dt.normalize()
    return {d: g['low'].to_numpy(float) for d, g in h.groupby('day')}, len(h)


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

    # sleeve A: identical to V63 / V54 section 2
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

    # core: F4 share of four signals on BTC closes, times LEV, weight set at close t applies to t+1 -> t+2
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
        btc_bench[fk] = rB_w - fee * dwb
    msk = {'FULL': np.ones(len(win), bool), 'H1': Dw <= V44.H1[1], 'H2': Dw >= V44.H2[0]}
    turn_core = LEV * np.abs(np.diff(np.r_[0.0, wW]))

    def pack(g, fk):
        return LEV * wW * rB_w - FEES[fk] * turn_core + g * sA_w[fk]

    def met(R, bench, m, g):
        Rm, bm = R[m], bench[m]
        yrs = m.sum() / ANN
        out = {'cagr': V54.cagr_n(Rm), 'mdd': V49.mdd(Rm), 'btc_cagr': V54.cagr_n(bm), 'btc_mdd': V49.mdd(bm),
               'sharpe': V54.sharpe(Rm)}
        out['excess_pp'] = 100 * (out['cagr'] - out['btc_cagr'])
        out['core_turn_yr'] = float(turn_core[m].sum() / yrs)
        out['sleeve_turn_yr'] = float(g * turnA[win][m].sum() / yrs)
        out['p_excess'] = V54.boot_p(Rm - bm)
        return out

    # sleeve daily adverse excursion per unit gross (V63 method, daily bound)
    ok = np.isfinite(Ow) & (Ow > 0)
    lo_p = np.minimum(np.where(ok & np.isfinite(Lw), Lw / np.where(ok, Ow, 1.0) - 1.0, 0.0), 0.0)
    hi_p = np.maximum(np.where(ok & np.isfinite(Hw), Hw / np.where(ok, Ow, 1.0) - 1.0, 0.0), 0.0)
    Wsl = WA[win]
    adv_unit = np.where(Wsl > 0, Wsl * lo_p, np.where(Wsl < 0, Wsl * hi_p, 0.0)).sum(axis=1)
    btc_open = Ow[:, bi]
    lowday = {}  # filled below from 1h file

    def margin(R, g):
        E = np.ones(len(R))
        E[1:] = np.cumprod(1.0 + R[:-1])
        res = {'liq_1h_days': 0, 'liq_daily_days': 0, 'min_ratio_1h': np.inf, 'im_ok': True}
        for i, d in enumerate(Dw):
            pos = LEV * wW[i]
            if pos == 0 and g == 0:
                continue
            Ei = E[i]
            lows = lowday.get(d)
            x_daily = lo_p[i, bi]
            x_h = (lows / btc_open[i] - 1.0) if lows is not None and len(lows) else np.array([x_daily])
            eq = Ei + pos * Ei * x_h + g * Ei * adv_unit[i]
            nt = pos * Ei * (1.0 + x_h) + g * Ei
            ratio = eq / np.maximum(nt, 1e-12)
            if (eq < MMR * nt).any():
                res['liq_1h_days'] += 1
            res['min_ratio_1h'] = min(res['min_ratio_1h'], float(ratio.min()))
            eq_d = Ei + pos * Ei * x_daily + g * Ei * adv_unit[i]
            nt_d = pos * Ei * (1.0 + x_daily) + g * Ei
            if eq_d < MMR * nt_d:
                res['liq_daily_days'] += 1
            if IMR * (pos + g) > 1.0 + 1e-12:
                res['im_ok'] = False
        if res['min_ratio_1h'] == np.inf:
            res['min_ratio_1h'] = None
        return res

    results = {'checks': checks, 'configs': {}, 'regimes': {}, 'quarters': {str(k): float(v) for k, v in qret.items()},
               'quarter_labels': {str(k): v for k, v in qlab.items()}}
    lowday_src, n_bars = load_1h_lows()
    lowday.update(lowday_src)
    results['h1_bars'] = int(n_bars)
    results['h1_days'] = len(lowday)
    results['h1_days_in_window'] = int(sum(1 for d in Dw if d in lowday))
    for g in GS:
        for fk in FEES:
            R = pack(g, fk)
            cfg = {h: met(R, btc_bench[fk], msk[h], g) for h in ('FULL', 'H1', 'H2')}
            results['configs'][f'g={g}|{fk}'] = cfg
    R_head = {g: pack(g, HEAD) for g in GS}
    for g in GS:
        results['configs'][f'g={g}|{HEAD}']['margin'] = margin(R_head[g], g)
    full = results['configs'][f'g=0.5|{HEAD}']['FULL']
    mg = results['configs'][f'g=0.5|{HEAD}']['margin']
    flags = {
        'A1': full['excess_pp'] > 0,
        'A2': abs(full['mdd']) < abs(full['btc_mdd']),
        'A3': mg['liq_1h_days'] == 0,
        'A4': full['p_excess'] < 0.05,
    }
    results['rule_g0.5'] = flags
    results['PASS_g0.5'] = bool(all(flags.values()))
    for g in GS:
        R = R_head[g]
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
                      'core_turn_yr': float(turn_core[m].sum() / (m.sum() / ANN))}
        results['regimes'][f'g={g}'] = tab
    (OUT / 'results.json').write_text(json.dumps(results, indent=1, default=float), encoding='utf-8')
    print(json.dumps({k: v for k, v in results.items() if k not in ('quarters', 'quarter_labels')}, default=float)[:9000])


if __name__ == '__main__':
    main()
