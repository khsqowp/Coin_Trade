#!/usr/bin/env python3
"""V65 adversarial audit of V62_DIAG and the F18 TRAIN addendum. TRAIN only: archive months <= 2023-10, filtered by
file name before opening (klines and funding); the forward store is pointed at a non-existent dir so it is never read."""
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_f17 as P  # noqa: E402  F17/F18 rule contexts
F, FSR, V = P.F, P.FSR, P.V

F.FWD = Path('/nonexistent_v65')  # funding_frames would otherwise open forward-period csv files
TD = Path(os.environ['TRADING_DATA_DIR'])
OUT = TD / 'cache/v65_audit'
TRAIN = lambda ym: ym <= (2023, 10)  # noqa: E731
FEE = 0.001


def summary(net, idx, keep=None):
    keep = np.ones(len(idx), bool) if keep is None else keep
    n, d = net[keep], idx[keep]
    t, p, nb = F.block_test(n, d, *F.FULL)
    out = {h: round(100 * F.cell_ret(n, d, *r), 1) for h, r in (('full', F.FULL), ('H1', F.H1), ('H2', F.H2))}
    return dict(out, t=round(t, 2), p=round(p, 4), blocks=nb)


def funding_runs(idx, cols, frames, Fv, Hv):
    out, nets = {}, {}
    for name in ('F17', 'F18'):
        for lab, fv in (('zero', np.zeros_like(Fv)), ('funding', Fv)):
            with P.rule_ctx(P.RULES[name]):
                res = F.run_engine(idx, cols, frames, fv, Hv, 'prereg')
                it = F.check_items(res, idx)
            it['held_name_days_without_funding'] = int(res['next_open']['nofund'].sum())
            it['cum'] = {f'{lag}|{fk}': summary(F.net_of(res[lag], fee), idx) for lag in F.LAGS for fk, fee in F.FEES.items()}
            out[f'{name}|{lab}'] = it
            nets[f'{name}|{lab}'] = F.net_of(res['next_open'], FEE)
    m = F.window(idx, *F.FULL)
    for lab in ('zero', 'funding'):
        out[f'corr|{lab}'] = float(np.corrcoef(nets[f'F17|{lab}'][m], nets[f'F18|{lab}'][m])[0, 1])
    return out


def book(idx, cols, frames, Fv):
    """F17 with the V42 missing-open rule (the one behind 291%), keeping per-name daily contributions."""
    dec = [t for t in idx if t >= F.ANCHOR and (t - F.ANCHOR).days % F.REB == 0 and t + pd.Timedelta(days=2) <= idx[-1]]
    S = (frames['tbqv'] / frames['qv']).where(frames['qv'] > 0)
    M = FSR.pit_mask(frames['close'], frames['qv'], 'f12')
    tg = F.targets(S.rolling(F.W, min_periods=F.W).mean(), M, dec, cols)
    Ov = frames['open'].to_numpy(float)
    T, n = Ov.shape
    fills = {idx.get_loc(t + pd.Timedelta(days=1)): t for t in dec}
    w = np.zeros(n)
    W, C, turn = np.zeros((T, n)), np.zeros((T, n)), np.zeros(T)
    for k in range(T - 1):
        if k in fills:
            turn[k] = np.abs(tg[fills[k]] - w).sum()
            w = tg[fills[k]]
        with np.errstate(all='ignore'):
            ok = np.isfinite(Ov[k]) & np.isfinite(Ov[k + 1]) & (Ov[k] > 0)
            C[k] = w * np.where(ok, Ov[k + 1] / np.where(ok, Ov[k], 1.0) - 1, 0.0)
        W[k] = w
    return dec, tg, fills, W, C - W * Fv, turn


def name_weeks(idx, cols, dec, tg, fills, contrib, turn, med):
    ks = sorted(fills)
    prev, rows = np.zeros(len(cols)), []
    for k, end in zip(ks, ks[1:] + [len(idx)]):
        t = fills[k]
        e, s = tg[t], contrib[k:end].sum(0)
        for i in np.flatnonzero(e):
            rows.append((k, end, i, t, cols[i], float(s[i] - FEE * abs(e[i] - prev[i])), med.at[t, cols[i]]))
        prev = e
    return pd.DataFrame(rows, columns=['k', 'end', 'i', 'dec', 'name', 'net', 'med'])


