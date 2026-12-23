"""Descriptive mix of forward candidates on 2023-11-01..2026-11-30. SEEN only, decides nothing.
Usage: MIX_forward.py {btc_f4|v8|v14|mix}. Imports V8_funding, V12_mom read-only. Writes TRADING_DATA_DIR/cache/mix_20261223."""
import json, os, sys
import numpy as np, pandas as pd

sys.path.insert(0, '/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness')
D = os.environ['TRADING_DATA_DIR']
OUT = D + '/cache/mix_20261223'
os.makedirs(OUT, exist_ok=True)
A, B = '2023-11-01', '2026-11-30'
COST = 0.001  # 10 bp per unit traded, common cost


def save(name, s):
    s.to_csv(f'{OUT}/{name}.csv', header=['ret'])


def ld(name):
    return pd.read_csv(f'{OUT}/{name}.csv', index_col=0, parse_dates=True).iloc[:, 0]


def stage_btc_f4():
    import V12_mom as V  # noqa: F401  (only to confirm import path; not used)
    z = np.load(D + '/cache/m5_holdout_20261223/m1_panel.npz')
    assets = [str(a) for a in z['assets']]
    p = z['c'][:, assets.index('BTC#0')]
    assert not np.isnan(p).any()
    days = pd.DatetimeIndex(np.datetime64('1970-01-01', 'D') + np.arange(len(p)) + np.timedelta64(int(z['day0']), 'D'))
    T = len(p)
    sig = np.zeros((4, T), bool)
    for k, n in enumerate((50, 100, 200)):
        for t in range(n - 1, T):
            sig[k, t] = p[t] > p[t - n + 1:t + 1].mean()
    sig[3, 30:] = p[30:] > p[:-30]
    w = sig.mean(0)
    r = np.r_[0, p[1:] / p[:-1] - 1]
    held = np.r_[0, 0, w[:-2]]
    dturn = np.abs(np.diff(np.r_[0, held]))
    f4 = (1 + held * r) * (1 - COST * dturn) - 1
    f4_20 = (1 + held * r) * (1 - 0.002 * dturn) - 1
    m = (days >= pd.Timestamp(A)) & (days <= pd.Timestamp(B))
    btc = pd.Series(r, index=days)[m]
    save('btc', btc)
    save('f4', pd.Series(f4, index=days)[m])
    save('f4_native20bp', pd.Series(f4_20, index=days)[m])
    save('f4_mean_weight', pd.Series(held, index=days)[m])
    print('SEEN m1 BTC total over window', round(float(np.prod(1 + btc.values) - 1), 4), 'rows', int(m.sum()), flush=True)


def stage_v8():
    import V8_funding as V8
    z = np.load(D + '/ir1_panel_full_20261206.npz')
    syms = [str(s) for s in z['symbols']]
    days, names, p = V8.load(D, syms, '2023-08-01', '2026-11-30', True)
    b = names.index('BTCUSDT')
    a = days.get_loc(pd.Timestamp(A))
    s, beta, el = V8.signal(p, b)
    idx = days[a:]
    # saved 6 bp schedule-0 NAV from the study: parity check of the rebuild
    saved = np.load(D + '/cache/v8_20261223/v8_nav.npy')
    nav6 = V8.run(p, s, beta, el, a)
    print('SEEN parity v8_nav.npy len', saved.shape, 'rebuild len', nav6.shape, 'max abs diff', float(np.max(np.abs(saved - nav6))), flush=True)

    def daily(first, **kw):
        nav = V8.run(p, s, beta, el, first, **kw)
        r = nav[1:] / nav[:-1] - 1
        out = np.zeros(len(idx))
        out[first - a:] = r
        return pd.Series(out, index=idx)

    s0, s1 = daily(a, fee=COST), daily(a + 1, fee=COST)
    save('f9_s0_10bp', s0)
    save('f9_s1_10bp', s1)
    save('f9_10bp', 0.5 * s0 + 0.5 * s1)
    save('f9_6bp_native', 0.5 * daily(a) + 0.5 * daily(a + 1))
    print('SEEN F9 net 10bp total', round(float(np.prod(1 + (0.5 * s0 + 0.5 * s1).values) - 1), 4), flush=True)


def stage_v14():
    import V12_mom as V
    C, Q, F, FO = V.load_panels()
    ret = C / C.shift(1) - 1
    sig = C / C.shift(V.LB) - 1

    def sl(a, b):
        return {'C': C.loc[a:b], 'ret': ret.loc[a:b], 'F': F.loc[a:b], 'FO': FO.loc[a:b]}

    mask_w = V.pit_mask(C, Q).loc[A:B]
    excl = [c for c in mask_w.columns if c in V.EXCL or c.startswith(V.EXCL_PREFIX)]
    assert not mask_w[excl].values.any(), 'excluded symbol in PIT universe'
    assert int(mask_w.sum(axis=1).max()) <= 45
    rows, net = V.run_all(sl(A, B), COST, 0, pd.Timestamp(A), sig.loc[A:B], mask_w)
    idx = C.loc[A:B].index
    save('v14_10bp', pd.Series(net, index=idx))
    ref = json.load(open(D + '/cache/v14_20261223/A/result.json'))
    print('SEEN parity v14 cagr per offset rebuilt', [round(r['cagr'], 6) for r in rows],
          'saved', [round(r['cagr'], 6) for r in ref['main_10bp_rows']], flush=True)


def stage_mix():
    import V12_mom as V
    comp = {'BTC': ld('btc'), 'F4_gated_BTC': ld('f4'), 'F9_funding2d': ld('f9_10bp'), 'V14_rotation': ld('v14_10bp')}
    df = pd.DataFrame(comp).dropna()
    dates = df.index
    sleeve = 0.5 * df['F9_funding2d'] + 0.5 * df['V14_rotation']
    mixes = {
        'M1_BTC1_plus_0.5sleeve': df['BTC'] + 0.5 * sleeve,
        'M2_F4gatedBTC1_plus_0.5sleeve': df['F4_gated_BTC'] + 0.5 * sleeve,
        'BTC_alone': df['BTC'],
    }
    allr = pd.concat([df, pd.DataFrame(mixes)], axis=1)
    allr.to_csv(OUT + '/daily_returns_all.csv')
    out = {'label': 'SEEN_DESCRIPTIVE_ONLY', 'window': [A, B], 'rows': int(len(dates)), 'cost_bp': 10,
           'corr': allr[list(comp)].corr().round(4).to_dict(),
           'corr_mixes': allr[['BTC', 'F4_gated_BTC', 'F9_funding2d', 'V14_rotation']].corr().round(4).to_dict(),
           'stats': {k: V.metrics(allr[k].values, dates) for k in allr.columns}}
    out['native_cost_checks'] = {
        'F4_native_20bp': V.metrics(ld('f4_native20bp').values, dates),
        'F9_native_6bp': V.metrics(ld('f9_6bp_native').values, dates),
    }
    json.dump(out, open(OUT + '/mix_results.json', 'w'), indent=1, default=float)
    for k in allr.columns:
        s = out['stats'][k]
        print('SEEN %-32s CAGR %+.4f MDD %.4f Sharpe %.3f yr %s' % (k, s['cagr'], s['mdd'], s['sharpe'],
              {y: round(v, 3) for y, v in s['yearly'].items()}), flush=True)
    print('SEEN corr\n', allr[list(comp)].corr().round(3).to_string(), flush=True)


if __name__ == '__main__':
    {'btc_f4': stage_btc_f4, 'v8': stage_v8, 'v14': stage_v14, 'mix': stage_mix}[sys.argv[1]]()
