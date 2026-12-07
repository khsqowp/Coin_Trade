"""Run only deterministic synthetic SP1 compatibility cells."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys

# The path helper is a local read-only import.
HERE = Path(__file__).absolute().parent
sys.path.insert(0, str(HERE.parent / "orderblock_loop"))
from research_paths import (create_exclusive_data_file, require_trading_data_dir,
                            require_within_repository, require_within_trading_data)


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    config = json.loads(require_within_repository(HERE / "sp1_smoke_config.json").read_text())

    import numpy as np
    import ba4_registry
    import lane_t_us_etf as legacy
    from sp1_adapters import close_panel, eligible, enter, legacy_signal, no_exit, passthrough
    from sp1_spine import (Strategy, TrainPanel, approve, bind_slots, load_synthetic,
                           prefix, run, simulate, standard_cost)

    through = date.fromisoformat(config["through"])
    rng = np.random.default_rng(71)
    dates = tuple(through - timedelta(days=i) for i in reversed(range(320)))
    symbols = legacy.SYMBOLS
    closes = 100 * np.exp(np.cumsum(rng.normal(.0006, .014, (len(dates), len(symbols))), axis=0))
    opens = closes * np.exp(rng.normal(0, .003, closes.shape))
    mask = np.ones_like(closes, dtype=bool)
    panel = load_synthetic(config["market"], through, lambda _: TrainPanel(
        "us", dates, symbols, opens, closes, mask, np.zeros_like(closes), mask))
    whole = close_panel(prefix(panel, len(dates)))

    implemented = {
        "universe": "point_in_time_mask", "entry": "legacy_target", "exit": "disabled",
        "sizing": "passthrough", "risk": "unit_gross_cap", "cost": "standard",
        "validation": "legacy_parity", "correction": "bonferroni",
        "reporting": "exclusive_json", "infrastructure": "local_serial",
    }

    choices = {
        "universe": {"point_in_time_mask": lambda: eligible},
        "entry": {"legacy_target": lambda: enter},
        "exit": {"disabled": lambda: no_exit},
        "sizing": {"passthrough": lambda: passthrough},
        "risk": {"unit_gross_cap": lambda: passthrough},
        "cost": {"standard": lambda: standard_cost},
    }

    def evaluate(cell):
        slots = cell["slots"]
        if (set(slots) != {*implemented, "execution", "signal"} or
                any(slots.get(key) != value for key, value in implemented.items() if key not in choices)):
            raise ValueError("unregistered smoke slot implementation")
        name = slots["signal"]["implementation"]
        overrides = slots["signal"]["params"]
        execution = slots["execution"]
        multiplier = execution["cost_multiplier"]
        adapter, clock = legacy_signal(name, overrides, execution["lag"])
        bound = bind_slots({slot: slots[slot] for slot in choices}, choices)
        cost = bound.pop("cost")
        strategy = Strategy(signal=adapter.signal, **bound)
        spec = ba4_registry.get_plugin(name)
        days = np.arange(clock.warmup, len(dates) - 1 - clock.lag, clock.step)
        old_targets = spec.weights_fn(whole, days, {**spec.default_params, **overrides})
        new_targets = np.stack([strategy.target(panel, int(d) + 1) for d in days])
        old_nav, first, reallocs, _ = legacy.simulate(
            opens, closes, days, old_targets, standard_cost("us")[0] * multiplier, clock.lag)
        actual = simulate(panel, strategy, clock, cost, cost_multiplier=multiplier)
        target_error = float(np.max(np.abs(new_targets - old_targets)))
        nav_error = float(np.max(np.abs(actual["nav"] - old_nav)))
        gates = {
            "weights_match": target_error <= 1e-12,
            "nav_match": nav_error <= 1e-12,
            "fills_match": actual["fills"] == (days + clock.lag).tolist() and
            actual["fills"][0] == first and len(actual["fills"]) == reallocs + 1,
        }
        return {"plugin": name, "execution": execution, "smoke_gates": gates,
                "max_weight_error": target_error, "max_nav_error": nav_error,
                "fills": len(actual["fills"]), "approval": approve({}, synthetic=True)}

    report = run(config, evaluate)
    report.update(scope="synthetic_only", sessions=len(dates), symbols=len(symbols),
                  holdout_rows_read=0, sealed_rows_read=0, spend=0)
    path = root / "sp1_smoke_20261207.json"
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    try:
        with os.fdopen(create_exclusive_data_file(path), "w", encoding="utf-8") as output:
            output.write(payload)
    except FileExistsError:
        if require_within_trading_data(path).read_text(encoding="utf-8") != payload:
            raise ValueError("existing smoke JSON differs from the reproduction") from None
    print(path)
    if any(row["status"] != "ok" or not all(row["result"]["smoke_gates"].values())
           for row in report["rows"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
