"""BA6 candidate triage CLI. It operates on recovered TRAIN artifacts only."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import shutil

from ba6_effective_trials import ReturnSample, adjustments, dsr
from ba6_gates import LOCAL_GATES, SCENARIOS, benchmark, local_gates, null_p, survivorship, valid_metrics
from ba6_ingest import Batch, encode, require_trading_data_dir, require_within_trading_data
from ba6_surface import Surface, cohort, representatives
from research_paths import create_exclusive_data_file


def scenario(row):
    return row["cost_mult"], row["lag"]


def coordinate_key(row):
    return encode(row["params"])


def pair_context(row):
    return row["pair_key"], row["start"], row["end"], row.get("fold"), row.get("stage"), row.get("window")


def stats():
    return {"cells": 0, "base": 0, "failed": 0, "survivor_base": 0,
            "all_gates": 0, "representatives": 0, "SURVIVORSHIP_FLAG": 0, "pair_unavailable": 0}


class Analysis:
    def __init__(self, batch):
        self.batch = batch
        self.gate_counts = {name: Counter(evaluated=0, passed=0) for name in
                            (*LOCAL_GATES, "cost_2x", "delay_1bar", "survivorship",
                             "plateau", "multiple_testing")}
        self.reasons = Counter()
        self.families = defaultdict(stats)
        self.p_values = {}
        self.sample = ReturnSample()
        self.anchors = {}
        self.survivor_keys = {}
        self.pair_counts = Counter()
        self.pair_examples = []
        self.surfaces = {name: Surface(axes) for name, axes in batch.manifest["axes"].items()}

    def tally(self, checks):
        for name, passed in checks.items():
            self.gate_counts[name]["evaluated"] += 1
            self.gate_counts[name]["passed"] += bool(passed)
            if not passed:
                self.reasons[name] += 1

    def first_pass(self):
        for row in self.batch.rows():
            family = self.families[row["family_id"]]
            family["cells"] += 1
            if row["status"] != "OK":
                family["failed"] += 1
                self.reasons["failed_execution"] += 1
                continue
            cid = row[self.batch.key]
            self.sample.add(cid, row)
            if scenario(row) != SCENARIOS[0]:
                continue
            family["base"] += 1
            p = null_p(row)
            checks = local_gates(row, p)
            self.tally(checks)
            if row["universe_mode"] == "survivor_only":
                key = pair_context(row)
                if key in self.survivor_keys:
                    raise ValueError("ambiguous survivor-only base pair")
                self.survivor_keys[key] = (cid, row["family_id"])
                family["survivor_base"] += 1
                self.reasons["survivor_only"] += 1
            else:
                if p <= 0.05:
                    self.p_values[cid] = p
                if all(checks.values()):
                    group = cohort(row)
                    surface = self.surfaces[row["plugin"]]
                    self.anchors[cid] = (group, coordinate_key(row), surface.coordinate(row["params"]))

    def evidence(self):
        wanted = {(group, key) for group, key, _ in self.anchors.values()}
        groups = {group for group, _, _ in self.anchors.values()}
        plugins = {group[1] for group in groups}
        scores, stresses, pairs = defaultdict(dict), defaultdict(dict), defaultdict(dict)
        anchor_pairs = set()
        # A different universe mode shares the same context and parameter settings.
        opposite = {(group[:2] + ("survivor_only",) + group[3:], key) for group, key in wanted}
        anchors = {}
        for row in self.batch.rows():
            if row["status"] != "OK":
                continue
            context = pair_context(row)
            if row["plugin"] not in plugins and context not in self.survivor_keys:
                continue
            group = cohort(row)
            plan_key = group, coordinate_key(row)
            cid = row[self.batch.key]
            case = scenario(row)
            if context in self.survivor_keys or (case in SCENARIOS and (plan_key in wanted
                                                                         or plan_key in opposite)):
                mode = row["universe_mode"]
                if mode in pairs[context]:
                    raise ValueError("ambiguous paired result")
                pairs[context][mode] = {key: row[key] for key in
                                        ("cell_id", "pair_key", "plugin", "params", "cost_mult",
                                         "lag", "universe_mode", "metrics") if key in row}
            if group in groups and case == SCENARIOS[0]:
                point = self.surfaces[row["plugin"]].coordinate(row["params"])
                if point in scores[group]:
                    raise ValueError("ambiguous parameter surface point")
                scores[group][point] = row["metrics"]["sharpe"] if valid_metrics(row) else None
            if plan_key in wanted and case in SCENARIOS:
                if case in stresses[plan_key]:
                    raise ValueError("ambiguous stress evidence")
                stresses[plan_key][case] = benchmark(row), context
                anchor_pairs.add(context)
                if cid in self.anchors:
                    anchors[cid] = row
        audit = {}
        for context in sorted(set(self.survivor_keys) | anchor_pairs, key=encode):
            pair = pairs[context]
            result = survivorship(pair.get("survivor_only"), pair.get("with_delisted"))
            audit[context] = result["status"], result["SURVIVORSHIP_FLAG"]
            if context not in self.survivor_keys:
                continue
            _, family = self.survivor_keys[context]
            flag = result["SURVIVORSHIP_FLAG"]
            self.pair_counts[result["status"]] += 1
            self.pair_counts["SURVIVORSHIP_FLAG"] += flag is True
            self.families[family]["SURVIVORSHIP_FLAG"] += flag is True
            self.families[family]["pair_unavailable"] += flag is None
            if flag is not False and len(self.pair_examples) < 20:
                self.pair_examples.append({"context": context, "scope_label": "TRAIN_ONLY_NOT_G",
                                           "g_eligible": False, **result})
        return scores, stresses, audit, anchors

    def select(self, scores, stresses, pair_audit, rows, adjusted, n_total, n_eff):
        candidates = []
        review = []
        for cid, (group, key, point) in sorted(self.anchors.items()):
            row = rows[cid]
            surface = self.surfaces[row["plugin"]]
            terrain = surface.plateau(point, scores[group])
            variants = stresses[group, key]
            pair_ok = all(case in variants and pair_audit[variants[case][1]] == ("COMPARED", False)
                          for case in SCENARIOS)
            bonf, holm, eff_bonf, eff_holm = adjusted[cid]
            full_dsr, eff_dsr = dsr(row, n_total), dsr(row, n_eff)
            checks = {
                "cost_2x": variants.get((2, 1), (False, None))[0],
                "delay_1bar": variants.get((1, 2), (False, None))[0],
                "survivorship": pair_ok,
                "plateau": terrain["pass"],
                "multiple_testing": holm <= 0.05 and full_dsr >= 0.95,
            }
            self.tally(checks)
            if all(passed for name, passed in checks.items() if name != "multiple_testing"):
                evidence = {
                    "id": cid, "cohort": group, "coordinate": point, "params": row["params"],
                    "plateau": terrain, "net_return": row["metrics"]["net_return"],
                    "sharpe": row["metrics"]["sharpe"], "raw_p": self.p_values[cid],
                    "bonferroni": bonf, "holm": holm, "dsr": full_dsr,
                    "effective_bonferroni": eff_bonf, "effective_holm": eff_holm, "effective_dsr": eff_dsr,
                    "earlier_period_available": row.get("earlier_period") is not None,
                    "SURVIVORSHIP_FLAG": False, "pair_status": "COMPARED",
                    "scope_label": "TRAIN_ONLY_NOT_G", "g_eligible": False,
                }
                if checks["multiple_testing"]:
                    candidates.append(evidence)
                    self.families[row["family_id"]]["all_gates"] += 1
                else:
                    review.append(evidence)
        return representatives(candidates), representatives(review)[:20]

    def run(self):
        self.first_pass()
        n_total = self.batch.count + self.batch.prior
        estimated = self.sample.estimate(n_total)
        effective = estimated["effective_trials"]
        adjusted = adjustments(self.p_values, n_total, effective)
        if self.anchors or self.survivor_keys:
            scores, stresses, pairs, rows = self.evidence()
        else:
            scores, stresses, pairs, rows = {}, {}, {}, {}
        selected, review = self.select(scores, stresses, pairs, rows, adjusted, n_total, effective)
        for candidate in selected:
            self.families[candidate["cohort"][0]]["representatives"] += 1
        return {
            "interface_version": "ba_interface/v1", "scope_label": "TRAIN_ONLY_NOT_G",
            "synthetic": self.batch.manifest.get("synthetic", False),
            "g_eligible": False, "g_candidates": 0, "market": self.batch.market,
            "train_start": self.batch.start, "train_end": self.batch.end,
            "cells_counted_in_denominator": self.batch.count,
            "prior_trials": self.batch.prior, "full_trial_denominator": n_total,
            "correlation": estimated, "gate_counts": self.gate_counts,
            "rejection_reasons": self.reasons, "families": self.families,
            "pair_counts": self.pair_counts, "survivorship_examples": self.pair_examples,
            "candidate_count": len(selected), "candidates": selected,
            "multiple_testing_rejections": review,
            "heatmaps": [{"cohort": group, "axes": self.surfaces[group[1]].declared_axes,
                          "points": self.surfaces[group[1]].heatmap(s)}
                         for group, s in sorted(scores.items(), key=lambda item: encode(item[0]))],
        }


def markdown(result):
    def safe(value):
        return str(value).replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")

    lines = ["# BA6 TRAIN 결과", "",
             f"**{result['cells_counted_in_denominator']:,}셀 계상 · "
             f"탐색 후보 {result['candidate_count']:,}개 · G 후보 0개**", "",
             f"`TRAIN_ONLY_NOT_G` · {result['market']} · "
             f"{result['train_start']} ~ {result['train_end']} · "
             f"합성 {'예' if result['synthetic'] else '아니오'}", "",
             f"전체 보정 분모 {result['full_trial_denominator']:,} · "
             f"군집 진단 분모 {result['correlation']['effective_trials']:,}", "",
             "## 상위 탐색 후보", "",
             "| 패밀리 | 셀 | 매개변수 | 순수익 | 샤프 | Holm | DSR | 상폐 짝 대조 |",
             "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |"]
    for row in result["candidates"][:20]:
        lines.append(f"| {safe(row['cohort'][0])} | {row['id']} | {safe(encode(row['params']))} | "
                     f"{row['net_return']:.2%} | {row['sharpe']:.3f} | {row['holm']:.4g} | "
                     f"{row['dsr']:.4f} | SURVIVORSHIP_FLAG=False |")
    if result["multiple_testing_rejections"]:
        lines += ["", "## 다중검정 탈락 대표", "",
                  "| 패밀리 | 셀 | 원 p | 전체 Holm | 군집 Holm | 전체 DSR | 군집 DSR |",
                  "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
        for row in result["multiple_testing_rejections"]:
            lines.append(f"| {safe(row['cohort'][0])} | {row['id']} | {row['raw_p']:.4g} | "
                         f"{row['holm']:.4g} | {row['effective_holm']:.4g} | "
                         f"{row['dsr']:.4f} | {row['effective_dsr']:.4f} |")
    lines += ["", "## 게이트별 통과 및 탈락", "",
              "| 게이트 | 평가 | 통과 | 탈락 |", "| --- | ---: | ---: | ---: |"]
    for label, values in result["gate_counts"].items():
        n, passed = values["evaluated"], values["passed"]
        lines.append(f"| {label} | {n:,} | {passed:,} | {n-passed:,} |")
    lines += ["", "탈락 사유는 중복 집계한다.", ""]
    lines.extend(f"- {key} · {value:,}" for key, value in sorted(result["rejection_reasons"].items()))
    lines += ["", "## 패밀리별 대사", "",
              "| 패밀리 | 전체 셀 | 기본 성공 셀 | 실행 실패 | 생존 기본 | 편향 플래그 | 짝 미확인 | 전 관문 | 대표 |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, family in sorted(result["families"].items()):
        lines.append("| " + " | ".join([safe(name), *(f"{family[k]:,}" for k in stats())]) + " |")
    return "\n".join(lines) + "\n"


def registry_code(result, report, execution):
    kwargs = dict(track="coin" if result["market"] == "coin" else "stock", phase="TRAIN",
                  title="BA6 recovered TRAIN results", method="Parameter plateau and robustness gates",
                  scope=f"{result['train_start']}~{result['train_end']} TRAIN_ONLY_NOT_G",
                  headline_metric=f"{result['candidate_count']} triage / "
                                  f"{result['cells_counted_in_denominator']} recovered cells",
                  verdict="VALIDATION_REQUIRED" if result["candidate_count"] else "NOT_EVALUABLE",
                  artifacts=[str(execution)], doc_ref=str(report),
                  note="Recovered cells are reconciled here. G candidates=0.")
    guard = "    raise SystemExit('Synthetic results cannot enter the research registry')\n"
    if not result["synthetic"]:
        guard = ("    import os\n    import sys\n"
                 f"    sys.path.insert(0, {str(Path(__file__).resolve().parents[3])!r})\n"
                 f"    sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / 'orderblock_loop')!r})\n"
                 "    from research_paths import require_trading_data_dir\n"
                 "    require_trading_data_dir(os.environ.get('TRADING_DATA_DIR'))\n"
                 "    from scripts.research.registry import log_experiment\n"
                 f"    print(log_experiment(**{kwargs!r}))\n")
    return '"""Explicit registry entry point generated by BA6."""\nif __name__ == "__main__":\n' + guard


def main(argv=None, *, generated_batch=None):
    require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", required=True, type=Path, help="new BA6 JSON output path")
    args = parser.parse_args(argv)
    output = require_within_trading_data(args.out)
    if output.suffix != ".json" or not output.name.startswith("ba6_"):
        parser.error("--out must be a new ba6_*.json inside trading_data")
    report, registry = output.with_suffix(".md"), output.with_name(output.stem + "_registry.py")
    outputs = [require_within_trading_data(p) for p in (output, report, registry)]
    if any(os.path.lexists(p) for p in outputs):
        parser.error("output path already exists")
    if shutil.disk_usage(output.parent).free < 40 * 1024**3:
        raise RuntimeError("less than 40 GiB free")
    if generated_batch is not None and (generated_batch.path != require_within_trading_data(args.manifest)
                                        or generated_batch.manifest.get("synthetic") is not True):
        raise ValueError("generated batch is outside the benchmark contract")
    result = Analysis(generated_batch if generated_batch is not None else Batch(args.manifest)).run()
    result["execution_json"] = str(output)
    texts = [json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
             markdown(result), registry_code(result, report, output)]
    # Write JSON last so downstream processes can use it as the completion marker.
    for path, contents in reversed(list(zip(outputs, texts))):
        with os.fdopen(create_exclusive_data_file(path), "w") as handle:
            handle.write(contents)
    return result


if __name__ == "__main__":
    main()
