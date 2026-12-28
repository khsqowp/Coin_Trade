#!/usr/bin/env python3
"""V64 TRAIN runner (docs/research/V64_PREREG_taker_beta_neutral.md, frozen): F17 names (V42 C_W28_K10_s+)
with beta-neutral leg sizes. Imports V42_taker unchanged. Opens archive months <= 2023-10 only (by file name).
Writes trading_data/cache/v64_train/results.json."""
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V42_taker as V42  # noqa: E402
import forward_score_rot as FSR  # noqa: E402

OUT = V42.TD / 'cache/v64_train'
W, K = 28, 10
BETA_WIN, BETA_MIN = 90, 60
MIN_NAMES = 2 * K


def beta_table(C):
    R = C.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    btc = R['BTCUSDT']
    cov = R.rolling(BETA_WIN, min_periods=BETA_MIN).cov(btc)
    var = btc.rolling(BETA_WIN, min_periods=BETA_MIN).var()
    return cov.div(var, axis=0)


def sized_targets(X, M, B, cols, pos, dec):
    out, book_beta, fallbacks, zero_hold = {}, {}, 0, 0
    for t in dec:
        x = X.loc[t]
        xs = x[M.loc[t] & x.notna()]
        tg = np.zeros(len(cols))
        if len(xs) < MIN_NAMES:
            out[t] = tg
            continue
        srt = xs.sort_values(kind='mergesort')
        lo, hi = srt.index[:K], srt.index[-K:]
        bt = B.loc[t]
        bl_raw, bs_raw = bt[hi], bt[lo]
        fallbacks += int(bl_raw.isna().sum() + bs_raw.isna().sum())
        bl = float(bl_raw.where(np.isfinite(bl_raw), 1.0).mean())
        bs = float(bs_raw.where(np.isfinite(bs_raw), 1.0).mean())
        if not (bl > 0 and bs > 0 and bl + bs > 0):
            zero_hold += 1
            out[t] = tg
            continue
        a, b = bs / (bl + bs), bl / (bl + bs)
        for c in hi:
            tg[pos[c]] = a / K
        for c in lo:
            tg[pos[c]] = -b / K
        assert abs(np.abs(tg).sum() - 1) < 1e-12  # gross 1; net dollar a-b is intended
        out[t] = tg
        book_beta[t] = a * bl - b * bs
    return out, book_beta, fallbacks, zero_hold


def metrics(net, dates, rng):
    m = V42.window(dates, rng)
    x = net[m]
    eq = np.concatenate([[1.0], np.cumprod(1 + x)])
    dd = eq / np.maximum.accumulate(eq) - 1
    sharpe = float(x.mean() / x.std(ddof=1) * np.sqrt(365))
    return {'ret': float(eq[-1] - 1), 'sharpe': sharpe, 'maxdd': float(dd.min()), 'n_days': int(m.sum())}


def slope(y, x, dates, rng):
    m = V42.window(dates, rng) & np.isfinite(y) & np.isfinite(x)
    xv, yv = x[m], y[m]
    return float(np.cov(yv, xv, ddof=1)[0, 1] / np.var(xv, ddof=1))


