"""Bounded snapshot preparation only. No scores."""
from io import BytesIO
import json
import numpy as np
from ba5_common import atomic, data
from z39_data import load

JOB = "cache/z44_20261214/job_r55"


def prepare(phase):
    if phase == "A":
        path = data("external/binance_vision_2017_2019/panel/coin_pre2020_daily.npz")
        with np.load(path, allow_pickle=False) as a:
            dates = a["dates_ms"].astype("datetime64[ms]").astype("datetime64[D]")
            if not np.array_equal(dates, np.arange("2017-08-17", "2020-01-01", dtype="datetime64[D]")):
                raise ValueError("A dates")
            names = json.loads(a["meta"].tobytes())["symbols"]
            o, c, ok, eligible, retire = [a[k] for k in ("opens", "closes", "tradable", "eligible", "retire")]
            i = names.index("BTCUSDT")
            spot = np.column_stack((o[:, i], c[:, i]))
            fund = np.zeros((len(o), 3, len(names)))
    else:
        m = load({"B": "early", "C": "train"}[phase])
        p, start = m.panel, m.start+1
        dates = p.dates[start:].tz_localize(None).to_numpy().astype("datetime64[D]")
        names = list(p.symbols[:-1])
        o, c, ok, eligible, retire = [getattr(p, k)[start:, :-1] for k in
                                      ("opens", "closes", "tradable", "eligible", "retire")]
        spot = np.column_stack((p.opens[start:, -1], p.closes[start:, -1]))
        fund = p.settlements[start:, :, :-1]
    buf = BytesIO()
    np.savez_compressed(buf, dates=dates, names=names, o=o, c=c, ok=ok, eligible=eligible,
                        retire=retire, spot=spot, fund=fund)
    atomic(data(JOB)/"inputs"/f"{phase}.npz", buf.getvalue())
    print(phase, o.shape, np.isfinite(spot).all(), ok[-1].sum(), ok.any(0).sum(), flush=True)


if __name__ == "__main__":
    data(JOB+"/inputs").mkdir(parents=True, exist_ok=True)
    for sample in "CBA":
        prepare(sample)
