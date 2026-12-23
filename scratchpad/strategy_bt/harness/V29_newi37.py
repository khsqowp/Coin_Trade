#!/usr/bin/env python3
"""V29: NEWI-37 I37-05 point-in-time retest. Prereg docs/research/V29_PREREG_newi37_pit.md. TRAIN only (< 2023-11-06)."""
import ast, csv, glob, hashlib, io, json, os, re, sys, zipfile
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
TD = Path(os.environ['TRADING_DATA_DIR'])
FROZEN_SRC = REPO / 'scratchpad/strategy_bt/aws_sprint/i_crypto_lane_p_r2.py'
PANEL = TD / 'cache/v26_train/C/panel.pkl'
FUND_DIR = TD / 'external/crypto/binance_um_funding_all/zip'
OUT = TD / 'cache/v29_train'
PREREG = REPO / 'docs/research/V29_PREREG_newi37_pit.md'
UTC = 'UTC'
START = pd.Timestamp('2020-03-01', tz=UTC)
LAST = pd.Timestamp('2023-11-05', tz=UTC)
CUT_MS = int(pd.Timestamp('2023-11-06', tz=UTC).value // 1_000_000)
H8 = 8 * 3600_000
BETA_WIN, ATR_WIN, BETA_CLIP, K_MAX, MAX_DAILY = 60, 20, 2.0, 6, 2
CENTRE = (25, 10)
CELLS = [('centre', 25, 10), ('n_breakout15', 15, 10), ('n_breakout40', 40, 10), ('n_exit5', 25, 5), ('n_exit14', 25, 14)]
FEES = {'10bp': 0.0010, '20bp': 0.0020}
LAGS = (1, 2)


def freeze_check():
    """Frozen rule source sha for the record; the copy below must match it on synthetic data."""
    return hashlib.sha256(FROZEN_SRC.read_bytes()).hexdigest()


# ---------- rule copy (identical to frozen signals_newi37 / simulate_newi37 except parameters and one membership gate)
class Pos:
    def __init__(self, alt_idx, alt_qty, alt_entry, btc_idx, btc_qty, btc_entry, total_margin, entry_fee):
        self.alt_idx, self.alt_qty, self.alt_entry = alt_idx, alt_qty, alt_entry
        self.btc_idx, self.btc_qty, self.btc_entry = btc_idx, btc_qty, btc_entry
        self.total_margin, self.entry_fee, self.funding = total_margin, entry_fee, 0.0

    def value(self, prices):
        return (self.total_margin + self.alt_qty * (prices[self.alt_idx] - self.alt_entry)
                + self.btc_qty * (prices[self.btc_idx] - self.btc_entry))


def true_range(highs, lows, closes):
    tr = np.empty_like(closes, dtype=float)
    tr[0] = highs[0] - lows[0]
    tr[1:] = np.maximum.reduce([highs[1:] - lows[1:], np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])])
    return tr


