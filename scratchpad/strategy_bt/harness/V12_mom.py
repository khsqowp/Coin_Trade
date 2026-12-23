"""V12 prereg runner (docs/research/V12_PREREG_perp_momentum_backward.md, commit 6b61fe5).
Stage 1: parity vs registry 78 baseline on 2022-01-01..2026-10-09 (gate on CAGR, 25 percent relative).
Stage 2 (only if parity passes): backward window 2020-03-01..2021-12-31, run once.
Reads only app/momentum_rotation_loop.py (UNIVERSE). Writes under trading_data/cache/v12_20261223."""
import ast
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path('/home/noroot/CODE/Coin_Trade')
DATA = ROOT / 'trading_data/external/crypto'
OUT = ROOT / 'trading_data/cache/v12_20261223'
LB, K, R = 14, 8, 3
OFFSETS = (0, 1, 2)
SEED, NULL_N = 20261223, 1000
COST = 0.001
REF_CAGR = 0.192
PAR_WIN = ('2022-01-01', '2026-10-09')
MAIN_WIN = ('2020-03-01', '2021-12-31')
# Index and stablecoin symbols dropped from the point-in-time universe (chosen before the run).
EXCL = {'USDCUSDT', 'BUSDUSDT', 'TUSDUSDT', 'FDUSDUSDT', 'USDPUSDT', 'DAIUSDT',
        'EURUSDT', 'GBPUSDT', 'AUDUSDT', 'USTCUSDT'}
EXCL_PREFIX = ('BTCDOM', 'DEFI')


def perp(s):
    return s.endswith('USDT') and '_' not in s


def read_zip(path, pos, names):
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as fh:
            raw = pd.read_csv(fh, header=None)
    df = raw.iloc[:, pos].apply(lambda s: pd.to_numeric(s, errors='coerce'))
    df.columns = names
    df = df.dropna(subset=['ts'])
    ts = df['ts'].to_numpy(float)
    ts = np.where(ts > 1e14, ts / 1000.0, ts)  # some archives use microseconds
    df.index = pd.to_datetime(ts.astype('int64'), unit='ms').normalize()
    return df


def load_panels():
    kl, fu = {}, {}
    for f in (DATA / 'binance_um_klines_1d_all/zip').iterdir():
        m = re.match(r'^(.+?)-1d-\d{4}-\d{2}\.zip$', f.name)
        if m and perp(m.group(1)):
            kl.setdefault(m.group(1), []).append(read_zip(f, [0, 4, 7], ['ts', 'close', 'qv']))
    for f in (DATA / 'binance_um_funding_all/zip').iterdir():
        m = re.match(r'^(.+?)-fundingRate-\d{4}-\d{2}\.zip$', f.name)
        if m and perp(m.group(1)):
            fu.setdefault(m.group(1), []).append(read_zip(f, [0, 2], ['ts', 'rate']))
    close, qv, rate, obs = {}, {}, {}, {}
    for s, lst in kl.items():
        d = pd.concat(lst)
        d = d[~d['ts'].duplicated(keep='last')]
        g = d.groupby(level=0)
        close[s], qv[s] = g['close'].last(), g['qv'].last()
    for s, lst in fu.items():
        d = pd.concat(lst)
        d = d[~d['ts'].duplicated(keep='last')]
        g = d.groupby(level=0)['rate']
        rate[s], obs[s] = g.sum(), g.count()
    C = pd.DataFrame(close).sort_index()
    idx = pd.date_range(C.index.min(), C.index.max(), freq='D')
    C = C.reindex(idx)
    cols = C.columns
    Q = pd.DataFrame(qv).reindex(index=idx, columns=cols)
    F = pd.DataFrame(rate).reindex(index=idx, columns=cols).fillna(0.0)
    FO = pd.DataFrame(obs).reindex(index=idx, columns=cols).fillna(0.0)
    return C, Q, F, FO


