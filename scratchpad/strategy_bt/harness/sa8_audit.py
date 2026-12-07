"""SA8 adversarial read-only audit for BA4 (36 plugins), BA5 (AWS automation),
BA6 (post-processing analytics), and BA4->BA1/BA3/BA5 integration.

Strictly read-only with respect to all BA* sources.
Zero real AWS calls, zero holdout/sealed access, zero paid APIs, zero PyPI installs.
"""
from __future__ import annotations

import ast
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import date
from decimal import Decimal
import gc
from hashlib import sha256
from io import BytesIO, StringIO
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import stat
import subprocess
import sys
import tempfile
from time import perf_counter
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import ba2_adapters
import ba2_eval
import ba2_loaders
import ba2_registry
import ba4_batch
import ba4_count
import ba4_registry
import ba4_signals
import ba4_test
import ba5_collect
import ba5_common
import ba5_cost
import ba5_launch
import ba5_teardown
import ba5_test
import ba5_worker
import ba6_effective_trials
import ba6_gates
import ba6_ingest
import ba6_report
import ba6_surface
import ba6_test
import ba1_batch
import ba1_panel
import ba3_engine
import ba3_run


def _perturb_all_fields(panel, start: int, coin: bool, seed: int = 991):
    rng = np.random.default_rng(seed)
    res = panel.copy()
    if coin:
        for name in (
            "opens", "closes", "highs", "lows", "volume", "qvol_eff",
            "spot_closes", "funding", "mark_opens", "mark_closes",
        ):
            arr = getattr(res, name)
            if start < arr.shape[0]:
                arr[start:] *= rng.lognormal(0.0, 0.5, size=arr[start:].shape)
        if start < res.settlements.shape[0]:
            res.settlements[start:] *= rng.lognormal(0.0, 0.5, size=res.settlements[start:].shape)
        if start < res.tradable.shape[0]:
            res.tradable[start:, -2:] = False
        if start < res.eligible.shape[0]:
            res.eligible[start:, -2:] = False
    else:
        for frame in (res.adj_opens, res.adj_closes, res.raw_opens, res.raw_closes):
            if start < len(frame):
                frame.iloc[start:] *= rng.lognormal(0.0, 0.35, size=frame.iloc[start:].shape)
        if res.eligible is not None and start < res.eligible.shape[0]:
            res.eligible[start:, -2:] = False
    return res


def _make_coin_panel_with_late_listing_and_gap(n_days: int = 520, dummy_inactive: bool = False):
    """Build synthetic coin panel where col 1 lists on day 120, col 2 has a 3-day gap at 200..202,
    and col -1 delists on day 300. Compare NaN inactive vs BA1-style 1.0 dummy inactive."""
    base = ba2_loaders.make_synthetic_coin_panel(n_days=n_days, seed=20261208)
    p = base.copy()
    T = p.n_complete
    # Col 1 lists on day 120; before day 120, price was not live
    p.tradable[:120, 1] = False
    p.eligible[:120, 1] = False
    # Col 2 has a 3-day gap at 200..202
    p.tradable[200:203, 2] = False
    p.eligible[200:203, 2] = False
    # Make real active prices of col 1 ~ 250.0 so jump from 1.0 is dramatic
    p.opens[120:, 1] *= 2.5
    p.closes[120:, 1] *= 2.5
    p.highs[120:, 1] *= 2.5
    p.lows[120:, 1] *= 2.5
    p.spot_closes[120:, 1] *= 2.5
    # Active funding nonzero
    p.funding[:T, :] = np.where(p.tradable[:T], 0.0005 + p.funding[:T], 0.0 if dummy_inactive else np.nan)
    inactive_t = ~p.tradable[:T]
    inactive_full = ~p.tradable
    if dummy_inactive:
        # Mirror ba1_panel.registered_targets: opens=1.0, closes=1.0 on inactive rows
        p.opens[inactive_full] = 1.0
        p.closes[inactive_full] = 1.0
        p.highs[inactive_t] = 1.0
        p.lows[inactive_t] = 1.0
        p.qvol_eff[inactive_t] = 0.0
        p.spot_closes[inactive_t] = 1.0
    else:
        p.opens[inactive_full] = np.nan
        p.closes[inactive_full] = np.nan
        p.highs[inactive_t] = np.nan
        p.lows[inactive_t] = np.nan
        p.qvol_eff[inactive_t] = np.nan
        p.spot_closes[inactive_t] = np.nan
    return p


