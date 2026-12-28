#!/usr/bin/env python3
"""V68: independent re-computation of V63 (TRAIN only, months <= 2023-10 chosen by file name).
Own loaders, sleeve and accounting. Only the V25 exclusion list (why_excluded) is reused. No new strategy variant."""
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ROT_orderlevel import why_excluded  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
UM = TD / 'external/crypto'
END, A0, A1 = pd.Timestamp('2023-10-31'), pd.Timestamp('2020-03-01'), pd.Timestamp('2023-10-30')
BTC, FEE = 'BTCUSDT', {'10bp': 0.001, '20bp': 0.002}


def zips(folder, kind):
    rx = re.compile(r'^(.+)-' + kind + r'-(\d{4}-\d{2})\.zip$')
    for f in sorted((UM / folder).iterdir()):
        m = rx.match(f.name)
        if m and m.group(2) <= '2023-10':  # name filter before any read
            yield m.group(1), f


def csv(f, **kw):
    with zipfile.ZipFile(f) as z, z.open(z.namelist()[0]) as fh:
        return pd.read_csv(fh, **kw)


def day(ms):
    return pd.to_datetime(np.asarray(ms, dtype='int64'), unit='ms').normalize()


def load():
    k = {}
    for s, f in zips('binance_um_klines_1d_all/zip', '1d'):
        if not s.endswith('USDT') or why_excluded(s):
            continue
        x = csv(f, header=None, usecols=[0, 1, 2, 3, 4, 7, 10]).apply(pd.to_numeric, errors='coerce').dropna(subset=[0])
        x.index = day(np.where(x[0] > 1e14, x[0] / 1000, x[0]))
        k.setdefault(s, []).append(x)
    k = {s: pd.concat(v).sort_index() for s, v in k.items()}
    k = {s: v[~v.index.duplicated(keep='last')] for s, v in k.items()}
    idx = pd.date_range(min(v.index[0] for v in k.values()), END)
    wide = [pd.DataFrame({s: v[c] for s, v in k.items()}).reindex(idx) for c in (1, 2, 3, 4, 7, 10)]
    fr = {}
    for s, f in zips('binance_um_funding_all/zip', 'fundingRate'):
        if s in k:
            x = csv(f)
            fr.setdefault(s, []).append(pd.Series(x['last_funding_rate'].to_numpy(float), index=day(x['calc_time'])))
    F = pd.DataFrame({s: pd.concat(v).groupby(level=0).sum() for s, v in fr.items()})
    return idx, wide, F.reindex(index=idx, columns=wide[0].columns).fillna(0.0)


def sleeve(idx, O, C, Q, TB, F):
    """V42 C_W28_K10_s+: weights set at close t, filled at open t+1, constant for 7 days."""
    share = (TB / Q).where(Q > 0).rolling(28, min_periods=28).mean()
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)  # as FSR.pit_mask, cited by V42
    top = med.rank(axis=1, ascending=False, method='first') <= 45
    W = pd.DataFrame(np.nan, index=idx, columns=C.columns)
    W.iloc[0] = 0.0
    for t in idx[(idx >= A0) & (idx <= END - pd.Timedelta(days=2))]:
        if (t - A0).days % 7:
            continue
        x = share.loc[t][top.loc[t]].dropna().sort_values(kind='mergesort')
        w = pd.Series(0.0, index=C.columns)
        if len(x) >= 20:
            w[x.index[:10]], w[x.index[-10:]] = -0.05, 0.05
        W.loc[t + pd.Timedelta(days=1)] = w
    W = W.ffill()
    ret = (O.shift(-1) / O.where(O > 0) - 1).fillna(0.0)
    gross = (W * (ret - F)).sum(axis=1)
    turn = W.diff().abs().sum(axis=1)
    return W, gross, turn


def cagr(x):
    return float(np.prod(1 + x) ** (365 / len(x)) - 1)


def mdd(x):
    p = np.r_[1.0, np.cumprod(1 + x)]
    return float((p / np.maximum.accumulate(p) - 1).min())