def drop_rows(contrib, rows):
    c = contrib.copy()
    for r in rows.itertuples():
        c[r.k:r.end, r.i] = 0.0  # position never held; its fee is left in
    return c.sum(1)


def drifted(idx, frames, tg, fills, Fv):
    """Same targets, but units held between weekly fills (no free daily re-balance); fee on actual traded notional."""
    px = frames['open'].where(frames['open'] > 0).fillna(frames['close'].ffill().shift(1)).ffill().to_numpy(float)
    can = (frames['open'] > 0).to_numpy()
    T, n = px.shape
    u, E, net = np.zeros(n), 1.0, np.zeros(T)
    for k in range(T - 1):
        E0, p, p1 = E, np.nan_to_num(px[k]), np.nan_to_num(px[k + 1])
        if k in fills:
            w = np.where(can[k], tg[fills[k]], 0.0)
            E -= FEE * np.abs(w * E - u * p).sum()
            u = np.where(w != 0, w * E / np.where(p > 0, p, 1.0), 0.0)
        E += float(u @ (p1 - p)) - float((u * p) @ Fv[k])
        assert E > 0
        net[k] = E / E0 - 1
    return net


def midnight_funding(idx, cols):
    """Rate of the 00:00 UTC print per day and symbol (archive <= 2023-10)."""
    out = np.zeros((len(idx), len(cols)))
    pos = {c: i for i, c in enumerate(cols)}
    for f in sorted(F.FARCH.iterdir()):
        m = re.match(r'^(.+?)-fundingRate-(\d{4})-(\d{2})\.zip$', f.name)
        if m and m.group(1) in pos and TRAIN((int(m.group(2)), int(m.group(3)))):
            d = V.read_zip(f, [0, 2], ['ts', 'rate'])
            d = d[(d['ts'].astype('int64') % 86_400_000 < 3_600_000) & d.index.isin(idx)]
            out[idx.get_indexer(d.index), pos[m.group(1)]] = d['rate'].to_numpy()
    return out