def signals(highs, lows, closes, breakout, exit_d, alt_cols, btc_col, names, ok=None):
    n_days, n_alts = closes.shape[0], len(alt_cols)
    alt_arr = np.asarray(alt_cols, dtype=int)
    ret = np.empty_like(closes, dtype=float)
    ret[0] = np.nan
    ret[1:] = closes[1:] / closes[:-1] - 1.0
    tr = true_range(highs, lows, closes)
    exits = np.zeros((n_days, n_alts), dtype=bool)
    entries = np.zeros((n_days, n_alts), dtype=np.int8)
    entry_betas = np.full((n_days, n_alts), np.nan, dtype=float)
    in_sig = np.zeros(n_alts, dtype=np.int8)
    for t in range(BETA_WIN, n_days):
        exited_today = np.zeros(n_alts, dtype=bool)
        ex_low = lows[t - exit_d: t, alt_arr].min(axis=0)
        ex_high = highs[t - exit_d: t, alt_arr].max(axis=0)
        cur = closes[t, alt_arr]
        for a in range(n_alts):
            if in_sig[a] == 1 and cur[a] < ex_low[a]:
                exits[t, a] = True; in_sig[a] = 0; exited_today[a] = True
            elif in_sig[a] == -1 and cur[a] > ex_high[a]:
                exits[t, a] = True; in_sig[a] = 0; exited_today[a] = True
        x = ret[t - BETA_WIN + 1: t + 1, btc_col]
        var_x = float(np.var(x, ddof=1)) if np.isfinite(x).all() else np.nan
        if not np.isfinite(var_x) or var_x <= 0:
            continue
        y = ret[t - BETA_WIN + 1: t + 1, alt_arr]
        xc, yc = x - x.mean(), y - y.mean(axis=0)
        raw = (xc[:, None] * yc).sum(axis=0) / ((BETA_WIN - 1) * var_x)
        beta = np.where(np.isfinite(raw), np.clip(raw, -BETA_CLIP, BETA_CLIP), np.nan)
        slots = min(MAX_DAILY, K_MAX - int(np.count_nonzero(in_sig)))
        if slots <= 0:
            continue
        atr20 = tr[t - ATR_WIN + 1: t + 1, alt_arr].mean(axis=0)
        ch_high = highs[t - breakout: t, alt_arr].max(axis=0)
        ch_low = lows[t - breakout: t, alt_arr].min(axis=0)
        cands = []
        for a in range(n_alts):
            if in_sig[a] != 0 or exited_today[a]:
                continue
            if ok is not None and not ok[t, a]:
                continue
            if not (np.isfinite(atr20[a]) and atr20[a] > 0 and np.isfinite(beta[a])):
                continue
            if cur[a] > ch_high[a]:
                cands.append((-float((cur[a] - ch_high[a]) / atr20[a]), names[a], a, 1))
            elif cur[a] < ch_low[a]:
                cands.append((-float((ch_low[a] - cur[a]) / atr20[a]), names[a], a, -1))
        cands.sort()
        for _, _, a, d in cands[:slots]:
            entries[t, a] = d; entry_betas[t, a] = float(beta[a]); in_sig[a] = d
    return exits, entries, entry_betas


def simulate(opens, closes, exits, entries, betas, settles, fee, lag, alt_cols, btc_col):
    cash, pos, trades, nav = 1.0, {}, [], []
    failed, max_bar, max_conc = False, 0, 0
    final, n_alts = len(opens) - 1, len(alt_cols)

    def close_pos(a, prices, day):
        p = pos.pop(a)
        alt_p, btc_p = float(prices[p.alt_idx]), float(prices[p.btc_idx])
        exit_fee = (abs(p.alt_qty) * alt_p + abs(p.btc_qty) * btc_p) * fee
        delta = p.value(prices) - exit_fee
        pnl = (p.alt_qty * (alt_p - p.alt_entry) + p.btc_qty * (btc_p - p.btc_entry)
               - p.funding - p.entry_fee - exit_fee)
        trades.append((pnl, p.total_margin, a))
        return delta

    for day in range(len(opens)):
        opening = opens[day]
        for p in pos.values():
            pay = p.alt_qty * settles[day, 0, p.alt_idx] + p.btc_qty * settles[day, 0, btc_col]
            p.funding += pay; cash -= pay
        if day == final:
            for a in sorted(list(pos)):
                cash += close_pos(a, opening, day)
            nav.append(cash)
            failed = failed or cash <= 0 or not np.isfinite(cash)
            break
        sig = day - lag
        if sig >= 0:
            for a in sorted(list(pos)):
                if exits[sig, a]:
                    cash += close_pos(a, opening, day)
        nav_now = cash + sum(p.value(opening) for p in pos.values())
        if nav_now <= 0 or not np.isfinite(nav_now):
            failed = True; break
        if sig >= 0:
            reqs, m_alt_t = [], nav_now / (2 * K_MAX)
            for a in range(n_alts):
                d = int(entries[sig, a])
                if d != 0 and a not in pos:
                    beta = float(betas[sig, a])
                    reqs.append((a, d, beta, m_alt_t, m_alt_t * (1.0 + abs(beta))))
            if reqs:
                total = sum(r[4] for r in reqs)
                available = max(0.0, cash / (1.0 + fee))
                scale = min(1.0, available / total) if total > 0 else 0.0
                filled = 0
                for a, d, beta, m_alt0, m_tot0 in reqs:
                    m_tot = m_tot0 * scale
                    if m_tot <= 1e-12:
                        continue
                    m_alt = m_alt0 * scale
                    ai = alt_cols[a]
                    alt_p, btc_p = float(opening[ai]), float(opening[btc_col])
                    entry_fee = m_tot * fee
                    pos[a] = Pos(ai, d * m_alt / alt_p, alt_p, btc_col, (-d * beta) * m_alt / btc_p, btc_p, m_tot, entry_fee)
                    cash -= m_tot + entry_fee
                    filled += 1
                max_bar = max(max_bar, filled)
                max_conc = max(max_conc, len(pos))
        for p in pos.values():
            pay = p.alt_qty * settles[day, 1:, p.alt_idx].sum() + p.btc_qty * settles[day, 1:, btc_col].sum()
            p.funding += pay; cash -= pay
        closing = cash + sum(p.value(closes[day]) for p in pos.values())
        nav.append(closing)
        if closing <= 0 or not np.isfinite(closing):
            failed = True; break
    return dict(nav=nav, trades=trades, failed=failed, max_bar=max_bar, max_conc=max_conc)


