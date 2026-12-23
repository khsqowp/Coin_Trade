"""V53: adversarial attack on V46 basis|2d|neutral (TRAIN only). Prereg: docs/research/V53_PREREG_basis_attack.md.
Cut: rows on or after 2023-11-06 are dropped on load; no archive month after 2023-11 is opened."""
import csv, io, json, math, os, re, sys, zipfile
from pathlib import Path
import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path[:0] = [str(HARNESS), str(REPO)]
import CR2_factors as CF
import ROT_orderlevel as RO
import V33_funding2d as V33
import V41_cr2_pit as V41
import V46_basis as V46
import V42_taker as V42

TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v53_train'
CUT = pd.Timestamp('2023-11-05')  # last allowed day; rows >= 2023-11-06 are dropped
V46.END = CUT
V46_JSON = TD / 'cache/v46_train/results.json'
BONF_P = 0.05 / 60
ONE_DAY = 86400000
viol = {'rows': 0, 'non_midnight': 0, 'dropped_after_cut': 0}


def read_close_checked(path):
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith('.csv')][0]
        text = z.read(name).decode('utf-8', 'replace')
    out = {}
    for line in csv.reader(io.StringIO(text)):
        if not line or not line[0].strip().isdigit():
            continue
        t = int(line[0])
        if t > 10 ** 14:
            t //= 1000
        viol['rows'] += 1
        if t % ONE_DAY:
            viol['non_midnight'] += 1
        day = pd.Timestamp(t, unit='ms').normalize()
        if day > CUT:
            viol['dropped_after_cut'] += 1
            continue
        out[day] = float(line[4])
    return out


V46.read_close = read_close_checked  # same parser as V46, adds the midnight check and the cut


def net(r):
    return float(np.prod(1 + r) - 1)


def pval(r):
    sd = float(r.std(ddof=1))
    t = float(r.mean() / (sd / math.sqrt(len(r)))) if sd > 0 else 0.0
    return 0.5 * math.erfc(t / math.sqrt(2))


