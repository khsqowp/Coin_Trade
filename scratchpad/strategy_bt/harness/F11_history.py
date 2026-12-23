#!/usr/bin/env python3
"""F11 descriptive history, label SEEN. Prereg docs/research/F11_PREREG_forward_btc_short_alts.md @c02afd5. Run once."""
import ast, glob, json, os, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
CR = TD / 'external/crypto'
UM_ZIP = CR / 'binance_um_klines_1d_all/zip'
DL = CR / 'binance_delisted/data/futures/um/monthly'
FUND_UM = CR / 'binance_um_funding_all/zip'
OUT = TD / 'cache/f11_20261223'
OUT.mkdir(parents=True, exist_ok=True)
UTC = 'UTC'
START, END = pd.Timestamp('2020-04-01', tz=UTC), pd.Timestamp('2026-11-30', tz=UTC)
END_EXCL = pd.Timestamp('2026-12-01', tz=UTC)
PRE = pd.Timestamp('2019-09-01', tz=UTC)
TOP, MIN_BARS, FEE, MMR = 30, 90, 0.001, 0.05
W_LONG, W_SHORT = 1.0, 0.5
DAY_NS = 86_400_000_000_000

# exclusion sets reused from V11 (read-only): exec only the three literal assignments
src = (REPO / 'scratchpad/strategy_bt/harness/V11_pit.py').read_text(encoding='utf-8')
ns = {'set': set}
for node in ast.parse(src).body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in {'EXCL_INDEX', 'EXCL_STABLE_FX', 'EXCL_NONCRYPTO'} for t in node.targets):
        exec(compile(ast.Module([node], []), 'v11_excl', 'exec'), ns)
EXCL = ns['EXCL_INDEX'] | ns['EXCL_STABLE_FX'] | ns['EXCL_NONCRYPTO']


