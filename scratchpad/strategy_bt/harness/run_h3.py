"""Lane H3 runner using shared hx_us / frozen lane_t_us_etf engine (TRAIN <= 2018-10-26)."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import hx_us
import lane_t_us_etf as L
import plugins_h3 as P


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--round", choices=("r1", "r2", "r3", "all"), default="r1")
    ap.add_argument("--only", default="")
    args = ap.parse_args(argv)

    out_path = L.data_path(args.out)
    if out_path.exists():
        raise SystemExit(f"output exists: {out_path}")

    pool = {
        "r1": P.PLUGINS_R1,
        "r2": getattr(P, "PLUGINS_R2", []),
        "r3": getattr(P, "PLUGINS_R3", []),
        "all": P.ALL_PLUGINS,
    }[args.round]
    sel = [p for p in pool if not args.only or p.name in args.only.split(",")]
    if not sel:
        raise SystemExit("no plugins selected")

    fams, qa = hx_us.run_plugins(sel, hx_us.load_panel())
    cells = sum(f["settings"] for f in fams.values())
    payload = {
        "harness": "hx_us_h3",
        "round": args.round,
        "scope": "TRAIN_ONLY_NOT_G",
        "exploratory": True,
        "cells_counted_in_denominator": cells,
        "data_quality": qa,
        "families": fams,
    }
    L.write_output(out_path, json.dumps(payload, allow_nan=False))
    print(f"round={args.round} families={len(fams)} cells={cells} out={out_path}")


if __name__ == "__main__":
    main()
