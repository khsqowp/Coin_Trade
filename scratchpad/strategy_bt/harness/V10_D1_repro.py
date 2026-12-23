"""D1 reproduction: round-14 winner (donchian, lookback 70, hold 25, btc hysteresis 0.03, inverse-vol) on the rebuilt cache."""
import json, sys
sys.path.insert(0, '/home/noroot/CODE/Coin_Trade')
from app import crypto_round12_research as old
from app.crypto_round13_extension import build
from app.technical_portfolio_engine import simulate_portfolio
CONFIG = {"family": "donchian", "btc_hysteresis": 0.03, "sizing": "inverse_vol", "target_vol": 1.0,
          "weight_cap": 0.25, "params": {"lookback": 70}, "hold_days": 25}
frames, manifest, skipped = old.load_data()
print('loaded', len(frames), 'skipped', skipped)
p, kw, state = build(frames, CONFIG)
full = simulate_portfolio(p, return_trace=True, **kw)
m = old.summary(full)
print(json.dumps({k: round(float(v), 4) for k, v in m.items() if isinstance(v, (int, float))}))
