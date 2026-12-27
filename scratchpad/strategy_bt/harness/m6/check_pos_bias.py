"""Look-ahead check for positioning NaN pattern. Among (t, name) with elig100 at t and not in elig45 at t, compare P(elig45 at t+7d)
for rows where all positioning features are NaN vs present. Also prints positioning NaN share by year over elig100 rows."""
import os
from pathlib import Path

import numpy as np
import pandas as pd

TD = Path(os.environ['TRADING_DATA_DIR'])
P = np.load(TD / 'cache/m6/panel.npz')
feat, grp = P['feat'], P['group']
pc = np.nonzero(grp == 'positioning')[0]
t = P['t']
X = P['X']
e100, e45 = P['elig100'], P['elig45']
step = 42  # 4h grid: 7 days
ok = np.zeros(len(t), bool)
ok[:-step] = (t[step:] - t[:-step]) == 7 * 86400
i = np.nonzero(ok)[0]
j = i + step
nanall = np.all(np.isnan(X[:, :, pc]), axis=2)  # (T,N)
base = e100[i] & ~e45[i]
pres = ~nanall[i]
for name, mask in (('positioning all-NaN', nanall[i]), ('positioning present', pres)):
    m = base & (mask if 'all-NaN' in name else pres)
    print(f'{name}: n={int(m.sum())} P(elig45 at t+7d)={e45[j][m].mean():.4f}', flush=True)
yrs = pd.to_datetime(t, unit='s').year.to_numpy()
for y in np.unique(yrs):
    m = yrs == y
    e = e100[m]
    print(y, 'positioning NaN share (all positioning features NaN) over elig100 rows: %.3f' % nanall[m][e].mean(),
          '| mean share of positioning cells NaN: %.3f' % np.isnan(X[m][e][:, pc]).mean(), flush=True)
