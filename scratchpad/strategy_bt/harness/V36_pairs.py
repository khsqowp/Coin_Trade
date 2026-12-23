"""V36: pairs / cointegration mean reversion, PIT, TRAIN only.
Prereg: docs/research/V36_PREREG_pairs.md. Nothing on or after 2023-11-06 is loaded."""
import json
import math
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
import ROT_orderlevel as RO  # non-crypto exclusion, as V25_panel.py
import V33_funding2d as V33  # PIT membership and the fill/cost/funding/delisting simulator, unchanged

TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', TD
OUT_DIR = TD / 'cache/v36_train'
END = pd.Timestamp('2023-11-05')
START = pd.Timestamp('2020-03-01')
CUT = pd.Timestamp('2022-06-30')
H1 = (pd.Timestamp('2020-03-01'), pd.Timestamp('2021-12-31'))
H2 = (pd.Timestamp('2022-01-01'), END)
EXIT_Z, STOP_Z, TIME_STOP = 0.5, 4.0, 60
HL_RANGE = (5, 60)
ADF_T_CUT = -3.34  # MacKinnon 5%, two variables, constant
KMAX = 20
COSTS = {'10bp': 0.0010, '20bp': 0.0020}
LAGS = {'fill1': 1, 'fill2': 2}
CFG = {  # name: (F rows, R days, K pairs, E entry z)
    'C0_centre': (180, 30, 10, 2.0),
    'N1_F90': (90, 30, 10, 2.0),
    'N2_F365': (365, 30, 10, 2.0),
    'N3_E1.5': (180, 30, 10, 1.5),
    'N4_E2.5': (180, 30, 10, 2.5),
    'N5_K5': (180, 30, 5, 2.0),
    'N6_K20': (180, 30, 20, 2.0),
    'N7_R60': (180, 60, 10, 2.0),
    'D1_F90_E1.5': (90, 30, 10, 1.5),
    'D2_F90_E2.5': (90, 30, 10, 2.5),
    'D3_F365_E1.5': (365, 30, 10, 1.5),
    'D4_F365_E2.5': (365, 30, 10, 2.5),
}
NEIGH = ['N1_F90', 'N2_F365', 'N3_E1.5', 'N4_E2.5', 'N5_K5', 'N6_K20', 'N7_R60']
CENTRE = 'C0_centre'
assert len(CFG) == 12


def load_panel(cut=None):
    v = pickle.load(open(TD / 'cache/v25_train/panel.pkl', 'rb'))
    fr = {k: v[k].sort_index() for k in ('O', 'C', 'Q', 'F', 'FO')}
    for k, df in fr.items():
        assert df.index.max() <= END, k
        assert df.index.equals(fr['C'].index) and df.columns.equals(fr['C'].columns), k
    if cut is not None:
        fr = {k: df.loc[df.index <= cut] for k, df in fr.items()}
    return fr


def make_ctx(fr):
    C = fr['C']
    excl = {c for c in C.columns if RO.why_excluded(c) is not None}
    member = V33.pit_members(fr['Q'], excl).to_numpy(bool)
    return {'member': member, 'logC': np.log(C.to_numpy(float)), 'forms': {},
            'p0': int(C.index.get_loc(START)), 'T': len(C)}


