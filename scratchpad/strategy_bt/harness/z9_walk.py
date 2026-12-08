"""BA3 walk-forward orchestration with kernel NAV on threshold evaluations."""
import json

import numpy as np

import ba3_run as ba3
from ba2_loaders import load_coin_universe, load_us_etf_universe
from z3_cli import with_binding
from z3_route import Trials, threshold_block

AXES = ((34., 43., 52., 61., 70.), (18., 26., 34., 42., 50.), (0.15,), (0.15,))


class Discard:
    schema = None

    def write_table(self, table):
        pass


class KernelWalk:
    def __init__(self):
        self.trials = Trials()
        self.errors = {}

    def evaluate(self, writer, dataset, family, *args, **kwargs):
        def thresholds(panel, score, rules, fee, lag):
            multiplier = fee / ba3.FEE[panel.market]
            rows = threshold_block(panel, score, family, rules, multiplier, lag, self.trials)
            for row in rows:
                if row["status"] != "OK":
                    raise ArithmeticError(row["error"])
                self.errors[row["cell_id"]] = row["max_nav_error"]
            # BA3's episode statistics retain the frozen accounting definition.
            _, episodes = ba3.thresholds(panel, score, rules, fee, lag)
            return np.stack([row["nav"] for row in rows]), episodes

        evaluate = with_binding(ba3.evaluate, thresholds=thresholds)
        return evaluate(writer, dataset, family, *args, **kwargs)

    def walk(self, writer, terrain_writer, panel, axes, coarse, scores, size, folds):
        scan = with_binding(ba3.surface_scan, evaluate=self.evaluate)
        infer = with_binding(ba3.infer_gate, evaluate=self.evaluate)
        run = with_binding(ba3.walk, surface_scan=scan, infer_gate=infer)
        return run(writer, terrain_writer, panel, axes, coarse, scores, size, folds)


def train_panel(market):
    if market == "coin":
        arrays = ba3.coin_snapshot_arrays(load_coin_universe())
    elif market == "us_etf":
        arrays = ba3.us_snapshot_arrays(load_us_etf_universe())
    else:
        raise ValueError("unsupported TRAIN market")
    arrays["symbols"] = tuple(arrays["symbols"])
    arrays["dates"] = ba3.validate_dates(arrays["dates"], market)
    fields = {name: arrays.pop(name) for name in ba3.COIN_SIGNAL_FIELDS if name in arrays}
    return ba3.Panel(market=market, haircut=0., min_qvol_usd=0.,
                     signal_fields=fields, **arrays).validate()


def main():
    from z3_cli import check_disk
    from research_paths import require_trading_data_dir
    import os

    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    check_disk(root)
    for market in ("coin", "us_etf"):
        panel = train_panel(market)
        runner = KernelWalk()
        rows, folds, _, _ = runner.walk(Discard(), Discard(), panel, AXES, AXES,
                                         {"momentum": ba3.score_for(panel, "momentum")}, 12, 1)
        total = runner.trials.ledger.summary()["cells_counted_in_denominator"]
        if total < 50 or len(runner.errors) != total or max(runner.errors.values()) > 1e-12:
            raise ArithmeticError("walk-forward parity or sample coverage failed")
        print(json.dumps(dict(market=market, rows=rows, cells=total,
                              start=str(panel.dates[0]), end=str(panel.dates[-1]),
                              rule=folds[0]["rule"], max_error=max(runner.errors.values()))), flush=True)


if __name__ == "__main__":
    main()