def uni45():
    tree = ast.parse((ROOT / 'app/momentum_rotation_loop.py').read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'UNIVERSE' for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError('UNIVERSE missing')


def registry_mask(C, names):
    ok = C.notna().astype(int).rolling(60).sum() == 60  # registry 78: 60 consecutive closes
    ok.loc[:, ~C.columns.isin(list(names))] = False
    return ok


def pit_mask(C, Q, n=45):
    cols = [c for c in C.columns if c not in EXCL and not c.startswith(EXCL_PREFIX)]
    c, q = C[cols], Q[cols]
    have = c.notna() & (c.notna().cumsum() >= 30)  # at least 30 daily bars up to t
    med = q.where(have).rolling(30, min_periods=30).median().where(have)
    rk = med.rank(axis=1, ascending=False, method='first')
    return ((rk <= n) & med.notna()).reindex(columns=C.columns, fill_value=False)


def target(score, ok):
    idx = np.flatnonzero(ok)
    k = min(K, idx.size // 2)
    w = np.zeros(score.size)
    if k:
        order = idx[np.argsort(score[idx], kind='stable')]
        w[order[-k:]] = 0.5 / k
        w[order[:k]] = -0.5 / k
    return w


def rescale(w):
    lg, sh = w[w > 0].sum(), -w[w < 0].sum()
    if lg <= 0 or sh <= 0:
        return np.zeros_like(w)
    return np.where(w > 0, w * 0.5 / lg, np.where(w < 0, w * 0.5 / sh, 0.0))


def simulate(W, sig, mask, cost, delay, anchor, off):
    dates = W['C'].index
    Cv = W['C'].to_numpy(float)
    S, M = sig.to_numpy(float), mask.to_numpy(bool)
    T, n = Cv.shape
    reb = ((dates - anchor).days % R) == off
    Wt = np.zeros((T, n))
    cur = np.zeros(n)
    for i in range(T):
        if reb[i]:
            ok = M[i] & np.isfinite(Cv[i]) & np.isfinite(S[i])
            cur = target(S[i], ok)
        dead = (cur != 0) & ~np.isfinite(Cv[i])  # stopped trading: closed at last price
        if dead.any():
            cur = rescale(np.where(dead, 0.0, cur))
        Wt[i] = cur
    if delay:
        Wt = np.vstack([np.zeros((delay, n)), Wt[:-delay]])
    held = np.vstack([np.zeros((1, n)), Wt[:-1]])
    turn = np.abs(np.diff(np.vstack([np.zeros((1, n)), Wt]), axis=0)).sum(axis=1)
    ret = np.nan_to_num(W['ret'].to_numpy(float))
    fund = np.nan_to_num(W['F'].to_numpy(float))
    gross = (held * ret).sum(axis=1)
    funding = (held * fund).sum(axis=1)
    net = (1 + gross - funding) * (1 - cost * turn) - 1
    exp = np.abs(held).sum(axis=1)
    cov_num = (np.abs(held) * (W['FO'].to_numpy(float) > 0)).sum(axis=1)
    cov = float(cov_num[exp > 0].sum() / exp[exp > 0].sum()) if (exp > 0).any() else 0.0
    return net, {'turn': turn, 'fund': funding, 'cov': cov}


def metrics(net, dates):
    eq = np.cumprod(1 + net)
    peak = np.maximum(np.maximum.accumulate(eq), 1.0)
    mdd = float((1 - eq / peak).max())
    years = len(net) / 365
    total = float(eq[-1] - 1)
    cagr = float(eq[-1] ** (1 / years) - 1) if eq[-1] > 0 else -1.0
    sd = float(net.std(ddof=1))
    sharpe = float(net.mean() / sd * np.sqrt(365)) if sd > 0 else 0.0
    yr = pd.Series(net, index=dates).groupby(dates.year).agg(lambda s: float((1 + s).prod() - 1))
    return {'cagr': cagr, 'total': total, 'mdd': mdd, 'calmar': cagr / mdd if mdd > 0 else 0.0,
            'sharpe': sharpe, 'yearly': {str(k): float(v) for k, v in yr.items()}}


def run_all(W, cost, delay, anchor, sig, mask):
    rows, nets = [], []
    years = len(W['C']) / 365
    for off in OFFSETS:
        net, aux = simulate(W, sig, mask, cost, delay, anchor, off)
        m = metrics(net, W['C'].index)
        m.update(offset=off, turnover_yr=float(aux['turn'].sum() / years),
                 fee_yr=float(cost * aux['turn'].sum() / years),
                 funding_yr=float(aux['fund'].sum() / years), funding_coverage=aux['cov'])
        rows.append(m)
        nets.append(net)
    return rows, np.mean(nets, axis=0)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    C, Q, F, FO = load_panels()
    ret = C / C.shift(1) - 1
    sig = C / C.shift(LB) - 1
    print('panel', C.shape, C.index.min().date(), C.index.max().date(), flush=True)

    def sl(a, b):
        return {'C': C.loc[a:b], 'ret': ret.loc[a:b], 'F': F.loc[a:b], 'FO': FO.loc[a:b]}

    u = uni45()
    names = [x + 'USDT' for x in u]
    print('registry universe found', sum(c in C.columns for c in names), 'of', len(names), flush=True)

    pa, pb = PAR_WIN
    rows_p, _ = run_all(sl(pa, pb), COST, 0, pd.Timestamp(pa), sig.loc[pa:pb],
                        registry_mask(C, names).loc[pa:pb])
    rel = rows_p[0]['cagr'] / REF_CAGR - 1
    gate = abs(rel) <= 0.25
    parity = {'window': list(PAR_WIN), 'ref_cagr_78': REF_CAGR, 'ref_calmar_78': 0.90,
              'offset0_cagr': rows_p[0]['cagr'], 'offset0_calmar': rows_p[0]['calmar'],
              'offset0_sharpe': rows_p[0]['sharpe'], 'offset0_mdd': rows_p[0]['mdd'],
              'avg3_cagr': float(np.mean([r['cagr'] for r in rows_p])),
              'rel_diff_offset0_cagr': float(rel), 'gate_pass': bool(gate), 'rows': rows_p}
    (OUT / 'parity.json').write_text(json.dumps(parity, indent=1, ensure_ascii=False))
    print('PARITY offset0 cagr %.4f vs 0.192 rel %+.3f gate %s' % (rows_p[0]['cagr'], rel, gate), flush=True)
    if not gate:
        res = {'verdict': 'NOT_EVALUABLE', 'reason': 'parity gate failed', 'parity': parity}
        (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
        print('NOT_EVALUABLE', flush=True)
        return

    a, b = MAIN_WIN
    Ww = sl(a, b)
    sig_w = sig.loc[a:b]
    mask_w = pit_mask(C, Q).loc[a:b]
    anchor = pd.Timestamp(a)
    rows10, avg10 = run_all(Ww, 0.001, 0, anchor, sig_w, mask_w)
    rows20, _ = run_all(Ww, 0.002, 0, anchor, sig_w, mask_w)
    rowsd, _ = run_all(Ww, 0.001, 1, anchor, sig_w, mask_w)
    obs = float(np.mean([r['cagr'] for r in rows10]))
    rng = np.random.default_rng(SEED)
    vals = sig_w.to_numpy(float)
    null = []
    for _ in range(NULL_N):
        sh = int(rng.integers(1, len(sig_w)))
        sdf = pd.DataFrame(np.roll(vals, sh, axis=0), index=sig_w.index, columns=sig_w.columns)
        rs, _ = run_all(Ww, 0.001, 0, anchor, sdf, mask_w)
        null.append(float(np.mean([r['cagr'] for r in rs])))
    null = np.array(null)
    p = (1 + int((null >= obs).sum())) / (NULL_N + 1)
    print('MAIN obs avg cagr %.4f p %.4f' % (obs, p), flush=True)

    btc = ret.loc[a:b, 'BTCUSDT'].fillna(0.0).to_numpy(float)
    dates = sig_w.index
    btc_m = metrics(btc, dates)
    half_m = metrics(0.5 * btc + 0.5 * avg10, dates)
    g1 = float(np.mean([r['total'] for r in rows10])) > 0
    g2 = float(np.mean([r['total'] for r in rows20])) > 0
    g3 = float(np.mean([r['total'] for r in rowsd])) > 0
    g4 = p < 0.05
    verdict = 'FORWARD_CANDIDATE' if (g1 and g2 and g3 and g4) else 'REJECT'
    cnt = mask_w.sum(axis=1)
    res = {
        'verdict': verdict, 'label': 'OUT_OF_SAMPLE_BACKWARD', 'window': list(MAIN_WIN),
        'criteria': {'net_gt0_10bp_avg_total': g1, 'net_gt0_20bp_avg_total': g2,
                     'net_gt0_delay1d_avg_total': g3, 'p_lt_0_05': g4},
        'null': {'n': NULL_N, 'statistic': 'mean over offsets of annualised net CAGR at 10bp',
                 'observed': obs, 'p_one_sided': p, 'null_mean': float(null.mean()),
                 'null_p95': float(np.percentile(null, 95))},
        'main_10bp': {'rows': rows10, 'avg_cagr': obs,
                      'avg_total': float(np.mean([r['total'] for r in rows10]))},
        'cost_20bp': {'rows': rows20}, 'delay_1d_10bp': {'rows': rowsd},
        'reported_not_deciding': {'btc_hold': btc_m, 'btc_plus_half_sleeve': half_m},
        'universe_size_per_day': {'min': int(cnt.min()), 'mean': float(cnt.mean()), 'max': int(cnt.max())},
        'parity': parity,
        'deviations': [
            'parity uses daily 1d archive bars; registry 78 used 1h bars aggregated to days',
            'PIT universe excludes stablecoins (USDC/BUSD/TUSD/FDUSD/USDP/DAI/EUR/GBP/AUD/USTC) and BTCDOM/DEFI index contracts; list fixed before the run',
            'null is one common circular shift of the signal panel within the window; statistic not fixed by the prereg, chosen as offset-averaged CAGR',
            'stopped-trading coin closed at last close with cost; survivors rescaled to neutral (registry convention)',
            'signal history from 2020-01 used for warmup; no positions before 2020-03-01',
        ],
    }
    (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print('VERDICT', verdict, 'gates', g1, g2, g3, g4, flush=True)


if __name__ == '__main__':
    main()