def select_pairs(win, cols, F):
    """Greedy cointegrated pairs at one formation date. Uses only the window win (rows t-F+1..t)."""
    n = win.shape[1]
    cands = []
    for a in range(n):
        y = win[:, a]
        for b in range(a + 1, n):
            x = win[:, b]
            xm, ym = x.mean(), y.mean()
            dx = x - xm
            beta = float(dx @ (y - ym) / (dx @ dx))
            if beta <= 0:
                continue
            alpha = ym - beta * xm
            e = y - alpha - beta * x
            de, el = np.diff(e), e[:-1]
            X = np.column_stack([np.ones(len(el)), el])
            coef = np.linalg.lstsq(X, de, rcond=None)[0]
            u = de - X @ coef
            s2 = float(u @ u) / (len(de) - 2)
            g = float(coef[1])
            if g >= 0 or g <= -1:
                continue
            t = g / math.sqrt(s2 * np.linalg.inv(X.T @ X)[1, 1])
            if t >= ADF_T_CUT:
                continue
            hl = -math.log(2) / math.log1p(g)
            if not (HL_RANGE[0] <= hl <= HL_RANGE[1]):
                continue
            sd = float(e.std(ddof=1))
            if sd <= 0:
                continue
            cands.append((t, int(cols[a]), int(cols[b]), float(alpha), beta, sd))
    cands.sort(key=lambda c: c[0])
    used, out = set(), []
    for t, i, j, alpha, beta, sd in cands:
        if i in used or j in used:
            continue
        used |= {i, j}
        out.append({'i': i, 'j': j, 'alpha': alpha, 'beta': beta, 'sd': sd, 't': float(t)})
        if len(out) == KMAX:
            break
    return out


def get_forms(ctx, F, R):
    key = (F, R)
    if key not in ctx['forms']:
        out = {}
        for p in range(ctx['p0'], ctx['T']):
            if p < F - 1 or (p - ctx['p0']) % R:
                continue
            win = ctx['logC'][p - F + 1:p + 1]
            cols = np.flatnonzero(np.all(np.isfinite(win), axis=0) & ctx['member'][p])
            out[p] = select_pairs(win[:, cols], cols, F) if len(cols) >= 2 else []
        ctx['forms'][key] = out
    return ctx['forms'][key]


def build_weights(ctx, cfg):
    F, R, K, E = cfg
    forms = get_forms(ctx, F, R)
    logC, T = ctx['logC'], ctx['T']
    N = logC.shape[1]
    W = np.zeros((T, N))
    active = {}
    for p in range(ctx['p0'], T):
        if p in forms:
            sel = forms[p][:K]
            keys = {(d['i'], d['j']) for d in sel}
            for key in [k for k in active if k not in keys]:
                del active[key]
            for d in sel:
                key = (d['i'], d['j'])
                if key in active:
                    active[key].update(alpha=d['alpha'], beta=d['beta'], sd=d['sd'])
                else:
                    active[key] = dict(d, state=0, held=0, lock=False)
        for (i, j), st in active.items():
            if not (np.isfinite(logC[p, i]) and np.isfinite(logC[p, j])):
                st.update(state=0, held=0, lock=True)
                continue
            z = (logC[p, i] - st['alpha'] - st['beta'] * logC[p, j]) / st['sd']
            if abs(z) <= EXIT_Z:
                st['lock'] = False
            if st['state'] != 0:
                st['held'] += 1
                if abs(z) <= EXIT_Z or abs(z) >= STOP_Z or st['held'] >= TIME_STOP:
                    st['lock'] = abs(z) >= STOP_Z or st['held'] >= TIME_STOP
                    st.update(state=0, held=0)
                continue
            if st['lock']:
                continue
            if z <= -E:
                st.update(state=1, held=0)
            elif z >= E:
                st.update(state=-1, held=0)
        for (i, j), st in active.items():
            if st['state']:
                s, b = st['state'], st['beta']
                W[p, i] += s / (K * (1 + b))
                W[p, j] -= s * b / (K * (1 + b))
    return W


def run_one(ctx, fr, cfg, lag, fee):
    W = build_weights(ctx, cfg)
    C, O, Fu, FO = fr['C'], fr['O'], fr['F'], fr['FO']
    dates, T = C.index, len(C)
    s0 = int(dates.get_loc(START))
    sig = [t for t in range(s0, T - 1) if np.any(W[t] != W[t - 1])]
    fund = Fu.where(FO > 0).where(C.notna()).to_numpy(float)
    rets, st = V33.simulate(O.to_numpy(float), C.to_numpy(float), fund, C.ffill().to_numpy(float),
                            W, s0, lag, fee, sig)
    return pd.Series(rets, index=dates[s0 + 1:]), st, W


