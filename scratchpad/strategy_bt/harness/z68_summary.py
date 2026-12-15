"""Summarize z68_result.json into stage counts and tables (reads only the result file)."""
import json
import os
import sys

import numpy as np

P = os.path.join(os.environ["TRADING_DATA_DIR"], "z68_out", "z68_result.json")
R = json.load(open(P))
E = ["E1", "E2", "E3"]
cells = R["cells"]
n = len(cells)
reg = np.array([not c.startswith("FREE") for c in cells])
ev = R["eras"]
dS6 = np.array([ev[e]["dS6"] for e in E])
dC6 = np.array([ev[e]["dC6"] for e in E])
dSv = np.array([ev[e]["dSv"] for e in E])
dS12 = np.array([ev[e]["dS12"] for e in E])
dC12 = np.array([ev[e]["dC12"] for e in E])
S1 = ((dS6 > 0) & (dC6 > 0)).all(axis=0)
S1b = (dSv > 0).all(axis=0)
DR = []
for e in E:
    for k, v in ev[e]["DR"].items():
        DR.append((k, np.array(v)))
S2 = np.all([v >= 15 for _, v in DR], axis=0)
pA = np.array(R["pA"])
pB = np.array(R["pB"], dtype=float)
S3A = pA < 0.05
S3B = np.where(reg, np.nan_to_num(pB, nan=1.0) < 0.05, True)
S4 = ((dS12 > 0) & (dC12 > 0)).all(axis=0)
A1 = S1
A2 = A1 & S1b
A3 = A2 & S2
A4 = A3 & S3A
A5 = A4 & S3B
A6 = A5 & S4
print("B", R["B"], "cells", n, "regime-on", int(reg.sum()))
print("stage marginal and cumulative counts (of 144)")
for lab, m, c in [("S1 matched excess all eras (dS>0,dC>0)", S1, A1), ("S1b vol-matched dS>0 all eras", S1b, A2),
                  ("S2 bear DR>=15pp all 4 episodes", S2, A3), ("S3a FWER Null A p<0.05", S3A, A4),
                  ("S3b FWER Null B p<0.05 (regime 128)", S3B, A5), ("S4 cost 12bp S1", S4, A6)]:
    print(f"  {lab}: marginal {int(m.sum())}, cumulative {int(c.sum())}")
print("survivors (all stages):", int(A6.sum()))
print("family: M_obs", round(R["family"]["M_obs"], 4), "best", R["family"]["best_cell"])
print("  pA family", R["family"]["pA_family"], "pB family(128)", R["family"]["pB_family_regime128"])
print("  minpA", R["family"]["minpA"], "holmA min", round(R["family"]["holmA_min"], 4), "minpB", R["family"]["minpB"])
print("  cum denominators", R["family"]["minpA_x_4327751"], R["family"]["minpA_x_5205418"])
print("  cells with pA<0.05:", int((pA < 0.05).sum()), " with holmA<0.05:", int((np.array(R["holmA"]) < 0.05).sum()))
for i, e in enumerate(E):
    x = ev[e]
    print(e, x["first"], x["last"], "n_eval", x["n_eval"], "market", {k: round(v, 4) for k, v in x["market"].items() if k in ("cagr", "mdd", "sharpe")})
    print("   median dS6", round(float(np.median(dS6[i])), 3), "frac dS6>0", round(float((dS6[i] > 0).mean()), 3),
          "median dC6", round(float(np.median(dC6[i])), 3), "frac dC6>0", round(float((dC6[i] > 0).mean()), 3))
    print("   median cell CAGR", round(float(np.median(x["cell"]["cagr"])), 4), "median bench CAGR", round(float(np.median(x["bench"]["cagr"])), 4),
          "median dCAGR6", round(float(np.median(x["dCAGR6"])), 4), "frac dCAGR>0", round(float((np.array(x["dCAGR6"]) > 0).mean()), 3))
    print("   median cell MDD", round(float(np.median(x["cell"]["mdd"])), 4), "median bench MDD", round(float(np.median(x["bench"]["mdd"])), 4))
    print("   median UC", round(float(np.median(x["cell"]["uc"])), 3), "median DC", round(float(np.median(x["cell"]["dc"])), 3),
          "bench UC", round(float(np.median(x["bench"]["uc"])), 3), "bench DC", round(float(np.median(x["bench"]["dc"])), 3))
    print("   median ebar", round(float(np.median(x["ebar"])), 3), "max realized gap", round(x["max_realized_gap"], 4), "vol clipped cells", x["vol_clipped_cells"])
    print("   median year top3 share", round(float(np.nanmedian(x["share3"])), 3), "median frac positive years", round(float(np.median(x["fracpos"])), 3))
    for k, v in x["DR"].items():
        print("   DR", k, "median", round(float(np.median(v)), 1), "cells>=15", int((np.array(v) >= 15).sum()))
fail = {"S1": int((~S1).sum()), "S1b": int((~S1b).sum()), "S2": int((~S2).sum()), "S3a": int((~S3A).sum()), "S3b_regime": int((reg & ~(pB < 0.05)).sum())}
print("failures by stage (not passing):", fail)
order = np.argsort(pA)
print("top 12 cells by pA (cell, pA, holmA, dS6 min, S1, S1b, S2, S3B, S4)")
for c in order[:12]:
    print("  ", cells[c], round(pA[c], 4), round(R["holmA"][c], 4), round(float(dS6[:, c].min()), 3), bool(S1[c]), bool(S1b[c]), bool(S2[c]), bool(S3B[c]), bool(S4[c]))
for c in np.nonzero(A6)[0]:
    print("SURVIVOR", cells[c], "pA", round(pA[c], 4), "pB", pB[c], "dS6", dS6[:, c].round(3).tolist(), "dC6", dC6[:, c].round(3).tolist())
