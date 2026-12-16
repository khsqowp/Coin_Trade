"""Synthetic smoke panel: 2 DEV days + 1 CONFIRM day (CONFIRM rows must be dropped by the loader)."""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import t2_core as C  # noqa: E402

out = HERE / "t2_test_scratch"
out.mkdir(exist_ok=True)
T = 3 * 1440
rng = np.random.default_rng(42)
S = 6
lr = rng.normal(0.0, 0.002, size=(T, S))
c = 100 * np.exp(np.cumsum(lr, axis=0))
o = np.vstack([c[:1], c[:-1]])
sc = c * np.exp(rng.normal(0, 1e-4, size=(T, S)))
fund = np.zeros((T, S))
fund[::480] = 1e-4
start = C.CONFIRM_START_MS - 2 * C.MS_DAY  # two DEV days then one CONFIRM day
ts = start + np.arange(T, dtype=np.int64) * C.MS_MIN
path = out / "smoke_panel.npz"
np.savez(path, ts=ts, symbols=np.array(C.SYMBOLS), open=o, close=c, spot_close=sc, funding=fund)
print(path, T, flush=True)
