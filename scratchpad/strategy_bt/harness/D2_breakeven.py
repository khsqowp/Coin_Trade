import sys
sys.path.insert(0, "/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/a3_007")
import numpy as np, A3_engine as A3
A = A3.load_real("/home/noroot/CODE/Coin_Trade/trading_data/cache/goal_20261223/jobsrc/a3_007/data")
# A4 C1 cost 2.227% of equity over 1218 trading days; notional share of equity = 1/2.2
yrs = 1218/365.25; cost_yr = 0.022274/yrs; be = cost_yr/(1/2.2)/365.25
print("breakeven_daily_funding_per_notional(cost only, cash earns 0) = %.6f ; cost_per_yr_equity=%.4f" % (be, cost_yr))
for name in ("BTC","ETH"):
    F = A[name]["Fday"]
    for y,(a,b) in {"2020H2":(182,365),"2021":(366,730),"2022":(731,1095),"2023":(1096,1399)}.items():
        x = F[a:b+1]; print(name, y, "mean_daily %.6f" % x.mean(), "share_days_above_BE %.3f" % (x>be).mean(), "gross_fund_yr_equity %.4f" % (x.mean()*365.25/2.2))
    tot = F[182:1400]; s2021 = F[182:731].sum()
    print(name, "share of trade-window funding sum in 2020H2+2021 = %.3f" % (s2021/tot.sum()))