def main():
    idx, (O, H, L, C, Q, TB), F = load()
    assert idx[-1] == END
    W, sgross, sturn = sleeve(idx, O, C, Q, TB, F)
    c = C[BTC]
    gate = sum((c > c.rolling(n, min_periods=n).mean()).astype(float) for n in (50, 100, 200)) + (c > c.shift(30))
    gate = gate / 4
    weights = {'prereg_text': gate.where(c.notna().cumsum() >= 200, 0.0),  # "before 200 closes the weight is 0"
               'runner_code': gate}
    d = idx[(idx >= A0) & (idx <= A1)]
    r = (c / c.shift(1) - 1 - F[BTC]).loc[d].to_numpy()
    bench = {k: r - f * np.r_[1.0, np.zeros(len(d) - 1)] for k, f in FEE.items()}
    sl = {k: (sgross - f * sturn).loc[d].to_numpy() for k, f in FEE.items()}

    cq = c.loc[:A1].dropna()
    ql = cq.groupby(cq.index.to_period('Q')).last()
    qr = ql / ql.shift(1) - 1
    lab = np.array([('bull' if qr[p] > .2 else 'bear' if qr[p] < -.2 else 'sideways') for p in d.to_period('Q')])
    win = {'FULL': np.ones(len(d), bool), 'H1': d <= '2021-12-31', 'H2': d >= '2022-01-01'}

    print('first BTC bar', c.first_valid_index().date(), '| 200th close', c.dropna().index[199].date(),
          '| quarter labels', {str(p): ('bull' if v > .2 else 'bear' if v < -.2 else 'sideways') for p, v in qr.items()})
    res = {}
    for name, ws in weights.items():
        w = ws.shift(2).fillna(0.0).loc[d].to_numpy()  # close t -> return close t+1..t+2
        tn = np.abs(np.diff(np.r_[0.0, w]))
        print(f'\n=== {name}: core turnover/yr {tn.sum() / len(d) * 365:.2f}, days w=0 {(w == 0).sum()} of {len(d)}')
        for fk, fee in FEE.items():
            core = w * r - fee * tn
            acct = {'btc': bench[fk], 'core': core, 'g0.5': core + .5 * sl[fk], 'g1.0': core + sl[fk]}
            for a, x in acct.items():
                row = {h: (cagr(x[m]), mdd(x[m])) for h, m in win.items()}
                res[name, a, fk] = row
                print(fk, f'{a:5s}', ' '.join(f'{h} cagr {v[0]:+.2%} mdd {v[1]:.2%}' for h, v in row.items()))
        core = w * r - .002 * tn
        acct = {'btc': bench['20bp'], 'core': core, 'g1.0': core + sl['20bp']}
        for L_ in ('bull', 'bear', 'sideways'):
            m = lab == L_
            print(f'regime {L_:8s} days {m.sum()} turn/yr {tn[m].sum() / m.sum() * 365:.1f}',
                  ' '.join(f'| {a} ret {np.prod(1 + x[m]) - 1:+.1%} mdd {mdd(x[m]):.1%}' for a, x in acct.items()))

        # margin (daily bound, open-based worst moves)
        o = O.where(O > 0)
        lo = (L / o - 1).clip(upper=0).fillna(0.0).loc[d]
        hi = (H / o - 1).clip(lower=0).fillna(0.0).loc[d]
        ws_ = W.loc[d]
        adv = (ws_.clip(lower=0) * lo + ws_.clip(upper=0) * hi).sum(axis=1).to_numpy()
        lb = lo[BTC].to_numpy()
        for g in (0.5, 1.0):
            R = core + g * sl['20bp']
            E = np.r_[1.0, np.cumprod(1 + R[:-1])]
            conv = {  # (collateral / E, notional under maintenance)
                'frozen (no cash)': (.8 * w * (1 + lb) + g * adv, g + 0 * w),
                'cash + BTC collateral': ((1 - w) + .8 * w * (1 + lb) + g * adv, g + 0 * w),
                'all USDT, core as perp': (1 + w * lb + g * adv, g + w)}
            for cn, (coll, note) in conv.items():
                liq = coll < .05 * note
                im_ok = {'frozen (no cash)': .8 * w, 'cash + BTC collateral': 1 - .2 * w}.get(cn, 1 + 0 * w)
                print(f'margin g={g} {cn:23s} liq_days {liq.sum()} (w=0: {(liq & (w == 0)).sum()}) '
                      f'im_fail {(im_ok < .5 * note).sum()} min ratio {(coll / note).min():.3f} '
                      f'min collateral/equity {coll.min():.3f} min equity {E.min():.3f}')
        # BTC in both legs
        sb = ws_[BTC].to_numpy()
        for g in (0.5, 1.0):
            net = w + g * sb
            over = .002 * (tn + np.abs(np.diff(np.r_[0.0, g * sb])) - np.abs(np.diff(np.r_[0.0, net])))
            print(f'BTC overlap g={g}: sleeve long {(sb > 0).sum()}d short {(sb < 0).sum()}d, opposite to core '
                  f'{((sb < 0) & (w > 0)).sum()}d, net BTC range [{net.min():.3f},{net.max():.3f}], '
                  f'extra cost charged vs netted {over.sum() / len(d) * 365:.4%}/yr, max gross {(w + g).max():.2f}')

    # self-check: the runner's behaviour must reproduce V63 results.json
    ref = json.loads((TD / 'cache/v63_train/results.json').read_text(encoding='utf-8'))['configs']
    diff = max(abs(res['runner_code', a, fk][h][i] - ref[f'g={g}|{fk}'][h][key])
               for a, g in (('core', '0.0'), ('g0.5', '0.5'), ('g1.0', '1.0')) for fk in FEE
               for h in ('FULL', 'H1', 'H2') for i, key in enumerate(('cagr', 'mdd')))
    print('\nmax abs diff vs V63 results.json (runner_code, cagr and mdd):', diff)


if __name__ == '__main__':
    main()