def main():
    pan = pickle.load(open(V42.PANEL, 'rb'))
    keep = set(pan['C'].columns)
    assert 'BTCUSDT' in keep
    wide, used = V42.load_archive(keep)
    O, C, Q, TB = wide['open'], wide['close'], wide['qv'], wide['tbqv']
    idx = O.index
    assert idx.max() <= V42.END
    cols = O.columns
    pos = {c: i for i, c in enumerate(cols)}
    F = pan['F'].loc[:V42.END].reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    S = (TB / Q).where(Q > 0)
    X = S.rolling(V42.WS[2], min_periods=V42.WS[2]).mean()  # W=28
    assert V42.WS[2] == W
    M = FSR.pit_mask(C, Q, 'f12')
    dec = [t for t in idx if t >= V42.ANCHOR and (t - V42.ANCHOR).days % V42.REB == 0 and t + pd.Timedelta(days=2) <= V42.END]
    B = beta_table(C)

    base_tg = V42.targets(X, M, K, cols, pos, dec)
    v64_tg, book_beta, fallbacks, zero_hold = sized_targets(X, M, B, cols, pos, dec)
    dates = pd.DatetimeIndex(idx)
    btc_ret = (O['BTCUSDT'].shift(-1) / O['BTCUSDT'] - 1).to_numpy(dtype=float)

    out = {}
    for variant, tg in (('F17', base_tg), ('V64', v64_tg)):
        cells = {}
        for lag, L in V42.LAGS.items():
            effs = {t + pd.Timedelta(days=L): tg[t] for t in dec}
            g, f, tu, miss = V42.backtest(effs, Ov, Fv, idx)
            for fk, fee in V42.FEES.items():
                net = g + f - fee * tu
                cells[f'{fk}|{lag}'] = {
                    'H1': metrics(net, dates, V42.H1), 'H2': metrics(net, dates, V42.H2),
                    'FULL': metrics(net, dates, V42.FULL),
                    'beta_realised_H1': slope(net, btc_ret, dates, V42.H1),
                    'beta_realised_H2': slope(net, btc_ret, dates, V42.H2),
                    'beta_realised_FULL': slope(net, btc_ret, dates, V42.FULL),
                    'missing_opens': int(miss.sum()),
                }
        out[variant] = cells

    # reproduction of V42 F17 numbers
    ref = json.loads((V42.TD / 'cache/v42_train/results.json').read_text(encoding='utf-8'))
    ref_c = ref['configs']['C_W28_K10_s+']['cells']
    repro = {
        'H1_10bp_next': abs(out['F17']['10bp|next_open']['H1']['ret'] - ref_c['10bp|next_open']['H1']['ret']),
        'H2_10bp_next': abs(out['F17']['10bp|next_open']['H2']['ret'] - ref_c['10bp|next_open']['H2']['ret']),
    }
    assert max(repro.values()) < 1e-9, repro

    prim = '10bp|next_open'
    verdict = {}
    for h in ('H1', 'H2'):
        f, v = out['F17'][prim][h], out['V64'][prim][h]
        verdict[h] = {'sharpe_better': v['sharpe'] > f['sharpe'], 'dd_shallower': v['maxdd'] > f['maxdd']}
    passed = all(verdict[h]['sharpe_better'] and verdict[h]['dd_shallower'] for h in ('H1', 'H2'))

    res = {
        'prereg': 'docs/research/V64_PREREG_taker_beta_neutral.md', 'reproduction_abs_diff': repro,
        'files_opened': len(used), 'data_max_date': str(idx.max().date()), 'n_symbols': len(cols),
        'beta_fallbacks': fallbacks, 'zero_hold_rebalances': zero_hold, 'n_rebalances': len(dec),
        'V64_mean_ex_ante_book_beta': float(np.mean(list(book_beta.values()))) if book_beta else None,
        'verdict_primary': verdict, 'pass': bool(passed), 'cells': out,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('repro_diff', repro, 'files', len(used), 'symbols', len(cols), 'max_date', idx.max().date())
    print('beta_fallbacks', fallbacks, 'zero_hold', zero_hold, 'rebal', len(dec), 'V64_book_beta_mean', res['V64_mean_ex_ante_book_beta'])
    for variant in ('F17', 'V64'):
        for ck, c in out[variant].items():
            print(variant, ck, ' '.join(f"{h}: ret={c[h]['ret']:.3f} sh={c[h]['sharpe']:.2f} dd={c[h]['maxdd']:.3f} b={c['beta_realised_' + h]:.2f}" for h in ('H1', 'H2')))
    print('verdict', verdict, 'PASS' if passed else 'FAIL')


if __name__ == '__main__':
    main()
