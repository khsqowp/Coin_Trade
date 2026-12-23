import sys
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness")
import V10_D2 as V
import app.new_strategy_precision as P
import pandas as pd
frames, skipped = V.load_frames()
fr = {k: v[v.index < V.PARITY_END] for k, v in frames.items()}
var = P.variants_for(P.CANDIDATES[5], fr["BTC"]["Close"])[0]
full = P.simulate_market_neutral(P._prepare(fr, var), 8, 20)
print("yearly", {k: round(v, 2) for k, v in full["yearly_returns"].items()})
print("trades", full["trades"], "start", full["start"], "end", full["end"])
for k, v in fr.items():
    if k in ("BTC", "ETH", "SOL"): print(k, v.index[0].date(), v.index[-1].date(), len(v))
