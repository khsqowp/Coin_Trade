"""Diagnostic only (post-freeze). Entry sizing as A4_engine: u = E/((S+P)(1+fee)), C = u*P (cost via sizing).
Frozen E9_blind_replication.sleeve is patched in memory; the frozen file is not modified."""
import inspect
import E9_blind_replication as M

src = inspect.getsource(M.sleeve)
OLD = ("                u = eqn / (S_o + P_o)\n"
       "                C = u * P_o - c * u * (S_o + P_o)\n")
NEW = ("                u = eqn / ((S_o + P_o) * (1 + c))\n"
       "                C = u * P_o\n")
assert src.count(OLD) == 1
ns = dict(vars(M))
exec(src.replace(OLD, NEW), ns)
sl = ns["sleeve"]
B, Et = M.load("BTC"), M.load("ETH")
gB, gE = M.gate_of(B), M.gate_of(Et)
for label, bp, delay in [("base", 6, 0), ("stress", 12, 1)]:
    eB, _ = sl(B, gB, 1.0, bp, delay)
    bt, _ = sl(B, gB, 0.5, bp, delay)
    et, _ = sl(Et, gE, 0.5, bp, delay)
    print(label, "entry-sizing variant: C1 %.3f  C3 %.3f" % (
        M.ann(eB, 181, 1399) * 100, M.ann(bt + et, 181, 1399) * 100))
