"""Z73 stage counts and per-era tables from z73_out/z73_results.json (reads only the results file)."""
import json
import os
import numpy as np

R = json.load(open(os.path.join(os.environ["TRADING_DATA_DIR"], "z73_out", "z73_results.json")))
ERAS = ["E1", "E2", "E3"]
EP = {"E1": ["B1"], "E2": ["B2"], "E3": ["B3", "B4"]}
rows = []
for c in R["cells"]:
    e = c["eras"]
    s1 = all(e[x]["dS"] > 0 and e[x]["dC"] > 0 for x in ERAS)
    s1b = all(e[x]["dSv"] > 0 for x in ERAS)
    drs = [e[x]["DR"].get(b, np.nan) for x in ERAS for b in EP[x]]
    s2 = all((not np.isnan(v)) and v >= 15 for v in drs)
    s3 = c["pA"] < 0.05 and (("pB" not in c) or c["pB"] < 0.05)
    s4 = all(c["cost12"][x]["dS"] > 0 and c["cost12"][x]["dC"] > 0 for x in ERAS)
    rows.append((c["id"], s1, s1b, s2, s3, s4))
    parts = []
    for x in ERAS:
        q = e[x]
        parts.append("%s: dS=%+.3f dC=%+.3f dSv=%+.3f hbar=%.2f" % (x, q["dS"], q["dC"], q["dSv"], q["hbar"]))
    dr = " ".join("%s=%+.1f" % (k, v) for x in ERAS for k, v in e[x]["DR"].items())
    print(c["id"], "T=%+.3f pA=%.3f holmA=%.3f pB=%s" % (c["T"], c["pA"], c["holmA"], c.get("pB")), "| S1 %d S1b %d S2 %d S3 %d S4 %d" % (s1, s1b, s2, s3, s4))
    print("   ", " | ".join(parts))
    print("    DR:", dr)
n = len(rows)
ok = [True] * n
cum = []
for k, name in enumerate(["S1", "S1b", "S2", "S3", "S4"]):
    ok = [ok[i] and rows[i][k + 1] for i in range(n)]
    cum.append((name, sum(ok)))
print("CUM", cum, "of", n)
print("p_fam", R["p_fam"], "M_obs", R["M_obs"])
