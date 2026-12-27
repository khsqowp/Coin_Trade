"""V59 runner: BTC quarterly delivery cash-and-carry overlay (prereg docs/research/V59_PREREG_quarterly_basis.md + amendment 1).
Window 2021-03-26 08:00 UTC .. 2023-09-29 08:00 UTC, 10 full cycles. TRAIN only (files <= 2023-10, bars < 2023-11-01)."""
import bisect, csv, io, json, os, sys, zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

TD = Path(os.environ['TRADING_DATA_DIR'])
DL = TD / 'external/crypto/binance_v59_1h'
OUTD = TD / 'research/V59'
DAY = 86_400_000
HR = 3_600_000
MMR, LIQ_FEE = 0.005, 0.005
SPOT_BP, FUT_BP = 0.0012, 0.0007   # fee + slippage per side
L_PRIMARY, L_SENS = 2.0, 3.0
CONTRACTS = ['210625', '210924', '211231', '220325', '220624', '220930', '221230', '230331', '230630', '230929']
EXP_STR = ['2021-06-25', '2021-09-24', '2021-12-31', '2022-03-25', '2022-06-24', '2022-09-30',
           '2022-12-30', '2023-03-31', '2023-06-30', '2023-09-29']
START_STR, END_STR = '2021-03-26', '2023-09-29'
TRAIN_CUT_MS = None


