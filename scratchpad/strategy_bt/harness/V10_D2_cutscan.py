import sys
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness")
import V10_D2 as V
import app.new_strategy_precision as P
import pandas as pd
frames, _ = V.load_frames()
for cut in ["2026-10-31", "2026-11-01", "2026-11-05", "2026-11-10", "2026-11-15", "2026-11-20", "2026-11-30"]:
    e = pd.Timestamp(cut, tz="UTC")
    fr = {k: v[v.index < e] for k, v in frames.items()}
    var = P.variants_for(P.CANDIDATES[5], fr["BTC"]["Close"])[0]
    full = P.simulate_market_neutral(P._prepare(fr, var), 8, 20)
    bl = P.simulate_market_neutral(P._prepare(fr, var), 8, 20, start=P.TEST_START)
    print(cut, "cagr", round(full["cagr"], 2), "mdd", round(full["mdd"], 2), "sh", round(full["sharpe"], 2),
          "trades", full["trades"], "y2026", round(full["yearly_returns"].get(2026, 0), 2),
          "blind", round(bl["cagr"], 2), round(bl["mdd"], 2), flush=True)
