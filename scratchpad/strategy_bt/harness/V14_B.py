"""V14-B runner: registry 80 design C (crash-reversal + trend-switch, K=12, R=2), as in docs/research/regime.md
and app/rs_regime_wf.py design_w("combo", 200, 28, -0.10, 5). Prereg: docs/research/V14_PREREG_rotation_pit.md (64d840e).
Stage 1 parity: fixed 45-name list, 2022-01-04..2026-10-09, phase-averaged net CAGR at 10bp vs 30.1% (25 percent relative).
Stage 2 (only if parity passes): PIT top-45 universe (V12 pit_mask), window 2023-11-01..2026-11-30, run once, 10bp and 20bp.
Phases = rebalance offsets 0 and 1 from 2022-01-01 (anchor), averaged. Writes under trading_data/cache/v14_20261223/B."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from V12_mom import ROOT, load_panels, uni45, pit_mask  # noqa: E402

OUT = ROOT / 'trading_data/cache/v14_20261223/B'
K, R = 12, 2
L_BASE, L_TREND, L_CRASH = 14, 28, 5
SMA_N, CRASH_THR = 200, -0.10
OFFSETS = (0, 1)
SIM_START = pd.Timestamp('2022-01-01')
PAR_WIN = ('2022-01-04', '2026-10-09')
REF_FULL_CAGR, GATE = 0.301, 0.25
REPORT_WIN = ('2023-11-01', '2026-11-30')
COSTS = {10: 0.001, 20: 0.002}


def rescale(w):
    lg, sh = w[w > 0].sum(), -w[w < 0].sum()
    if lg <= 0 or sh <= 0:
        return np.zeros_like(w)
    return np.where(w > 0, w * 0.5 / lg, np.where(w < 0, w * 0.5 / sh, 0.0))


def rank_book(score, ok):
    # Same rule as rs_regime_lib.ranked_book: long top K, short bottom K, zero book if fewer than 2K valid names.
    idx = np.flatnonzero(ok)
    w = np.zeros(score.size)
    if idx.size >= 2 * K:
        order = idx[np.argsort(score[idx], kind='stable')]
        w[order[-K:]] = 0.5 / K
        w[order[:K]] = -0.5 / K
    return w


def sim(C, F, Rt, mom, up, crash, off, pit=None):
    """Daily net of design C for one rebalance phase. Signals at close t earn from t+1; costs on turnover at the earning date."""
    dates, n = C.index, C.shape[1]
    Cv = C.to_numpy(float)
    moms = {L: mom[L].to_numpy(float) for L in mom}
    pv = None if pit is None else pit.to_numpy(bool)
    legs = {L: np.zeros(n) for L in moms}
    W = np.zeros((len(dates), n))
    for i in range(dates.searchsorted(SIM_START), len(dates)):
        d = (dates[i] - SIM_START).days
        alive = np.isfinite(Cv[i])
        for L, m in moms.items():
            if d % R == off:
                ok = np.isfinite(m[i]) & alive
                if pv is not None:
                    ok &= pv[i]
                legs[L] = rank_book(m[i], ok)
            dead = (legs[L] != 0) & ~alive  # stopped trading: closed at last price, book re-neutralised
            if dead.any():
                legs[L] = rescale(np.where(dead, 0.0, legs[L]))
        w = legs[L_BASE]
        if up[i]:
            w = legs[L_TREND]
        if crash[i]:
            w = -legs[L_CRASH]
        W[i] = w
    earned = np.vstack([np.zeros((1, n)), W[:-1]])
    gross = (earned * Rt).sum(1)
    fund = (earned * F.to_numpy(float)).sum(1)
    turn = np.r_[0.0, np.abs(np.diff(earned, axis=0)).sum(1)]
    out = pd.DataFrame({'gross': gross, 'fund': fund, 'turn': turn}, index=dates)
    out = out.loc[SIM_START:]
    for bp, c in COSTS.items():
        out[f'net{bp}'] = out.gross - c * out.turn - out.fund
    out['names'] = (np.abs(W) > 0).sum(1)[dates >= SIM_START]
    return out


def stats(r):
    if len(r) < 30:
        return {'CAGR': None, 'MDD': None, 'Calmar': None, 'Sharpe': None, 'years': {}}
    eq = (1 + r).cumprod()
    y = len(r) / 365
    cagr = float(eq.iloc[-1] ** (1 / y) - 1) if eq.iloc[-1] > 0 else -1.0
    mdd = float((1 - eq / eq.cummax().clip(lower=1)).max())
    sd = r.std()
    return {'CAGR': cagr, 'MDD': mdd, 'Calmar': cagr / mdd if mdd > 0 else None,
            'Sharpe': float(r.mean() / sd * np.sqrt(365)) if sd > 0 else None,
            'years': {str(k): float((1 + s).prod() - 1) for k, s in r.groupby(r.index.year)}}


def run(C, F, Rt, mom, up, crash, pit=None):
    return [sim(C, F, Rt, mom, up, crash, off, pit) for off in OFFSETS]


def phase_avg(runs, col, win):
    rs = [x[col].loc[win[0]:win[1]] for x in runs]
    cagr = float(np.mean([stats(r)['CAGR'] for r in rs]))
    return cagr, pd.concat(rs, axis=1).mean(axis=1), [stats(r) for r in rs]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    C, Q, F, _FO = load_panels()
    C = C.loc[:, C.notna().any()]
    Q, F = Q[C.columns], F[C.columns]
    Rt = C.pct_change(fill_method=None).fillna(0.0)
    mom = {L: C / C.shift(L) - 1 for L in (L_BASE, L_TREND, L_CRASH)}
    btc = C['BTCUSDT']
    up = (btc / btc.rolling(SMA_N, min_periods=SMA_N).mean() - 1 > 0).to_numpy()
    crash = (btc.pct_change(14, fill_method=None) < CRASH_THR).to_numpy()
    print('panel', C.shape, C.index.min().date(), C.index.max().date(), 'up days', int(up.sum()), 'crash days', int(crash.sum()), flush=True)

    fixed = [x + 'USDT' for x in uni45()]
    fixed_mask = C.columns.isin(fixed)
    fixed_mom = {L: m.where(np.broadcast_to(fixed_mask, m.shape)) for L, m in mom.items()}
    print('fixed names present', int(fixed_mask.sum()), 'of', len(fixed), flush=True)

    runs_fix = run(C, F, Rt, fixed_mom, up, crash)
    par_cagr, _, par_rows = phase_avg(runs_fix, 'net10', PAR_WIN)
    rel = par_cagr / REF_FULL_CAGR - 1
    gate = abs(rel) <= GATE
    parity = {'window': list(PAR_WIN), 'design': 'C = combo(n=200, Lalt=28, thr=-0.10, Lrev=5), K=12, R=2',
              'ref_full_cagr_regime_md': REF_FULL_CAGR, 'phase_avg_cagr_10bp': par_cagr,
              'per_phase': par_rows, 'rel_diff': float(rel), 'gate_pass': bool(gate)}
    (OUT / 'parity.json').write_text(json.dumps(parity, indent=1, ensure_ascii=False, default=float))
    print('PARITY phase-avg CAGR %.4f vs 0.301 rel %+.3f gate %s' % (par_cagr, rel, gate), flush=True)
    if not gate:
        res = {'verdict': 'NOT_EVALUABLE', 'reason': 'parity gate failed', 'parity': parity}
        (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float))
        print('NOT_EVALUABLE', flush=True)
        return

    pit = pit_mask(C, Q)
    runs_pit = run(C, F, Rt, mom, up, crash, pit)
    btc_r = Rt['BTCUSDT'].loc[REPORT_WIN[0]:REPORT_WIN[1]]
    btc_m = stats(btc_r)
    crit, main10 = {}, None
    for bp in (10, 20):
        cagr, avg, rows = phase_avg(runs_pit, f'net{bp}', REPORT_WIN)
        mix = 0.5 * btc_r + 0.5 * avg.reindex(btc_r.index)
        mix_cagr = stats(mix)['CAGR']
        crit[f'{bp}bp'] = {'sleeve_phase_avg_cagr': cagr, 'btc_plus_half_sleeve_cagr': mix_cagr,
                           'btc_hold_cagr': btc_m['CAGR'], 'pass': bool(cagr > 0 and mix_cagr >= btc_m['CAGR']),
                           'per_phase': rows}
        if bp == 10:
            main10 = (avg, rows)
    verdict = 'FORWARD_CANDIDATE' if all(v['pass'] for v in crit.values()) else 'REJECT'
    pre = phase_avg(runs_pit, 'net10', ('2022-01-01', '2023-10-31'))[0]
    fixed_win = phase_avg(runs_fix, 'net10', REPORT_WIN)[0]
    names = [int(pit.loc[REPORT_WIN[0]:REPORT_WIN[1]].sum(axis=1).min()), int(pit.loc[REPORT_WIN[0]:REPORT_WIN[1]].sum(axis=1).max())]
    res = {'verdict': verdict, 'label': 'OUT_OF_SAMPLE_PREREG_V14B', 'window': list(REPORT_WIN),
           'criteria_10_20bp': crit, 'parity': parity,
           'reported_not_deciding': {'pit_phase_avg_cagr_2022_01_to_2023_10': pre,
                                     'fixed_list_phase_avg_cagr_on_window': fixed_win,
                                     'pit_10bp_stats_per_phase': main10[1], 'btc_hold': btc_m},
           'pit_universe_size_min_max_in_window': names,
           'deviations': ['daily 1d archive bars instead of 1h-derived closes (same UTC daily close)',
                          'PIT exclusions as V12 (stablecoins, BTCDOM/DEFI); no extra downloads needed, local archive covers 2020-01..2026-11',
                          'cost on turnover at earning date and additive net as rs_regime_lib.Engine; stopped-trading names closed at last price',
                          'BTC-plus-half-sleeve uses the phase-averaged daily sleeve net, 50/50 daily rebalanced']}
    (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float))
    print('VERDICT', verdict, {k: (round(v['sleeve_phase_avg_cagr'], 4), round(v['btc_plus_half_sleeve_cagr'], 4), round(v['btc_hold_cagr'], 4), v['pass']) for k, v in crit.items()}, flush=True)


if __name__ == '__main__':
    main()
