"""Independent check of panel.npz cells against the raw zips. Does not import features.py; parses zips directly.
Checks px, fund, ph_ret24h, ih_rv24, fd_v42_tbshare28 for three (symbol, time) cells."""
import os
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
EXT = TD / 'external/crypto'
HOUR, DAY = 3_600_000, 86_400_000
CELLS = [('BTCUSDT', '2020-07-01 00:00'), ('ETHUSDT', '2022-03-10 04:00'), ('SOLUSDT', '2023-05-02 16:00')]
FK = {
    'h1': lambda s, ym: EXT / 'binance_um_1h_train/data/futures/um/monthly/klines' / s / '1h' / f'{s}-1h-{ym}.zip',
    'd1': lambda s, ym: EXT / 'binance_um_klines_1d_all/zip' / f'{s}-1d-{ym}.zip',
    'fu': lambda s, ym: EXT / 'binance_um_funding_all/zip' / f'{s}-fundingRate-{ym}.zip',
}


def read_zip_df(p):
    with zipfile.ZipFile(p) as z:
        with z.open(z.namelist()[0]) as fh:
            df = pd.read_csv(fh, header=None)
    df = df.apply(pd.to_numeric, errors='coerce')
    df = df[df[0].notna()].copy()
    df[0] = np.where(df[0] > 1e14, df[0] / 1000, df[0]).astype('int64')
    return df.drop_duplicates(0, keep='last').set_index(0)


def load(kind, sym, t0, t1):
    frames = []
    for m in pd.period_range(t0, t1, freq='M'):
        p = FK[kind](sym, m.strftime('%Y-%m'))
        if p.exists():
            frames.append(read_zip_df(p))
    return pd.concat(frames).sort_index()


def indep(sym, t):
    tm = int(t.value // 10**6)
    h = load('h1', sym, t - pd.Timedelta(hours=30), t + pd.Timedelta(hours=6))
    hc, ho = h[4], h[1]
    hp = tm - HOUR
    px = float(ho.loc[tm + HOUR])
    lc = lambda ms: np.log(float(hc[ms])) if ms in hc.index else np.nan  # noqa: E731
    ph_ret24h = lc(hp) - lc(hp - 24 * HOUR)
    r = [lc(hp - k * HOUR) - lc(hp - (k + 1) * HOUR) for k in range(24)]
    r = np.array([x for x in r if np.isfinite(x)])
    ih_rv24 = float(np.std(r, ddof=1)) if len(r) >= 18 else np.nan
    dp = (tm - tm % DAY) - DAY  # last completed UTC day, ms
    d = load('d1', sym, t - pd.Timedelta(days=45), t)
    share = (d[10] / d[7]).where(d[7] > 0)
    win = [share.get(dp - k * DAY, np.nan) for k in range(28)]
    fd_v42 = float(np.mean(win)) if all(np.isfinite(win)) else np.nan
    f = load('fu', sym, t, t + pd.Timedelta(hours=6))
    sel = f[(f.index > tm + HOUR) & (f.index <= tm + 5 * HOUR)]
    fund = float(sel[2].sum())
    return dict(px=px, fund=fund, ph_ret24h=ph_ret24h, ih_rv24=ih_rv24, fd_v42_tbshare28=fd_v42)


def main():
    P = np.load(TD / 'cache/m6/panel.npz')
    feat = list(P['feat'])
    sym = list(P['sym'])
    t_sec = P['t']
    X = P['X']
    ok_all = True
    for s, ts in CELLS:
        t = pd.Timestamp(ts)
        ti = int(np.nonzero(t_sec == int(t.value // 10**9))[0][0])
        si = sym.index(s)
        mine = indep(s, t)
        panel = {'px': float(P['px'][ti, si]), 'fund': float(P['fund'][ti, si])}
        for nm in ('ph_ret24h', 'ih_rv24', 'fd_v42_tbshare28'):
            panel[nm] = float(X[ti, si, feat.index(nm)])
        for k in mine:
            a, b = panel[k], mine[k]
            good = (np.isnan(a) and np.isnan(b)) or (np.isfinite(a) and np.isfinite(b) and abs(a - b) <= 1e-6 * max(1.0, abs(b)))
            ok_all &= bool(good)
            print(f'{s} {ts} {k:18s} panel={a:.10g} independent={b:.10g} {"OK" if good else "MISMATCH"}', flush=True)
    print('VERIFY_CELLS', 'PASS' if ok_all else 'FAIL', flush=True)


if __name__ == '__main__':
    main()
