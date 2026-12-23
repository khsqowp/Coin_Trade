#!/usr/bin/env python3
"""V49 overlay runner. Frozen spec: docs/research/V49_PREREG_overlay.md (2026-12-24).
Engine and loaders reused from V44_taker_attack (helpers only); universe rule from ROT_orderlevel.why_excluded.
Reads only UM klines and funding zips whose YYYY-MM (file name) is <= 2023-10. Never opens a panel pickle.
Writes trading_data/cache/v49_train/results.json."""
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

HARNESS = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS))
import V44_taker_attack as V44  # noqa: E402  helpers only
from ROT_orderlevel import why_excluded  # noqa: E402

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v49_train'
PREREG = TD.parent / 'docs/research/V49_PREREG_overlay.md'
END = pd.Timestamp('2023-10-31')
ANCHOR = V44.ANCHOR
BTC = 'BTCUSDT'
D2 = pd.Timedelta(days=2)
H1, H2 = V44.H1, V44.H2
FULL = (ANCHOR, H2[1])
FEES = {'10bp': 0.001, '20bp': 0.002}
LAGS = (1, 2)
HC, IMR, MMR = 0.80, 0.50, 0.05   # 20 percent haircut on BTC collateral; IM 50 percent; MM 5 percent
MINNOT = 5.0
MIXES = [
    ('M1', {'A': 1.0}, 1.0),
    ('M2', {'F': 1.0}, 1.0),
    ('M3', {'A': 0.5, 'F': 0.5}, 0.25),
    ('M4', {'A': 0.5, 'F': 0.5}, 0.5),
    ('M5', {'A': 0.5, 'F': 0.5}, 1.0),
]
BLOCK, NBOOT, SEED = 7, 5000, 49


def read_kline(path):
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None, usecols=[0, 1, 2, 3, 4, 7, 10])
    raw.columns = ['ts', 'open', 'high', 'low', 'close', 'qv', 'tbqv']
    raw = raw.apply(pd.to_numeric, errors='coerce').dropna(subset=['ts'])
    ts = raw['ts'].to_numpy(float)
    ts = np.where(ts > 1e14, ts / 1000.0, ts)
    raw.index = pd.to_datetime(ts.astype('int64'), unit='ms').normalize()
    return raw.drop(columns='ts')


def load_um():
    frames, opened = {}, []
    for sym, f in V44.files_in(V44.UM_K, V44.K_RE, (0, 0), (2023, 10)):
        if not sym.endswith('USDT') or why_excluded(sym):
            continue
        opened.append(f.name)
        frames.setdefault(sym, []).append(read_kline(f))
    per = {}
    for s, lst in frames.items():
        d = V44.stack(lst)
        per[s] = d[d.index <= END]
    idx = pd.date_range(min(d.index.min() for d in per.values()), END, freq='D')
    return per, idx, opened


def load_funding(cols, idx):
    sums, cnts, opened = {}, {}, []
    for sym, f in V44.files_in(V44.UM_F, V44.F_RE, (0, 0), (2023, 10)):
        if sym not in cols:
            continue
        opened.append(f.name)
        with zipfile.ZipFile(f) as z:
            with z.open(z.namelist()[0]) as fh:
                df = pd.read_csv(fh)
        day = pd.DatetimeIndex(pd.to_datetime(df['calc_time'].astype('int64'), unit='ms').dt.normalize())
        s = pd.Series(df['last_funding_rate'].astype(float).to_numpy(), index=day)
        sums.setdefault(sym, []).append(s.groupby(level=0).sum())
        cnts.setdefault(sym, []).append(s.groupby(level=0).count())
    F = pd.DataFrame({k: pd.concat(v).groupby(level=0).sum() for k, v in sums.items()})
    N = pd.DataFrame({k: pd.concat(v).groupby(level=0).sum() for k, v in cnts.items()})
    return F.reindex(index=idx, columns=cols), N.reindex(index=idx, columns=cols).fillna(0), opened


