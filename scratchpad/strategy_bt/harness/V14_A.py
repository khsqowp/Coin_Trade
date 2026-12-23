"""V14-A runner (docs/research/V14_PREREG_rotation_pit.md, commit 64d840e).
Parity: registry 78 baseline on the fixed list 2022-01-01..2026-10-09 (offsets averaged, 25 percent relative gate).
Main: point-in-time top-45 universe, 2023-11-01..2026-11-30, run once. Engine: V12_mom (verified by reading).
Writes under trading_data/cache/v14_20261223/A."""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, '/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness')
import V12_mom as V  # noqa: E402

OUT = V.ROOT / 'trading_data/cache/v14_20261223/A'
PAR_WIN = ('2022-01-01', '2026-10-09')
MAIN_WIN = ('2023-11-01', '2026-11-30')
REP_WIN = ('2022-01-01', '2023-10-31')
COST10, COST20 = 0.001, 0.002


def cagr_avg(rows):
    return float(np.mean([r['cagr'] for r in rows]))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    C, Q, F, FO = V.load_panels()
    ret = C / C.shift(1) - 1
    sig = C / C.shift(V.LB) - 1
    names = [x + 'USDT' for x in V.uni45()]
    print('panel', C.shape, C.index.min().date(), C.index.max().date(), flush=True)
    print('registry universe found', sum(c in C.columns for c in names), 'of', len(names), flush=True)

    def sl(a, b):
        return {'C': C.loc[a:b], 'ret': ret.loc[a:b], 'F': F.loc[a:b], 'FO': FO.loc[a:b]}

    fixed = V.registry_mask(C, names)
    pa, pb = PAR_WIN
    rows_p, _ = V.run_all(sl(pa, pb), V.COST, 0, pd.Timestamp(pa), sig.loc[pa:pb], fixed.loc[pa:pb])
    avg_p = cagr_avg(rows_p)
    rel = avg_p / V.REF_CAGR - 1
    gate = abs(rel) <= 0.25
    parity = {'window': list(PAR_WIN), 'ref_cagr_78': V.REF_CAGR, 'avg3_cagr': avg_p,
              'offset0_cagr': rows_p[0]['cagr'], 'rel_diff_avg3_cagr': float(rel),
              'gate_pass': bool(gate), 'rows': rows_p}
    (OUT / 'parity.json').write_text(json.dumps(parity, indent=1, ensure_ascii=False))
    print('PARITY avg3 cagr %.4f offset0 %.4f vs 0.192 rel %+.3f gate %s'
          % (avg_p, rows_p[0]['cagr'], rel, gate), flush=True)
    if not gate:
        res = {'verdict': 'NOT_EVALUABLE', 'reason': 'parity gate failed', 'parity': parity}
        (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
        print('NOT_EVALUABLE', flush=True)
        return

    a, b = MAIN_WIN
    Ww = sl(a, b)
    anchor = pd.Timestamp(a)
    mask_w = V.pit_mask(C, Q).loc[a:b]
    excl = [c for c in mask_w.columns if c in V.EXCL or c.startswith(V.EXCL_PREFIX)]
    assert not mask_w[excl].values.any(), 'excluded symbol in PIT universe'
    cnt = mask_w.sum(axis=1)
    assert int(cnt.max()) <= 45, 'PIT universe larger than 45'
    rows10, net10 = V.run_all(Ww, COST10, 0, anchor, sig.loc[a:b], mask_w)
    rows20, net20 = V.run_all(Ww, COST20, 0, anchor, sig.loc[a:b], mask_w)
    dates = C.loc[a:b].index
    btc = ret.loc[a:b, 'BTCUSDT'].fillna(0.0).to_numpy(float)
    btc_m = V.metrics(btc, dates)
    c10, c20 = cagr_avg(rows10), cagr_avg(rows20)
    half10 = V.metrics(0.5 * btc + 0.5 * net10, dates)
    half20 = V.metrics(0.5 * btc + 0.5 * net20, dates)
    reasons = []
    if c10 <= 0:
        reasons.append('net CAGR <= 0 at 10bp')
    if c20 <= 0:
        reasons.append('net CAGR <= 0 at 20bp')
    if half10['cagr'] < btc_m['cagr']:
        reasons.append('BTC+half sleeve CAGR < BTC at 10bp')
    if half20['cagr'] < btc_m['cagr']:
        reasons.append('BTC+half sleeve CAGR < BTC at 20bp')
    verdict = 'REJECT' if reasons else 'FORWARD_CANDIDATE'
    print('MAIN cagr10 %.4f cagr20 %.4f btc %.4f half10 %.4f half20 %.4f -> %s'
          % (c10, c20, btc_m['cagr'], half10['cagr'], half20['cagr'], verdict), flush=True)

    ra, rb = REP_WIN
    rep_rows, rep_net = V.run_all(sl(ra, rb), COST10, 0, pd.Timestamp(ra), sig.loc[ra:rb], fixed.loc[ra:rb])
    rep = V.metrics(rep_net, C.loc[ra:rb].index)
    rep['cagr_avg_offsets'] = cagr_avg(rep_rows)
    main_m = V.metrics(net10, dates)
    res = {
        'verdict': verdict, 'reasons': reasons, 'label': 'KILL_TEST_NOT_FORWARD',
        'window': list(MAIN_WIN),
        'net_cagr_10bp_avg_offsets': c10, 'net_cagr_20bp_avg_offsets': c20,
        'btc_hold': btc_m, 'btc_plus_half_sleeve_10bp': half10, 'btc_plus_half_sleeve_20bp': half20,
        'main_10bp_rows': rows10, 'main_20bp_rows': rows20,
        'main_10bp_avg_net_series': main_m,
        'reported_not_deciding': {'window': list(REP_WIN), 'fixed_list_10bp': rep, 'rows': rep_rows},
        'universe_size_per_day': {'min': int(cnt.min()), 'mean': float(cnt.mean()), 'max': int(cnt.max())},
        'parity': parity,
        'deviations': [
            'PIT universe mask from V12_mom.pit_mask (V12 prereg rules); no delay test (not in V14 criteria)',
            'parity gate uses offsets-averaged CAGR (prereg: all offsets averaged); offset0 also reported',
            'stopped-trading coin closed at last close (V12 convention): its final-day return is set to 0',
            'extra public downloads (binance_v14a) not needed: 1d archives cover 2026-11',
        ],
    }
    (OUT / 'result.json').write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float))
    print('VERDICT', verdict, reasons, flush=True)


if __name__ == '__main__':
    main()