# ---------- self-check: copy vs frozen functions (extracted from source, not imported; no data)
def frozen_ns():
    tree = ast.parse(FROZEN_SRC.read_text(encoding='utf-8'))
    want = {'_true_range', 'signals_newi37', 'PairedPosition', 'PathResult', '_close_paired', 'simulate_newi37'}
    body = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in want]
    assert {n.name for n in body} == want, 'frozen extraction incomplete'
    code = ('from __future__ import annotations\nfrom dataclasses import dataclass\nimport numpy as np\n'
            "UM_SYMBOLS = ('AAVEUSDT','ADAUSDT','ATOMUSDT','AVAXUSDT','BCHUSDT','BNBUSDT','BTCUSDT','CRVUSDT',"
            "'DOGEUSDT','DOTUSDT','ETCUSDT','ETHUSDT','LINKUSDT','RUNEUSDT','UNIUSDT')\n"
            'BTC_IDX = 6\nALT_INDICES = tuple(i for i in range(15) if i != 6)\n'
            'ALT_SYMBOLS = tuple(UM_SYMBOLS[i] for i in ALT_INDICES)\n'
            'BETA_WINDOW_37 = 60\nATR_WINDOW_37 = 20\nBETA_CLIP_37 = 2.0\nK_MAX_37 = 6\nMAX_DAILY_ENTRIES_37 = 2\n')
    code += ast.unparse(ast.Module(body=body, type_ignores=[]))
    ns = {}
    exec(compile(code, 'frozen_extract', 'exec'), ns)
    return ns


def selftest():
    ns = frozen_ns()
    rng = np.random.default_rng(7)
    alt_cols = list(ns['ALT_INDICES']); names = list(ns['ALT_SYMBOLS'])
    n_cases = 0
    for bo, ex_d in [(15, 5), (25, 10), (40, 14)]:
        n = 600
        rets = rng.normal(0, 0.03, size=(n, 15)); rets[:, 6] = rng.normal(0, 0.02, size=n)
        C = 100 * np.exp(np.cumsum(rets, axis=0))
        O = np.vstack([C[:1], C[:-1]]) * (1 + rng.normal(0, 0.003, (n, 15)))
        H = np.maximum(O, C) * (1 + np.abs(rng.normal(0, 0.01, (n, 15))))
        L = np.minimum(O, C) * (1 - np.abs(rng.normal(0, 0.01, (n, 15))))
        S = rng.normal(0, 0.0005, size=(n, 3, 15)) * O[:, None, :]
        C2 = C.copy(); C2[-1] = O[-1]
        fe, fn, fb = ns['signals_newi37'](H[:-1], L[:-1], C2[:-1], bo, ex_d)
        me, mn, mb = signals(H[:-1], L[:-1], C2[:-1], bo, ex_d, alt_cols, 6, names)
        assert np.array_equal(fe, me) and np.array_equal(fn, mn) and np.allclose(fb, mb, equal_nan=True), 'signal mismatch'
        assert fn.any(), 'self-test produced no entries; weak test'
        for fee, lag in [(0.0006, 1), (0.0012, 2)]:
            fr = ns['simulate_newi37'](O, C2, fe, fn, fb, S, fee, lag)
            mr = simulate(O, C2, me, mn, mb, S, fee, lag, alt_cols, 6)
            assert len(fr.nav) == len(mr['nav']) and np.allclose(fr.nav, mr['nav'], rtol=1e-12, atol=0), 'nav mismatch'
            assert len(fr.trades) == len(mr['trades']) and fr.failed == mr['failed'], 'trade/fail mismatch'
            assert np.allclose([t[0] for t in fr.trades], [t[0] for t in mr['trades']], rtol=1e-12, atol=0), 'pnl mismatch'
            n_cases += 1
    print('SELFTEST OK cases', n_cases, flush=True)


