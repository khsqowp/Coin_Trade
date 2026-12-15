"""Evaluate Z38 once, with a durable lane-local TrialLedger projection."""
import argparse
from dataclasses import asdict
from pathlib import Path
from time import process_time

from ba5_common import atomic, data, digest, encode
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z38_data import DataUnavailable, PREREG, korean_input, us_input
from z38_eval import ARMS, BENCHMARKS, Korea, US, criterion, holm, paired, plan
from z38_signals import candidates


class Journal:
    def __init__(self, folder, roster, inputs):
        self.folder = folder
        self.ledger = TrialLedger()
        coordinates = plan(roster)
        binding = dict(prereg=PREREG, evidence=inputs, roster=[asdict(c) for c in roster])
        self.ids = {key: digest(encode([binding, key])) for key in coordinates}
        for cell_id in self.ids.values():
            self.ledger.admit(cell_id)
        self.rows = []
        folder.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.folder / "trial_ledger.json", encode(dict(
            scope="TRAIN_ONLY_NOT_G", **self.ledger.summary(),
            declaration=[dict(key=key, cell_id=cid) for key, cid in self.ids.items()],
            results=self.rows)))

    def evaluate(self, key, fn, score=None):
        started = process_time()
        cid = self.ids[key]
        try:
            value = fn()
            metrics = score(value) if score else None
            state, failures = TrialState.SCREENED, ()
        except DataUnavailable as error:
            value, metrics = None, {"reason": str(error)}
            state, failures = TrialState.DATA_INSUFFICIENT, (FailureCode.DATA_FIELDS,)
        except Exception as error:
            value, metrics = None, {"reason": f"{type(error).__name__}: {error}"}
            state, failures = TrialState.FAILED, (FailureCode.EXECUTION,)
        self.ledger.update(TrialRecord(cid, state, failures, process_time() - started))
        self.rows.append(dict(key=key, **asdict(self.ledger.admit(cid)), metrics=metrics))
        self.save()
        if state is TrialState.FAILED:
            raise RuntimeError(metrics["reason"])
        return value, metrics


def blocked(reason):
    raise DataUnavailable(reason)


def evaluate_market(name, loader, adapter, roster, journal):
    try:
        market = adapter(loader())
    except (DataUnavailable, FileNotFoundError) as error:
        for key in journal.ids:
            if key[0] == name:
                journal.evaluate(key, lambda: blocked(str(error)))
        return dict(evaluated=0, confirmed=0, status="DATA_INSUFFICIENT", reason=str(error))
    names = BENCHMARKS if name == "US" else ("KOSPI",)
    refs = {key: (journal.evaluate((name, key, "benchmark"), lambda: market.benchmark(key))[0]
                  if name == "US" else market.benchmark(key)) for key in names}
    if any(ref is None for ref in refs.values()):
        raise RuntimeError("benchmark construction failed")
    dates = market.dates[market.start:]
    results = {}
    for candidate in roster:
        values = {}
        for arm in ARMS:
            ret, metrics = journal.evaluate((name, candidate.name, arm),
                                            lambda: market.strategy(candidate, arm),
                                            lambda value: paired(value, refs, dates))
            if ret is not None:
                values[arm] = metrics
        results[candidate.name] = values
    adjusted = holm({key: max((m["p"] for m in value.get("base", {}).values()), default=1.)
                     for key, value in results.items()})
    return dict(evaluated=sum("base" in v for v in results.values()),
                confirmed=sum(criterion(v, adjusted[key]) for key, v in results.items()),
                dates=[str(d.date()) for d in dates[[0, len(dates)//2, -1]]], sessions=len(dates),
                adjusted=adjusted, results=results, status="SCREENED")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    options = parser.parse_args(argv)
    folder = data("cache/z38_20261214/evaluation")
    if digest(Path(__file__).with_name("z38_prereg.md").read_bytes()) != PREREG:
        raise ValueError("preregistration digest mismatch")
    roster, hashes = candidates()
    if len(roster) != 7 or len(set(plan(roster))) != 45:
        raise ValueError("Z38 declaration mismatch")
    if options.preflight:
        print(encode(dict(roster=[asdict(c) for c in roster], evidence=hashes)).decode())
        return
    journal = Journal(folder, roster, hashes)
    markets = {name: evaluate_market(name, loader, adapter, roster, journal)
               for name, loader, adapter in (("US", us_input, US), ("KR", korean_input, Korea))}
    result = dict(markets=markets, roster=[asdict(c) for c in roster], g_pass=0,
                  evidence=hashes, **journal.ledger.summary())
    atomic(folder / "results.json", encode(result))
    print(encode({name: {k: v[k] for k in ("evaluated", "confirmed", "status")}
                  for name, v in markets.items()}).decode())


if __name__ == "__main__":
    main()