def tail_targets(score, M, dec, cols, div=3, min_names=10):
    pos = {c: i for i, c in enumerate(cols)}
    out = {}
    for t in dec:
        x = score.loc[t]
        xs = x[M.loc[t] & x.notna()]
        tg = np.zeros(len(cols))
        if len(xs) >= min_names:
            k = max(len(xs) // div, 1)
            srt = xs.sort_values(kind='mergesort')
            lo = [pos[c] for c in srt.index[:k]]
            hi = [pos[c] for c in srt.index[-k:]]
            tg[hi] = 0.5 / k
            tg[lo] = -0.5 / k
        out[t] = tg
    return out


def weight_path(sched, T, n):
    W, w = np.zeros((T, n)), np.zeros(n)
    for k in range(T - 1):
        if k in sched:
            w = sched[k][0].copy()
        W[k] = w
    return W


def cagr(x, rng):
    days = (rng[1] - rng[0]).days + 1
    return float(np.prod(1.0 + x) ** (365.0 / days) - 1.0)


def mdd(x):
    path = np.r_[1.0, np.cumprod(1.0 + x)]
    return float((path / np.maximum.accumulate(path) - 1.0).min())


def boot_p(x):
    """One-sided block bootstrap p: share of resampled mean excess >= observed (centred resampling)."""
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
    per, idx, um_opened = load_um()
    dates = pd.DatetimeIndex(idx)
    assert dates.max() <= END and V44.max_ym(um_opened, V44.K_RE) <= 202310
    W_ = {c: pd.DataFrame({s: d[c] for s, d in per.items()}).reindex(idx)
          for c in ('open', 'high', 'low', 'close', 'qv', 'tbqv')}
    O, Hh, Lo, C, Q, TB = (W_[k] for k in ('open', 'high', 'low', 'close', 'qv', 'tbqv'))
    cols = list(C.columns)
    assert BTC in cols
    bi = cols.index(BTC)
    Fdf, Ndf, f_opened = load_funding(cols, idx)
    assert V44.max_ym(f_opened, V44.F_RE) <= 202310
    Ov, Hv, Lv = O.to_numpy(float), Hh.to_numpy(float), Lo.to_numpy(float)
    Fv = Fdf.fillna(0.0).to_numpy(float)
    T, n = len(idx), len(cols)
    S = (TB / Q).where(Q > 0)
    X = V44.signal(S)
    M, ADV = V44.pit(C, Q)
    SIG = np.log(C / C.shift(1)).rolling(V44.W, min_periods=V44.W).std()
    dec_all = [t for t in idx if t >= ANCHOR and t + D2 <= END]

    Mf = M.copy()
    Mf[BTC] = False
    score_f = (-(Fdf.where(Ndf > 0)).rolling(7, min_periods=1).mean()).where(C.notna())
    tg = {'A': V44.targets(X, M, [t for t in dec_all if (t - ANCHOR).days % 7 == 0], cols),
          'F': tail_targets(score_f, Mf, [t for t in dec_all if (t - ANCHOR).days % 2 == 0], cols)}
    mask_of = {'H1': (dates >= H1[0]) & (dates <= H1[1]), 'H2': (dates >= H2[0]) & (dates <= H2[1]),
               'full': (dates >= FULL[0]) & (dates <= FULL[1])}
    rng_of = {'H1': H1, 'H2': H2, 'full': FULL}

    sl, Wp, sleeve_stats = {}, {}, {}
    for nm, Mx in (('A', M), ('F', Mf)):
        for L in LAGS:
            sch = V44.make_sched(tg[nm], idx, L, Mx, SIG, ADV)
            ob = V44.backtest(sch, Ov, Fv)
            Wp[(nm, L)] = weight_path(sch, T, n)
            for fk, fee in FEES.items():
                x = V44.net_of(ob, fee)
                sl[(nm, fk, L)] = x
                sleeve_stats[f'{nm}|{fk}|L{L}'] = {h: {'cagr': cagr(x[mask_of[h]], rng_of[h]),
                                                       'mdd': mdd(x[mask_of[h]])} for h in mask_of}

    # reproduction of V42 C_W28_K10_s+ (not a pass rule)
    ref = json.loads((TD / 'cache/v42_train/results.json').read_text(encoding='utf-8'))['configs']['C_W28_K10_s+']
    rep = {}
    for L, lag_name in ((1, 'next_open'), (2, 'plus1d')):
        for fk in FEES:
            for h in ('H1', 'H2'):
                mine = V44.comp(sl[('A', fk, L)], dates, rng_of[h])
                rep[f'{fk}|{lag_name}|{h}'] = {'mine': mine, 'v42': ref['cells'][f'{fk}|{lag_name}'][h]['ret'],
                                              'match': bool(V44.close(mine, ref['cells'][f'{fk}|{lag_name}'][h]['ret']))}

    # BTC hold: open-to-open daily return dated d (needs open of d+1)
    rB = np.zeros(T)
    rB[:-1] = Ov[1:, bi] / Ov[:-1, bi] - 1.0
    assert np.isfinite(rB[mask_of['full']]).all()
    btc_stats = {h: {'cagr': cagr(rB[mask_of[h]], rng_of[h]), 'mdd': mdd(rB[mask_of[h]])} for h in mask_of}

    # adverse intraday excursions from the day's low and high (holding period = candle of day d)
    ok = np.isfinite(Ov) & (Ov > 0)
    lo_p = np.minimum(np.where(ok & np.isfinite(Lv), Lv / np.where(ok, Ov, 1.0) - 1.0, 0.0), 0.0)
    hi_p = np.maximum(np.where(ok & np.isfinite(Hv), Hv / np.where(ok, Ov, 1.0) - 1.0, 0.0), 0.0)
    btc_lo = lo_p[:, bi]

    mixes = {}
    for mid, shares, g in MIXES:
        cells, min_e0 = {}, []
        for L in LAGS:
            Wc = sum(sh * Wp[(nm, L)] for nm, sh in shares.items())
            adv = np.where(Wc > 0, Wc * lo_p, np.where(Wc < 0, Wc * hi_p, 0.0)).sum(axis=1)
            dW = np.diff(np.vstack([np.zeros((1, n)), g * Wc]), axis=0)
            for fk in FEES:
                s = sum(sh * sl[(nm, fk, L)] for nm, sh in shares.items())
                ex = g * s
                r = rB + ex
                E = np.ones(T)
                E[1:] = np.cumprod(1.0 + r[:-1])
                coll_low = HC * E * (1.0 + btc_lo) + g * E * adv
                liq = (g > 0) & (coll_low < MMR * g * E) & mask_of['full']
                cell = {'liq_days': int(liq.sum()), 'im_ok': bool(HC * 1.0 >= IMR * g)}
                cell['min_margin_ratio'] = float(np.min((coll_low / np.where(g > 0, g * E, 1.0))[mask_of['full']]))
                for h in mask_of:
                    m = mask_of[h]
                    cell[h] = {'cagr': cagr(r[m], rng_of[h]), 'mdd': mdd(r[m]),
                               'btc_cagr': btc_stats[h]['cagr'], 'btc_mdd': btc_stats[h]['mdd']}
                    cell[h]['excess_cagr_pp'] = 100 * (cell[h]['cagr'] - cell[h]['btc_cagr'])
                cell['block_p'] = boot_p(ex[mask_of['full']])
                cells[f'{fk}|L{L}'] = cell
                if fk == '20bp':
                    kk, nn = np.nonzero(np.abs(dW) > 1e-12)
                    if kk.size:
                        min_e0.append(float((MINNOT / (E[kk] * np.abs(dW[kk, nn]))).max()))
        ok_cells = all(cells[c][h]['cagr'] > cells[c][h]['btc_cagr'] and cells[c][h]['mdd'] >= cells[c][h]['btc_mdd']
                       for c in cells for h in ('H1', 'H2'))
        no_liq = all(c['liq_days'] == 0 for c in cells.values())
        p_head = cells['20bp|L1']['block_p']
        mixes[mid] = {'gross_overlay': g, 'shares': shares, 'max_total_gross': 1.0 + g,
                      'E0_min_usdt_20bp': max(min_e0) if min_e0 else None,
                      'cells_CAGR_and_MDD_ok': ok_cells, 'no_liquidation': no_liq,
                      'p_headline_20bp_L1': p_head, 'pass': bool(ok_cells and no_liq and p_head < 0.01),
                      'cells': cells}

    res = {
        'prereg': 'docs/research/V49_PREREG_overlay.md',
        'prereg_sha256_16': hashlib.sha256(PREREG.read_bytes()).hexdigest()[:16],
        'end': str(END.date()), 'return_end': str(H2[1].date()),
        'files': {'um_klines_opened': len(um_opened), 'um_klines_max_ym': V44.max_ym(um_opened, V44.K_RE),
                  'um_funding_opened': len(f_opened), 'um_funding_max_ym': V44.max_ym(f_opened, V44.F_RE),
                  'panel_pickles_opened': 0},
        'symbols_um': n, 'btc_in_universe': True,
        'reproduction_A_vs_V42': {'all_match': all(v['match'] for v in rep.values()), 'cells': rep},
        'sleeves': sleeve_stats, 'btc_hold': btc_stats, 'mixes': mixes,
        'assumptions': {'min_notional_usdt': MINNOT, 'haircut': 1 - HC, 'im': IMR, 'mm': MMR,
                        'block': BLOCK, 'boot': NBOOT, 'seed': SEED, 'fund_missing': 0.0,
                        'F_min_names': 10, 'F_tail_div': 3, 'collateral_overlay_pnl_credit': False},
        'verdict': 'PASS' if any(m['pass'] for m in mixes.values()) else 'NO_PASS',
    }
    (OUT / 'results.json').write_text(json.dumps(V44.J(res), indent=1, ensure_ascii=False), encoding='utf-8')
    print('written', OUT / 'results.json', 'reproA', res['reproduction_A_vs_V42']['all_match'],
          'verdict', res['verdict'])


if __name__ == '__main__':
    main()