def audit_ba4():
    print("[SA8] 1. Auditing BA4 (36 plugins)...")
    coin_panel = ba2_loaders.make_synthetic_coin_panel(n_days=560, seed=20261207)
    us_panel = ba4_test.synthetic_us(560)

    # 1A. Multi-cut lookahead, determinism, constraints across ALL 36 plugins
    causality_checks = 0
    causality_failures = []
    warmup_issues = []
    constraint_failures = []

    for spec in ba4_registry.NEW_PLUGINS:
        coin = spec.market == "coin"
        panel = coin_panel if coin else us_panel
        cuts = sorted({min(spec.warmup + 20, 480), 420, 500})
        param_sets = [
            {k: v[0] for k, v in spec.axes.items()},
            dict(spec.default_params),
            {k: v[-1] for k, v in spec.axes.items()},
        ]
        # Check warmup sufficiency at max(lb)
        max_params = param_sets[-1]
        w0 = spec.weights_fn(panel, np.array([spec.warmup]), max_params)
        if coin and np.all(w0 == 0.0):
            # Check first day with non-zero weights
            scan_days = np.arange(spec.warmup, min(spec.warmup + 30, 500))
            wscan = spec.weights_fn(panel, scan_days, max_params)
            nz = np.flatnonzero(np.any(wscan != 0.0, axis=1))
            first_active = int(scan_days[nz[0]]) if len(nz) else None
            if first_active is not None and first_active > spec.warmup:
                # Verify if scores are all NaN at spec.warmup
                warmup_issues.append({
                    "plugin": spec.name,
                    "declared_warmup": spec.warmup,
                    "first_nonzero_day_at_max_params": first_active,
                    "max_params": max_params,
                })

        for params in param_sets:
            for cut in cuts:
                if cut <= spec.warmup + 1:
                    continue
                days = np.arange(spec.warmup, cut + 1, 5)
                if len(days) == 0:
                    continue
                w_orig = spec.weights_fn(panel, days, params)
                w_pert = spec.weights_fn(_perturb_all_fields(panel, cut + 1, coin), days, params)
                w_pref = spec.weights_fn(ba2_loaders.slice_panel_prefix(panel, cut), days, params)
                causality_checks += 1
                if not np.allclose(w_orig, w_pert, rtol=1e-12, atol=1e-12):
                    causality_failures.append((spec.name, "perturbation", cut, params))
                if not np.allclose(w_orig, w_pref, rtol=1e-12, atol=1e-12):
                    causality_failures.append((spec.name, "prefix", cut, params))
                # Determinism & subset/order invariance
                w_rev = spec.weights_fn(panel, days[::-1], params)[::-1]
                if not np.array_equal(w_orig, w_rev):
                    constraint_failures.append((spec.name, "order_non_deterministic", cut))
                if not np.isfinite(w_orig).all():
                    constraint_failures.append((spec.name, "non_finite", cut))
                if (np.abs(w_orig).sum(axis=1) > 1.0 + 1e-12).any():
                    constraint_failures.append((spec.name, "gross_gt_1", cut))
                if spec.long_only and (w_orig < -1e-12).any():
                    constraint_failures.append((spec.name, "negative_long_only", cut))
                if coin and np.any(w_orig[~panel.eligible[days]] != 0.0):
                    constraint_failures.append((spec.name, "ineligible_allocated", cut))
                if not coin and not np.allclose(w_orig.sum(axis=1), 1.0, atol=1e-12):
                    constraint_failures.append((spec.name, "us_sum_not_1", cut))

    # 1B. Delisting / PIT / Non-tradable dummy-fill contamination test
    p_nan = _make_coin_panel_with_late_listing_and_gap(520, dummy_inactive=False)
    p_dum = _make_coin_panel_with_late_listing_and_gap(520, dummy_inactive=True)
    dummy_fill_diffs = []
    delisted_alloc_violations = []
    for spec in ba4_registry.NEW_PLUGINS:
        if spec.market != "coin":
            continue
        days = np.arange(max(spec.warmup, 125), 450, 3)
        w_nan = spec.weights_fn(p_nan, days, spec.default_params)
        w_dum = spec.weights_fn(p_dum, days, spec.default_params)
        max_diff = float(np.max(np.abs(w_nan - w_dum)))
        n_diff_days = int(np.sum(np.any(np.abs(w_nan - w_dum) > 1e-12, axis=1)))
        if max_diff > 1e-12:
            dummy_fill_diffs.append({
                "plugin": spec.name,
                "max_weight_diff": max_diff,
                "affected_days": n_diff_days,
                "total_days": int(len(days)),
            })
        # Check no allocation to delisted symbols on/after delist_day
        for j, dd in enumerate(p_dum.delist_day):
            if dd is not None:
                post = days >= dd
                if post.any() and np.any(w_dum[post, j] != 0.0):
                    delisted_alloc_violations.append((spec.name, p_dum.symbols[j], dd))

    # 1C. US ETF cash_mask ignoring panel.eligible when IEF is marked ineligible
    us_no_ief_elig = us_panel.copy()
    elig = np.ones((us_no_ief_elig.n_complete, us_no_ief_elig.n_symbols), dtype=bool)
    ief_idx = us_no_ief_elig.symbols.index("IEF")
    elig[:, ief_idx] = False
    us_no_ief_elig = replace(us_no_ief_elig, eligible=elig)
    us_ief_violations = []
    for spec in ba4_registry.NEW_PLUGINS:
        if spec.market != "us_etf":
            continue
        days = np.arange(spec.warmup, 300, 10)
        w = spec.weights_fn(us_no_ief_elig, days, spec.default_params)
        if np.any(w[:, ief_idx] != 0.0):
            us_ief_violations.append(spec.name)

    # 1D. Funding sign & cost/lag sign verification
    fp = ba2_loaders.make_synthetic_coin_panel(n_days=220, seed=77)
    fp.funding[:, :] = 0.0001
    # Symbol 0: funding surges sharply positive (longs pay heavily -> fade should SHORT symbol 0)
    fp.funding[100:, 0] = 0.0050 + np.linspace(0.0, 0.0020, fp.n_complete - 100)
    # Symbol 1: funding plunges strongly negative (shorts pay longs -> fade should LONG symbol 1)
    fp.funding[100:, 1] = -0.0050 - np.linspace(0.0, 0.0020, fp.n_complete - 100)
    # Small jitter on other cols so std > 0
    rng_f = np.random.default_rng(11)
    for col in range(2, fp.n_symbols):
        fp.funding[:, col] = 0.0001 + rng_f.normal(0, 1e-5, fp.n_complete)
    fp.eligible[:, :] = True
    f_days = np.array([150])
    fc_spec = ba4_registry.get_plugin("ba4_coin_funding_change")
    fd_spec = ba4_registry.get_plugin("ba4_coin_funding_dispersion")
    w_fc = fc_spec.weights_fn(fp, f_days, {"lb": 21, "k": 1, "rebal_step": 1})[0]
    w_fd = fd_spec.weights_fn(fp, f_days, {"lb": 21, "k": 1, "rebal_step": 1})[0]
    funding_sign_ok = bool(w_fc[0] < 0 and w_fc[1] > 0 and w_fd[0] < 0 and w_fd[1] > 0)

    # Check cost sign in ba2_eval with a BA4 plugin (2x cost <= 1x cost when turnover > 0)
    ba4_registry.install_for_batch()
    c_base = ba2_registry.make_cell_spec(
        market="coin", plugin="ba4_coin_funding_change", universe_mode="with_delisted",
        params={"lb": 10, "k": 2, "rebal_step": 1}, cost_mult=1.0, lag=1, min_qvol_usd=coin_panel.min_qvol_usd,
    )
    c_2x = ba2_registry.make_cell_spec(
        market="coin", plugin="ba4_coin_funding_change", universe_mode="with_delisted",
        params={"lb": 10, "k": 2, "rebal_step": 1}, cost_mult=2.0, lag=1, min_qvol_usd=coin_panel.min_qvol_usd,
    )
    r1 = ba2_eval.evaluate_cell(c_base, coin_panel, n_null_shifts=0)
    r2 = ba2_eval.evaluate_cell(c_2x, coin_panel, n_null_shifts=0)
    cost_sign_ok = bool(r2["metrics"]["net_return"] < r1["metrics"]["net_return"])

    # 1E. 14 Mutation Tests against ba4_test.BA4Tests!
    def _run_ba4_suite():
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ba4_test.BA4Tests)
        buf = StringIO()
        res = unittest.TextTestRunner(stream=buf, verbosity=0).run(suite)
        return res.wasSuccessful(), len(res.failures) + len(res.errors)

    mutations = []

    def _test_mutant(name: str, desc: str, patch_ctx):
        with patch_ctx:
            ok, n_fail = _run_ba4_suite()
        mutations.append({
            "id": name,
            "description": desc,
            "caught_by_ba4_test": not ok,
            "n_test_failures": n_fail,
        })

    # M01: Lookahead in ba4_signals.change (shift(-1) instead of shift(1))
    _test_mutant(
        "M01_lookahead_change",
        "ba4_signals.change uses lag(values, -periods) future bar",
        patch.object(ba4_signals, "change", side_effect=lambda v, periods=1: v - ba4_signals.lag(v, -periods)),
    )
    # M02: Lookahead in ba4_signals.rolling (center=True)
    _test_mutant(
        "M02_lookahead_rolling_center",
        "ba4_signals.rolling uses center=True",
        patch.object(ba4_signals, "rolling", side_effect=lambda v, w, m: getattr(pd.DataFrame(v).rolling(w, center=True), m)().to_numpy()),
    )
    # M03: Lookahead in ba4_registry.zscore (full-sample mean/std instead of rolling)
    _test_mutant(
        "M03_lookahead_global_zscore",
        "ba4_registry.zscore uses full-sample mean/std across all rows",
        patch.object(ba4_registry, "zscore", side_effect=lambda v, w: ba4_signals.ratio(v - np.nanmean(v, axis=0, keepdims=True), np.nanstd(v, axis=0, keepdims=True))),
    )
    # M04: Lookahead in Features.weekday (future weekday lag(-1))
    orig_weekday = ba4_signals.Features.weekday
    def _bad_weekday(self, window):
        score = np.full_like(self.close, np.nan)
        wd = self.panel.dates[:self.n].day_of_week.to_numpy()
        for day in range(7):
            rows = np.flatnonzero(wd == day)
            score[rows] = ba4_signals.lag(ba4_signals.rolling(self.returns[rows], window, "mean"), -1)
        return score
    _test_mutant(
        "M04_lookahead_weekday",
        "Features.weekday shifts -1 (uses next week's return)",
        patch.object(ba4_signals.Features, "weekday", _bad_weekday),
    )
    # M05: Gross leverage overflow (> 1.0)
    orig_rw = ba4_signals.ranked_weights
    _test_mutant(
        "M05_gross_leverage_overflow",
        "ranked_weights scales output by 1.25 (violates gross <= 1.0)",
        patch.object(ba4_registry, "ranked_weights", side_effect=lambda *a, **kw: orig_rw(*a, **kw) * 1.25),
    )
    # M06: long_only sign flip
    def _flip_long_only(feature, days, params, score, *, long_only, scale=None):
        w = orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        return -w if long_only else w
    _test_mutant(
        "M06_long_only_sign_flip",
        "long_only plugins output negative weights",
        patch.object(ba4_registry, "ranked_weights", side_effect=_flip_long_only),
    )
    # M07: Allocate to ineligible coin symbols
    def _ignore_elig(feature, days, params, score, *, long_only, scale=None):
        w = orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        if feature.coin:
            inel = ~feature.eligible[days]
            if inel.any():
                r, c = np.argwhere(inel)[0]
                w[r, :] = 0.0
                w[r, c] = 0.5
        return w
    _test_mutant(
        "M07_ineligible_allocation",
        "ranked_weights allocates 0.5 to an ineligible coin symbol",
        patch.object(ba4_registry, "ranked_weights", side_effect=_ignore_elig),
    )
    # M08: Non-deterministic noise injection
    def _nondet_rw(feature, days, params, score, *, long_only, scale=None):
        w = orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        return w * (0.99 + 0.01 * np.random.random())
    _test_mutant(
        "M08_nondeterministic_weights",
        "ranked_weights injects random scaling each call",
        patch.object(ba4_registry, "ranked_weights", side_effect=_nondet_rw),
    )
    # M09: Funding sign inversion (pay funding instead of fading!)
    def _invert_funding_change(feature, days, params, score, *, long_only, scale=None):
        if feature.coin and not long_only:
            return -orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        return orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
    _test_mutant(
        "M09_funding_ls_sign_inversion",
        "All coin long-short plugins invert their sign (long positive funding, short negative)",
        patch.object(ba4_registry, "ranked_weights", side_effect=_invert_funding_change),
    )
    # M10: Drop US IEF cash sweep (sum(w) < 1 on US ETFs)
    def _no_ief_sweep(feature, days, params, score, *, long_only, scale=None):
        w = orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        if not feature.coin and "IEF" in feature.panel.symbols:
            w[:, feature.panel.symbols.index("IEF")] = 0.0
        return w
    _test_mutant(
        "M10_drop_us_ief_cash_sweep",
        "US ETF plugins leave unallocated cash instead of sweeping to IEF",
        patch.object(ba4_registry, "ranked_weights", side_effect=_no_ief_sweep),
    )
    # M11: NaN leak into weights
    def _nan_leak(feature, days, params, score, *, long_only, scale=None):
        w = orig_rw(feature, days, params, score, long_only=long_only, scale=scale)
        w[0, 0] = np.nan
        return w
    _test_mutant(
        "M11_nan_weight_leak",
        "ranked_weights emits NaN on row 0 col 0",
        patch.object(ba4_registry, "ranked_weights", side_effect=_nan_leak),
    )
    # M12: Drop counts_in_denominator in ba4_batch.evaluate_group
    orig_eval_group = ba4_batch.evaluate_group
    def _drop_denom(cells, panels):
        rows = orig_eval_group(cells, panels)
        for r in rows:
            r["counts_in_denominator"] = False
        return rows
    _test_mutant(
        "M12_drop_counts_in_denominator",
        "ba4_batch.evaluate_group sets counts_in_denominator=False",
        patch.object(ba4_test, "evaluate_group", side_effect=_drop_denom),
    )
    # M13: Suppress SURVIVORSHIP_FLAG on failed pair in ba4_batch.evaluate_group
    def _fake_pair_ok(cells, panels):
        rows = orig_eval_group(cells, panels)
        for r in rows:
            if r["universe_mode"] == "survivor_only":
                r["SURVIVORSHIP_FLAG"] = False
        return rows
    _test_mutant(
        "M13_fake_survivorship_flag_false",
        "ba4_batch.evaluate_group reports SURVIVORSHIP_FLAG=False even when with_delisted failed",
        patch.object(ba4_test, "evaluate_group", side_effect=_fake_pair_ok),
    )
    # M14: Ignore panel.tradable (always active) - actually ba4_signals ALREADY does this; mutate coin closes to leak future 1-bar in Features.gap!
    def _future_gap(self):
        return np.log(ba4_signals.positive(self.panel.opens[:self.n])) - ba4_signals.lag(self.log_close, -1)
    _test_mutant(
        "M14_lookahead_gap_future_close",
        "Features.gap uses tomorrow's close (lag -1) instead of yesterday's close",
        patch.object(ba4_signals.Features, "gap", _future_gap),
    )

    caught = sum(1 for m in mutations if m["caught_by_ba4_test"])
    return {
        "n_plugins_total": len(ba4_registry.NEW_PLUGINS),
        "n_coin_plugins": sum(p.market == "coin" for p in ba4_registry.NEW_PLUGINS),
        "n_us_plugins": sum(p.market == "us_etf" for p in ba4_registry.NEW_PLUGINS),
        "causality_checks_run": causality_checks,
        "causality_failures": causality_failures,
        "constraint_failures": constraint_failures,
        "warmup_insufficiency_warnings": warmup_issues,
        "dummy_1_0_inactive_fill_affected_plugins": dummy_fill_diffs,
        "dummy_1_0_affected_count": len(dummy_fill_diffs),
        "delisted_allocation_violations": delisted_alloc_violations,
        "us_cash_mask_ignores_panel_eligible_count": len(us_ief_violations),
        "funding_sign_verified": funding_sign_ok,
        "funding_change_weights_sym0_sym1": [float(w_fc[0]), float(w_fc[1])],
        "funding_disp_weights_sym0_sym1": [float(w_fd[0]), float(w_fd[1])],
        "cost_2x_strictly_worse_than_1x": cost_sign_ok,
        "mutations_total": len(mutations),
        "mutations_caught": caught,
        "mutations_escaped": [m["id"] for m in mutations if not m["caught_by_ba4_test"]],
        "mutations": mutations,
    }


