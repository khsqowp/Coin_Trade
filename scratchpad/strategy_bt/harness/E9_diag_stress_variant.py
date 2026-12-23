"""Diagnostic only (post-freeze). Variants of the stress path, made by source patch in memory from the frozen
E9_blind_replication.sleeve. The frozen file is not modified.
 V1: trigger re-checked after the delayed action (as A4_engine does).
 V2: a pending trigger is NOT cleared on a roll day (as A4_engine does: pend_rebal is not reset at a switch)."""
import inspect
import E9_blind_replication as M

base_src = inspect.getsource(M.sleeve)
OLD_KIND = "                kind, pend_act = pend_act, trig\n"
OLD_EQ = "            eq[d] = u * S_c + C + u * (Pref - P_c)  # v2: include perp unrealized PnL\n"
OLD_ROLL = "            pos, u, C, pend_act = False, 0.0, 0.0, None\n"
assert base_src.count(OLD_KIND) == 1 and base_src.count(OLD_EQ) == 1 and base_src.count(OLD_ROLL) == 1


def variant(post_check, keep_pending):
    src = base_src
    if post_check:
        src = src.replace(OLD_KIND, "                kind, pend_act = pend_act, None\n")
        src = src.replace(OLD_EQ, OLD_EQ + (
            "            if delay == 1 and u > 0:\n"
            "                mg2 = (C + u * (Pref - P_c)) / (u * P_c)\n"
            "                pend_act = 'top' if mg2 < 0.6 else ('rel' if mg2 > 1.6 else None)\n"))
    if keep_pending:
        src = src.replace(OLD_ROLL, "            pos, u, C = False, 0.0, 0.0\n")
    ns = dict(vars(M))
    exec(src, ns)
    return ns["sleeve"]


B, Et = M.load("BTC"), M.load("ETH")
gB, gE = M.gate_of(B), M.gate_of(Et)
for name, pc, kp in [("V1 post-check", True, False), ("V2 keep-pending", False, True), ("V1+V2", True, True)]:
    sl = variant(pc, kp)
    eB, evB = sl(B, gB, 1.0, 12, 1)
    bt, _ = sl(B, gB, 0.5, 12, 1)
    et, _ = sl(Et, gE, 0.5, 12, 1)
    tot = bt + et
    print(name, "stress C1 %.2f (HG %.2f)  C3 %.2f (HG %.2f)  topups %d rel %d" % (
        M.ann(eB, 181, 1399) * 100, M.ann(eB, 730, 1399) * 100, M.ann(tot, 181, 1399) * 100,
        M.ann(tot, 730, 1399) * 100, evB["topups"], evB["releases"]))
