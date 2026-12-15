"""Z40 one-shot TRAIN and DATA1 evaluation with a private admission ledger."""
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
import argparse
import json

from z37_data import btc_spot, presample, train
from z37_run import canonical, write
from research_paths import require_trading_data_dir, require_within_trading_data
from rm0_contract import FailureCode, TrialLedger, TrialState
from z33_signal_ic import PATHS
from z40_eval import DENOMINATORS, KEYS, evaluate
from z40_signals import FAMILY

HERE = Path(__file__).resolve().parent
OUTPUT = Path("cache/z40_20261214")


def pins():
    names = ("z40_prereg.md", "z40_signals.py", "z40_eval.py", "z40_run.py", "z37_data.py",
             "z37_portfolio.py", "z37_run.py", "z33_signal_ic.py", "rm2_null.py",
             "ba2_loaders.py", "ba2_adapters.py", "k1_kernel.py", "k1_view.py",
             "z34_panel.py", "k3_pilot.py", "data1_panel.py", "rm0_contract.py", "ba2_eval.py")
    return {name: sha256((HERE / name).read_bytes()).hexdigest() for name in names}


def ledger_plan(phase, fingerprint):
    ledger = TrialLedger()
    entries = {}
    for key in KEYS:
        coordinates = {"lane": "Z40", "phase": phase, "key": key, "pins": fingerprint}
        entries[key] = ledger.admit(sha256(canonical(coordinates)).hexdigest())
    if len(entries) != 136 or ledger.summary()["cells_counted_in_denominator"] != 136:
        raise ValueError("Z40 cell count differs from preregistration")
    return ledger, entries


def ledger_payload(ledger, entries):
    return {"summary": ledger.summary(),
            "rows": [{"key": key, **asdict(record)} for key, record in entries.items()]}


def completed_ledger(ledger, entries, states):
    if entries.keys() != states.keys():
        raise ValueError("evaluation and admissions differ")
    reasons = {"DATA_INSUFFICIENT": (FailureCode.DATA_SAMPLE,), "FAILED": (FailureCode.EXECUTION,)}
    for key, state in states.items():
        entries[key] = replace(entries[key], state=TrialState[state], failure_codes=reasons.get(state, ()))
        ledger.update(entries[key])
    return ledger_payload(ledger, entries)


def prior_train(path, fingerprint):
    payload = path.read_bytes()
    final = json.loads(payload)
    keys = [list(key) for key in FAMILY]
    if (final["phase"] != "train" or final["pins"] != fingerprint
            or [row["key"] for row in final["rows"]] != keys):
        raise ValueError("presample requires finalized TRAIN with the pinned family and implementation")
    return final, sha256(payload).hexdigest()


def score_phase(phase, root):
    output = require_within_trading_data(OUTPUT)
    if root != require_within_trading_data("."):
        raise ValueError("mismatched data root")
    paths = {name: require_within_trading_data(output / f"{phase}_{name}.json")
             for name in ("admissions", "result")}
    fingerprint = pins()
    if phase == "presample":
        trained, train_sha = prior_train(require_within_trading_data(output / "train_result.json"),
                                         fingerprint)
    if any(path.exists() for path in paths.values()):
        raise FileExistsError("one-shot phase already admitted")
    output.mkdir(parents=True, exist_ok=True)
    ledger, entries = ledger_plan(phase, fingerprint)
    write(paths["admissions"], ledger_payload(ledger, entries))
    source, panel, start, audit = (train if phase == "train" else presample)()
    bounds = [str(panel.dates[index].date()) for index in (start + 1, -2)]
    expected = {"train": ["2020-11-02", "2023-10-31"], "presample": ["2020-01-02", "2020-10-31"]}
    if bounds != expected[phase]:
        raise ValueError("sample dates differ from preregistration")
    spot, digest = btc_spot(panel.dates)
    rows, states, baselines = evaluate(panel, spot, source, start, PATHS)
    result = dict(phase=phase, pins=fingerprint, bounds=bounds, audit=audit, spot_sha256=digest,
                  days=len(panel.dates) - start - 2, symbols=panel.symbols, paths=PATHS, rows=rows,
                  benchmarks=baselines, cumulative_denominators=DENOMINATORS, g_pass=0,
                  ledger=completed_ledger(ledger, entries, states))
    if phase == "presample":
        result["train_sha256"] = train_sha
        for row, older in zip(rows, trained["rows"], strict=True):
            row.update(train_pass=older["sample_pass"], confirmed=older["sample_pass"] and row["sample_pass"])
    staged = require_within_trading_data(paths["result"].with_suffix(".part"))
    write(staged, result)
    staged.rename(paths["result"])
    print(paths["result"])


def main():
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train", "presample", "smoke"))
    phase = parser.parse_args().phase
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    if phase == "smoke":
        from z40_test import fixture

        source, panel, spot = fixture()
        rows, states, _ = evaluate(panel, spot, source, 0, 3)
        ledger, entries = ledger_plan("smoke", pins())
        completed_ledger(ledger, entries, states)
        print(f"smoke family={len(rows)} cells={len(states)}")
        return
    score_phase(phase, root)


if __name__ == "__main__":
    main()
