"""SEEN diagnostic only, decides nothing. Live momentum loop vs tested V14 rule, one difference at a time.
Convention: drifting exposures, fill at next open. Writes trading_data/cache/livediff_20261223/."""
import json
import re
import sys
import zipfile

import numpy as np
import pandas as pd

sys.path.insert(0, '/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness')
import V12_mom as V  # noqa: E402

OUT = V.ROOT / 'trading_data/cache/livediff_20261223'
D1 = V.DATA / 'binance_um_klines_1d_all/zip'
FUNDD = V.DATA / 'binance_um_funding_all/zip'
H1 = V.DATA / 'binance_um_v8/1h'
K, LB, CRASH_T, KILL_DD, HALT_D = 8, 14, -0.10, 0.35, 14
ANCHOR, WIN_END = pd.Timestamp('2023-11-01'), pd.Timestamp('2026-11-30')
UNIVERSE = {x + 'USDT' for x in V.uni45()}


def read_raw(path):
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            return pd.read_csv(fh, header=None)


def num(raw, pos, names, norm):
    df = raw.iloc[:, pos].apply(lambda s: pd.to_numeric(s, errors='coerce'))
    df.columns = names
    df = df.dropna(subset=[names[0]])
    ts = df[names[0]].to_numpy(float)
    ts = np.where(ts > 1e14, ts / 1000.0, ts)
    idx = pd.to_datetime(ts.astype('int64'), unit='ms')
    df.index = idx.normalize() if norm else idx
    return df


def load_daily():
    kl, fu = {}, {}
    for f in D1.iterdir():
        m = re.match(r'^(.+?)-1d-\d{4}-\d{2}\.zip$', f.name)
        if m and V.perp(m.group(1)):
            kl.setdefault(m.group(1), []).append(
                num(read_raw(f), [0, 1, 4, 7], ['ts', 'open', 'close', 'qv'], True))
    for f in FUNDD.iterdir():
        m = re.match(r'^(.+?)-fundingRate-\d{4}-\d{2}\.zip$', f.name)
        if m and V.perp(m.group(1)):
            fu.setdefault(m.group(1), []).append(num(read_raw(f), [0, 2], ['ts', 'rate'], True))
    O, C, Q, R = {}, {}, {}, {}
    for s, lst in kl.items():
        x = pd.concat(lst)
        x = x[~x['ts'].duplicated(keep='last')].groupby(level=0)
        O[s], C[s], Q[s] = x['open'].last(), x['close'].last(), x['qv'].last()
    for s, lst in fu.items():
        x = pd.concat(lst)
        x = x[~x['ts'].duplicated(keep='last')]
        R[s] = x.groupby(level=0)['rate'].sum()
    idx = pd.date_range('2020-01-01', WIN_END, freq='D')
    C_df = pd.DataFrame(C).sort_index().reindex(idx)
    cols = C_df.columns
    O_df = pd.DataFrame(O).sort_index().reindex(index=idx, columns=cols)
    Q_df = pd.DataFrame(Q).sort_index().reindex(index=idx, columns=cols)
    F_df = pd.DataFrame(R).sort_index().reindex(index=idx, columns=cols).fillna(0.0)
    return C_df, O_df, Q_df, F_df


