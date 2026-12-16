"""T1 package -> DEV 1-minute panel (npz). Missing bars stay NaN (no interpolation). CONFIRM rows never enter.

Usage: t2_adapter.py SRC_DIR OUT_NPZ
SRC_DIR holds bars/1m/{crypto_perp,crypto_spot}.parquet, funding/{funding_minute_grid}.parquet.
Funding rule (prereg v3 s.3): settlement minute M = minute where last_next_funding_ts_ms changes and equals M;
paid rate = last_funding_rate at minute M-1.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import t2_core as C  # noqa: E402

BASES = ("BTC", "ETH", "BNB", "SOL", "XRP", "DOGE")
DEV0 = C.DEV_START_MS
DEV1 = C.CONFIRM_START_MS  # exclusive
N = (DEV1 - DEV0) // C.MS_MIN


def pivot_bars(path, value_col):
    t = pq.read_table(path, columns=["symbol", "bar_open_ms", value_col]).to_pandas()
    t = t[(t.bar_open_ms >= DEV0) & (t.bar_open_ms < DEV1)]
    if (t.bar_open_ms % C.MS_MIN != 0).any():
        raise ValueError("bar_open_ms not minute-aligned")
    if t.duplicated(["symbol", "bar_open_ms"]).any():
        raise ValueError("duplicate bars")
    out = np.full((N, len(BASES)), np.nan)
    for j, b in enumerate(BASES):
        g = t[t.symbol == b]
        idx = (g.bar_open_ms.to_numpy() - DEV0) // C.MS_MIN
        out[idx, j] = g[value_col].to_numpy()
    return out


def funding(path):
    t = pq.read_table(path, columns=["symbol", "minute_open_ms", "last_funding_rate",
                                     "last_next_funding_ts_ms"]).to_pandas()
    out = np.zeros((N, len(BASES)))
    events = {}
    for j, b in enumerate(BASES):
        g = t[(t.symbol == b) & (t.minute_open_ms >= DEV0) & (t.minute_open_ms < DEV1)]
        g = g.sort_values("minute_open_ms")
        mins = g.minute_open_ms.to_numpy()
        rate = g.last_funding_rate.to_numpy()
        nxt = g.last_next_funding_ts_ms.to_numpy()
        if len(mins) != N or np.any(np.diff(mins) != C.MS_MIN):
            raise ValueError(f"{b} funding grid is not the DEV minute grid")
        k = 0
        for i in range(1, len(mins)):
            if nxt[i] != nxt[i - 1] and nxt[i - 1] == mins[i]:
                m = (mins[i] - DEV0) // C.MS_MIN  # settlement minute index inside DEV
                if m >= 0 and m < N:
                    out[m, j] = rate[i - 1]
                    k += 1
        events[b] = k
    return out, events


def main(src, out):
    src = Path(src)
    perp_o = pivot_bars(src / "bars/1m/crypto_perp.parquet", "open")
    perp_c = pivot_bars(src / "bars/1m/crypto_perp.parquet", "close")
    spot_c = pivot_bars(src / "bars/1m/crypto_spot.parquet", "close")
    fund, events = funding(src / "funding/funding_minute_grid.parquet")
    # bar missing in any stream -> NaN in every stream for that minute (joint observation rule)
    miss = np.isnan(perp_o) | np.isnan(perp_c) | np.isnan(spot_c)
    perp_o[miss] = np.nan
    perp_c[miss] = np.nan
    spot_c[miss] = np.nan
    ts = DEV0 + np.arange(N, dtype=np.int64) * C.MS_MIN
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, ts=ts, symbols=np.array(C.SYMBOLS), open=perp_o, close=perp_c,
                        spot_close=spot_c, funding=fund)
    summary = dict(minutes=N, missing_minutes_any=int(miss.any(1).sum()),
                   missing_per_symbol={b: int(miss[:, j].sum()) for j, b in enumerate(BASES)},
                   settlements=events, funding_nonzero=int((fund != 0).sum()), out=str(out))
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