def main():
    per = F.kline_parts(P.univ_keep, TRAIN, False, F.TRAIN_END)
    idx = pd.date_range(min(d.index.min() for d in per.values()), F.TRAIN_END, freq='D')
    cols, frames = F.frames_of(per, idx)
    Fv, Fcnt = F.funding_frames(lambda s: s in per, TRAIN, idx, cols, F.TRAIN_END)
    res = {'data_max': str(idx[-1].date()), 'symbols': len(cols), 'funding_runs': funding_runs(idx, cols, frames, Fv, Fcnt > 0)}

    dec, tg, fills, W, contrib, turn = book(idx, cols, frames, Fv)
    net = contrib.sum(1) - FEE * turn
    base = summary(net, idx)
    assert (base['full'], base['H1'], base['H2']) == (291.0, 165.8, 47.1), base  # reproduces V42 / V62
    C, Q = frames['close'], frames['qv']
    have = C.notna() & (C.notna().cumsum() >= 30)
    med = Q.where(have).rolling(30, min_periods=30).median().where(have)
    R = name_weeks(idx, cols, dec, tg, fills, contrib, turn, med)
    assert len(R) == 3720, len(R)
    order = R.sort_values('net', ascending=False)

    nf = (W != 0) & (Fcnt == 0)
    res['held_without_funding'] = {'name_days': int(nf.sum()), 'held_name_days': int((W != 0).sum()),
                                   'with_price_move': int((nf & (contrib != 0)).sum()), 'abs_price_pnl_pp': round(100 * float(np.abs(contrib[nf]).sum()), 1),
                                   'price_pnl_pp': round(100 * float(contrib[nf].sum()), 1),
                                   'top_symbols': {cols[i]: int(nf[:, i].sum()) for i in np.argsort(-nf.sum(0))[:8]}}

    conc = {'base': base}
    for N in (10, 30):
        conc[f'drop_top{N}'] = summary(drop_rows(contrib, order.head(N)) - FEE * turn, idx)
        conc[f'drop_top{N}_and_bottom{N}'] = summary(drop_rows(contrib, pd.concat([order.head(N), order.tail(N)])) - FEE * turn, idx)
    m = F.window(idx, *F.FULL)
    for q in idx[m].to_period('Q').unique():
        conc[f'drop_{q}'] = summary(net, idx, np.asarray(idx.to_period('Q') != q))
    jf = np.asarray((idx >= '2021-01-01') & (idx <= '2021-02-28'))
    conc['drop_2021-01..02'] = summary(net, idx, ~jf)
    conc['drop_2021-01..02_and_top10'] = summary(drop_rows(contrib, order.head(10)) - FEE * turn, idx, ~jf)
    res['concentration'] = conc

    half = np.where(R.dec <= F.H1[1], 'H1', 'H2')
    top = order.head(10)
    res['v62_top10_check'] = {'full_top10_pp': round(100 * top.net.sum(), 1), 'full_top10_in_H1': int((top.dec <= F.H1[1]).sum()),
                              'remaining_pp': {h: round(100 * (R.net[half == h].sum() - top.net[(top.dec <= F.H1[1]) == (h == 'H1')].sum()), 1)
                                               for h in ('H1', 'H2')}}
    # liquidity terciles ranked inside each decision date (point in time), instead of full-sample dollar cuts
    R['pit'] = np.ceil(R.groupby('dec').med.rank(pct=True, method='first') * 3).astype(int)
    res['pit_terciles_net_pp'] = {f'{h}|T{t}': [round(100 * g.net.sum(), 1), int(len(g))] for (h, t), g in R.groupby([half, 'pit'])}

    res['drifted_weights'] = summary(drifted(idx, frames, tg, fills, Fv), idx)

    # the 00:00 print on a fill day belongs to the old book (orders go in after it), the engine gives it to the new one
    F0 = midnight_funding(idx, cols)
    adj = np.zeros(len(idx))
    for k in fills:
        old = W[k - 1] if k else 0 * W[k]
        adj[k] = (W[k] - old) @ F0[k]
    res['midnight_print_to_old_book'] = dict(summary(net + adj, idx), sum_pp=round(100 * adj[m].sum(), 2))

    # 1m impact (V62 model, Y = 1.04) with order size fixed in USD vs growing with the book
    sig = np.log(C.where(C > 0)).diff().rolling(30, min_periods=30).std(ddof=1)
    cost, prev, unpriced = np.zeros(len(idx)), np.zeros(len(cols)), 0
    for k in sorted(fills):
        t = fills[k]
        dw = np.abs(tg[t] - prev)
        with np.errstate(all='ignore'):
            x = 1.04 * dw * sig.loc[t].to_numpy() * np.sqrt(1e6 * dw / med.loc[t].to_numpy())
        unpriced += int(((dw > 0) & ~np.isfinite(x)).sum())
        cost[k], prev = np.nansum(x[dw > 0]), tg[t]
    eq = np.ones(len(idx))
    grown = np.zeros(len(idx))
    for k in range(len(idx)):
        grown[k] = net[k] - cost[k] * np.sqrt(eq[k])
        eq[k + 1 if k + 1 < len(idx) else k] = eq[k] * (1 + grown[k])
    res['impact_1m'] = {'fixed_usd': summary(net - cost, idx), 'compounding_account': summary(grown, idx), 'unpriced_trades': unpriced}

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'results.json').write_text(json.dumps(res, indent=1, default=float), encoding='utf-8')
    for k, v in res['funding_runs'].items():
        if isinstance(v, dict):
            print(k, {a: round(v[a], 4) for a in ('cell|10bp|next_open|H1', 'cell|10bp|next_open|H2', 'cell|20bp|next_open|H1', 'cell|20bp|next_open|H2',
                                                  'cell|10bp|plus1d|H1', 'cell|10bp|plus1d|H2', 'block_t', 'block_p', 'gross_full', 'funding_full_sum',
                                                  'avg_turnover_per_reb', 'held_name_days_without_funding')}, v['cum']['next_open|10bp'])
        else:
            print(k, v)
    for k, v in conc.items():
        print(k, v)
    print(json.dumps({k: res[k] for k in res if k not in ('funding_runs', 'concentration')}))
    print(order.head(10)[['dec', 'name', 'net']].to_string(index=False))


if __name__ == '__main__':
    main()
