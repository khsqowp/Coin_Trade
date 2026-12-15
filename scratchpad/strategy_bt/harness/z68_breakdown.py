"""Breakdown of z68 stage passes by selection and detector (reads result JSON only)."""
import json, os
from collections import Counter
import numpy as np
R = json.load(open(os.path.join(os.environ["TRADING_DATA_DIR"], "z68_out", "z68_result.json")))
E = ["E1", "E2", "E3"]
cells = R["cells"]
pA = np.array(R["pA"]); pB = np.array(R["pB"], dtype=float)
dS6 = np.array([R["eras"][e]["dS6"] for e in E]); dC6 = np.array([R["eras"][e]["dC6"] for e in E])
dS12 = np.array([R["eras"][e]["dS12"] for e in E]); dC12 = np.array([R["eras"][e]["dC12"] for e in E])
S1 = ((dS6 > 0) & (dC6 > 0)).all(0)
S2 = np.all([np.array(v) >= 15 for e in E for v in R["eras"][e]["DR"].values()], axis=0)
S4 = ((dS12 > 0) & (dC12 > 0)).all(0)
A = (pA < 0.05)
def parts(c): d, s, vt = c.split("|")[0], c.split("|")[2], c.split("|")[3]; return d, s
print("Null A pass (pA<0.05):", Counter(parts(cells[i])[1] for i in np.nonzero(A)[0]))
print("Null A pass detectors:", Counter(parts(cells[i])[0] for i in np.nonzero(A)[0]))
print("S1 pass by selection:", Counter(parts(cells[i])[1] for i in np.nonzero(S1)[0]))
print("S1&S2&S4 (no nulls) by selection:", Counter(parts(cells[i])[1] for i in np.nonzero(S1 & S2 & S4)[0]))
print("S1&S2&S4&pA<0.05 detectors:", Counter(parts(cells[i])[0] for i in np.nonzero(S1 & S2 & S4 & A)[0]))
reg = np.array([not cells[i].startswith("FREE") for i in range(len(cells))])
print("regime cells pB min", round(float(np.nanmin(pB[reg])), 4), "median", round(float(np.nanmedian(pB[reg])), 3), "count pB<0.10", int((pB[reg] < 0.10).sum()))
for c in np.nonzero(A)[0]:
    print("  pA", round(pA[c], 4), cells[c], "pB", round(pB[c], 3) if reg[c] else "n/a")
