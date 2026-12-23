#!/usr/bin/env python3
"""V52 TRAIN runner (docs/research/V52_PREREG_taker_other_names.md, frozen).
Same fixed rule as V42 C_W28_K10_s+ on PIT rank bands 46-100 and 101-200, plus a 1-45 control.
Reuses V42_taker functions unchanged. Opens only archive months <= 2023-10. Writes trading_data/cache/v52_train/results.json."""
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

TD = Path(os.environ['TRADING_DATA_DIR'])
PANEL = TD / 'cache/v25_train/panel.pkl'
OUT = TD / 'cache/v52_train'
END, ANCHOR, REB, FULL = V42.END, V42.ANCHOR, V42.REB, V42.FULL
K, W, SIGN = 10, 28, 1
LAGS = {'next_open': 1, 'plus1d': 2}
FEES = {'10bp': 0.001, '20bp': 0.002, '30bp': 0.003}
PASS_COSTS = ('10bp', '20bp')
BANDS = {'B1_46_100': (46, 100), 'B2_101_200': (101, 200), 'control_1_45': (1, 45)}
ALPHA = 0.05


def band_mask(C, Q, lo, hi):
    cols = [c for c in C.columns if not FSR.excluded(c, 'f12')]
    c, q = C[cols], Q[cols]
    have = c.notna() & (c.notna().cumsum() >= 30)
    med = q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk >= lo) & (rk <= hi) & med.notna()).reindex(columns=C.columns, fill_value=False)


def active_days(effs, idx):
    nz, cur = np.zeros(len(idx), dtype=bool), False
    for k, d in enumerate(idx):
        e = effs.get(d)
        if e is not None:
            cur = bool(np.abs(e).sum() > 0)
        nz[k] = cur
    return nz


def main():
    pan = pickle.load(open(PANEL, 'rb'))
    keep = set(pan['C'].columns)
    wide, used = V42.load_archive(keep)
    O, C, Q, TB = wide['open'], wide['close'], wide['qv'], wide['tbqv']
    idx = O.index
    assert idx.max() <= END
    cols = O.columns
    assert set(cols) <= keep, 'universe outside panel'
    pos = {c: i for i, c in enumerate(cols)}
    pf = pan['F'].loc[:END]
    outside = [s for s in cols if s not in pf.columns]
    assert not outside, outside
    F = pf.reindex(index=idx, columns=cols).fillna(0.0)
    Fv, Ov = F.to_numpy(), O.to_numpy(dtype=float)
    S = (TB / Q).where(Q > 0)
    X = S.rolling(W, min_periods=W).mean()
    dec = [t for t in idx if t >= ANCHOR and (t - ANCHOR).days % REB == 0 and t + pd.Timedelta(days=2) <= END]
    dates = pd.DatetimeIndex(idx)
    top45 = FSR.pit_mask(C, Q, 'f12')
    assert band_mask(C, Q, 1, 45).equals(top45), 'band parity with FSR.pit_mask failed'

    res = {}
    for band, (lo, hi) in BANDS.items():
        M = band_mask(C, Q, lo, hi)
        tg = V42.targets(X, M, K, cols, pos, dec)
        r = {'n_valid_mean': float(np.mean([(M.loc[t] & X.loc[t].notna()).sum() for t in dec])),
             'flat_rebalances': int(sum(1 for t in dec if not tg[t].any())), 'n_rebalances': len(dec),
             'cells': {}, 'active_days_full': {}}
        for lag, L in LAGS.items():
            effs = {t + pd.Timedelta(days=L): SIGN * tg[t] for t in dec}
            g, f, tu, miss = V42.backtest(effs, Ov, Fv, idx)
            r['active_days_full'][lag] = int(active_days(effs, idx)[V42.window(dates, FULL)].sum())
            for fk, fee in FEES.items():
                net = g + f - fee * tu
                r['cells'][f'{fk}|{lag}'] = {'H1': V42.cell(net, dates, V42.H1), 'H2': V42.cell(net, dates, V42.H2)}
                if lag == 'next_open' and fk == '10bp':
                    r['block_t'], r['block_p'], r['n_blocks'] = V42.block_test(net, dates)
                    m = V42.window(dates, FULL)
                    r['gross_full'] = V42.cell(g, dates, FULL)['ret']
                    r['funding_full_sum'] = float(f[m].sum())
                    r['turnover_full_sum'] = float(tu[m].sum())
                    r['missing_opens'] = int(miss.sum())
        r['pass_cells'] = all(r['cells'][f'{c}|{l}'][h]['ret'] > 0 for c in PASS_COSTS for l in LAGS for h in ('H1', 'H2'))
        r['pass'] = bool(r['pass_cells'] and r['block_p'] < ALPHA)
        res[band] = r

    out = {'prereg': 'docs/research/V52_PREREG_taker_other_names.md', 'config': 'C_W28_K10_s+',
           'files_opened': len(used), 'last_archive_month_opened': '2023-10', 'data_max_date': str(idx.max().date()),
           'n_universe': len(cols), 'alpha': ALPHA, 'bands': res,
           'decision': {'band': 'B1_46_100', 'pass': res['B1_46_100']['pass']}}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('universe', len(cols), 'files', len(used), 'max_date', idx.max().date(), 'decision', out['decision'])
    for band, r in res.items():
        print(band, 'pass' if r['pass'] else 'fail', 'p=%.4f' % r['block_p'], 'valid_mean=%.1f' % r['n_valid_mean'],
              'flat=%d/%d' % (r['flat_rebalances'], r['n_rebalances']), 'active_no=%d' % r['active_days_full']['next_open'],
              'cells=' + ' '.join('%s:%.3f/%.3f' % (k, v['H1']['ret'], v['H2']['ret']) for k, v in r['cells'].items()))


if __name__ == '__main__':
    main()