def summarize(r):
    def stat(x):
        return V33.stats(np.asarray(x, float)) if len(x) else {'net': 0.0, 'sharpe': 0.0, 'mdd': 0.0}
    h1 = r[(r.index >= H1[0]) & (r.index <= H1[1])]
    h2 = r[(r.index >= H2[0]) & (r.index <= H2[1])]
    return {'full': stat(r.to_numpy()), 'H1': stat(h1.to_numpy()), 'H2': stat(h2.to_numpy())}


def pvalue_one_sided(r):
    x = r.to_numpy(float)
    t = x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))
    return 0.5 * math.erfc(t / math.sqrt(2))


def main():
    fr = load_panel()
    ctx = make_ctx(fr)
    s0 = ctx['p0']
    rows, daily = {}, {}
    for name, cfg in CFG.items():
        cells, wstats = {}, {}
        for cl, fee in COSTS.items():
            for fl, lag in LAGS.items():
                r, st, W = run_one(ctx, fr, cfg, lag, fee)
                cells[f'{cl}_{fl}'] = {**summarize(r), 'exec': st}
                if (cl, fl) == ('10bp', 'fill1'):
                    daily[name] = r
                    legs = (W != 0).sum(axis=1) / 2
                    forms = get_forms(ctx, cfg[0], cfg[1])
                    wstats = {'formations': len(forms),
                              'avg_selected_pairs': float(np.mean([len(v[:cfg[2]]) for v in forms.values()])) if forms else 0.0,
                              'avg_open_pairs': float(legs[s0:].mean())}
        pass_cells = {k: (c['H1']['net'] > 0 and c['H2']['net'] > 0) for k, c in cells.items()}
        pass_all = all(pass_cells.values())
        rows[name] = {'cfg': dict(zip(('F', 'R', 'K', 'E'), cfg)), 'cells': cells, 'pass_cells': pass_cells,
                      'pass_all': bool(pass_all), 'p_raw': pvalue_one_sided(daily[name]), **wstats}
        rows[name]['p_bonf'] = min(1.0, 12 * rows[name]['p_raw'])
        net = {k: round(c['full']['net'], 4) for k, c in cells.items()}
        print(name, 'PASS' if pass_all else '-', 'full_net', net, 'p_bonf', round(rows[name]['p_bonf'], 4),
              'open', round(wstats['avg_open_pairs'], 2), flush=True)
    nb_pass = sum(rows[n]['pass_all'] for n in NEIGH)
    nb_frac = nb_pass / len(NEIGH)
    centre_ok = rows[CENTRE]['pass_all'] and nb_frac >= 0.7
    # Truncation (no look-ahead) test on the centre, 10bp, fill1.
    fr_cut = load_panel(cut=CUT)
    ctx_cut = make_ctx(fr_cut)
    r_cut, _, _ = run_one(ctx_cut, fr_cut, CFG[CENTRE], 1, COSTS['10bp'])
    common = r_cut.index[:-3]
    trunc_diff = float((r_cut.loc[common] - daily[CENTRE].loc[common]).abs().max())
    trunc_ok = trunc_diff < 1e-12
    print('neighbour_pass', nb_pass, '/', len(NEIGH), 'frac', round(nb_frac, 3), flush=True)
    print('truncation_max_abs_diff', trunc_diff, 'ok', trunc_ok, 'n_days', len(common), flush=True)
    verdict = 'PASS_TRAIN' if (centre_ok and trunc_ok and rows[CENTRE]['p_bonf'] < 0.05) else 'FAIL'
    payload = {
        'status': 'TRAIN_ONLY_NOT_G', 'prereg': 'docs/research/V36_PREREG_pairs.md',
        'panel_max_date_ok': True, 'n_configs': len(CFG), 'bonferroni_m': len(CFG),
        'configs': rows, 'neighbours': {'pass': nb_pass, 'of': len(NEIGH), 'frac': nb_frac},
        'truncation': {'cut': str(CUT.date()), 'max_abs_diff': trunc_diff, 'ok': trunc_ok, 'days': len(common)},
        'centre_pass_rule': bool(centre_ok), 'verdict': verdict,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'results.json').write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n')
    print('VERDICT', verdict, 'WROTE', OUT_DIR / 'results.json', flush=True)


if __name__ == '__main__':
    main()