def parse_zip(path):
    with zipfile.ZipFile(path) as z:
        raw = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[0, 1, 2, 3, 4, 5, 7])
    t = pd.to_numeric(raw[0], errors='coerce')
    raw = raw.loc[t.notna()]
    ts = t.loc[t.notna()].astype('int64').to_numpy()
    ts = np.where(ts > 10**14, ts // 1000, ts)
    return pd.DataFrame({'Open': raw[1].astype(float).to_numpy(), 'High': raw[2].astype(float).to_numpy(),
                         'Low': raw[3].astype(float).to_numpy(), 'Close': raw[4].astype(float).to_numpy(),
                         'QV': raw[7].astype(float).to_numpy()},
                        index=pd.to_datetime(ts, unit='ms', utc=True))


# ---- 1. load daily USDT-M bars (listed + delisted), nothing at or after 2026-12-01
files = {}
for root in [UM_ZIP, DL / 'klines']:
    for p in root.rglob('*-1d-*.zip'):
        files.setdefault(p.name.split('-1d-')[0], []).append(p)
bars, dup_dropped = {}, 0
for sym, paths in sorted(files.items()):
    if not sym.endswith('USDT'):
        continue
    df = pd.concat([parse_zip(p) for p in sorted(paths)])
    n0 = len(df)
    df = df[~df.index.duplicated(keep='first')].sort_index()
    dup_dropped += n0 - len(df)
    df = df[(df.index < END_EXCL) & (df.index >= PRE)]
    if len(df):
        bars[sym[:-4]] = df
print('bases loaded', len(bars), 'duplicate rows dropped', dup_dropped, flush=True)

# ---- 2. split each base into instruments: gap > 1 day (ticker reuse / relisting) or power-of-10 scale break
#         (contract multiplier rename). A split closes the old instrument at its last close, never across the break.
seg_frames, gap_events, break_events, hole_fill = {}, [], [], []
for base, df in bars.items():
    c = df['Close'].to_numpy(float)
    n = len(c)
    gdays = np.zeros(n); gdays[1:] = (df.index[1:] - df.index[:-1]) / pd.Timedelta('1D')
    gap = gdays > 14
    brk = np.zeros(n, bool)
    with np.errstate(divide='ignore', invalid='ignore'):
        lr = np.log10(c[1:] / c[:-1])
    k = np.round(lr)
    cond = (np.abs(k) >= 2) & (np.abs(k) <= 6) & (np.abs(lr - k) < 0.015) & np.isfinite(lr) & ~gap[1:]
    brk[1:] = cond
    for i in np.where(gap)[0]:
        gap_events.append((base, str(df.index[i].date())))
    for i in np.where(brk)[0]:
        break_events.append((base, str(df.index[i].date()), float(c[i] / c[i - 1])))
    seg = np.cumsum(gap | brk)
    for s in np.unique(seg):
        part = df[seg == s][['Open', 'High', 'Low', 'Close', 'QV']]
        full = pd.date_range(part.index[0], part.index[-1], freq='D')
        if len(full) > len(part):
            hole_fill.append((base, len(full) - len(part)))
        part = part.reindex(full)
        cl = part['Close'].ffill()
        for col in ['Open', 'High', 'Low']:
            part[col] = part[col].fillna(cl)
        part['Close'] = cl
        part['QV'] = part['QV'].fillna(0.0)
        key = base if s == 0 else f'{base}#{s}'
        seg_frames[key] = part
keys = sorted(seg_frames)
print('instruments', len(keys), 'gap splits', len(gap_events), 'scale breaks', len(break_events), flush=True)

# stablecoin-like instruments not in V11 list: near 1.0 for 95% of bars with tiny daily moves
stable_keys = set()
for k, f in seg_frames.items():
    cl = f['Close']
    if len(cl) >= 90 and ((cl > 0.9) & (cl < 1.1)).mean() > 0.95 and cl.pct_change().std() < 0.01:
        stable_keys.add(k)

dall = pd.date_range(PRE, END, freq='D')
def wide(col):
    return pd.DataFrame({k: seg_frames[k][col].reindex(dall) for k in keys}, index=dall)
OP, HI, LO, CL, QVw = wide('Open'), wide('High'), wide('Low'), wide('Close'), wide('QV')
HAS = CL.notna()
NEUT = os.environ.get('F11_NEUTRALIZE_JUMPS') == '1'  # sensitivity: close held coin on a >3x one-day move, no P&L on that day
JUMP = (np.abs(np.log10(CL / CL.shift(1))) > np.log10(3)).fillna(False).astype(bool)
CNT = HAS.cumsum()
base_of = lambda k: k.split('#')[0]

# ---- 3. funding: daily sum of rates and record count per base
def load_funding(base):
    paths = glob.glob(str(FUND_UM / f'{base}USDT-fundingRate-*.zip')) + \
        glob.glob(str(DL / 'fundingRate' / f'{base}USDT' / f'{base}USDT-fundingRate-*.zip'))
    parts = []
    for z in paths:
        with zipfile.ZipFile(z) as zf:
            raw = pd.read_csv(zf.open(zf.namelist()[0]))
        parts.append(raw[['calc_time', 'last_funding_rate']])
    if not parts:
        return None
    f = pd.concat(parts).drop_duplicates('calc_time')
    ts = pd.to_datetime(f['calc_time'].astype('int64'), unit='ms', utc=True).dt.normalize()
    return f.groupby(ts)['last_funding_rate'].agg(['sum', 'count'])

bases = sorted({base_of(k) for k in keys})
FRS = pd.DataFrame(index=dall, columns=bases, dtype=float)
FRC = pd.DataFrame(index=dall, columns=bases, dtype=float)
n_fund = 0
for b in bases:
    g = load_funding(b)
    if g is not None:
        n_fund += 1
        FRS[b] = g['sum'].reindex(dall); FRC[b] = g['count'].reindex(dall)
print('bases with funding', n_fund, 'of', len(bases), flush=True)

# ---- 4. point-in-time universe at each month open (data up to day before)
def universe(d):
    prev = d - pd.Timedelta('1D')
    med = QVw.loc[d - pd.Timedelta('30D'):prev].median()
    ok = HAS.loc[d] & (CNT.loc[prev] >= MIN_BARS) & med.notna()
    cand = [k for k in med.index[ok.to_numpy()] if k != 'BTC' and base_of(k) not in EXCL and k not in stable_keys]
    s = med[cand].sort_values(ascending=False)
    return list(s.index[:TOP])

# ---- 5. simulation, daily, rebalance at month-open, cross margin, one account
sim_days = [d for d in dall if START <= d <= END]
rebal = set(pd.date_range(START, END, freq='MS'))
held, cash = {}, 1.0
ep, ep_done = {}, []
fees = fund_paid = 0.0
fund_missing = trades = 0
closures, ever_held, dup_pairs = [], set(), []
eq_rows, gross_rows = [], []
liq_worst, liq_shorts_hi, min_margin = [], [], (np.inf, None)

def finish_ep(k):
    if k in ep:
        ep_done.append(ep.pop(k))

for d in sim_days:
    # 1) instrument with no bar today has ended (delisting, data end, gap or scale break): close at its last close
    if NEUT:
        for k in list(held):
            if HAS.at[d, k] and JUMP.at[d, k]:
                p = float(CL.at[d - pd.Timedelta('1D'), k]); q = held.pop(k)
                cash += q * p - FEE * abs(q) * p; fees += FEE * abs(q) * p
                closures.append((k, str(d.date()), p, q)); finish_ep(k)
    for k in list(held):
        if not HAS.at[d, k]:
            p = float(CL.loc[:d - pd.Timedelta('1D'), k].dropna().iloc[-1])
            q = held.pop(k)
            cash += q * p - FEE * abs(q) * p
            fees += FEE * abs(q) * p
            closures.append((k, str(d.date()), p, q))
            finish_ep(k)
    # 2) monthly rebalance at open
    if d in rebal:
        Eo = cash + sum(q * OP.at[d, k] for k, q in held.items())
        picks = universe(d)
        norm = [base_of(k)[4:] if base_of(k).startswith('1000') else base_of(k) for k in picks]
        dup_pairs += [(str(d.date()), n) for n in set(norm) if norm.count(n) > 1]
        tgt = {'BTC': W_LONG * Eo / OP.at[d, 'BTC']}
        for k in picks:
            tgt[k] = -W_SHORT * Eo / len(picks) / OP.at[d, k]
        for k in set(held) | set(tgt):
            dq = tgt.get(k, 0.0) - held.get(k, 0.0)
            if dq:
                p = OP.at[d, k]
                cash -= dq * p
                f = FEE * abs(dq) * p
                cash -= f; fees += f; trades += 1
        for k in list(ep):
            finish_ep(k)
        held = {k: v for k, v in tgt.items() if v}
        for k in picks:
            ever_held.add(k)
            ep[k] = {'key': k, 'month': str(d.date())[:7], 'entry': float(OP.at[d, k]), 'qty': float(tgt[k]),
                     'E': float(Eo), 'maxhigh': float(OP.at[d, k])}
    # 3) funding settled during day d on the open-price notional
    for k, q in held.items():
        b = base_of(k)
        n = FRC.at[d, b]
        if not (n > 0):
            fund_missing += 1
            continue
        pay = q * OP.at[d, k] * FRS.at[d, b]
        cash -= pay; fund_paid += pay
    # 4) cross-margin maintenance check on the day's extremes
    adv_lo, mm_lo, adv_hi, mm_hi = cash, 0.0, cash, 0.0
    for k, q in held.items():
        if q > 0:
            pl, pc = q * LO.at[d, k], q * CL.at[d, k]
            adv_lo += pl; mm_lo += MMR * abs(pl)
            adv_hi += pc; mm_hi += MMR * abs(pc)
        else:
            ph = q * HI.at[d, k]
            adv_lo += ph; mm_lo += MMR * abs(ph)
            adv_hi += ph; mm_hi += MMR * abs(ph)
    if mm_lo > 0 and adv_lo / mm_lo < min_margin[0]:
        min_margin = (adv_lo / mm_lo, str(d.date()))
    if mm_lo > 0 and adv_lo <= mm_lo:
        liq_worst.append(str(d.date()))
    if mm_hi > 0 and adv_hi <= mm_hi:
        liq_shorts_hi.append(str(d.date()))
    # 5) mark at close
    eq = cash + sum(q * CL.at[d, k] for k, q in held.items())
    gross = sum(abs(q * CL.at[d, k]) for k, q in held.items()) / eq
    for k, q in held.items():
        if q < 0:
            ep[k]['maxhigh'] = max(ep[k]['maxhigh'], float(HI.at[d, k]))
    eq_rows.append((d, float(eq))); gross_rows.append((d, float(gross)))
for k in list(ep):
    finish_ep(k)

# ---- 6. statistics
def ser(rows):
    s = pd.Series([v for _, v in rows], index=[d for d, _ in rows])
    return pd.concat([pd.Series([1.0], index=[START]), s])
S = ser(eq_rows)
btc_close = CL['BTC'].loc[START:END]
B = pd.concat([pd.Series([1.0], index=[START]), btc_close / OP.at[START, 'BTC']])
B = B[~B.index.duplicated(keep='last')]
S = S[~S.index.duplicated(keep='last')]

def stats(s):
    yrs = (s.index[-1] - s.index[0]).days / 365.25
    return {'cagr': float((s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1),
            'mdd': float((s / s.cummax() - 1).min()), 'end': float(s.iloc[-1])}

def yearly(s):
    out = {}
    for y, g in s.groupby(s.index.year):
        prior = s[s.index < pd.Timestamp(f'{y}-01-01', tz=UTC)]
        start = float(prior.iloc[-1]) if len(prior) else float(s.iloc[0])
        path = np.r_[start, g.to_numpy(float)]
        out[int(y)] = {'ret': float(path[-1] / start - 1), 'mdd': float((path / np.maximum.accumulate(path) - 1).min())}
    return out

def monthly(s):
    me = s.groupby([s.index.year, s.index.month]).last()
    r = me / me.shift(1).fillna(float(s.iloc[0])) - 1
    lab = [f'{y}-{m:02d}' for y, m in r.index]
    i = int(np.argmin(r.to_numpy()))
    return {'month': lab[i], 'ret': float(r.iloc[i])}

G = pd.Series([g for _, g in gross_rows], index=[d for d, _ in gross_rows])
dev = (G - 1.5).abs()
ep_df = pd.DataFrame(ep_done)
ep_df['pct'] = ep_df['maxhigh'] / ep_df['entry'] - 1
ep_df['hit'] = ep_df['qty'].abs() * (ep_df['maxhigh'] - ep_df['entry']) / ep_df['E']
top_hit = ep_df.loc[ep_df['hit'].idxmax()]
top_pct = ep_df.loc[ep_df['pct'].idxmax()]
closed_at_break = sum(1 for k, dt, p, q in closures if (base_of(k), dt) in {(b, dd) for b, dd, _ in break_events} or (base_of(k), dt) in set(gap_events))
ep_fmt = lambda r: {'coin': r['key'], 'month': r['month'], 'entry_open': r['entry'], 'max_high_in_month': r['maxhigh'],
                    'move_pct': float(r['pct']), 'equity_hit_pct_of_E': float(r['hit'])}
result = {
    'label': 'SEEN', 'prereg': 'docs/research/F11_PREREG_forward_btc_short_alts.md @c02afd5',
    'window': [str(START.date()), str(END.date())], 'rule_changed': False,
    'total': {'strategy': stats(S), 'btc_hold': stats(B)},
    'per_year': {y: {'strategy': v, 'btc_hold': yearly(B)[y]} for y, v in yearly(S).items()},
    'worst_month_strategy': monthly(S), 'worst_month_btc': monthly(B),
    'largest_squeeze_by_equity_hit': ep_fmt(top_hit), 'largest_squeeze_by_coin_move': ep_fmt(top_pct),
    'gross': {'max': float(G.max()), 'max_date': str(G.idxmax().date()), 'min': float(G.min()),
              'max_abs_drift_from_1_5': float(dev.max()), 'max_drift_date': str(dev.idxmax().date())},
    'liquidation_cross_5pct_mm': {'worst_case_long_low_short_high': {'liquidated': len(liq_worst) > 0, 'first_dates': liq_worst[:5], 'days': len(liq_worst)},
                                  'shorts_at_high_longs_at_close': {'liquidated': len(liq_shorts_hi) > 0, 'first_dates': liq_shorts_hi[:5], 'days': len(liq_shorts_hi)},
                                  'min_equity_over_mm': {'ratio': float(min_margin[0]), 'date': min_margin[1]}},
    'hygiene': {'instruments': len(keys), 'gap_splits': len(gap_events), 'archive_holes_filled': len(hole_fill), 'hole_days_filled': sum(n for _, n in hole_fill), 'scale_breaks': break_events,
                'closures_total': len(closures), 'closures_at_gap_or_break': closed_at_break,
                'reused_or_split_instruments_ever_held': sorted(k for k in ever_held if '#' in k),
                'stable_like_flagged': sorted(stable_keys), 'same_underlying_pairs_in_picks': dup_pairs[:20],
                'funding_bases_loaded': n_fund, 'funding_coin_days_missing': fund_missing},
    'costs': {'trades': trades, 'fees_total': float(fees), 'funding_paid_total': float(fund_paid)},
    'closures_sample': [(k, dt, p) for k, dt, p, q in closures[:30]],
    'notes': ['daily bars only: MDD, squeeze and liquidation use daily close/high/low; intraday path unknown',
              'funding applied with open price as notional; delisted or broken instruments closed at last close, fee applied'],
}
(OUT / ('history_neutral.json' if NEUT else 'history.json')).write_text(json.dumps(result, indent=1, default=str, ensure_ascii=False))
print(json.dumps({k: result[k] for k in ['total', 'worst_month_strategy', 'gross', 'liquidation_cross_5pct_mm', 'costs']}, indent=1, default=str), flush=True)
print('written', OUT / 'history.json', flush=True)