def main():
    assert V33.TOP == 45, V33.TOP
    frames, v26, maxes = V33.load()  # asserts panel max == 2023-11-05
    O, C, Q, F, FO = (frames[k] for k in ('O', 'C', 'Q', 'F', 'FO'))
    dates = C.index
    T = len(dates)
    s0 = int(dates.get_loc(V33.START))
    bcol = list(C.columns).index(V33.BTC)
    assert dates.max() <= CUT and Q.index.max() <= CUT and F.index.max() <= CUT
    spot_s, n_spot = V46.load_spot(set(C.columns))
    prem_s, n_prem = V46.load_premium(set(C.columns))
    spot = V46.align(spot_s, dates, C.columns)
    prem = V46.align(prem_s, dates, C.columns)
    assert spot.index.max() <= CUT and prem.index.max() <= CUT
    assert viol['non_midnight'] == 0, viol
    excl = {c for c in C.columns if RO.why_excluded(c) is not None}
    member = V33.pit_members(Q, excl)
    avail = V41.availability(C, Q, member)
    raw, beta_df = V46.raw_inputs(C, Q, spot, prem)
    beta = beta_df.to_numpy(float)
    W = V41.weights_for(raw, beta_df, avail)
    Ov, Cv = O.to_numpy(float), C.to_numpy(float)
    Fv = F.where(FO > 0).where(C.notna()).to_numpy(float)
    Cf = C.ffill().to_numpy(float)
    rd = pd.DatetimeIndex(dates[s0 + 1:])
    h1m = (rd >= V33.H1[0]) & (rd <= V33.H1[1])
    h2m = (rd >= V33.H2[0]) & (rd <= V33.H2[1])

    def sim(Wm, lag, fee, sig, delist=0.0):
        n = T - s0 - 1
        N = Cv.shape[1]
        exec_map = {t + lag: t for t in sig if t + lag <= T - 1}
        units = np.zeros(N); nav = 1.0
        rets = np.zeros(n); price = np.zeros((n, N)); fund = np.zeros((n, N)); sign = np.zeros((n, N))
        cost = np.zeros(n); dl = np.zeros(n)
        forced = 0
        for d in range(s0 + 1, T):
            i = d - s0 - 1
            prev = np.nan_to_num(Cf[d - 1]); op = Ov[d]
            opx = np.where(np.isfinite(op) & (op > 0), op, prev)
            gap = units * (opx - prev)
            start = nav + float(gap.sum())
            price[i] += gap
            dead = (units != 0) & ~np.isfinite(Cv[d])
            if dead.any():
                c = fee * float(np.sum(np.abs(units[dead]) * opx[dead]))
                start -= c; cost[i] += c
                if delist > 0:
                    L = delist * float(np.sum(np.abs(units[dead]) * prev[dead]))
                    start -= L; dl[i] += L
                forced += int(dead.sum())
                units = np.where(dead, 0.0, units)
            if d in exec_map:
                tgt = Wm[exec_map[d]]
                tradable = np.isfinite(op) & (op > 0)
                desired = np.where(tradable, tgt * start / opx, units)
                diff = desired - units
                c = fee * float(np.sum(np.abs(diff) * opx))
                start -= c; cost[i] += c
                units = desired
            clos = np.where(np.isfinite(Cv[d]), Cv[d], opx)
            intr = units * (clos - opx)
            price[i] += intr
            fd = np.where(np.isfinite(Fv[d]), Fv[d], 0.0)
            fu = -units * opx * fd
            fund[i] = fu
            sign[i] = np.sign(units)
            end = start + float(intr.sum()) + float(fu.sum())
            if d == T - 1:
                c = fee * float(np.sum(np.abs(units) * clos))
                end -= c; cost[i] += c; units = np.zeros(N)
            rets[i] = end / nav - 1
            nav = end
        nav_prev = np.r_[1.0, np.cumprod(1 + rets)[:-1]]
        return {'rets': rets, 'price': price, 'fund': fund, 'sign': sign, 'cost': cost, 'delist': dl,
                'nav_prev': nav_prev, 'forced': forced}

    def full(res):
        r = res['rets']
        return {'full': V33.stats(r), 'H1': V33.stats(r[h1m]), 'H2': V33.stats(r[h2m]),
                'p_one_sided': pval(r), 'BONF_pass': bool(r.mean() > 0 and pval(r) < BONF_P),
                'forced_exits': res['forced']}

    def weights_from(val, ctrls, av):
        out = {}
        score = CF.residual(val.where(av), tuple(c.where(av) for c in ctrls))
        for m in V41.MODES:
            out[m] = CF.portfolio(score, beta, av.to_numpy(bool), m)
        return out

    sig0 = list(range(s0, T - 1, 2))
    Wb = W[('basis', 'neutral')]
    # --- reproduction against V46 (must match before any attack is trusted) ---
    base = sim(Wb, 1, 0.0006, sig0)
    v46 = json.loads(V46_JSON.read_text())
    cell = [c for c in v46['cells'] if c['factor'] == 'basis' and c['schedule'] == '2d' and c['mode'] == 'neutral'][0]
    repro = {}
    for s, (fee, lag) in V41.SCEN.items():
        r_new = sim(Wb, lag, fee, sig0)['rets']
        repro[s] = {'v53': net(r_new), 'v46': cell['scenarios'][s]['full']['net']}
        assert abs(repro[s]['v53'] - repro[s]['v46']) < 1e-9, (s, repro[s])
    ref = V33.simulate(Ov, Cv, Fv, Cf, Wb, s0, 1, 0.0006, sig0)[0]
    assert np.allclose(ref, base['rets'], atol=1e-12, rtol=0), 'sim differs from V33.simulate'
    print('REPRO OK', repro, flush=True)

    res = {'cut': '2023-11-05 (rows >= 2023-11-06 dropped)', 'reproduction': repro, 'loader_check': viol,
           'panel_max_dates': maxes, 'spot_files_loaded': n_spot, 'premium_files_ok': n_prem}
    base_full = full(base)
    res['base_2d_neutral'] = base_full
    assert base_full['forced_exits'] == cell['scenarios']['base']['exec']['forced_exits']

    # ---- T1 alignment: truncation check + shifted-spot control (informational) ----
    trunc = V46.truncation_check(C, Q, spot, prem, raw, beta_df, avail, member, W, excl)
    spot_lag = spot.shift(1)
    raw_lag = {'basis': (-((C / spot_lag) - 1).rolling(7).median(), raw['basis'][1])}
    W_lag = weights_from(raw_lag['basis'][0], raw_lag['basis'][1], avail)
    ctrl_lag = full(sim(W_lag['neutral'], 1, 0.0006, sig0))
    res['T1_alignment'] = {'midnight_violations': viol['non_midnight'], 'truncation': trunc,
                           'control_spot_lagged_1d': ctrl_lag,
                           'broken': bool(viol['non_midnight'] > 0 or not trunc['pass'])}

    # ---- T2 symbol rule (past data only) ----
    ratio = C / spot
    bmed = (ratio - 1).rolling(30, min_periods=30).median()
    rmed = ratio.rolling(30, min_periods=30).median()
    near = ((rmed / 1000 - 1).abs() < 0.03) | ((rmed / 0.001 - 1).abs() < 0.03)
    flag = (bmed.abs() > 0.10) | near
    flag = flag.fillna(False).astype(bool)
    bad_pairs = int((flag & avail).to_numpy().sum())
    flagged_syms = sorted(c for c in C.columns if (flag[c] & avail[c]).any())
    avail_r = avail & ~flag
    W_r = weights_from(raw['basis'][0].where(~flag), raw['basis'][1], avail_r)
    rule = full(sim(W_r['neutral'], 1, 0.0006, sig0))
    res['T2_symbol_rule'] = {'excluded_symbol_days': bad_pairs, 'flagged_symbols': flagged_syms,
                             'result': rule,
                             'broken': bool(rule['H2']['net'] <= 0 or not rule['BONF_pass'])}

    # ---- T3 offsets and execution lag ----
    t3 = {}
    for off in (0, 1):
        sig = list(range(s0 + off, T - 1, 2))
        for lag in (1, 2):
            t3[f'off{off}_lag{lag}'] = full(sim(Wb, lag, 0.0006, sig))
    res['T3_offsets_lags'] = t3
    res['T3_broken'] = bool(any(v['full']['net'] <= 0 or v['H2']['net'] <= 0 for v in t3.values()))

    # ---- T4 concentration, legs, price vs funding ----
    nav_prev = base['nav_prev']
    tot = base['price'] + base['fund']
    per_name = (tot / nav_prev[:, None]).sum(0)
    top3 = np.argsort(-per_name)[:3]
    r3 = base['rets'] - (tot[:, top3] / nav_prev[:, None]).sum(1)
    r10 = base['rets'].copy()
    r10[np.argsort(r10)[-10:]] = 0.0
    price_ret = (base['price'].sum(1) - base['cost'] - base['delist']) / nav_prev
    fund_ret = base['fund'].sum(1) / nav_prev
    long_ret = (tot * (base['sign'] > 0)).sum(1) / nav_prev
    short_ret = (tot * (base['sign'] < 0)).sum(1) / nav_prev
    cost_sum = float(base['cost'].sum())
    t4 = {'drop_top3_names_net': net(r3), 'drop_top3_names': [str(C.columns[i]) for i in top3],
          'drop_best10_days_net': net(r10),
          'price_only_net(ex_funding)': net(price_ret), 'funding_only_net': net(fund_ret),
          'long_leg_sum': float(long_ret.sum()), 'short_leg_sum': float(short_ret.sum()),
          'funding_sum': float(fund_ret.sum()), 'price_sum': float(price_ret.sum()), 'cost_sum': cost_sum}
    t4['broken'] = bool(t4['drop_top3_names_net'] <= 0 or t4['drop_best10_days_net'] <= 0
                        or t4['price_only_net(ex_funding)'] <= 0)
    t4['short_leg_nonpositive_flag'] = bool(t4['short_leg_sum'] <= 0)
    res['T4_concentration'] = t4

    # ---- T5 costs, liquidity floor, top 30 ----
    t5 = {}
    t5['fee12_lag1'] = full(sim(Wb, 1, 0.0012, sig0))
    t5['fee20_lag1'] = full(sim(Wb, 1, 0.0020, sig0))
    floor = Q.rolling(30, min_periods=30).median() >= 1e7
    W_floor = weights_from(raw['basis'][0], raw['basis'][1], avail & floor)
    t5['floor10m_fee6'] = full(sim(W_floor['neutral'], 1, 0.0006, sig0))
    t5['floor10m_fee12'] = full(sim(W_floor['neutral'], 1, 0.0012, sig0))
    V33.TOP = 30
    try:
        member30 = V33.pit_members(Q, excl)
    finally:
        V33.TOP = 45
    avail30 = V41.availability(C, Q, member30)
    W30 = weights_from(raw['basis'][0], raw['basis'][1], avail30)
    t5['top30_fee6'] = full(sim(W30['neutral'], 1, 0.0006, sig0))
    t5['top30_fee12'] = full(sim(W30['neutral'], 1, 0.0012, sig0))
    res['T5_costs_liquidity'] = t5
    res['T5_broken'] = bool(t5['fee20_lag1']['full']['net'] <= 0
                            or any(t5[k]['H2']['net'] <= 0 for k in ('floor10m_fee6', 'top30_fee6')))

    # ---- T6 carry vs V42 taker share ----
    arch = V42.V
    keep = set(C.columns)
    per = {}
    for f in sorted((V42.ARCH).iterdir()):
        m = re.match(r'^(.+?)-1d-(\d{4})-(\d{2})\.zip$', f.name)
        if not m or m.group(1) not in keep or (int(m.group(2)), int(m.group(3))) > (2023, 11):
            continue
        d = arch.read_zip(f, [0, 1, 4, 7, 10], ['ts', 'open', 'close', 'qv', 'tbqv'])
        per.setdefault(m.group(1), []).append(d)
    tk = {}
    for sym, lst in per.items():
        d = pd.concat(lst)
        d = d[~d.index.duplicated(keep='last')].sort_index()
        d = d[d.index <= CUT]
        tk[sym] = d
    assert max(d.index.max() for d in tk.values()) <= CUT
    TB = pd.DataFrame({s: d['tbqv'] for s, d in tk.items()}).reindex(dates)[C.columns]
    QV = pd.DataFrame({s: d['qv'] for s, d in tk.items()}).reindex(dates)[C.columns]
    S = (TB / QV).where(QV > 0)
    taker7 = S.rolling(7, min_periods=7).mean()
    fund7 = -(pd.DataFrame(Fv, index=dates, columns=C.columns)).rolling(7, min_periods=7).mean()
    basis_score = raw['basis'][0].where(avail)
    m_eval = (dates >= V33.START)

    def rowcorr(a, b):
        ra = a.where(avail).rank(axis=1); rb = b.where(avail).rank(axis=1)
        return ra.corrwith(rb, axis=1)[m_eval]
    rho_t = rowcorr(basis_score, taker7)
    rho_f = rowcorr(basis_score, fund7)
    vol, liq = raw['basis'][1]
    resid_score = CF.residual(basis_score, (vol.where(avail), liq.where(avail), fund7.where(avail), taker7.where(avail)))
    Wres = {m: CF.portfolio(resid_score, beta, avail.to_numpy(bool), m) for m in ('neutral',)}
    resid = full(sim(Wres['neutral'], 1, 0.0006, sig0))
    res['T6_taker_carry'] = {'spearman_basis_vs_taker7_median': float(np.nanmedian(rho_t)),
                             'spearman_basis_vs_funding7_median': float(np.nanmedian(rho_f)),
                             'residual_portfolio': resid,
                             'broken': bool((abs(np.nanmedian(rho_t)) > 0.5 or abs(np.nanmedian(rho_f)) > 0.5)
                                            and resid['full']['net'] <= 0)}

    # ---- T7 delisting loss ----
    dl = full(sim(Wb, 1, 0.0006, sig0, delist=0.5))
    res['T7_delisting'] = {'loss_50pct_on_forced_exit': dl, 'forced_exits': base['forced'],
                           'broken': bool(dl['full']['net'] <= 0 or dl['H2']['net'] <= 0)}

    tests = ['T1_alignment', 'T2_symbol_rule', 'T5_broken', 'T3_broken']
    broken = {'T1_alignment': res['T1_alignment']['broken'], 'T2_symbol_rule': res['T2_symbol_rule']['broken'],
              'T3_offsets_lags': res['T3_broken'], 'T4_concentration': t4['broken'],
              'T5_costs_liquidity': res['T5_broken'], 'T6_taker_carry': res['T6_taker_carry']['broken'],
              'T7_delisting': res['T7_delisting']['broken']}
    res['broken_flags'] = broken
    res['verdict'] = 'ATTACKED' if any(broken.values()) else 'SURVIVED_ALL_TESTS_NOT_G'
    res['status'] = 'TRAIN_ONLY_NOT_G'
    assert res['panel_max_dates']['C'] <= '2023-11-05'
    OUT.mkdir(parents=True, exist_ok=True)

    def clean(x):
        if isinstance(x, dict):
            return {str(k): clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        if isinstance(x, (np.floating, float)):
            return float(x) if np.isfinite(x) else None
        if isinstance(x, (np.integer,)):
            return int(x)
        if isinstance(x, (np.bool_,)):
            return bool(x)
        return x
    (OUT / 'results.json').write_text(json.dumps(clean(res), indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    print('WROTE', OUT / 'results.json', 'verdict', res['verdict'], 'broken', broken, flush=True)


if __name__ == '__main__':
    main()
