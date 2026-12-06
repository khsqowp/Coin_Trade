"""Compact summary of lane TRAIN JSONs (read-only). usage: summarize_train.py file.json [...]"""
import json, sys, statistics as st
def f(x, n=2): return "-" if x is None else (round(x, n) if isinstance(x, (int, float)) else str(x)[:20])
def walk(o, path=""):
    if isinstance(o, dict):
        if "cells" in o and isinstance(o["cells"], list): yield path or "root", o
        for k, v in o.items():
            if isinstance(v, dict) and k != "benchmarks": yield from walk(v, f"{path}/{k}")
def metrics(c):
    p = c.get("paths") or {k: c[k] for k in ("base", "cost_2x", "delay_1bar") if k in c and isinstance(c[k], dict)}
    b = p.get("base") or c.get("base") or {}
    x = p.get("cost_2x") or {}
    g = lambda d, *ks: next((d[k] for k in ks if k in d and d[k] is not None), None)
    return dict(id=c.get("id"), tr=g(b, "trades", "n_trades"), pf=g(b, "pf"), mdd=g(b, "mdd", "max_drawdown"), net=g(b, "net_return"), net2=g(x, "net_return"), flat=c.get("flatness"), edge=c.get("edge"))
for fn in sys.argv[1:]:
    d = json.load(open(fn)); print("=====", fn.split("/")[-1], "keys:", [k for k in d][:12])
    fams = d.get("families", {})
    for k, v in (fams.items() if isinstance(fams, dict) else enumerate(fams)):
        if isinstance(v, dict): print(" FAM", k, {a: (b if len(json.dumps(b)) < 160 else "...") for a, b in v.items() if a not in ("cells", "stats") and "nav" not in a})
        for c in (v.get("cells", []) if isinstance(v, dict) else []):
            m = metrics(c); print("  ", " ".join(f"{a}={f(b)}" for a, b in m.items()))
    for path, o in walk(d):
        if path.startswith("/families"): continue
        print(" GROUP", path, {a: (b if len(json.dumps(b)) < 160 else "...") for a, b in o.items() if a != "cells" and "nav" not in a})
        for c in o["cells"][:40]:
            m = metrics(c); print("  ", " ".join(f"{a}={f(b)}" for a, b in m.items()))