# ---------- data
def funding_table(base):
    tbl = {}
    for z in sorted(glob.glob(str(FUND_DIR / f'{base}USDT-fundingRate-*.zip'))):
        m = re.search(r'-(\d{4})-(\d{2})\.zip$', os.path.basename(z))
        if pd.Timestamp(int(m[1]), int(m[2]), 1, tz=UTC) > pd.Timestamp('2023-11-01', tz=UTC):
            continue
        with zipfile.ZipFile(z) as zf, zf.open(zf.namelist()[0]) as fh:
            rd = csv.reader(io.TextIOWrapper(fh, encoding='utf-8'))
            head = next(rd)
            ic, ir = head.index('calc_time'), head.index('last_funding_rate')
            prev = -1
            for row in rd:
                t = int(row[ic]) // 60000 * 60000
                if t >= CUT_MS:
                    break  # rows at/after the cutoff are never stored
                assert t >= prev, 'funding file not sorted'
                prev = t
                tbl[t] = float(row[ir])
    return tbl


def main():
    selftest()
    P = pd.read_pickle(PANEL)
    F, member, pad_info = P['F'], P['member'], P['pad_info']
    assert P['last'] == '2023-11-05', P['last']
    mx = max(f.index.max() for f in F.values())
    assert mx <= LAST, mx
    print('panel max date', mx.date(), 'symbols', len(F), 'excluded', len(P['excluded']), flush=True)
    days = pd.date_range(START, LAST, freq='D')
    n = len(days)
    ms = np.array([int(round(t.timestamp() * 1000)) for t in days], dtype=np.int64)
    k2 = int(days.get_loc(pd.Timestamp('2022-01-01', tz=UTC)))
    k23 = int(days.get_loc(pd.Timestamp('2023-01-01', tz=UTC)))
    mem = member.reindex(days).fillna(False).astype(bool)
    alts = [s for s in sorted(F) if s != 'BTC' and mem[s].any()]
    cols = ['BTC'] + alts
    def arr(c):
        return np.column_stack([F[s][c].reindex(days).ffill().to_numpy(float) for s in cols])
    O, H, L, C = arr('Open'), arr('High'), arr('Low'), arr('Close')
    ok = mem[alts].to_numpy()[:-1]
    alt_cols = list(range(1, len(cols)))
    names = alts
    pad_idx = {}
    for j, s in enumerate(cols):
        if s in pad_info:
            d = pad_info[s] + pd.Timedelta('1D')
            if d in days:
                pad_idx[j] = int(days.get_loc(d))
    S = np.zeros((n, 3, len(cols)))
    missing = 0
    for j, s in enumerate(cols):
        tbl = funding_table(s)
        for step in range(3):
            rate = np.array([tbl.get(int(k), np.nan) for k in ms + step * H8])
            price_ok = np.isfinite(O[:, j])
            missing += int((np.isnan(rate) & price_ok & mem[s].to_numpy() if s != 'BTC' else (np.isnan(rate) & price_ok)).sum())
            good = np.isfinite(rate) & price_ok
            S[:, step, j] = np.where(good, np.nan_to_num(O[:, j]) * np.nan_to_num(rate), 0.0)
    C2 = C.copy(); C2[-1] = O[-1]
    print('nonzero settlement cells', int((S != 0).sum()), 'ms[0]', int(ms[0]), flush=True)
    print('days', n, 'alts', len(alts), 'pad forced-exit rows', len(pad_idx), 'missing funding settlements', missing, flush=True)

    results, btc = {}, {}
    bo = O[:, 0]
    btc['h1'] = float(bo[k2] / bo[0] - 1); btc['h2'] = float(bo[n - 1] / bo[k2] - 1); btc['y2022'] = float(bo[k23] / bo[k2] - 1)
    for name, bo_, ex_d in CELLS:
        ex, en, eb = signals(H[:-1], L[:-1], C2[:-1], bo_, ex_d, alt_cols, 0, names, ok)
        for j, pi in pad_idx.items():
            if j > 0 and pi <= n - 2:
                ex[pi, j - 1] = True
        results[name] = {'breakout': bo_, 'exit': ex_d, 'signal_entries': int(np.count_nonzero(en))}
        for lag in LAGS:
            for bp, fee in FEES.items():
                res = simulate(O, C2, ex, en, eb, S, fee, lag, alt_cols, 0)
                results[name][f'lag{lag}_{bp}'] = stat(res, n, k2, k23, btc)
        print(name, 'entries', results[name]['signal_entries'], {k: v.get('net') for k, v in results[name].items() if isinstance(v, dict)}, flush=True)
    cen = results['centre']
    nb = ['n_breakout15', 'n_breakout40', 'n_exit5', 'n_exit14']
    base_c = cen['lag1_10bp']['net']
    frac = float(np.mean([results[x]['lag1_10bp']['net'] >= 0.5 * base_c for x in nb])) if base_c > 0 else 0.0
    ok20 = lambda k: all(cen[f'lag{l}_20bp']['status'] == 'OK' for l in LAGS)
    checks = {
        'P1_net_positive_each_half_20bp_both_fills': ok20(1) and all(cen[f'lag{l}_20bp']['h1_net'] > 0 and cen[f'lag{l}_20bp']['h2_net'] > 0 for l in LAGS),
        'P2_original_2022_vs_BTC_20bp_both_fills': ok20(1) and all(cen[f'lag{l}_20bp']['rel2022'] > 0 for l in LAGS),
        'P3_beats_BTC_hold_each_half_20bp_both_fills': ok20(1) and all(cen[f'lag{l}_20bp']['h1_net'] > btc['h1'] and cen[f'lag{l}_20bp']['h2_net'] > btc['h2'] for l in LAGS),
        'P4_flatness_base_10bp_lag1': bool(base_c > 0 and frac >= 0.7),
    }
    out = dict(prereg='docs/research/V29_PREREG_newi37_pit.md', prereg_sha256=hashlib.sha256(PREREG.read_bytes()).hexdigest(),
               frozen_source_sha256=freeze_check(), panel_max_date=str(mx.date()), days=n, alts=alts,
               benchmarks=btc, cells=results, flatness_fraction=frac, centre_base_net=base_c,
               checks=checks, verdict='PASS' if all(checks.values()) else 'FAIL',
               failed=[k for k, v in checks.items() if not v], missing_funding_settlements=missing,
               pad_forced_exit_rows=len(pad_idx), label='TRAIN_ONLY_NOT_G')
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(out, indent=1, ensure_ascii=False, default=float), encoding='utf-8')
    print('VERDICT', out['verdict'], 'failed', out['failed'], 'frac', frac, flush=True)


def stat(res, n, k2, k23, btc):
    if res['failed']:
        return dict(status='NAV_FAIL', net=-1.0)
    S = np.r_[1.0, np.asarray(res['nav'], float)]
    assert len(S) == n + 1 and np.isfinite(S).all(), 'nav length/finite check'
    def mdd(seg):
        return float((1 - seg / np.maximum.accumulate(seg)).max())
    t = res['trades']
    pnl = np.array([x[0] for x in t], float)
    loss = -pnl[pnl < 0].sum() if len(pnl) else 0.0
    return dict(status='OK', trades=int(len(pnl)),
                pf=float(pnl[pnl > 0].sum() / loss) if loss > 0 else None,
                ev_bp=float(np.mean([x[0] / x[1] for x in t]) * 1e4) if len(t) else None,
                net=float(S[n] - 1), mdd=mdd(S),
                h1_net=float(S[k2] - 1), h1_mdd=mdd(S[:k2 + 1]),
                h2_net=float(S[n] / S[k2] - 1), h2_mdd=mdd(S[k2:]),
                rel2022=float(S[k23] / S[k2] - 1 - btc['y2022']),
                max_bar_entries=res['max_bar'], max_concurrent=res['max_conc'])


if __name__ == '__main__':
    main()
