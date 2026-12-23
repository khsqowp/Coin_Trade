"""V43 independent audit of V36 / V38 / V39 / V40. Diagnostics only: no verdict, result, runner or registry is changed.
Inputs are the existing train-only caches (v25 panel, v26 C panel, early Binance spot 2017-08..2019-12). Rows >= 2023-11-06 are never read."""
import math, os, pickle, sys
from pathlib import Path
import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', TD
CUT = pd.Timestamp('2023-11-06')

import V33_funding2d as V33
import V36_pairs as V36
import V40_pairs_dist as V40
import V38_btc_scale as V38
import V39_ensemble as V39


def out(*a):
    print(*a, flush=True)


def part1_unit():
    T = 10
    P = np.full((T, 1), 100.0)
    fund = np.full((T, 1), 0.0003)
    for w, exp in ((1.0, 0.9973), (-1.0, 1.0027)):
        W = np.zeros((T, 1)); W[:, 0] = w
        rets, _ = V33.simulate(P, P, fund, P, W, 0, 1, 0.0, [0])
        cum = float(np.prod(1 + rets))
        out(f'T1 V33 leg w={w:+.0f} cumulative NAV after 9 days {cum:.6f} expect {exp} (units fixed, funding = units*open*rate)')
        assert abs(cum - exp) < 1e-12
    dates = pd.date_range('2021-01-01', periods=10)
    r = pd.Series(0.01, index=dates); f = pd.Series(0.0003, index=dates)
    for a0, exp in ((2.0, 0.0197), (0.5, 0.005), (1.0, 0.01)):
        pnl, _ = V38.run(pd.Series(a0, index=dates), r, f, 1, 0.0)
        out(f'T1 V38 a={a0} day2+ pnl={pnl.iloc[1]:.6f} expect {exp}')
        assert abs(pnl.iloc[1] - exp) < 1e-12
    pnl, _ = V38.run(pd.Series(2.0, index=dates), r, f, 1, 0.001)
    out(f'T1 V38 a=2 turnover 10bp day2 pnl={pnl.iloc[1]:.6f} expect {0.0197 - 0.001:.6f}')
    assert abs(pnl.iloc[1] - 0.0187) < 1e-12


def part2_funding_panel():
    pan = pickle.load(open(TD / 'cache/v25_train/panel.pkl', 'rb'))
    C, F, FO = pan['C'], pan['F'], pan['FO']
    assert C.index.max() < CUT and F.index.max() < CUT
    priced = C.notna()
    n = int(priced.to_numpy().sum())
    fo = FO.where(priced).to_numpy(float)
    fo = fo[~np.isnan(fo)]
    out(f'T2 priced symbol-days {n}; FO==0 (funding missing, booked as 0) {np.mean(fo == 0):.4f}; FO==3 {np.mean(fo == 3):.4f}; FO>3 {np.mean(fo > 3):.4f}')
    b = F['BTCUSDT'][FO['BTCUSDT'] > 0]
    out(f'T2 BTC daily funding sum: median {b.median():.6f} mean {b.mean():.6f} FO counts {FO["BTCUSDT"].value_counts().head(3).to_dict()}')


def part3_v38_truncation():
    c, _ = V38.load_panel()
    cut = pd.Timestamp('2022-06-30')
    _, sig, share = V38.signals(c)
    _, sig2, share2 = V38.signals(c[c.index <= cut])
    worst = 0.0
    for cfg in V38.CONFIGS:
        ef = V38.exposure(cfg, sig, share)
        et = V38.exposure(cfg, sig2, share2)
        d = (ef[ef.index <= cut] - et).abs().max()
        worst = max(worst, float(d))
    out(f'T3 V38 exposure full-vs-truncated(2022-06-30) max abs diff over 12 configs = {worst:.3e}')
    assert worst < 1e-12


def rs(x):
    cg, mdd = V38.metr(x)
    sh = float(x.mean() / x.std(ddof=1) * np.sqrt(365))
    return cg, mdd, sh, cg / abs(mdd)


def part4_v38_risk():
    c, f = V38.load_panel()
    ec = V38.load_early()
    srcs = {'panel': (c, f), 'early': (ec, pd.Series(V38.BORROW, index=ec.index))}
    sig_src = {k: V38.signals(cc) for k, (cc, _) in srcs.items()}
    for cfg in ('GATE_m1', 'CMB_80_c2'):
        for cname, (lag, cost) in {'L2_c20(primary)': (2, 0.0020), 'L1_c10(sens)': (1, 0.0010)}.items():
            for pname in ('P1', 'P2', 'P3'):
                sname = 'early' if pname == 'P3' else 'panel'
                r, sig, share = sig_src[sname]
                e = V38.exposure(cfg, sig, share)
                pnl, a = V38.run(e, r, srcs[sname][1], lag, cost)
                sp, sb = V38.slice_p(pnl, pname), V38.slice_p(r, pname).dropna()
                s, b = rs(sp), rs(sb)
                ai = a[sp.index]
                out(f'T4 {cfg} {cname} {pname}: strat CAGR {s[0]:.3f} MDD {s[1]:.3f} Sharpe {s[2]:.2f} Calmar {s[3]:.2f}'
                    f' | BTC CAGR {b[0]:.3f} MDD {b[1]:.3f} Sharpe {b[2]:.2f} Calmar {b[3]:.2f}'
                    f' | meanA {ai.mean():.2f} share a>1 {(ai > 1).mean():.2f}')


