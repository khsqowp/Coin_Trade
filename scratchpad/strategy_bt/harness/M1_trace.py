def trace(F, f, cost):
    """(day, asset, weight*return) of one config; same rules as the kernel, cost ignored in the trace weights."""
    o, K, R, g, ab, buf, v = map(int, f); hold = {}; lastreb = None; on = False; out = []
    for d in range(F["d0"], F["T"]):
        s = d - 1
        if not F["gate"][g, s]: hold = {}; on = False
        elif not on or d - lastreb >= R:
            n = F["cnt"][o, s]; n = min(n, F["npos"][o, s]) if ab else n; L = [int(i) for i in F["ord"][o, s, :n]]
            keep = [i for i in hold if buf > 1 and i in L[:buf * K]][:K]
            new = keep + [i for i in L if i not in keep and F["alive"][d, i]][:K - len(keep)]
            hold = {i: float(F["sc"][v, s]) / K for i in new}; on = True; lastreb = d
        r = {i: float(F["ret"][d, i]) for i in hold}; out += [(d, i, w * r[i]) for i, w in hold.items()]
        gr = 1 + sum(w * r[i] for i, w in hold.items()); hold = {i: w * (1 + r[i]) / gr for i, w in hold.items() if not F["last"][d, i]}
    return out
