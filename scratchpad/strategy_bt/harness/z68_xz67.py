"""Cross-check: which of the 55 Z67 as-executed candidates pass each Z68 stage (reads result JSONs only)."""
import json, os
import numpy as np
T = os.environ["TRADING_DATA_DIR"]
Z67 = json.load(open(os.path.join(T, "z67_out", "z67_result.json")))
Z68 = json.load(open(os.path.join(T, "z68_out", "z68_result.json")))
E = ["E1", "E2", "E3"]
cells = Z68["cells"]
idx = {c: i for i, c in enumerate(cells)}
cand = Z67["candidates"]
ii = np.array([idx[c] for c in cand])
dS6 = np.array([Z68["eras"][e]["dS6"] for e in E]); dC6 = np.array([Z68["eras"][e]["dC6"] for e in E])
dSv = np.array([Z68["eras"][e]["dSv"] for e in E])
S1 = ((dS6 > 0) & (dC6 > 0)).all(0)
S1b = (dSv > 0).all(0)
S2 = np.all([np.array(v) >= 15 for e in E for v in Z68["eras"][e]["DR"].values()], axis=0)
pA = np.array(Z68["pA"]); pB = np.array(Z68["pB"], dtype=float)
print("Z67 candidates", len(cand))
print("  pass matched S1:", int(S1[ii].sum()), " S1b:", int((S1 & S1b)[ii].sum()), " S2 (after S1,S1b):", int((S1 & S1b & S2)[ii].sum()))
print("  pass Null A (pA<0.05) after S1,S1b,S2:", int((S1 & S1b & S2 & (pA < 0.05))[ii].sum()))
print("  Z67 candidates that fail S1 in some era:", int((~S1)[ii].sum()))