def instr(ctx, cfg, mode, keep_open=False):
    """Instrumented copy of V36/V40 build_weights (same logic). keep_open=True is a counterfactual: pairs dropped at reformation are not force-closed while in a position."""
    F, R, K, E = cfg
    mod = V36 if mode == 'V36' else V40
    forms = mod.get_forms(ctx, F, R)
    logC, T = ctx['logC'], ctx['T']
    W = np.zeros((T, logC.shape[1]))
    active = {}
    cnt = {'entries': 0, 'exit_mean': 0, 'exit_stop': 0, 'exit_time': 0, 'drop_reform': 0, 'dead': 0}
    held_len, zs, beyond, act_days = [], [], 0, 0
    stop = mod.STOP_Z
    TIME = mod.TIME_STOP
    RE = 0.5

    def zscore(p, st, i, j):
        if mode == 'V36':
            return (logC[p, i] - st['alpha'] - st['beta'] * logC[p, j]) / st['sd']
        s = math.exp(logC[p, i] - st['l0a']) - math.exp(logC[p, j] - st['l0b'])
        return (s - st['mu']) / st['sd']

    def mean_exit(z, st):
        return abs(z) <= RE if mode == 'V36' else st['state'] * z <= 0

    for p in range(ctx['p0'], T):
        if p in forms:
            sel = forms[p][:K]
            keys = {(d['i'], d['j']) for d in sel}
            for key in [k for k in active if k not in keys]:
                if keep_open and active[key]['state'] != 0:
                    continue
                if active[key]['state'] != 0:
                    cnt['drop_reform'] += 1
                del active[key]
            for d in sel:
                key = (d['i'], d['j'])
                if key in active:
                    active[key].update({k: v for k, v in d.items() if k not in ('i', 'j')})
                else:
                    active[key] = dict(d, state=0, held=0, lock=False)
        for (i, j), st in active.items():
            if not (np.isfinite(logC[p, i]) and np.isfinite(logC[p, j])):
                if st['state'] != 0:
                    cnt['dead'] += 1
                st.update(state=0, held=0, lock=True)
                continue
            z = zscore(p, st, i, j)
            act_days += 1
            zs.append(z)
            beyond += abs(z) >= E
            if abs(z) <= RE:
                st['lock'] = False
            if st['state'] != 0:
                st['held'] += 1
                if mean_exit(z, st) or abs(z) >= stop or st['held'] >= TIME:
                    if abs(z) >= stop:
                        cnt['exit_stop'] += 1
                    elif st['held'] >= TIME:
                        cnt['exit_time'] += 1
                    else:
                        cnt['exit_mean'] += 1
                    held_len.append(st['held'])
                    st['lock'] = abs(z) >= stop or st['held'] >= TIME
                    st.update(state=0, held=0)
                continue
            if st['lock']:
                continue
            if z <= -E:
                st.update(state=1, held=0); cnt['entries'] += 1
            elif z >= E:
                st.update(state=-1, held=0); cnt['entries'] += 1
        for (i, j), st in active.items():
            if st['state']:
                if mode == 'V36':
                    s_, b = st['state'], st['beta']
                    W[p, i] += s_ / (K * (1 + b)); W[p, j] -= s_ * b / (K * (1 + b))
                else:
                    h = st['state'] / (2 * K); W[p, i] += h; W[p, j] -= h
    zs = np.asarray(zs)
    return W, dict(cnt, act_pair_days=act_days, beyond_E_share=beyond / max(act_days, 1), z_sd=float(zs.std()),
                   z_mean=float(zs.mean()), mean_hold=float(np.mean(held_len)) if held_len else 0.0,
                   avg_active_pairs=act_days / (T - ctx['p0'])), W


def part5_pairs():
    fr = V36.load_panel()
    for mode, mod in (('V36', V36), ('V40', V40)):
        ctx = V36.make_ctx(fr)
        cfg = V36.CFG['C0_centre']
        W, st, _ = instr(ctx, cfg, mode)
        ref = mod.build_weights(ctx, cfg)
        assert np.array_equal(W, ref), mode
        s0 = ctx['p0']
        gross = np.abs(W[s0:]).sum(1)
        out(f'T5 {mode} C0 instrumented == original build_weights: True')
        out(f'T5 {mode} C0 gross mean {gross.mean():.4f} avg open pairs {st["avg_active_pairs"]:.2f} entries {st["entries"]} '
            f'exits mean/stop/time {st["exit_mean"]}/{st["exit_stop"]}/{st["exit_time"]} drop@reform {st["drop_reform"]} dead {st["dead"]} '
            f'mean hold {st["mean_hold"]:.1f}d')
        out(f'T5 {mode} C0 active pair-days {st["act_pair_days"]} share |z|>=E {st["beyond_E_share"]:.4f} z sd {st["z_sd"]:.3f} z mean {st["z_mean"]:.3f}')
        ctx2 = V36.make_ctx(fr)
        _, st2, W2 = instr(ctx2, cfg, mode, keep_open=True)
        out(f'T5 {mode} C0 counterfactual keep open positions at reformation: gross mean {np.abs(W2[s0:]).sum(1).mean():.4f}')