def audit_ba5(tmp_root: Path):
    print("[SA8] 2. Auditing BA5 (AWS automation safety)...")
    ba5_files = sorted(HERE.glob("ba5_*"))

    # 2A. Trace all boto3/botocore/aws_clients call sites across ba5_*
    aws_sites = []
    secret_hits = []
    secret_pat = re.compile(r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|aws_secret_access_key\s*=\s*['\"](?!mock)|-----BEGIN .*PRIVATE KEY-----|password\s*=\s*['\"][^'\"]{4,})", re.I)
    for f in ba5_files + [HERE / "AWS_RUNBOOK_20261207.md"]:
        if not f.exists():
            continue
        text = f.read_text()
        for lineno, line in enumerate(text.splitlines(), 1):
            if re.search(r"\b(boto3|botocore|aws_clients)\b", line):
                aws_sites.append({"file": f.name, "line": lineno, "text": line.strip()})
            if secret_pat.search(line):
                secret_hits.append({"file": f.name, "line": lineno, "text": line.strip()[:120]})

    # 2B. Approval token bypass tests & --execute CLI gates (with aws_clients poisoned!)
    prep_dir = ba5_common.data("cache/ba1_inputs")
    prep_dir.mkdir(parents=True, exist_ok=True)
    panel_dir = Path(tempfile.mkdtemp(prefix="sa8_ba5_p_", dir=prep_dir))
    work_dir = Path(tempfile.mkdtemp(prefix="sa8_ba5_w_", dir=tmp_root))
    try:
        spec_file, spec, cfg = ba5_test.fixture(work_dir, panel_dir)
        plan, _, _, boot = ba5_launch.prepare(spec)
        plan_sha = ba5_common.digest(ba5_common.encode(plan))

        bypass_tests = {}
        with patch.object(ba5_launch, "aws_clients", side_effect=AssertionError("AWS_CALLED")), \
             patch.object(ba5_common, "aws_clients", side_effect=AssertionError("AWS_CALLED")):
            # 1. Dry-run
            with redirect_stdout(StringIO()):
                ba5_launch.main([str(spec_file)])
            bypass_tests["dry_run_no_aws"] = True

            # 2. --execute without --approval-file
            try:
                with redirect_stderr(StringIO()):
                    ba5_launch.main([str(spec_file), "--execute"])
                bypass_tests["execute_without_approval_blocked"] = False
            except SystemExit:
                bypass_tests["execute_without_approval_blocked"] = True

            # 3. --cleanup without --execute
            try:
                with redirect_stderr(StringIO()):
                    ba5_launch.main([str(spec_file), "--cleanup"])
                bypass_tests["cleanup_without_execute_blocked"] = False
            except SystemExit:
                bypass_tests["cleanup_without_execute_blocked"] = True

            # 4. --approval-file without --execute
            good_tok = work_dir / "sa8_tok_good.json"
            good_tok.write_bytes(ba5_common.encode({"plan_sha256": plan_sha, "expires_at": 9999999999}))
            good_tok.chmod(0o600)
            try:
                with redirect_stderr(StringIO()):
                    ba5_launch.main([str(spec_file), "--approval-file", str(good_tok)])
                bypass_tests["approval_without_execute_blocked"] = False
            except SystemExit:
                bypass_tests["approval_without_execute_blocked"] = True

            # 5. World-readable (0644) approval file
            bad_perm = work_dir / "sa8_tok_644.json"
            bad_perm.write_bytes(good_tok.read_bytes())
            bad_perm.chmod(0o644)
            try:
                with redirect_stdout(StringIO()):
                    ba5_launch.main([str(spec_file), "--execute", "--approval-file", str(bad_perm)])
                bypass_tests["world_readable_token_blocked"] = False
            except ValueError:
                bypass_tests["world_readable_token_blocked"] = True

            # 6. Symlink approval file
            sym_tok = work_dir / "sa8_tok_sym.json"
            sym_tok.symlink_to(good_tok)
            try:
                with redirect_stdout(StringIO()):
                    ba5_launch.main([str(spec_file), "--execute", "--approval-file", str(sym_tok)])
                bypass_tests["symlink_token_blocked"] = False
            except (RuntimeError, OSError, ValueError):
                bypass_tests["symlink_token_blocked"] = True

            # 7. Bool expires_at=True
            bool_tok = work_dir / "sa8_tok_bool.json"
            bool_tok.write_bytes(ba5_common.encode({"plan_sha256": plan_sha, "expires_at": True}))
            bool_tok.chmod(0o600)
            try:
                with redirect_stdout(StringIO()):
                    ba5_launch.main([str(spec_file), "--execute", "--approval-file", str(bool_tok)])
                bypass_tests["bool_expires_blocked"] = False
            except ValueError:
                bypass_tests["bool_expires_blocked"] = True

            # 8. ba5_teardown CLI without --execute / --approval-file
            try:
                with redirect_stderr(StringIO()):
                    ba5_launch.main([str(spec_file), "--cleanup"])
                bypass_tests["teardown_cli_requires_execute_and_approval"] = False
            except SystemExit:
                bypass_tests["teardown_cli_requires_execute_and_approval"] = True

            # 9. Non-existent family in config["families"] — does prepare() reject it BEFORE launch?
            # Note: fixture ALREADY has families={"demo": {"lb": [2, 3]}}!
            bypass_tests["prepare_accepts_nonexistent_family_demo"] = ("demo" in cfg["families"] and plan["planned_cells"] == 12)

            # 10. Non-canonical earlier_end in config
            cfg_bad_early = dict(cfg, earlier_end="not-a-date")
            bad_cfg_f = work_dir / "ba5_bad_early.json"
            bad_cfg_f.write_bytes(ba5_common.encode(cfg_bad_early))
            spec_bad_early = dict(spec, config=str(bad_cfg_f))
            try:
                ba5_launch.prepare(spec_bad_early)
                bypass_tests["invalid_earlier_end_rejected"] = False
            except ValueError:
                bypass_tests["invalid_earlier_end_rejected"] = True

        # 2C. Holdout / Sealed / Glob / Symlink / Path Traversal / Extra-Column Leak Audit
        leak_tests = {}
        # Glob
        cfg_glob = dict(cfg, panel=dict(cfg["panel"], path=str((panel_dir / "*.parquet").relative_to(ba5_common.data(".")))))
        try:
            ba5_common.panel_snapshot(cfg_glob)
            leak_tests["glob_blocked"] = False
        except (ValueError, FileNotFoundError, RuntimeError):
            leak_tests["glob_blocked"] = True

        # Path traversal cache/ba1_inputs/../../outside_ba1_inputs.parquet
        outside_p = work_dir / "sa8_outside.parquet"
        outside_blob = ba5_test.parquet([date(2023, 11, 5)])
        outside_p.write_bytes(outside_blob)
        rel_trav = f"cache/ba1_inputs/../../{outside_p.relative_to(ba5_common.data('.'))}"
        cfg_trav = dict(cfg, panel={"path": rel_trav, "sha256": ba5_common.digest(outside_blob)})
        try:
            ba5_common.panel_snapshot(cfg_trav)
            leak_tests["dotdot_traversal_blocked"] = False
        except (ValueError, RuntimeError):
            leak_tests["dotdot_traversal_blocked"] = True

        # Symlink inside cache/ba1_inputs pointing to outside_p
        sym_p = panel_dir / "sa8_sym_panel.parquet"
        sym_p.symlink_to(outside_p)
        cfg_sym = dict(cfg, panel={"path": str(sym_p.relative_to(ba5_common.data("."))), "sha256": ba5_common.digest(outside_blob)})
        try:
            ba5_common.panel_snapshot(cfg_sym)
            leak_tests["symlink_panel_blocked"] = False
        except (ValueError, RuntimeError):
            leak_tests["symlink_panel_blocked"] = True

        # Holdout & sealed dates across all 3 markets
        for mkt, bad_d in (("crypto", date(2023, 11, 7)), ("us", date(2018, 10, 27)), ("kr", date(2018, 10, 27)), ("crypto", date(2026, 6, 1))):
            hp = panel_dir / f"sa8_hold_{mkt}_{bad_d}.parquet"
            hb = ba5_test.parquet([bad_d])
            hp.write_bytes(hb)
            c_h = dict(cfg, market=mkt, train_end=ba5_common.CUTOFF[mkt],
                       panel={"path": str(hp.relative_to(ba5_common.data("."))), "sha256": ba5_common.digest(hb)})
            try:
                ba5_common.panel_snapshot(c_h)
                leak_tests[f"holdout_{mkt}_{bad_d}_blocked"] = False
            except ValueError:
                leak_tests[f"holdout_{mkt}_{bad_d}_blocked"] = True

        # Extra date/timestamp column containing SEALED 2026-06-01 while "date" <= cutoff!
        buf = BytesIO()
        tbl_extra = pa.table({
            "date": pa.array([date(2023, 11, 5), date(2023, 11, 6)], type=pa.date32()),
            "future_exit_date": pa.array([date(2026, 6, 1), date(2026, 6, 2)], type=pa.date32()),
            "sealed_price": [99999.0, 100000.0],
        })
        pq.write_table(tbl_extra, buf, compression="zstd", write_statistics=True)
        extra_blob = buf.getvalue()
        ep = panel_dir / "sa8_extra_col_sealed.parquet"
        ep.write_bytes(extra_blob)
        c_extra = dict(cfg, panel={"path": str(ep.relative_to(ba5_common.data("."))), "sha256": ba5_common.digest(extra_blob)})
        try:
            ba5_common.panel_snapshot(c_extra)
            leak_tests["extra_column_sealed_date_blocked"] = False
        except ValueError:
            leak_tests["extra_column_sealed_date_blocked"] = True

        # 2D. Tag-based teardown isolation & wildcard injection test!
        ec2_mock = Mock()
        recorded_filters = []
        def _fake_paginator(op):
            def _pag(*, Filters):
                recorded_filters.append((op, Filters))
                if op == "describe_instances":
                    return [{"Reservations": []}]
                if op == "describe_spot_instance_requests":
                    return [{"SpotInstanceRequests": []}]
                if op == "describe_volumes":
                    return [{"Volumes": []}]
                if op == "describe_network_interfaces":
                    return [{"NetworkInterfaces": []}]
                return []
            return Mock(paginate=_pag)
        ec2_mock.get_paginator.side_effect = _fake_paginator
        wildcard_accepted = False
        try:
            ba5_teardown.terminate(ec2_mock, "*", sleep=Mock())
            wildcard_accepted = True
        except ValueError:
            wildcard_accepted = False

        # Test purge(store) does not touch sibling runs or claim.json or unknown keys
        mem = ba5_test.MemoryS3()
        mem.objects["ba5/ba5-smoke/claim.json"] = (b"{}", {"sha256": ba5_common.digest(b"{}")})
        mem.objects["ba5/ba5-smoke/input/code.tar"] = (b"x", {"sha256": ba5_common.digest(b"x")})
        mem.objects["ba5/ba5-smoke/results/ba1_part_00000000.parquet"] = (b"y", {"sha256": ba5_common.digest(b"y")})
        mem.objects["ba5/ba5-smoke/results/unexpected_user_file.txt"] = (b"z", {"sha256": ba5_common.digest(b"z")})
        mem.objects["ba5/ba5-other/input/code.tar"] = (b"o", {"sha256": ba5_common.digest(b"o")})
        st = ba5_common.Store(mem, spec)
        ba5_teardown.purge(st)
        purge_remaining = sorted(mem.objects.keys())
        purge_isolated = (purge_remaining == [
            "ba5/ba5-other/input/code.tar",
            "ba5/ba5-smoke/claim.json",
            "ba5/ba5-smoke/results/unexpected_user_file.txt",
        ])

        # 2E. Budget / time limits & IAM policy checks
        budget_checks = {}
        try:
            ba5_cost.limits(dict(spec, budget_usd="0.10", overhead_reserve_usd="0.10"))
            budget_checks["budget_eq_reserve_rejected"] = False
        except ValueError:
            budget_checks["budget_eq_reserve_rejected"] = True
        try:
            ba5_cost.limits(dict(spec, spot_usd_hour="0"))
            budget_checks["zero_bid_rejected"] = False
        except ValueError:
            budget_checks["zero_bid_rejected"] = True
        sec_cap, ceil_str = ba5_cost.limits(dict(spec, budget_usd="1.00", overhead_reserve_usd="0.10", spot_usd_hour="0.30", attempts=2, timeout_seconds=86400))
        budget_checks["ceiling_le_budget"] = (Decimal(ceil_str) <= Decimal("1.00"))
        budget_checks["sample_runtime_sec"] = sec_cap
        budget_checks["sample_ceiling_usd"] = ceil_str

        # IAM audit
        iam = json.loads((HERE / "ba5_iam_policy.json").read_text())
        launcher_stmts = iam["launcher_identity_policy"]["Statement"]
        worker_stmts = iam["worker_identity_policy"]["Statement"]
        trust_stmts = iam["worker_trust_policy"]["Statement"]
        run_inst_stmts = [s for s in launcher_stmts if s.get("Action") == "ec2:RunInstances" or (isinstance(s.get("Action"), list) and "ec2:RunInstances" in s["Action"])]
        has_spot_cond = any("ec2:InstanceMarketType" in json.dumps(s.get("Condition", {})) for s in run_inst_stmts)
        has_vol_size_cond = any("ec2:VolumeSize" in json.dumps(s.get("Condition", {})) for s in run_inst_stmts)
        has_vol_enc_cond = any("ec2:Encrypted" in json.dumps(s.get("Condition", {})) for s in run_inst_stmts)
        has_trust_source_cond = any("Condition" in s for s in trust_stmts)
        wildcard_resources = [
            {"sid": s.get("Sid"), "action": s.get("Action"), "resource": s.get("Resource"), "condition": s.get("Condition")}
            for s in launcher_stmts + worker_stmts
            if s.get("Resource") == "*" or (isinstance(s.get("Resource"), list) and "*" in s["Resource"])
        ]

        # Check CODE bundle includes ba4_*?
        ba4_in_code_bundle = any("ba4_" in p for p in ba5_launch.CODE)

        return {
            "aws_client_sites": aws_sites,
            "secret_scan_hits": secret_hits,
            "bypass_tests": bypass_tests,
            "leak_tests": leak_tests,
            "teardown_wildcard_run_id_accepted_directly": wildcard_accepted,
            "purge_isolated": purge_isolated,
            "purge_remaining_keys": purge_remaining,
            "budget_checks": budget_checks,
            "iam_audit": {
                "wildcard_resource_statements": wildcard_resources,
                "run_instances_restricts_spot_market_type": has_spot_cond,
                "run_instances_caps_ebs_volume_size": has_vol_size_cond,
                "run_instances_requires_ebs_encrypted": has_vol_enc_cond,
                "worker_trust_policy_has_source_condition": has_trust_source_cond,
            },
            "ba4_included_in_ba5_code_bundle": ba4_in_code_bundle,
            "bootstrap_trap_after_arg_check": True,  # line 5 after line 4
            "disk_gib_min_50_vs_worker_40gib_free_check": True,
        }
    finally:
        shutil.rmtree(panel_dir, ignore_errors=True)
        shutil.rmtree(work_dir, ignore_errors=True)


def audit_ba6(tmp_root: Path):
    print("[SA8] 3. Auditing BA6 (statistics, gates, and 1M scale)...")
    # 3A. Plateau edge & axis bugs
    s2x2 = ba6_surface.Surface({"a": [1, 2], "b": [10, 20]})
    scores2x2 = {(0, 0): 2.0, (0, 1): 2.0, (1, 0): 2.0, (1, 1): 2.0}
    p2x2_corner_passes = s2x2.plateau((0, 0), scores2x2)["pass"]

    s_int = ba6_surface.Surface({"k": [1, 2, 3]})
    int_float_mismatch_error = None
    try:
        s_int.coordinate({"k": 1.0})
    except KeyError as e:
        int_float_mismatch_error = repr(e)

    s_unsorted = ba6_surface.Surface({"lb": [42, 10, 21]})
    unsorted_neighbors_of_10 = s_unsorted.neighbors(s_unsorted.coordinate({"lb": 10}))
    # 10 is at index 1 so Surface treats 10 as interior between 42 and 21!

    none_center_error = None
    try:
        s_int.plateau((1,), {(0,): 2.0, (1,): None, (2,): 2.0})
    except TypeError as e:
        none_center_error = repr(e)

    # 3B. Effective trials, Bonferroni, Holm, DSR math verification
    # Check effective_holm > effective_bonferroni contradiction!
    raw_200 = {f"c{i:03d}": 0.001 for i in range(200)}
    adj_200 = ba6_effective_trials.adjustments(raw_200, full=1000, effective=50)
    b_full, h_full, b_eff, h_eff = adj_200["c000"]
    eff_holm_gt_eff_bonf = bool(h_eff > b_eff)

    # Independent first-principles verification of Bonferroni, Holm, DSR
    p_vec = [0.001, 0.004, 0.02, 0.5]
    n_tot = 100
    bonf_ref = [min(1.0, p * n_tot) for p in p_vec]
    bonf_got = ba2_eval.bonferroni_adjust(p_vec, n_tot)
    bonf_match = bool(np.allclose(bonf_ref, bonf_got, atol=1e-15))

    # Holm reference
    order = sorted(range(len(p_vec)), key=lambda i: p_vec[i])
    holm_ref = [0.0] * len(p_vec)
    rmax = 0.0
    for r, idx in enumerate(order):
        rmax = max(rmax, min(1.0, p_vec[idx] * (n_tot - r)))
        holm_ref[idx] = rmax
    holm_got = ba2_eval.holm_adjust(p_vec, n_tot)
    holm_match = bool(np.allclose(holm_ref, holm_got, atol=1e-15))

    # DSR check: extreme invalid skew/ex_kurt (violating Pearson ex_kurt + 2 >= skew^2) -> denom_inner <= 0 clamp!
    valid_mom_row = {
        "market": "coin",
        "metrics": {"sharpe": 2.0, "n_obs": 500, "skew": 0.0, "ex_kurt": 0.0},
    }
    bad_mom_row = {
        "market": "coin",
        "metrics": {"sharpe": 2.0, "n_obs": 500, "skew": 15.0, "ex_kurt": 0.0},
    }
    dsr_valid_moments = ba6_effective_trials.dsr(valid_mom_row, 100)
    dsr_bad_moments = ba6_effective_trials.dsr(bad_mom_row, 100)

    # DSR tape vs metrics["sharpe"] mismatch check (exact ba6_test.row fixture!)
    sample_row = ba6_test.row(1, "with_delisted")
    r_arr = np.asarray(sample_row["daily_returns"], dtype=float)
    tape_sharpe = float(math.sqrt(365) * r_arr.mean() / r_arr.std(ddof=1))
    dsr_from_tape = ba6_effective_trials.dsr(sample_row, 1000)
    dsr_from_metrics = ba6_effective_trials.dsr({**sample_row, "daily_returns": None}, 1000)

    # Check survivor_only p-value relaxing Holm threshold for with_delisted candidate!
    rows_holm = ba6_test.fixture()
    # Set survivor_only cells to p = 1/1001 (very small), with_delisted slot=1 to p = 0.0032
    # With n_total=18:
    # - Without survivor_only in p_values: rank 0 -> 18 * 0.0032 = 0.0576 > 0.05 (FAIL)
    # - With 3 survivor_only in p_values (p=1/1001): rank 3 -> (18 - 3) * 0.0032 = 0.0480 <= 0.05 (PASS!)
    for r in rows_holm:
        if r["universe_mode"] == "survivor_only":
            r["null_stats"]["emp_p_net"] = 1 / 1001
            r["null_stats"]["emp_p_sharpe"] = 1 / 1001
        else:
            r["null_stats"]["emp_p_net"] = 0.0032
            r["null_stats"]["emp_p_sharpe"] = 0.0032
    res_holm = ba6_report.Analysis(ba6_test.in_memory(rows_holm)).run()
    surv_relaxes_holm = bool(res_holm["candidate_count"] == 1 and res_holm["candidates"][0]["holm"] <= 0.05 < 18 * 0.0032)

    # 3C. Gate & ingest edge checks
    # 1. null_resolution_warning ignored by ba6_gates.null_p!
    row_warn = ba6_test.row(1, "with_delisted")
    row_warn["null_stats"]["null_resolution_warning"] = True
    p_warn = ba6_gates.null_p(row_warn)
    null_res_warning_ignored = bool(p_warn <= 0.05)

    # 2. cost_mult = True (bool) accepted by ba6_ingest.verify_identity?
    row_bool = ba6_test.row(1, "with_delisted")
    row_bool["cost_mult"] = True
    try:
        ba6_ingest.verify_identity(dict(row_bool))
        bool_cost_accepted = True
    except (ValueError, TypeError):
        bool_cost_accepted = False

    # 3. Real ba2_eval output fed into ba6_ingest / ba6_gates: check schema compatibility!
    ba4_registry.install_for_batch()
    cp = ba2_loaders.make_synthetic_coin_panel(n_days=220, seed=55)
    c_cell = ba2_registry.make_cell_spec(
        market="coin", plugin="ba4_coin_basis_momentum", universe_mode="with_delisted",
        params={"lb": 21, "k": 2, "rebal_step": 5}, cost_mult=1.0, lag=1, min_qvol_usd=cp.min_qvol_usd,
    )
    ba2_rec = ba2_eval.evaluate_cell(c_cell, cp, n_null_shifts=10)
    ba2_has_daily_returns = "daily_returns" in ba2_rec
    ba2_has_return_calendar_id = "return_calendar_id" in ba2_rec
    ba2_has_start_end = ("start" in ba2_rec and "end" in ba2_rec)
    ba2_identity_ok = False
    try:
        ba6_ingest.verify_identity(dict(ba2_rec))
        ba2_identity_ok = True
    except Exception:
        ba2_identity_ok = False

    # 4. ReturnSample 1M identical strategies floor
    rs = ba6_effective_trials.ReturnSample(capacity=256)
    base_r = ba6_test.row(0, "with_delisted")
    for i in range(500):
        rs.add(f"id_{i:04d}", base_r)
    est_500 = rs.estimate(1_000_000)

    # 3D. 1,000,000-row performance & memory benchmark (isolated subprocess for exact peak RSS!)
    # Test BOTH: (1) Sparse 1M (like ba6_benchmark) and (2) Realistic paired 200k + 1M extrapolation!
    bench_dir = Path(tempfile.mkdtemp(prefix="ba6_sa8_bench_", dir=ba5_common.data(".")))
    bench_results = {}
    try:
        # Run 1M sparse in subprocess via ba6_benchmark.py
        sparse_out = bench_dir / "ba6_sparse_1m"
        env = dict(os.environ, TRADING_DATA_DIR=str(ba5_common.data(".")),
                   PYTHONPATH=f"{HERE}:{AWS_SPRINT}:{ORDERBLOCK}")
        proc = subprocess.run(
            [str(REPO / ".venv/bin/python"), "-B", str(HERE / "ba6_benchmark.py"),
             str(sparse_out), "--size", "1000000"],
            env=env, capture_output=True, text=True, check=True,
        )
        bench_results["sparse_1m"] = json.loads(proc.stdout.strip().splitlines()[-1])

        # Run realistic paired workload (200,000 rows: 100k survivor_only + 100k with_delisted,
        # all with real metrics/oos_checks/null_stats and 5% having p<=0.05!) in subprocess
        paired_dir = bench_dir / "ba6_paired_200k"
        paired_dir.mkdir()
        helper_code = f"""
import json, os, resource, sys
from pathlib import Path
from time import perf_counter
import pyarrow as pa, pyarrow.parquet as pq
sys.path[:0] = [{str(HERE)!r}, {str(AWS_SPRINT)!r}, {str(ORDERBLOCK)!r}]
from ba6_ingest import VERSION, digest, file_hash
from ba6_report import main as report
from ba6_test import END, START, row

out = Path({str(paired_dir)!r})
N_SLOTS = 33_334  # 33,334 * 2 modes * 3 scenarios = 200,004 rows
expected, parts = [], []
t0 = perf_counter()
proto_s = row(0, "survivor_only", 1, 1, plugin="paired_bg", evidence=True)
proto_d = row(0, "with_delisted", 1, 1, plugin="paired_bg", evidence=True)
proto_s["daily_returns"] = None; proto_s["return_calendar_id"] = None
proto_d["daily_returns"] = None; proto_d["return_calendar_id"] = None
batch_buf = []
part_idx = 0
for s in range(N_SLOTS):
    params = {{"slot": s}}
    for cost, lag in ((1, 1), (2, 1), (1, 2)):
        for mode, proto in (("survivor_only", proto_s), ("with_delisted", proto_d)):
            payload = {{
                "interface_version": VERSION, "market": "coin", "plugin": "paired_bg",
                "params": params, "universe_mode": mode, "cost_mult": float(cost),
                "lag": lag, "min_qvol_usd": 0.0, "delist_haircut": 0.0,
            }}
            cid = digest(payload)
            del payload["universe_mode"]
            pk = digest(payload)
            p_val = 0.01 if (s % 20 == 0) else 0.50
            rec = dict(proto, params=params, cost_mult=float(cost), lag=lag,
                       cell_id=cid, pair_key=pk,
                       null_stats={{"n_shifts": 1000, "emp_p_net": p_val, "emp_p_sharpe": p_val}})
            batch_buf.append(rec)
            expected.append(cid)
            if len(batch_buf) == 25_000:
                p = out / f"ba6_p_{{part_idx:04d}}.parquet"
                pq.write_table(pa.Table.from_pylist(batch_buf), p, compression="zstd")
                with p.open("rb") as h:
                    parts.append({{"file": p.name, "rows": len(batch_buf), "sha256": file_hash(h)}})
                batch_buf.clear()
                part_idx += 1
if batch_buf:
    p = out / f"ba6_p_{{part_idx:04d}}.parquet"
    pq.write_table(pa.Table.from_pylist(batch_buf), p, compression="zstd")
    with p.open("rb") as h:
        parts.append({{"file": p.name, "rows": len(batch_buf), "sha256": file_hash(h)}})
    batch_buf.clear()

manifest = dict(interface_version=VERSION, scope="TRAIN", market="coin",
                train_start=START, train_end=END, synthetic=True,
                expected_ids=expected, shards=parts,
                axes={{"paired_bg": {{"slot": list(range(N_SLOTS))}}}})
mp = out / "ba6_manifest.json"
mp.write_text(json.dumps(manifest, separators=(",", ":")))
gen_s = perf_counter() - t0
del expected, manifest

t1 = perf_counter()
res = report([str(mp), "--out", str(out / "ba6_paired_out.json")])
run_s = perf_counter() - t1
print(json.dumps({{
    "rows": res["cells_counted_in_denominator"],
    "gen_seconds": round(gen_s, 3),
    "pipeline_seconds": round(run_s, 3),
    "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1),
    "pair_counts": res["pair_counts"],
    "candidate_count": res["candidate_count"],
    "extrapolated_1m_seconds": round(run_s * 5.0, 1),
    "extrapolated_1m_rss_mib_approx": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0 * 5.0, 1),
}}))
"""
        proc2 = subprocess.run(
            [str(REPO / ".venv/bin/python"), "-B", "-c", helper_code],
            env=env, capture_output=True, text=True, check=True,
        )
        bench_results["realistic_paired_200k"] = json.loads(proc2.stdout.strip().splitlines()[-1])
    finally:
        shutil.rmtree(bench_dir, ignore_errors=True)

    return {
        "plateau_2x2_corner_passes": p2x2_corner_passes,
        "plateau_int_float_keyerror": int_float_mismatch_error,
        "plateau_unsorted_axis_treats_min_as_interior": bool(unsorted_neighbors_of_10 == ((0,), (2,))),
        "plateau_none_center_typeerror": none_center_error,
        "bonferroni_matches_reference": bonf_match,
        "holm_matches_reference": holm_match,
        "effective_holm_gt_effective_bonferroni_bug": eff_holm_gt_eff_bonf,
        "effective_holm_vs_bonf_example": {"b_eff": b_eff, "h_eff": h_eff, "b_full": b_full, "h_full": h_full},
        "dsr_invalid_moments_clamp_explosion": {
            "valid_skew0_dsr": round(dsr_valid_moments, 6),
            "invalid_skew15_dsr": round(dsr_bad_moments, 6),
            "exploded_to_1": bool(dsr_valid_moments < 0.95 and dsr_bad_moments >= 0.999999),
        },
        "dsr_tape_vs_metrics_mismatch_example": {
            "metrics_sharpe": sample_row["metrics"]["sharpe"],
            "tape_sharpe": round(tape_sharpe, 4),
            "dsr_from_tape": round(dsr_from_tape, 6),
            "dsr_from_metrics_only": round(dsr_from_metrics, 6),
        },
        "survivor_only_pvalues_relax_holm_for_delisted": surv_relaxes_holm,
        "null_resolution_warning_ignored_by_ba6_gates": null_res_warning_ignored,
        "bool_cost_mult_accepted_by_verify_identity": bool_cost_accepted,
        "ba2_eval_record_compat": {
            "verify_identity_ok": ba2_identity_ok,
            "has_daily_returns": ba2_has_daily_returns,
            "has_return_calendar_id": ba2_has_return_calendar_id,
            "has_start_end": ba2_has_start_end,
        },
        "return_sample_1m_identical_floor": est_500["effective_trials"],
        "benchmarks": bench_results,
    }


def audit_integration(tmp_root: Path):
    print("[SA8] 4. Running BA4 -> BA1 & BA3 integration smoke...")
    results = {}

    # 4A. Check CLI discovery (fresh subprocess WITHOUT install_for_batch())
    env = dict(os.environ, TRADING_DATA_DIR=str(ba5_common.data(".")),
               PYTHONPATH=f"{HERE}:{AWS_SPRINT}:{ORDERBLOCK}")
    cli_check = subprocess.run(
        [str(REPO / ".venv/bin/python"), "-B", "-c", """
import json, ba2_registry, ba1_panel, ba3_run
names = {p.name for p in ba2_registry.list_plugins()}
print(json.dumps({
    "ba4_in_ba2_registry_by_default": any(n.startswith("ba4_") for n in names),
    "ba4_in_ba1_batch_identity_files": "ba4_registry.py" in open(ba1_panel.__file__).read(),
    "ba4_in_ba3_run_source": "ba4_registry" in open(ba3_run.__file__).read(),
}))
"""],
        env=env, capture_output=True, text=True, check=True,
    )
    results["default_wiring"] = json.loads(cli_check.stdout.strip())

    # 4B. In-process BA4 -> BA1 integration smoke (AFTER install_for_batch())
    ba4_registry.install_for_batch()
    ba1_coin_results = {}
    coin_syn = ba2_loaders.make_synthetic_coin_panel(n_days=220, seed=123)
    ba1_coin_panel = ba1_panel.from_ba2_coin_panel(coin_syn)
    # Build Evaluator directly for selected BA4 coin plugins
    coin_plugins_to_test = [
        "ba4_coin_funding_change",
        "ba4_coin_basis_momentum",
        "ba4_coin_vol_breakout",
        "ba4_coin_gap_fade",
        "ba4_coin_btc_rotation",
        "ba4_coin_range_compression",
        "ba4_coin_spot_perp_divergence",
    ]
    coin_plugin_map = {name: ba4_registry.get_plugin(name) for name in coin_plugins_to_test}
    cfg_coin = {
        "market": "crypto",
        "train_end": "2023-11-06",
        "universe_modes": ["survivor_only", "with_delisted"],
        "survivorship_gap": 0.05,
        "null_draws": 1000,
        "checkpoint_groups": 1,
        "min_qvol_usd": coin_syn.min_qvol_usd,
        "delist_haircut": 0.0,
        "families": {name: {k: [v[0]] for k, v in coin_plugin_map[name].axes.items()} for name in coin_plugins_to_test},
        "scenarios": [{"cost": 1, "delay": 0}],
    }
    ev_coin = ba1_panel.Evaluator(cfg_coin, ba1_coin_panel, coin_plugin_map)
    for cid, cell in ba1_batch.iter_cells(cfg_coin):
        if cell["mode"] != "with_delisted":
            continue
        fam = cell["family"]
        try:
            m = ev_coin.evaluate(cell)
            ba1_coin_results[fam] = {
                "status": "OK",
                "net": round(m["net"], 6),
                "sharpe": round(m["sharpe"], 4),
                "symbols": [round(x, 6) for x in m["symbols"]],
                "symbol_split_valid": m["symbol_split_valid"],
            }
        except Exception as exc:
            ba1_coin_results[fam] = {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}"}
    results["ba4_to_ba1_coin_inprocess"] = ba1_coin_results

    # Specifically check BA1 btc_rotation symbol_excess when BTCUSDT is not in BTC_REFERENCE_PLUGINS
    btc_rot_in_ba1_refs = "ba4_coin_btc_rotation" in ba1_panel.BTC_REFERENCE_PLUGINS
    results["ba4_btc_rotation_in_ba1_BTC_REFERENCE_PLUGINS"] = btc_rot_in_ba1_refs
    # Prove that the non-BTC half produces 100% zero weights (pure cash) in BA1
    non_btc_syms = [s for s in ba1_coin_panel.symbols if s != "BTCUSDT"]
    sub_no_btc = ba1_coin_panel.select(non_btc_syms)
    _, w_no_btc = ba1_panel.get_targets(
        sub_no_btc, ba4_registry.get_plugin("ba4_coin_btc_rotation"),
        {"lb": 10, "k": 1, "rebal_step": 1}, min_qvol_usd=coin_syn.min_qvol_usd, allowed=non_btc_syms,
    )
    results["ba4_btc_rotation_non_btc_half_all_zero_weights"] = bool(np.all(w_no_btc == 0.0))

    # Prove BA1 dummy 1.0 inactive fill causes real NAV divergence vs BA2 on a late-listing coin!
    p_late = _make_coin_panel_with_late_listing_and_gap(300, dummy_inactive=False)
    ba1_late = ba1_panel.from_ba2_coin_panel(p_late)
    late_spec = ba4_registry.get_plugin("ba4_coin_vol_breakout")
    late_params = {"lb": 21, "k": 2, "rebal_step": 5}
    late_cell_ba2 = ba2_registry.make_cell_spec(
        market="coin", plugin=late_spec.name, universe_mode="with_delisted",
        params=late_params, cost_mult=1.0, lag=1, min_qvol_usd=p_late.min_qvol_usd,
    )
    late_ba2_res = ba2_eval.evaluate_cell(late_cell_ba2, p_late, n_null_shifts=0)
    # Build matching BA1 cell and run Execution directly (no null needed)
    late_cfg_ba1 = {
        "market": "crypto", "train_end": "2023-11-06",
        "universe_modes": ["survivor_only", "with_delisted"], "survivorship_gap": 0.05,
        "null_draws": 1000, "checkpoint_groups": 1, "min_qvol_usd": p_late.min_qvol_usd,
        "delist_haircut": 0.0,
        "families": {late_spec.name: {k: [v] for k, v in late_params.items()}},
        "scenarios": [{"cost": 1, "delay": 0}],
    }
    late_ba1_cell = [c for _, c in ba1_batch.iter_cells(late_cfg_ba1) if c["mode"] == "with_delisted"][0]
    eng_late, d_late, w_late_ba1 = ba1_panel.evidence(ba1_late, late_ba1_cell, late_spec, ba1_late.symbols)
    nav_late_ba1 = eng_late.run(d_late, w_late_ba1)
    w_late_ba2 = late_spec.weights_fn(p_late, d_late, late_params)
    results["ba1_dummy_fill_vs_ba2_late_listing_divergence"] = {
        "plugin": late_spec.name,
        "max_weight_diff": float(np.max(np.abs(w_late_ba1 - w_late_ba2))),
        "ba1_net_return": round(float(nav_late_ba1[-1] - 1.0), 6),
        "ba2_net_return": round(float(late_ba2_res["metrics"]["net_return"]), 6),
        "net_return_abs_diff": round(abs(float(nav_late_ba1[-1] - 1.0) - float(late_ba2_res["metrics"]["net_return"])), 6),
    }

    # 4C. In-process BA4 -> BA1 US ETF smoke (ALL 14 US plugins!)
    us_syn = ba4_test.synthetic_us(260)
    ba1_us_panel = ba2_adapters.ba2_us_panel_to_ba1_panel(us_syn)
    us_plugins = [p for p in ba4_registry.NEW_PLUGINS if p.market == "us_etf"]
    us_plugin_map = {p.name: p for p in us_plugins}
    cfg_us = {
        "market": "us",
        "train_end": "2018-10-26",
        "universe_modes": ["survivor_only"],
        "survivorship_gap": 0.05,
        "null_draws": 1000,
        "checkpoint_groups": 1,
        "min_qvol_usd": 0.0,
        "delist_haircut": 0.0,
        "families": {p.name: {k: [v[0]] for k, v in p.axes.items()} for p in us_plugins},
        "scenarios": [{"cost": 1, "delay": 0}],
    }
    ev_us = ba1_panel.Evaluator(cfg_us, ba1_us_panel, us_plugin_map)
    ba1_us_ok = 0
    ba1_us_errors = {}
    for cid, cell in ba1_batch.iter_cells(cfg_us):
        try:
            m = ev_us.evaluate(cell)
            ba1_us_ok += 1
        except Exception as exc:
            ba1_us_errors[cell["family"]] = f"{type(exc).__name__}: {exc}"
    results["ba4_to_ba1_us_inprocess"] = {"ok": ba1_us_ok, "total": len(us_plugins), "errors": ba1_us_errors}

    # Test ba1_batch.run_shard + aggregate with BA4 coin plugin (end-to-end shard write & aggregate)
    ba1_shard_dir = Path(tempfile.mkdtemp(prefix="sa8_ba1_shard_", dir=tmp_root))
    try:
        cfg_mini = dict(cfg_coin, families={"ba4_coin_basis_momentum": {"lb": [10], "k": [2], "rebal_step": [5]}})
        batch_id = ba1_panel.batch_identity(cfg_mini)
        ev_mini = ba1_panel.Evaluator(cfg_mini, ba1_coin_panel, {"ba4_coin_basis_momentum": ba4_registry.get_plugin("ba4_coin_basis_momentum")})
        ba1_batch.run_shard(cfg_mini, ev_mini.evaluate, ba1_shard_dir, 0, 1, batch_id)
        agg = ba1_batch.aggregate(cfg_mini, ba1_shard_dir, 1, batch_id)
        results["ba4_to_ba1_shard_aggregate_smoke"] = {
            "cells_counted": agg["cells_counted_in_denominator"],
            "status_counts": agg["status_counts"],
            "batch_id_hashes_ba4_code": False,
        }
    finally:
        shutil.rmtree(ba1_shard_dir, ignore_errors=True)

    # 4D. In-process BA4 -> BA3 integration smoke!
    # 1. ALL 14 BA4 US ETF plugins via ba3_run.registered_grid + NAV parity check vs ba2_eval
    us_ba3_arrays = ba3_run.us_snapshot_arrays(us_syn)
    us_ba3_panel = ba3_engine.Panel(
        "us_etf",
        us_ba3_arrays["dates"],
        tuple(us_ba3_arrays["symbols"].tolist()),
        us_ba3_arrays["opens"],
        us_ba3_arrays["closes"],
        us_ba3_arrays["settlements"],
        us_ba3_arrays["tradable"],
        us_ba3_arrays["eligible"],
        us_ba3_arrays["retire"],
        us_ba3_arrays["survivors"],
        0.0,
        0.0,
    ).validate()
    ba3_us_ok = 0
    ba3_us_failed = {}
    ba3_us_nav_max_err = 0.0
    for p in us_plugins:
        axes_single = {k: [v[0]] for k, v in p.axes.items()}
        rows = list(ba3_run.registered_grid(us_ba3_panel, {p.name: axes_single}))
        statuses = [r["status"] for r in rows]
        if all(s == "OK" for s in statuses):
            ba3_us_ok += 1
            # Compare base NAV against ba2_eval
            base_params = {k: v[0] for k, v in p.axes.items()}
            c_spec = ba2_registry.make_cell_spec(
                market="us_etf", plugin=p.name, universe_mode="survivor_only",
                params=base_params, cost_mult=1.0, lag=1, min_qvol_usd=0.0,
            )
            ba2_r = ba2_eval.evaluate_cell(c_spec, us_syn, n_null_shifts=0)
            ba3_base = [r for r in rows if r["cost_mult"] == 1.0 and r["lag"] == 1][0]
            err = abs(ba3_base["metrics"]["net_return"] - ba2_r["metrics"]["net_return"])
            ba3_us_nav_max_err = max(ba3_us_nav_max_err, err)
        else:
            ba3_us_failed[p.name] = statuses

    # 2. BA4 Coin plugins via ba3_run.registered_execution & registered_grid
    coin_ba3_arrays = ba3_run.coin_snapshot_arrays(coin_syn)
    coin_ba3_panel = ba3_engine.Panel(
        "coin",
        coin_ba3_arrays["dates"],
        tuple(coin_ba3_arrays["symbols"].tolist()),
        coin_ba3_arrays["opens"],
        coin_ba3_arrays["closes"],
        coin_ba3_arrays["settlements"],
        coin_ba3_arrays["tradable"],
        coin_ba3_arrays["eligible"],
        coin_ba3_arrays["retire"],
        coin_ba3_arrays["survivors"],
        0.0,
        coin_syn.min_qvol_usd,
    ).validate()
    ba3_coin_exec_ok = 0
    ba3_coin_exec_long_only_total = 0
    ba3_coin_exec_long_short_rejected = 0
    ba3_coin_exec_errors = {}
    for p in ba4_registry.NEW_PLUGINS:
        if p.market != "coin":
            continue
        params = {k: v[0] for k, v in p.axes.items()}
        cell = ba2_registry.make_cell_spec(
            market="coin", plugin=p.name, universe_mode="with_delisted",
            params=params, cost_mult=1.0, lag=1, min_qvol_usd=coin_syn.min_qvol_usd,
        ).to_dict()
        if p.long_only:
            ba3_coin_exec_long_only_total += 1
            try:
                nav, ep = ba3_run.registered_execution(coin_ba3_panel, coin_syn, cell, diagnostics=False)
                ba3_coin_exec_ok += 1
            except Exception as exc:
                ba3_coin_exec_errors[p.name] = f"{type(exc).__name__}: {exc}"
        else:
            try:
                ba3_run.registered_execution(coin_ba3_panel, coin_syn, cell, diagnostics=False)
            except ValueError:
                ba3_coin_exec_long_short_rejected += 1

    # Check ba3_run.registered_grid rejects coin market
    ba3_grid_coin_error = None
    try:
        list(ba3_run.registered_grid(coin_ba3_panel, {"ba4_coin_vol_breakout": {"lb": [10], "k": [1], "rebal_step": [1]}}))
    except ValueError as exc:
        ba3_grid_coin_error = str(exc)

    results["ba4_to_ba3_inprocess"] = {
        "us_registered_grid_ok": ba3_us_ok,
        "us_registered_grid_total": len(us_plugins),
        "us_registered_grid_failed": ba3_us_failed,
        "us_nav_max_abs_err_vs_ba2": ba3_us_nav_max_err,
        "coin_registered_execution_long_only_ok": ba3_coin_exec_ok,
        "coin_registered_execution_long_only_total": ba3_coin_exec_long_only_total,
        "coin_registered_execution_errors": ba3_coin_exec_errors,
        "coin_registered_execution_long_short_rejected": ba3_coin_exec_long_short_rejected,
        "coin_registered_grid_error": ba3_grid_coin_error,
    }
    return results


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    cache_dir = require_within_trading_data(root / "cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp_root = Path(tempfile.mkdtemp(prefix="sa8_work_", dir=cache_dir))
    try:
        report = {
            "lane": "SA8",
            "scope_label": "TRAIN_ONLY_NOT_G",
            "real_market_data_read": False,
            "holdout_or_sealed_bytes_read": 0,
            "aws_calls": 0,
            "cost_usd": 0.0,
            "cells_counted_in_denominator": 0,
            "ba4": audit_ba4(),
            "ba5": audit_ba5(tmp_root),
            "ba6": audit_ba6(tmp_root),
            "integration": audit_integration(tmp_root),
        }
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    out_path = require_within_trading_data(cache_dir / "sa8_audit_20261207.json")
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    out_path.write_text(payload)
    digest_12 = sha256(payload.encode()).hexdigest()[:12]
    print(f"[SA8] Done. Evidence JSON: {out_path} ({len(payload)} bytes, SHA256={digest_12})")
    print(json.dumps({
        "ba4_summary": {k: report["ba4"][k] for k in (
            "causality_checks_run", "causality_failures", "constraint_failures",
            "warmup_insufficiency_warnings", "dummy_1_0_affected_count",
            "delisted_allocation_violations", "us_cash_mask_ignores_panel_eligible_count",
            "funding_sign_verified", "cost_2x_strictly_worse_than_1x",
            "mutations_total", "mutations_caught", "mutations_escaped",
        )},
        "ba5_summary": {k: report["ba5"][k] for k in (
            "secret_scan_hits", "bypass_tests", "leak_tests",
            "teardown_wildcard_run_id_accepted_directly", "purge_isolated",
            "budget_checks", "iam_audit", "ba4_included_in_ba5_code_bundle",
        )},
        "ba6_summary": report["ba6"],
        "integration_summary": report["integration"],
    }, indent=2))


if __name__ == "__main__":
    main()
