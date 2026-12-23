"""V40: distance-method pairs (Gatev et al.), PIT, TRAIN only.
Prereg: docs/research/V40_PREREG_pairs_distance.md. Nothing on or after 2023-11-06 is loaded."""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path('/home/noroot/CODE/Coin_Trade')
HARNESS = REPO / 'scratchpad/strategy_bt/harness'
sys.path.insert(0, str(HARNESS))
sys.path.insert(0, str(REPO))
import V36_pairs as V36  # panel loader, PIT context, halves, summary, p-value: unchanged from V36
import V33_funding2d as V33  # fill/cost/funding/delisting simulator, unchanged

TD = Path(os.environ['TRADING_DATA_DIR'])
assert TD == REPO / 'trading_data', TD
OUT_DIR = TD / 'cache/v40_train'
STOP_Z, TIME_STOP, REENTRY_Z = 4.0, 60, 0.5  # same as V36 for comparability
KMAX = 20
M_FAMILY = 24  # V36 12 + V40 12
CFG = {  # name: (F rows, R days, K pairs, E entry z in formation sd)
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
assert len(CFG) == 12 and KMAX >= max(c[2] for c in CFG.values())


def select_pairs(win, cols):
    """Top-KMAX pairs by SSD of normalized paths. Uses only the formation window win (rows t-F+1..t)."""
    P = np.exp(win - win[0])  # P_t / P_window_start
    n = P.shape[1]
    diff = P[:, :, None] - P[:, None, :]
    ssd = (diff * diff).sum(axis=0)
    ia, ib = np.triu_indices(n, k=1)
    out = []
    for o in np.argsort(ssd[ia, ib], kind='stable'):
        a, b = int(ia[o]), int(ib[o])
        s = P[:, a] - P[:, b]
        sd = float(s.std(ddof=1))
        if not sd > 0:
            continue
        out.append({'i': int(cols[a]), 'j': int(cols[b]), 'ssd': float(ssd[a, b]), 'mu': float(s.mean()),
                    'sd': sd, 'l0a': float(win[0, a]), 'l0b': float(win[0, b])})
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
            out[p] = select_pairs(win[:, cols], cols) if len(cols) >= 2 else []
        ctx['forms'][key] = out
    return ctx['forms'][key]


def build_weights(ctx, cfg):
    F, R, K, E = cfg
    forms = get_forms(ctx, F, R)
    logC, T = ctx['logC'], ctx['T']
    W = np.zeros((T, logC.shape[1]))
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
                    active[key].update(l0a=d['l0a'], l0b=d['l0b'], mu=d['mu'], sd=d['sd'])
                else:
                    active[key] = dict(d, state=0, held=0, lock=False)
        for (i, j), st in active.items():
            if not (np.isfinite(logC[p, i]) and np.isfinite(logC[p, j])):
                st.update(state=0, held=0, lock=True)
                continue
            s = math.exp(logC[p, i] - st['l0a']) - math.exp(logC[p, j] - st['l0b'])
            z = (s - st['mu']) / st['sd']
            if abs(z) <= REENTRY_Z:
                st['lock'] = False
            if st['state'] != 0:
                st['held'] += 1
                if st['state'] * z <= 0 or abs(z) >= STOP_Z or st['held'] >= TIME_STOP:
                    st['lock'] = abs(z) >= STOP_Z or st['held'] >= TIME_STOP
                    st.update(state=0, held=0)
                continue
            if st['lock']:
                continue
            if z <= -E:
                st.update(state=1, held=0)
            elif z >= E:
                st.update(state=-1, held=0)
        for st in active.values():
            if st['state']:
                h = st['state'] / (2 * K)
                W[p, st['i']] += h
                W[p, st['j']] -= h
    return W


def run_one(ctx, fr, cfg, lag, fee):
    W = build_weights(ctx, cfg)
    C, O, Fu, FO = fr['C'], fr['O'], fr['F'], fr['FO']
    dates, T = C.index, len(C)
    s0 = int(dates.get_loc(V36.START))
    sig = [t for t in range(s0, T - 1) if np.any(W[t] != W[t - 1])]
    fund = Fu.where(FO > 0).where(C.notna()).to_numpy(float)
    rets, st = V33.simulate(O.to_numpy(float), C.to_numpy(float), fund, C.ffill().to_numpy(float),
                            W, s0, lag, fee, sig)
    return V36.pd.Series(rets, index=dates[s0 + 1:]), st, W


def main():
    fr = V36.load_panel()
    ctx = V36.make_ctx(fr)
    s0 = ctx['p0']
    v36 = json.loads((TD / 'cache/v36_train/results.json').read_text())
    v36_p = {k: c['p_raw'] for k, c in v36['configs'].items()}
    rows, daily = {}, {}
    for name, cfg in CFG.items():
        cells, wstats = {}, {}
        for cl, fee in V36.COSTS.items():
            for fl, lag in V36.LAGS.items():
                r, st, W = run_one(ctx, fr, cfg, lag, fee)
                cells[f'{cl}_{fl}'] = {**V36.summarize(r), 'exec': st}
                if (cl, fl) == ('10bp', 'fill1'):
                    daily[name] = r
                    gross = np.abs(W[s0:]).sum(axis=1)
                    forms = get_forms(ctx, cfg[0], cfg[1])
                    wstats = {'formations': len(forms),
                              'avg_selected_pairs': float(np.mean([len(v[:cfg[2]]) for v in forms.values()])) if forms else 0.0,
                              'avg_gross_exposure': float(gross.mean()),
                              'max_gross_exposure': float(gross.max()),
                              'avg_net_exposure': float(W[s0:].sum(axis=1).mean()),
                              'avg_open_pairs': float(gross.mean() * cfg[2])}
        pass_cells = {k: (c['H1']['net'] > 0 and c['H2']['net'] > 0) for k, c in cells.items()}
        pass_all = all(pass_cells.values())
        p_raw = V36.pvalue_one_sided(daily[name])
        rows[name] = {'cfg': dict(zip(('F', 'R', 'K', 'E'), cfg)), 'cells': cells, 'pass_cells': pass_cells,
                      'pass_all': bool(pass_all), 'p_raw': p_raw, 'p_bonf': min(1.0, M_FAMILY * p_raw), **wstats}
        net = {k: round(c['full']['net'], 4) for k, c in cells.items()}
        print(name, 'PASS' if pass_all else '-', 'full_net', net, 'p_bonf24', round(rows[name]['p_bonf'], 4),
              'gross', round(wstats['avg_gross_exposure'], 3), 'open', round(wstats['avg_open_pairs'], 2), flush=True)
    nb_pass = sum(rows[n]['pass_all'] for n in NEIGH)
    nb_frac = nb_pass / len(NEIGH)
    centre_ok = rows[CENTRE]['pass_all'] and nb_frac >= 0.7
    fr_cut = V36.load_panel(cut=V36.CUT)
    ctx_cut = V36.make_ctx(fr_cut)
    r_cut, _, _ = run_one(ctx_cut, fr_cut, CFG[CENTRE], 1, V36.COSTS['10bp'])
    common = r_cut.index[:-3]
    trunc_diff = float((r_cut.loc[common] - daily[CENTRE].loc[common]).abs().max())
    trunc_ok = trunc_diff < 1e-12
    pool = {**{f'V36_{k}': v for k, v in v36_p.items()}, **{f'V40_{k}': rows[k]['p_raw'] for k in CFG}}
    min_key = min(pool, key=pool.get)
    print('neighbour_pass', nb_pass, '/', len(NEIGH), 'frac', round(nb_frac, 3), flush=True)
    print('truncation_max_abs_diff', trunc_diff, 'ok', trunc_ok, 'n_days', len(common), flush=True)
    print('family24_min_p_bonf', min(1.0, M_FAMILY * pool[min_key]), min_key, flush=True)
    verdict = 'PASS_TRAIN' if (centre_ok and trunc_ok and rows[CENTRE]['p_bonf'] < 0.05) else 'FAIL'
    payload = {
        'status': 'TRAIN_ONLY_NOT_G', 'prereg': 'docs/research/V40_PREREG_pairs_distance.md',
        'panel_max_date_ok': True, 'n_configs': len(CFG), 'bonferroni_m': M_FAMILY,
        'configs': rows, 'neighbours': {'pass': nb_pass, 'of': len(NEIGH), 'frac': nb_frac},
        'truncation': {'cut': str(V36.CUT.date()), 'max_abs_diff': trunc_diff, 'ok': trunc_ok, 'days': len(common)},
        'family24_min_p_bonf': {'key': min_key, 'value': min(1.0, M_FAMILY * pool[min_key])},
        'centre_pass_rule': bool(centre_ok), 'verdict': verdict,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'results.json').write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n')
    print('VERDICT', verdict, 'WROTE', OUT_DIR / 'results.json', flush=True)


if __name__ == '__main__':
    main()
