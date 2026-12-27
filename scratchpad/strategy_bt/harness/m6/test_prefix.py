"""Prefix-invariance self-test: build the panel with two data cuts and check that every row before the earlier cut is identical.
X and elig100/elig45 must match for t < CA; px needs t+1h < CA, fund needs t+5h < CA (their fill data lies after the cut otherwise).
Build A is saved to a temporary npz before build B runs (memory cap); the temporary file is removed at the end."""
import gc
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import features as M  # noqa: E402

CA, CB = pd.Timestamp('2022-06-01'), pd.Timestamp('2023-06-01')


def same(a, b):
    return (a == b) | (np.isnan(a) & np.isnan(b))


def main():
    tmp = M.TD / 'cache/m6/prefix_A_tmp.npz'
    A = M.build(CA)
    A.pop('info')
    np.savez(tmp, **A)
    del A
    gc.collect()
    B = M.build(CB)
    B.pop('info')
    A = dict(np.load(tmp))
    ca = int(CA.value // 10**9)
    assert np.array_equal(A['feat'], B['feat']) and np.array_equal(A['sym'], B['sym'])
    ia = np.nonzero(A['t'] < ca)[0]
    ib = np.searchsorted(B['t'], A['t'][ia])
    assert np.array_equal(B['t'][ib], A['t'][ia]), 'time grids differ'
    bad_x, nn_x = 0, 0
    for s in range(0, len(ia), 400):
        xa = A['X'][ia[s:s + 400]]
        xb = B['X'][ib[s:s + 400]]
        bad_x += int((~same(xa, xb)).sum())
        nn_x += int(np.isfinite(xa).sum())
    bad_e = {k: int((A[k][ia] != B[k][ib]).sum()) for k in ('elig100', 'elig45')}
    i1 = np.nonzero(A['t'] + 3600 < ca)[0]
    j1 = np.searchsorted(B['t'], A['t'][i1])
    bad_px = int((~same(A['px'][i1], B['px'][j1])).sum())
    nn_px = int(np.isfinite(A['px'][i1]).sum())
    i5 = np.nonzero(A['t'] + 5 * 3600 < ca)[0]
    j5 = np.searchsorted(B['t'], A['t'][i5])
    bad_fu = int((~same(A['fund'][i5], B['fund'][j5])).sum())
    nn_fu = int(np.isfinite(A['fund'][i5]).sum())
    after = B['t'] >= ca
    print(f'rows before {CA.date()} compared: {ia.size} (X cells {A["X"][ia[:1]].size * ia.size}, non-NaN X cells {nn_x})')
    print('mismatches: X', bad_x, '| elig100', bad_e['elig100'], '| elig45', bad_e['elig45'],
          f'| px (t+1h<cut) {bad_px} of {i1.size} rows, {nn_px} non-NaN', f'| fund (t+5h<cut) {bad_fu}, {nn_fu} non-NaN', flush=True)
    print('build B after cut: px non-NaN', int(np.isfinite(B['px'][after]).sum()), 'elig100 cells', int(B['elig100'][after].sum()), flush=True)
    ok = bad_x == 0 and sum(bad_e.values()) == 0 and bad_px == 0 and bad_fu == 0 and nn_x > 0
    tmp.unlink()
    print('PREFIX_TEST', 'PASS' if ok else 'FAIL', flush=True)


if __name__ == '__main__':
    main()
