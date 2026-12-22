import sys
from multiprocessing import Pool
import t1_fast_bars as F
import t1_bars_stream as S

if __name__ == "__main__":
    tasks = [(cat, sym) for cat in F.TRADE_CATS for sym in sorted(p.name.split("=", 1)[1] for p in (F.FAST / F.TRADE_CATS[0]).glob("symbol=*"))]
    with Pool(1, maxtasksperchild=1) as pool:
        for s in pool.imap_unordered(S.bars_task, tasks):
            print("bars", s, flush=True)
    F.final()