def ts(s):
    s = s if len(s) > 10 else s + ' 08:00'
    return int(datetime.strptime(s, '%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc).timestamp() * 1000)


EXP_TS = [ts(e) for e in EXP_STR]
EXP_SET = set(EXP_TS)
START, END = ts(START_STR), ts(END_STR)
TRAIN_CUT_MS = ts('2023-11-01 00:00')


def months_between(a, b):
    out, y, m = [], a[0], a[1]
    while (y, m) <= b:
        out.append(f'{y}-{m:02d}')
        y, m = (y + (m // 12), m % 12 + 1)
    return out


def ym(ms):
    d = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
    return d.year, d.month


def read_months(base, sym, months):
    d = {}
    for m in months:
        assert m <= '2023-10', m  # TRAIN file-name filter before opening
        p = base / sym / f'{sym}-1h-{m}.zip'
        with zipfile.ZipFile(p) as z:
            raw = z.read(z.namelist()[0]).decode('utf-8')
        for row in csv.reader(io.StringIO(raw)):
            if not row or not row[0].isdigit():
                continue
            t = int(row[0])
            if t >= TRAIN_CUT_MS:
                continue
            d[t] = (float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[7]))
    return d


def cycle_months(k):
    prev = START if k == 0 else EXP_TS[k - 1]
    return months_between(ym(prev), ym(EXP_TS[k]))


def load():
    spot = read_months(DL / 'spot', 'BTCUSDT', months_between((2019, 8), (2023, 10)))
    fut = [read_months(DL / 'um', f'BTCUSDT_{c}', cycle_months(k)) for k, c in enumerate(CONTRACTS)]
    return spot, fut


def qa(spot, fut):
    rep = {}
    grid = range(START, END + HR, HR)
    miss_spot = sum(1 for t in grid if t not in spot)
    rep["spot_missing_hours_in_window_filled_flat"] = miss_spot
    per = []
    for k, c in enumerate(CONTRACTS):
        lo = START if k == 0 else EXP_TS[k - 1]
        g = [t for t in range(lo, EXP_TS[k], HR)]
        miss = sum(1 for t in g if t not in fut[k])
        basis = [fut[k][t][0] / spot[t][0] - 1 for t in g if t in fut[k] and t in spot]
        per.append({'contract': c, 'expected_hours': len(g), 'missing': miss,
                    'basis_min': min(basis), 'basis_max': max(basis)})
    rep['contracts'] = per
    assert all(p['missing'] == 0 for p in per), 'QA failed: missing bars'
    return rep


def day_of(t):
    return t - t % DAY


def regime_map(spot):
    first = day_of(min(spot))
    dc = {}
    for d in range(first, day_of(END) + DAY, DAY):
        if d + 23 * HR in spot:
            dc[d] = spot[d + 23 * HR][3]
    reg = {}
    days = sorted(dc)
    for i in range(200, len(days)):
        d_prev = days[i - 1]
        if d_prev - days[i - 200] != 199 * DAY:
            continue
        sma = sum(dc[days[j]] for j in range(i - 200, i)) / 200
        reg[days[i]] = 'U' if dc[d_prev] > sma else 'D'
    return reg


def simulate(spot, fut, reg, mode, L, cm, liq=True, costs=True):
    fs = SPOT_BP * cm if costs else 0.0
    ff = FUT_BP * cm if costs else 0.0
    lf = LIQ_FEE * cm if costs else 0.0
    S0 = spot[START][0]
    q = (1 - fs) / S0
    cash, M, u, F0 = 0.0, 0.0, 0.0, 0.0
    hedged, off = False, False
    vals, caps, ev = [], [], defaultdict(int)
    liq_log = []
    trace = []
    mincash, rec = 0.0, []
    open_rec = None
    t = START
    while t <= END:
        So = spot[t][0]
        Sc = spot[t][3]
        k = min(bisect.bisect_right(EXP_TS, t), len(CONTRACTS) - 1)
        if hedged and t in EXP_SET:
            pnl = -u * (So - F0)
            cash += M + pnl
            M, u, hedged = 0.0, 0.0, False
            ev['settle'] += 1
            if open_rec is not None:
                v_after = q * So + cash
                rec.append(v_after - (open_rec[0] + open_rec[1] * (open_rec[2] - open_rec[3])))
                open_rec = None
        if t in EXP_SET:
            off = False
        if t < END:
            R = reg.get(day_of(t), 'D') if mode == 'overlay' else 'D'
            want = (R == 'D' and not off) if mode == 'overlay' else (not off)
            if want and not hedged:
                Fo = fut[k][t][0]
                V = q * So + cash
                u_new = V * (1 - 2 * (fs + ff * L)) / (So + Fo / L)
                trade = u_new - q
                if trade < 0:
                    cash += -trade * So * (1 - fs)
                else:
                    cash -= trade * So * (1 + fs)
                q, u, F0 = u_new, u_new, Fo
                M = u * F0 / L
                cash -= M + ff * u * F0
                hedged = True
                ev["open"] += 1
                trace.append(("open", t, round(So), round(Fo), round(Fo/So-1, 4), round(u_new*So,3), R))
                if costs or True:
                    open_rec = (V, u, F0, So)
                    prior = [fut[k][x][4] for x in range(t - 168 * HR, t, HR) if x in fut[k]]
                    if len(prior) >= 24:
                        med = float(np.median(prior))
                        caps.append({'t': t, 'Nf': u * F0, 'med_qv': med,
                                     'cap_V_at_1pct': 0.01 * med * (So + F0 / L) / F0})
            elif hedged and not want:
                Fo = fut[k][t][0]
                pnl = -u * (Fo - F0)
                cash += M + pnl - ff * u * Fo
                M, u, hedged = 0.0, 0.0, False
                ev["close"] += 1
                trace.append(("close", t, round(spot[t][0]), round(Fo), round(pnl,3), round(cash,3)))
            if (not hedged) and mode == 'overlay' and R == 'U' and t < END:
                V = q * So + cash
                q_full = V * (1 - fs) / So
                buy = q_full - q
                if buy > 0:
                    cash -= buy * So * (1 + fs)
                    q = q_full
                    ev['rebuy_full'] += 1
            if hedged and liq:
                Hh = fut[k][t][1]
                eq_low = M - u * (Hh - F0)
                if eq_low < MMR * u * Hh:
                    P = F0 * (1 + 1 / L - MMR)
                    pnl = -u * (P - F0)
                    cash += M + pnl - lf * u * P
                    M, u, hedged, off = 0.0, 0.0, False, True
                    ev["liq"] += 1
                    liq_log.append((t, k, round(F0, 1), round(So, 1), round(Hh, 1), round(u, 6)))
        Vt = q * Sc + cash
        if hedged:
            Vt += M - u * (fut[k][t][3] - F0)
        if t == END:
            Vt -= fs * q * Sc
        mincash = min(mincash, cash)
        vals.append((t, Vt))
        t += HR
    return {'vals': vals, 'caps': caps, 'ev': dict(ev), 'min_cash': mincash, 'check_resid': rec, 'liq_log': liq_log, 'trace': trace}


def bh(spot, cm):
    fs = SPOT_BP * cm
    q = (1 - fs) / spot[START][0]
    vals = [(t, q * spot[t][3] - (fs * q * spot[t][3] if t == END else 0.0)) for t in range(START, END + HR, HR)]
    return {'vals': vals, 'caps': [], 'ev': {}, 'min_cash': 0.0, 'check_resid': []}


def metrics(res):
    arr = np.array(res['vals'], dtype=float)
    tt, v = arr[:, 0].astype(np.int64), arr[:, 1]
    years = (END - START) / (365.25 * DAY)
    cagr = float(v[-1] ** (1 / years) - 1)
    mdd = float((v / np.maximum.accumulate(v) - 1).min())
    idx = np.where((tt % DAY == 23 * HR) | (tt == END))[0]
    idx = np.concatenate([[0], idx[idx > 0]])
    dv = v[idx]
    r = dv[1:] / dv[:-1] - 1
    sharpe = float(r.mean() / r.std(ddof=1) * np.sqrt(365))
    sub = {}
    for name, a, b in [('2021-03..2022-03', '2021-03-26', '2022-03-26'),
                       ('2022-03..2023-03', '2022-03-26', '2023-03-26'),
                       ('2023-03..2023-09', '2023-03-26', '2023-09-29')]:
        ia = int(np.searchsorted(tt, ts(a))); ib = int(np.searchsorted(tt, ts(b)))
        sub[name] = float(v[ib] / v[ia] - 1)
    return {'cagr': cagr, 'mdd': mdd, 'sharpe': sharpe, 'calmar': cagr / abs(mdd),
            'final': float(v[-1]), 'subperiod_ret': sub, 'daily_ret': r.tolist(),
            'daily_idx_n': int(len(r))}


def boot(ro, rb, B=5000, block=30, seed=59):
    rng = np.random.default_rng(seed)
    n = len(ro)
    diffs = np.empty(B)
    for b in range(B):
        idx = np.empty(n, dtype=np.int64)
        idx[0] = rng.integers(n)
        restart = rng.random(n) < 1 / block
        new = rng.integers(n, size=n)
        for i in range(1, n):
            idx[i] = new[i] if restart[i] else (idx[i - 1] + 1) % n
        co = np.prod(1 + ro[idx]) ** (365.25 / n) - 1
        cb = np.prod(1 + rb[idx]) ** (365.25 / n) - 1
        diffs[b] = co - cb
    return {'q05': float(np.quantile(diffs, 0.05)), 'q50': float(np.quantile(diffs, 0.5)),
            'p_gt0': float((diffs > 0).mean())}


def strip(m):
    return {k: v for k, v in m.items() if k != 'daily_ret'}


def main():
    OUTD.mkdir(parents=True, exist_ok=True)
    spot, fut = load()
    grid = range(START, END + HR, HR)
    filled = 0
    for t in grid:
        if t not in spot:
            spot[t] = (spot[t - HR][3],) * 4 + (0.0,)
            filled += 1
    print("spot gap hours filled flat (close carried):", filled)
    qa_rep = qa(spot, fut)
    qa_rep["spot_gap_hours_filled"] = filled
    reg = regime_map(spot)
    nD = sum(1 for d in reg if START <= d <= END and reg[d] == 'D')
    nU = sum(1 for d in reg if START <= d <= END and reg[d] == 'U')
    print(f'regime days in window: D={nD} U={nU}')

    # self-check: no-cost, no-liquidation carry identity (basis locked at entry)
    chk = simulate(spot, fut, reg, 'carry', L_PRIMARY, 0, liq=False, costs=False)
    resid = max(abs(x) for x in chk['check_resid'])
    assert len(chk['check_resid']) == len(CONTRACTS) - 1 + 1 and resid < 1e-6, (len(chk['check_resid']), resid)
    print(f'self-check locked-basis identity: cycles={len(chk["check_resid"])} max_resid={resid:.2e}')

    runs = {}
    runs['BH_base'] = bh(spot, 1)
    runs['BH_stress'] = bh(spot, 2)
    for L in (L_PRIMARY, L_SENS):
        tag = f'L{int(L)}'
        for cm, cname in ((1, 'base'), (2, 'stress')):
            runs[f'overlay_{tag}_{cname}'] = simulate(spot, fut, reg, 'overlay', L, cm)
            runs[f'carry_{tag}_{cname}'] = simulate(spot, fut, reg, 'carry', L, cm)
    runs["carry_L2_gross"] = simulate(spot, fut, reg, "carry", L_PRIMARY, 0, liq=False, costs=False)
    runs["overlay_L2_gross"] = simulate(spot, fut, reg, "overlay", L_PRIMARY, 0, liq=False, costs=False)
    met = {}
    for name, res in runs.items():
        m = metrics(res)
        met[name] = {**strip(m), 'events': res['ev'], 'min_cash': res['min_cash']}
        if res['caps']:
            met[name]['cap_min_capital_usd_at_1pct'] = min(c['cap_V_at_1pct'] for c in res['caps'])
            met[name]['cap_median_capital_usd_at_1pct'] = float(np.median([c['cap_V_at_1pct'] for c in res['caps']]))
            met[name]['n_opens'] = len(res['caps'])
            met[name]['cap_max_participation_pct'] = max(c['Nf'] / c['med_qv'] for c in res['caps']) * 100
    bo = metrics(runs['overlay_L2_base'])
    bb = metrics(runs['BH_base'])
    bs = metrics(runs['overlay_L2_stress'])
    bhs = metrics(runs['BH_stress'])
    ro, rb = np.array(bo['daily_ret']), np.array(bb['daily_ret'])
    bt = boot(ro, rb)
    criteria = {
        'C1_cagr_gt_bh': met['overlay_L2_base']['cagr'] > met['BH_base']['cagr'],
        'C2_mdd_smaller_than_bh': met['overlay_L2_base']['mdd'] > met['BH_base']['mdd'],
        'C3_boot_q05_gt0': bt['q05'] > 0,
        'C4_stress_cagr_gt_bh_stress': met['overlay_L2_stress']['cagr'] > met['BH_stress']['cagr'],
    }
    verdict = 'PASS' if all(criteria.values()) else 'FAIL'
    out = {'qa': qa_rep, 'regime_days': {'D': nD, 'U': nU}, 'selfcheck_max_resid': resid,
           'runs': met, 'boot_overlay_minus_bh_L2_base': bt, 'criteria': criteria, 'verdict': verdict,
           'stress_bh_cagr': met['BH_stress']['cagr'], 'stress_overlay_cagr': met['overlay_L2_stress']['cagr']}
    (OUTD / 'V59_results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
    for name, m in met.items():
        print(f"{name:20s} cagr={m['cagr']*100:7.2f}% mdd={m['mdd']*100:7.2f}% sharpe={m['sharpe']:.2f} "
              f"final={m['final']:.3f} ev={m['events']} minCash={m['min_cash']:.4f}")
    print('criteria', criteria, 'boot', bt, 'VERDICT', verdict)
    print('wrote', OUTD / 'V59_results.json')


if __name__ == '__main__':
    main()