def btc_corr(raw, h, cn, lag, fee_both):
    fee = V39.COSTS[cn][0]
    C_, O_ = raw['C']['BTCUSDT'], raw['O']['BTCUSDT']
    a, b = V39.HALVES[h]
    m = (C_.index >= a) & (C_.index <= b)
    c = C_[m].ffill().to_numpy(float); o = O_[m].ffill().to_numpy(float)
    e = lag - 1
    nav = np.ones(len(c))
    k = (1 - fee) / (1 + fee) if fee_both else (1 - fee)
    nav[e:] = (c[e:] / o[e]) * k
    return pd.Series(nav / np.r_[1.0, nav[:-1]] - 1, index=C_.index[m])


def part6_ensemble():
    raw25 = pickle.load(open(V39.P25, 'rb'))
    raw_c = pickle.load(open(V39.P26C, 'rb'))
    s1, _ = V39.sleeve_s1(raw25)
    s2, _ = V39.sleeve_s2(raw25)
    s3, _, _ = V39.sleeve_s3(raw25, raw_c)
    import V25_A as V25
    import ROT_orderlevel as RO
    A, _ = V25.load_arrays()
    s4 = {}
    for cn, (fee, _, _) in V39.COSTS.items():
        for ln, lag in V39.LAGS.items():
            s4[(cn, ln)] = pd.Series(V25.evaluate(A, 8, 3, fee, lag, RO)['r'], index=A['dates'])
    btc_r = raw25['C']['BTCUSDT'].pct_change()
    btc_r.index = pd.to_datetime(btc_r.index)
    for name, sl in (('S1', s1), ('S2', s2), ('S3', s3), ('S4', s4)):
        ser = sl[('10bp', 'base')]
        ser.index = pd.to_datetime(ser.index)
        cors = {k: round(float(ser.corr(btc_r.shift(k).reindex(ser.index))), 3) for k in (-1, 0, 1)}
        out(f'T6 {name} corr with BTC return at shift -1/0/+1: {cors}')
    stored = {(c['cost'], c['lag'], c['half']): c for c in
              __import__('json').loads((TD / 'cache/v39_train/results.json').read_text())['cells']}
    fee_flags = {False: [], True: []}
    for fee_both in (False, True):
        ok_all = {}
        for cn in V39.COSTS:
            for ln, lag in V39.LAGS.items():
                for h in V39.HALVES:
                    master = V39.half(s1[(cn, ln)], h).index
                    sl = {'S1': V39.half(s1[(cn, ln)], h), 'S2': V39.half(s2[(cn, ln)], h),
                          'S3': V39.half(s3[(cn, ln)], h), 'S4': V39.half(s4[(cn, ln)], h)}
                    if not fee_both:
                        nan_n = {k: int(v.reindex(master).isna().sum()) for k, v in sl.items()}
                        if any(nan_n.values()):
                            out(f'T6 reindex NaN before fill {cn} {ln} {h}: {nan_n}')
                    sl = {k: v.reindex(master).fillna(0.0) for k, v in sl.items()}
                    btc = btc_corr(raw25, h, cn, lag, fee_both).reindex(master).fillna(0.0)
                    if not fee_both:
                        ref = stored[(cn, ln, h)]['btc_hold_spot']
                        assert abs(V39.cagr(btc) - ref['cagr']) < 1e-9, (cn, ln, h)
                    mx = V39.mixes(sl, btc)
                    for k in mx:
                        ok = V39.cagr(mx[k]) > V39.cagr(btc) and abs(V39.mdd(mx[k])) <= abs(V39.mdd(btc))
                        ok_all[k] = ok_all.get(k, True) and ok
                    if fee_both:
                        out(f'T6 BTC {cn} {ln} {h}: spot CAGR stored-method {stored[(cn, ln, h)]["btc_hold_spot"]["cagr"]:.4f}'
                            f' -> entry+exit fee {V39.cagr(btc):.4f}')
        out(f'T6 all-cells pass with {"entry+exit" if fee_both else "exit-only (V39 as run)"} BTC benchmark: {ok_all}')


if __name__ == '__main__':
    part1_unit()
    part2_funding_panel()
    part3_v38_truncation()
    part4_v38_risk()
    part5_pairs()
    part6_ensemble()
    out('V43_AUDIT_DONE')
