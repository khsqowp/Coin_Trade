"""Single-shot Z42 TRAIN evaluation through the server resource wrapper."""
import argparse
from dataclasses import asdict
from pathlib import Path
from time import process_time

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ba5_common import atomic, data, digest, encode
from k1_view import DataGate
import hx_us
from KR1b_panel import INPUT as KR_INPUT
from rm0_contract import FailureCode, TrialLedger, TrialRecord, TrialState
from z42_eval import BENCHMARKS, PERIODS, Execution, coordinates, paired, selection, stats, windows
from z42_signals import RULES

PREREG = "9708be911a9ad021f39e4236b9650d5400912f2d2cc73af2a943426a3c6f16ce"
FOLDER = "cache/z42_20261214/final"
CUMULATIVE = (4327751, 5205418)


def us_input():
    frozen = hx_us.L
    blob, _ = frozen.verify_inputs(data(hx_us.ROOT))
    reader = pq.ParquetFile(pa.BufferReader(blob))
    dates = pd.DatetimeIndex(reader.read(columns=["date"], use_threads=False)["date"].to_pandas())
    if len(dates) != frozen.PANEL_ROWS or dates.isna().any() or (dates != dates.normalize()).any():
        raise ValueError("invalid US snapshot date column")
    DataGate.calendar("us_equity", dates.unique().sort_values())
    _, _, opening, close, qa = frozen.aligned_prices(frozen.read_train_panel(blob))
    return opening, close, qa


def korea_metadata():
    file = data(KR_INPUT / "daily_stocks_current.parquet")
    try:
        with file.open("rb") as handle:
            reader = pq.ParquetFile(handle)
            column = reader.schema.names.index("date")
            for group in range(reader.num_row_groups):
                bounds = reader.metadata.row_group(group).column(column).statistics
                if bounds is None or not bounds.has_min_max or bounds.null_count != 0:
                    return "KR1b 날짜 경계 통계 부족"
                if pd.Timestamp(bounds.min) <= hx_us.L.CUTOFF < pd.Timestamp(bounds.max):
                    return f"KR1b daily_stocks_current 행 그룹 {group}에 TRAIN 경계 혼합"
    except FileNotFoundError:
        return "KR1b 가격 파일 없음"
    return "KR1b에서 대응 채권·해외 주식·배당 조정 ETF 입력 확인 안 됨"


class Journal:
    def __init__(self, folder, window_map):
        self.folder = folder
        self.ledger = TrialLedger()
        binding = [PREREG, hx_us.L.PANEL_SHA, window_map]
        self.ids = {(p, r, a): digest(encode([binding, p, r, a]))
                    for p in PERIODS for r, a in coordinates()}
        for cell_id in self.ids.values():
            self.ledger.admit(cell_id)
        self.rows = []
        folder.mkdir(exist_ok=False)
        self.save()

    def save(self):
        atomic(self.folder / "trial_ledger.json", encode(dict(
            scope="TRAIN_ONLY_NOT_G", **self.ledger.summary(),
            declared=[dict(key=key, cell_id=cid) for key, cid in self.ids.items()],
            evaluated=self.rows)))

    def evaluate(self, key, compute):
        cid = self.ids[key]
        start = process_time()
        try:
            value, metrics = compute()
        except Exception:
            self.record(key, cid, start, TrialState.FAILED, (FailureCode.EXECUTION,), None)
            raise
        self.record(key, cid, start, TrialState.SCREENED, (), metrics)
        return value, metrics

    def record(self, key, cid, start, state, codes, metrics):
        result = TrialRecord(cid, state, codes, process_time() - start)
        self.ledger.update(result)
        self.rows.append(dict(key=key, **asdict(result), metrics=metrics))
        self.save()


def evaluate(period, engine, journal):
    refs = {}
    results = {}
    for rule, arm in coordinates():
        is_reference = rule in BENCHMARKS and arm == "base"

        def compute():
            value = engine.returns(rule, arm)
            return value, stats(value) if is_reference else paired(value, refs, engine.dates)

        value, metrics = journal.evaluate((period, rule, arm), compute)
        if is_reference:
            refs[rule] = value
        else:
            results[rule, arm] = metrics
    results["balanced", "base"] = paired(refs["balanced"], refs, engine.dates)
    return dict(dates=[str(d.date()) for d in engine.dates[[0, -1]]],
                sessions=len(engine.dates), refs={k: stats(v) for k, v in refs.items()},
                evidence=selection(results),
                results={f"{r}/{a}": row for (r, a), row in results.items()})


def outcome(periods):
    result = {}
    for rule in RULES:
        base = periods["full"]["results"][f"{rule}/base"]["comparisons"]
        defense = (all(row["annual"][2008] > 0. for row in base.values())
                   and base["SPY"]["annual"][2018] >= 0.)
        result[rule] = dict(
            defense=defense,
            passed=bool(defense and all(periods[p]["evidence"][rule]["passed"]
                                        for p in ("early", "late"))))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    folder = data(FOLDER)
    prereg = Path(__file__).with_name("z42_prereg.md")
    if digest(prereg.read_bytes()) != PREREG:
        raise ValueError("Z42 preregistration digest mismatch")
    if len(RULES) != 8 or len(set(coordinates())) != 42 or len(coordinates()) != 42:
        raise ValueError("Z42 family count mismatch")
    if args.preflight:
        print("Z42 preflight: K=8, 126 cells, pinned TRAIN only")
        return

    opening, close, qa = us_input()
    window_map = windows(close.index)
    journal = Journal(folder, window_map)
    periods = {}
    for period in PERIODS:
        periods[period] = evaluate(period, Execution(opening, close, *window_map[period]), journal)
        atomic(folder / f"{period}.json", encode(periods[period]))
    denominator = journal.ledger.summary()["cells_counted_in_denominator"]
    thresholds = {str(n + denominator): .05 / (n + denominator) for n in CUMULATIVE}
    confirmed = outcome(periods)
    result = dict(input_sha=hx_us.L.PANEL_SHA, input_qa=qa, prereg=PREREG,
                  periods=periods, confirmed=confirmed, cumulative_thresholds=thresholds,
                  korea=korea_metadata(), g_pass=0, **journal.ledger.summary())
    atomic(folder / "results.json", encode(result))
    print(encode(dict(passed=sum(row["passed"] for row in confirmed.values()),
                      korea=result["korea"], **journal.ledger.summary())).decode())


if __name__ == "__main__":
    main()
