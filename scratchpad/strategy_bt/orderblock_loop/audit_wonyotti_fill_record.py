"""Aggregate structural diagnostics for the preregistered Wonyotti fills."""

from __future__ import annotations

import csv
import os
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path("/Users/user/CODE/Coin_Trade")
EXPECTED_DATA = ROOT / "trading_data"
RAW_DIR = EXPECTED_DATA / "external/crypto/wonyotti_bitmex/raw"
FILES = (
    "aoa-execution-2018-03-01-2018-12-31.csv",
    "aoa-execution-2019-01-01-2020-12-31.csv",
    "aoa-execution-2021-01-01-2021-06-30.csv",
    "aoa-execution-2021-07-01-2021-12-31.csv",
)
NEEDED = (
    "transacttime", "timestamp", "symbol", "side", "lastqty", "lastpx",
    "exectype", "ordstatus", "orderid", "cumqty", "leavesqty",
)


def _number(value: str) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def audit(paths: tuple[Path, ...]) -> dict[str, object]:
    counts: Counter[str] = Counter()
    by_symbol: Counter[str] = Counter()
    by_side: Counter[str] = Counter()
    by_status: Counter[str] = Counter()
    order_totals: dict[tuple[str, str], float] = defaultdict(float)
    order_cum_max: dict[tuple[str, str], float] = defaultdict(float)
    order_leaves_last: dict[tuple[str, str], float] = {}
    invalid_order_links = 0
    time_inversions = 0
    equal_time = 0
    previous_time: str | None = None
    previous_file: Path | None = None
    trade_qty_missing = trade_px_missing = 0
    trade_qty_nonpositive = trade_px_nonpositive = 0
    trade_rows = 0
    for path in paths:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not set(NEEDED).issubset(reader.fieldnames):
                raise ValueError(f"Required schema missing in {path.name}")
            for row in reader:
                kind = (row.get("exectype") or "").strip()
                counts[f"exectype:{kind or '<blank>'}"] += 1
                if kind != "Trade":
                    continue
                trade_rows += 1
                symbol = (row.get("symbol") or "").strip()
                side = (row.get("side") or "").strip()
                status = (row.get("ordstatus") or "").strip()
                by_symbol[symbol or "<blank>"] += 1
                by_side[side or "<blank>"] += 1
                by_status[status or "<blank>"] += 1
                qty_raw = (row.get("lastqty") or "").strip()
                px_raw = (row.get("lastpx") or "").strip()
                qty = _number(qty_raw)
                px = _number(px_raw)
                trade_qty_missing += not bool(qty_raw)
                trade_px_missing += not bool(px_raw)
                trade_qty_nonpositive += qty == 0 if qty is not None else False
                trade_px_nonpositive += px == 0 if px is not None else False
                t = (row.get("transacttime") or row.get("timestamp") or "").strip()
                if t:
                    if previous_file == path and previous_time is not None:
                        time_inversions += t < previous_time
                        equal_time += t == previous_time
                    previous_time, previous_file = t, path
                order = (symbol, (row.get("orderid") or "").strip())
                if not order[0] or not order[1]:
                    invalid_order_links += 1
                    continue
                if qty is not None:
                    order_totals[order] += qty
                cum = _number((row.get("cumqty") or "").strip())
                leaves = _number((row.get("leavesqty") or "").strip())
                if cum is not None:
                    order_cum_max[order] = max(order_cum_max[order], cum)
                if leaves is not None:
                    order_leaves_last[order] = leaves
    order_cum_underfill = sum(
        order_totals[key] > order_cum_max.get(key, 0.0) + 1e-9
        for key in order_totals
    )
    return {
        "trade_rows": trade_rows,
        "nontrade_rows": sum(v for k, v in counts.items() if not k.startswith("exectype:Trade")),
        "exectype": dict(sorted(counts.items())),
        "symbols": dict(sorted(by_symbol.items())),
        "sides": dict(sorted(by_side.items())),
        "statuses": dict(sorted(by_status.items())),
        "missing_qty": trade_qty_missing,
        "missing_px": trade_px_missing,
        "nonpositive_qty": trade_qty_nonpositive,
        "nonpositive_px": trade_px_nonpositive,
        "within_file_time_inversions": time_inversions,
        "within_file_equal_adjacent_times": equal_time,
        "missing_symbol_or_order_id": invalid_order_links,
        "orders_with_fill_sum_above_max_cumqty": order_cum_underfill,
        "orders_with_nonzero_last_leavesqty": sum(v > 1e-9 for v in order_leaves_last.values()),
        "order_count_with_trade_rows": len(order_totals),
    }


def main() -> None:
    configured = os.environ.get("TRADING_DATA_DIR")
    if configured != str(EXPECTED_DATA):
        raise SystemExit("TRADING_DATA_DIR must equal the canonical repository data root")
    paths = tuple(RAW_DIR / name for name in FILES)
    if any(not path.is_file() for path in paths):
        raise SystemExit("A preregistered input file is missing")
    print(audit(paths))


if __name__ == "__main__":
    main()