def load_hourly():
    kl = {}
    for f in H1.iterdir():
        m = re.match(r'^(.+?)-1h-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or not V.perp(m.group(1)) or (m.group(2), m.group(3)) < ('2023', '09'):
            continue
        kl.setdefault(m.group(1), []).append(num(read_raw(f), [0, 1], ['ts', 'open'], False))
    out = {}
    for s, lst in kl.items():
        x = pd.concat(lst)
        x = x[~x.index.duplicated(keep='last')].sort_index()
        out[s] = x['open']
    return out


def unfin_sig(H, C, hourly):
    """Ranking signal at day d + H hours: 1h open at d+H over close d-14. Falls back to closed d-1 bar."""
    ph = np.full(C.shape, np.nan)
    stamps = C.index + pd.Timedelta(hours=H)
    for j, c in enumerate(C.columns):
        if c in hourly:
            ph[:, j] = hourly[c].reindex(stamps).to_numpy(float)
    s = ph / C.shift(LB).to_numpy(float) - 1
    prev = (C.shift(1) / C.shift(LB + 1) - 1).to_numpy(float)
    fb = ~np.isfinite(s)
    return np.where(fb, prev, s), fb


def targets(s, m):
    idx = np.flatnonzero(m & np.isfinite(s))
    if idx.size < 2 * K:
        return None
    order = idx[np.argsort(s[idx], kind='stable')]
    w = np.zeros(s.size)
    w[order[-K:]] = 0.5 / K
    w[order[:K]] = -0.5 / K
    return w


def simulate(cfg, off, ctx):
    days, Ov, Fv, t0, t1 = ctx['days'], ctx['O'], ctx['F'], ctx['t0'], ctx['t1']
    fee = cfg['fee'] / 1e4
    sig = ctx['sig_unfin'][cfg['H']] if cfg['rank'] == 'unfin' else ctx['sig_closed']
    mask = ctx['fixed'] if cfg['univ'] == 'fixed' else ctx['pit']
    crash = ctx['crash'] if cfg['crash'] else np.zeros(len(days), bool)
    N = Ov.shape[1]
    E, X, hwm = 1.0, np.zeros(N), 1.0
    halted, halt_end, pend_t, pend_flat = False, None, None, False
    eqs, kills = [1.0], []
    for f in range(t0, t1):
        # A: fills at open of day f
        if halted and f >= halt_end:
            halted, halt_end, hwm = False, None, E
        if (pend_flat or crash[f]) and np.any(X):
            E -= fee * np.abs(X).sum()
            X = np.zeros(N)
        pend_flat = False
        if pend_t is not None and not crash[f] and not halted:
            tgt = pend_t * E
            E -= fee * np.abs(tgt - X).sum()
            X = tgt
        pend_t = None
        # decision on day f (snapshot or close), filled at next open
        if (days[f] - ANCHOR).days % 3 == off and not halted and not crash[f]:
            w = targets(sig[f], mask[f])
            if w is not None:
                pend_t = w
        # B: accrue open f -> open f+1 (drifting exposures, funding paid on exposure)
        r = np.nan_to_num(Ov[f + 1] / Ov[f] - 1, nan=0.0, posinf=0.0, neginf=0.0)
        fund = np.nan_to_num(Fv[f + 1], nan=0.0)
        E += float(np.sum(X * r) - np.sum(X * fund))
        X = X * (1 + r)
        eqs.append(E)
        hwm = max(hwm, E)
        if cfg['kill'] and not halted and 1 - E / hwm >= KILL_DD:
            kills.append(str(days[f + 1].date()))
            pend_flat, halted, halt_end = True, True, f + 1 + HALT_D
    return eqs, kills


def metrics(eqs, n_days):
    e = np.asarray(eqs, float)
    r = e[1:] / e[:-1] - 1
    years = n_days / 365
    cagr = float(e[-1] ** (1 / years) - 1) if e[-1] > 0 else -1.0
    mdd = float(np.max(1 - e / np.maximum.accumulate(e)))
    sd = r.std(ddof=1)
    sharpe = float(r.mean() / sd * np.sqrt(365)) if sd > 0 else 0.0
    return dict(cagr=cagr, mdd=mdd, sharpe=sharpe)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    C, O, Q, F = load_daily()
    hourly = load_hourly()
    cols, days = C.columns, C.index
    fc = [j for j, c in enumerate(cols) if c in UNIVERSE]
    fixed = np.zeros(C.shape, bool)
    fixed[:, fc] = (C.iloc[:, fc].notna().astype(int).rolling(LB + 1, min_periods=LB + 1).sum()
                    == LB + 1).to_numpy()
    pit = V.pit_mask(C, Q).to_numpy(bool)
    t0, t1 = days.get_loc(ANCHOR), days.get_loc(WIN_END)
    bt = C['BTCUSDT']
    crash = ((bt.shift(1) / bt.shift(LB + 1) - 1) < CRASH_T).fillna(False).to_numpy(bool)
    sig_unfin, fb = {}, {}
    for H in (0, 6, 12, 18):
        sig_unfin[H], fb[H] = unfin_sig(H, C, hourly)
    win = slice(t0, t1 + 1)
    cov = {H: float(1 - fb[H][win][fixed[win]].mean()) for H in fb}
    print('1h snapshot coverage (fixed list, window):', {k: round(v, 4) for k, v in cov.items()}, flush=True)
    print('coins with 1h data:', len(hourly), 'daily cols:', len(cols), 'PIT coin-days/day mean:',
          round(float(pit[win].sum(axis=1).mean()), 1), flush=True)
    ctx = dict(days=days, O=O.to_numpy(float), F=F.to_numpy(float), t0=t0, t1=t1, fixed=fixed, pit=pit,
               crash=crash, sig_closed=(C / C.shift(LB) - 1).to_numpy(float), sig_unfin=sig_unfin)
    base = dict(fee=4, univ='fixed', rank='unfin', H=12, crash=True, kill=True)
    tested = dict(fee=10, univ='pit', rank='closed', H=12, crash=False, kill=False)
    runs = {'LIVE all': base, 'TESTED all': tested}
    for k in ('fee', 'univ', 'rank', 'crash', 'kill'):
        a = dict(base); a[k] = tested[k]
        runs['LIVE minus ' + k] = a
        b = dict(tested); b[k] = base[k]
        runs['TESTED plus ' + k] = b
    for H in (0, 6, 18):
        runs['LIVE all H=%d' % H] = dict(base, H=H)
    out = {}
    for name, cfg in runs.items():
        per = {}
        for off in (0, 1, 2):
            eqs, kills = simulate(cfg, off, ctx)
            m = metrics(eqs, t1 - t0)
            m['kill_dates'] = kills
            per[off] = m
        mean = {k: float(np.mean([per[o][k] for o in per])) for k in ('cagr', 'mdd', 'sharpe')}
        mean['kill_any'] = any(per[o]['kill_dates'] for o in per)
        out[name] = dict(cfg=cfg, offsets=per, mean=mean)
        line = ' | '.join('o%d %+.1f%% mdd %.1f%% sh %.2f kill %s' % (
            o, 100 * per[o]['cagr'], 100 * per[o]['mdd'], per[o]['sharpe'],
            per[o]['kill_dates'][:1] or '-') for o in per)
        print('%-26s %s || mean %+.1f%% mdd %.1f%% sh %.2f kill_any %s' % (
            name, line, 100 * mean['cagr'], 100 * mean['mdd'], mean['sharpe'], mean['kill_any']), flush=True)
    bcagr = float((C['BTCUSDT'].iloc[t1] / C['BTCUSDT'].iloc[t0]) ** (365 / (t1 - t0)) - 1)
    print('BTC hold CAGR window %+.1f%%' % (100 * bcagr), flush=True)
    res = dict(label='SEEN_DIAGNOSTIC_NOT_A_DECISION', snapshot_assumption_hour_utc=12,
               coverage_1h=cov, btc_hold_cagr=bcagr, runs=out)
    (OUT / 'livediff_20261223.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    print('wrote', OUT / 'livediff_20261223.json', flush=True)


if __name__ == '__main__':
    main()
