"""SA11 independent offline audit for FX9 BA5/BA6 fixes and regression hunting.

Zero real AWS calls, zero network sockets, zero spend, zero PyPI, zero real market/holdout/sealed data.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_FLOOR
from fractions import Fraction
from io import BytesIO, StringIO
import itertools
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch


def _socket_fence(event, args):
    if event.startswith("socket."):
        raise AssertionError(f"SA11 socket fence blocked: {event}")


sys.addaudithook(_socket_fence)

REPO = Path("/home/noroot/CODE/Coin_Trade")
TRADING_DATA = REPO / "trading_data"
assert os.environ.get("TRADING_DATA_DIR") == str(TRADING_DATA), "TRADING_DATA_DIR must be canonical"

HARNESS = REPO / "scratchpad/strategy_bt/harness"
AWS_SPRINT = REPO / "scratchpad/strategy_bt/aws_sprint"
OB_LOOP = REPO / "scratchpad/strategy_bt/orderblock_loop"
for p in (str(HARNESS), str(AWS_SPRINT), str(OB_LOOP)):
    if p not in sys.path:
        sys.path.insert(0, p)

import boto3
from botocore.exceptions import ClientError
from botocore.stub import Stubber
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import ba1_batch
import ba1_panel
import ba5_authority as authority_mod
import ba5_collect as collect_mod
import ba5_common as common
import ba5_cost as cost_mod
import ba5_evidence as evidence_mod
import ba5_launch as launch
import ba5_teardown as teardown
import ba5_watchdog as watchdog_mod
import ba5_worker as worker
from ba5_test import MemoryS3
import ba6_effective_trials as trials_mod
import ba6_gates as gates_mod
import ba6_ingest as ingest_mod
import ba6_report as report_mod
import ba6_surface as surface_mod


RESULTS: dict[str, dict] = {}


def _jsonable(v):
    if isinstance(v, dict):
        return {str(k): _jsonable(val) for k, val in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, set):
        return sorted(_jsonable(x) for x in v)
    if isinstance(v, Decimal):
        return str(v)
    return v


def record(section: str, label: str, expected, observed, detail: str = ""):
    key = f"{section}.{label}"
    RESULTS[key] = {
        "section": section,
        "label": label,
        "expected": _jsonable(expected),
        "observed": _jsonable(observed),
        "passed": observed == expected,
        "detail": detail,
    }


def openssl(*args, payload=None, fds=()):
    return subprocess.run(
        ["/usr/bin/openssl", *args],
        input=payload,
        pass_fds=fds,
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout


def gen_rsa_keypair():
    priv = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
    pub = openssl("pkey", "-pubout", payload=priv)
    return priv, pub


def sign_claims(priv_pem: bytes, claims: dict) -> dict:
    fd = os.memfd_create("sa11-sign-key")
    try:
        os.write(fd, priv_pem)
        sig = openssl(
            "dgst", "-sha256", "-sign", f"/proc/self/fd/{fd}",
            payload=common.encode(claims), fds=(fd,),
        ).hex()
    finally:
        os.close(fd)
    return {"claims": claims, "signature": sig}


def make_root_fstat(real_fstat, target_path: Path | None = None, uid=0):
    target_ino = target_path.stat().st_ino if target_path is not None else None
    def fake_fstat(fd):
        st = real_fstat(fd)
        if target_ino is not None and st.st_ino != target_ino:
            return st
        return SimpleNamespace(st_mode=st.st_mode, st_uid=uid, st_size=st.st_size, st_ino=st.st_ino)
    return fake_fstat


def make_synthetic_panel_parquet(
    days: list[date],
    symbols: list[str],
    delisted_at: dict[str, int] | None = None,
    *,
    market: str = "crypto",
    seed: int = 42,
    stats: bool = True,
) -> bytes:
    """Create a valid rectangular BA1 panel Parquet strictly inside TRAIN."""
    rng = np.random.default_rng(seed)
    n_days = len(days)
    delisted_at = delisted_at or {}
    rows_date, rows_sym = [], []
    cols = {k: [] for k in (
        "open", "close", "high", "low", "volume", "qvol",
        "funding", "settle0", "settle8", "settle16", "active", "exit",
    )}
    for j, sym in enumerate(symbols):
        exit_idx = delisted_at.get(sym)
        # Mild upward drift + idiosyncratic oscillations so signals fire cleanly
        base = 50.0 + 10.0 * j
        drift = 0.0005 + 0.0001 * (j % 3)
        rets = drift + rng.normal(0.0, 0.015, size=n_days)
        prices = base * np.exp(np.cumsum(rets))
        for i, d in enumerate(days):
            rows_date.append(d)
            rows_sym.append(sym)
            if exit_idx is not None and i > exit_idx:
                act, ex = 0, 0
                op = cl = hi = lo = vol = qv = float("nan")
                fnd = s0 = s8 = s16 = 0.0 if market == "us" else float("nan")
            elif exit_idx is not None and i == exit_idx:
                act, ex = 0, 1
                op = float(prices[i])
                cl = hi = lo = vol = qv = float("nan")
                fnd = s8 = s16 = 0.0 if market == "us" else float("nan")
                s0 = 0.0
            else:
                act, ex = 1, 0
                op = float(prices[i])
                cl = float(prices[i] * (1.0 + rng.normal(0.0, 0.003)))
                hi = max(op, cl) * 1.005
                lo = min(op, cl) * 0.995
                vol = 10000.0
                qv = 2_000_000.0
                if market == "crypto":
                    # Construct clear cross-sectional funding dispersion
                    fnd = float(0.0002 * ((j % 2) * 2 - 1) + 0.00005 * math.sin(i / 7.0 + j))
                    s0 = s8 = s16 = float(op * fnd / 3.0)
                else:
                    fnd = s0 = s8 = s16 = 0.0
            cols["open"].append(op)
            cols["close"].append(cl)
            cols["high"].append(hi)
            cols["low"].append(lo)
            cols["volume"].append(vol)
            cols["qvol"].append(qv)
            cols["funding"].append(fnd)
            cols["settle0"].append(s0)
            cols["settle8"].append(s8)
            cols["settle16"].append(s16)
            cols["active"].append(act)
            cols["exit"].append(ex)

    table = pa.table({
        "date": pa.array(rows_date, type=pa.date32()),
        "symbol": pa.array(rows_sym, type=pa.string()),
        **{k: pa.array(v, type=pa.int64() if k in ("active", "exit") else pa.float64())
           for k, v in cols.items()},
    })
    buf = BytesIO()
    pq.write_table(table, buf, compression="zstd", write_statistics=stats)
    return buf.getvalue()


def make_exec_claims(plan: dict, *, start_at=1000, deadline=2000, cleanup_until=2600) -> dict:
    return {
        "purpose": "ba5-execution/v1",
        "plan_sha256": common.digest(common.encode(plan)),
        "code_sha256": plan["inputs"]["input/code.tar"]["sha256"],
        "region": plan["region"],
        "bucket": plan["bucket"],
        "account": plan["account"],
        "run_id": plan["run_id"],
        "budget_usd": plan["budget_usd"],
        "spot_usd_hour": plan["spot_usd_hour"],
        "overhead_reserve_usd": plan["overhead_reserve_usd"],
        "attempts": plan["attempts"],
        "timeout_seconds": plan["timeout_seconds"],
        "start_at": start_at,
        "deadline": deadline,
        "cleanup_until": cleanup_until,
        "watchdog": {
            "group": "ba5-grp",
            "name": "ba5-wd-01",
            "target": f"arn:aws:lambda:{plan['region']}:{plan['account']}:function:ba5-watchdog:1",
        },
    }


def make_train_source_claims(config: dict, panel_blob: bytes, meta: dict) -> dict:
    delisted = config["panel"].get("delisted") or {}
    sources = [
        {"source": "prepared/synthetic_active.parquet", "sha256": "1" * 64, "last_close": meta["max_close"]},
    ]
    for src in delisted.values():
        sources.append({"source": src, "sha256": "2" * 64, "last_close": meta["max_close"]})
    return {
        "purpose": "ba5-train-source/v1",
        "config_sha256": common.digest(common.encode(config)),
        "panel_sha256": common.digest(panel_blob),
        "market": config["market"],
        "train_end": config["train_end"],
        "point_in_time": True,
        "min_close": meta["min_close"],
        "max_close": meta["max_close"],
        "rows": meta["rows"],
        "sources": sources,
    }


def build_base_fixture(tmp_root: Path, panel_dir: Path, priv_pem: bytes):
    days = [date(2023, 11, 5), date(2023, 11, 6)]
    blob = make_synthetic_panel_parquet(days, ["BTCUSDT", "ETHUSDT"], market="crypto")
    panel_path = panel_dir / "sa11_panel.parquet"
    panel_path.write_bytes(blob)
    meta = common.verify_panel_dates(blob, date(2023, 11, 6), require_all=True)
    config = {
        "market": "crypto",
        "train_end": "2023-11-06",
        "universe_modes": ["survivor_only", "with_delisted"],
        "survivorship_gap": 0.05,
        "null_draws": 1000,
        "checkpoint_groups": 1,
        "families": {
            "ba2_coin_funding_carry": {
                "lb": [7, 14], "k": [5], "rebal_step": [2], "weighting": ["inv_vol"],
            }
        },
        "scenarios": [{"cost": c, "delay": d} for c, d in ((1, 0), (2, 0), (1, 1))],
        "panel": {
            "path": str(panel_path.relative_to(common.data("."))),
            "sha256": common.digest(blob),
            "universe": "um",
            "delisted": {"SYN_DEL": "external/crypto/binance_delisted/syn_del.parquet"},
        },
    }
    cfg_path = tmp_root / "sa11_config.json"
    cfg_path.write_bytes(common.encode(config))
    spec = {
        "config": str(cfg_path),
        "run_id": "ba5-sa11-test",
        "account": "123456789012",
        "region": "us-east-1",
        "bucket": "sa11-ba5-bucket",
        "ami": "ami-0123456789abcdef0",
        "subnet": "subnet-01234567",
        "security_group": "sg-01234567",
        "profile": "BA5WorkerRole",
        "device": "/dev/sda1",
        "shards": 2,
        "attempts": 2,
        "disk_gib": 64,
        "instance_type": "c7i.2xlarge",
        "spot_usd_hour": "0.30",
        "budget_usd": "1.00",
        "overhead_reserve_usd": "0.10",
        "timeout_seconds": 1800,
    }
    spec_path = tmp_root / "sa11_spec.json"
    spec_path.write_bytes(common.encode(spec))
    source_claims = make_train_source_claims(config, blob, meta)
    source_token = sign_claims(priv_pem, source_claims)
    source_path = tmp_root / "sa11_train_source.json"
    source_path.write_bytes(common.encode(source_token))
    return spec_path, spec, config, blob, meta, source_token, source_path


def run_audit():
    priv_pem, pub_pem = gen_rsa_keypair()
    other_priv, _ = gen_rsa_keypair()

    with tempfile.TemporaryDirectory(dir=common.data("."), prefix="sa11_audit_") as tmp, \
         tempfile.TemporaryDirectory(dir=common.data("cache/ba1_inputs"), prefix="sa11_in_") as pin:
        tmp_root = Path(tmp)
        panel_dir = Path(pin)
        pub_key = tmp_root / "ba5_approval_public.pem"
        pub_key.write_bytes(pub_pem)
        pub_key.chmod(0o644)

        real_fstat = os.fstat
        root_fstat = make_root_fstat(real_fstat, pub_key, uid=0)

        spec_path, spec, config, blob, meta, source_token, source_path = build_base_fixture(
            tmp_root, panel_dir, priv_pem
        )

        # =====================================================================
        # SECTION 1: B1 — Approval Boundary, Forgery, Replay, Different Args
        # =====================================================================
        with patch.object(authority_mod, "TRUST_KEY", pub_key), \
             patch.object(authority_mod.os, "fstat", root_fstat), \
             patch.object(authority_mod.time, "time", return_value=1200):
            plan, cfg, payloads, boot = launch.prepare(spec, source=source_token)
            exec_claims = make_exec_claims(plan, start_at=1000, deadline=2000, cleanup_until=2600)
            valid_token = sign_claims(priv_pem, exec_claims)

            # 1a. Socket fence itself works
            try:
                socket.socket().connect(("127.0.0.1", 1))
                record("B1", "socket_fence_active", True, False)
            except AssertionError:
                record("B1", "socket_fence_active", True, True)

            # 1b. Forged key signature rejected
            forged_token = sign_claims(other_priv, exec_claims)
            try:
                authority_mod.Authority(forged_token, plan, phase="work")
                record("B1", "forged_rsa_key_rejected", True, False)
            except PermissionError:
                record("B1", "forged_rsa_key_rejected", True, True)

            # 1c. Tampered claim rejected (deadline + 1)
            tampered_token = {"claims": dict(exec_claims, deadline=2001), "signature": valid_token["signature"]}
            try:
                authority_mod.Authority(tampered_token, plan, phase="work")
                record("B1", "tampered_claim_rejected", True, False)
            except PermissionError:
                record("B1", "tampered_claim_rejected", True, True)

            # 1d. Wrong purpose token (replay train_source as execution) rejected
            try:
                authority_mod.Authority(source_token, plan, phase="work")
                record("B1", "wrong_purpose_replay_rejected", True, False)
            except ValueError:
                record("B1", "wrong_purpose_replay_rejected", True, True)

            # 1e. Reuse valid token with different execution args (modified plan: instance_type/shards/budget)
            for field, new_val in (("instance_type", "c7i.4xlarge"), ("shards", 1),
                                   ("budget_usd", "2.00"), ("run_id", "ba5-sa11-other")):
                alt_plan = dict(plan, **{field: new_val})
                try:
                    authority_mod.Authority(valid_token, alt_plan, phase="work")
                    record("B1", f"token_reuse_diff_{field}", True, False)
                except ValueError:
                    record("B1", f"token_reuse_diff_{field}", True, True)

            # 1f. Direct aws_clients without valid Authority or with Mock/subclass rejected
            class FakeAuth(authority_mod.Authority):
                def __init__(self):
                    self.claims = exec_claims
                    self.phase = "work"
            for name, bad_auth in (("none", None), ("mock", Mock(claims=exec_claims, phase="work")),
                                   ("subclass", FakeAuth())):
                try:
                    common.aws_clients("us-east-1", "ec2", authority=bad_auth)
                    record("B1", f"aws_clients_rejects_{name}", True, False)
                except ValueError:
                    record("B1", f"aws_clients_rejects_{name}", True, True)

            # 1g. Direct launch.execute / worker.main with invalid token never reach aws_clients
            with patch.object(launch, "aws_clients", side_effect=AssertionError("reached")) as f_launch:
                try:
                    launch.execute(plan, cfg, payloads, boot, forged_token)
                except PermissionError:
                    pass
                record("B1", "direct_execute_forged_zero_factory", 0, f_launch.call_count)

            with patch.object(worker, "aws_clients", side_effect=AssertionError("reached")) as f_worker:
                try:
                    worker.main([
                        plan["region"], plan["bucket"], plan["account"], plan["run_id"],
                        str(exec_claims["deadline"]), plan["inputs"]["input/code.tar"]["sha256"],
                        common.encode(forged_token).decode(),
                    ])
                except PermissionError:
                    pass
                record("B1", "worker_forged_zero_factory", 0, f_worker.call_count)

            # 1h. Worker restricted to S3 only and WORKER_CALLS only
            w_env = tuple(exec_claims[k] for k in ("region", "bucket", "account", "run_id", "deadline", "code_sha256"))
            w_auth = authority_mod.Authority(valid_token, phase="worker", envelope=w_env)
            try:
                common.aws_clients(plan["region"], "ec2", authority=w_auth)
                record("B1", "worker_ec2_client_blocked", True, False)
            except PermissionError:
                record("B1", "worker_ec2_client_blocked", True, True)

            # Worker S3 client rejects DeleteObject and cross-run Prefix
            s3_w, = common.aws_clients(plan["region"], "s3", authority=w_auth)
            with Stubber(s3_w) as stub_w:
                stub_w.add_response("delete_object", {})
                try:
                    s3_w.delete_object(Bucket=plan["bucket"], Key=f"ba5/{plan['run_id']}/input/job.json",
                                       ExpectedBucketOwner=plan["account"])
                    record("B1", "worker_s3_delete_blocked", True, False)
                except PermissionError:
                    record("B1", "worker_s3_delete_blocked", True, True)
                stub_w._queue.clear()
                stub_w.add_response("get_object", {"Body": BytesIO(b""), "ContentLength": 0, "Metadata": {}})
                try:
                    s3_w.get_object(Bucket=plan["bucket"], Key="ba5/ba5-other/input/job.json",
                                    ExpectedBucketOwner=plan["account"])
                    record("B1", "worker_s3_other_run_blocked", True, False)
                except PermissionError:
                    record("B1", "worker_s3_other_run_blocked", True, True)

            # 1i. Non-root or world-writable TRUST_KEY rejected
            with patch.object(authority_mod.os, "fstat", make_root_fstat(real_fstat, pub_key, uid=1000)):
                try:
                    authority_mod.signed(valid_token, "ba5-execution/v1")
                    record("B1", "nonroot_trust_key_rejected", True, False)
                except PermissionError:
                    record("B1", "nonroot_trust_key_rejected", True, True)
            pub_key.chmod(0o664)
            try:
                authority_mod.signed(valid_token, "ba5-execution/v1")
                record("B1", "group_writable_trust_key_rejected", True, False)
            except PermissionError:
                record("B1", "group_writable_trust_key_rejected", True, True)
            pub_key.chmod(0o644)

            # 1j. Missing AWS_SESSION_TOKEN rejected for controller
            auth_work = authority_mod.Authority(valid_token, plan, phase="work")
            with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "y", "AWS_SESSION_TOKEN": ""}):
                try:
                    common.aws_clients(plan["region"], "ec2", authority=auth_work)
                    record("B1", "controller_requires_session_token", True, False)
                except ValueError:
                    record("B1", "controller_requires_session_token", True, True)

            # 1k. Generated user_data with signed token passes bash -n
            req = launch.request(plan, boot, exec_claims["deadline"], 0, valid_token)
            res_bash = subprocess.run(["bash", "-n"], input=req["UserData"].encode(), capture_output=True)
            record("B1", "generated_userdata_bash_syntax", 0, res_bash.returncode, res_bash.stderr.decode())

            # 1l. Check if before_parameters checks InstanceType/VolumeSize on RunInstances
            with patch.dict(os.environ, {
                "AWS_ACCESS_KEY_ID": "mock", "AWS_SECRET_ACCESS_KEY": "mock", "AWS_SESSION_TOKEN": "mock"
            }):
                ec2_w, = common.aws_clients(plan["region"], "ec2", authority=auth_work)
                bad_req = dict(req, InstanceType="p5.48xlarge")
                with Stubber(ec2_w) as stub:
                    stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-00000001"}]}, bad_req)
                    try:
                        ec2_w.run_instances(**bad_req)
                        record("B1", "before_parameters_blocks_tampered_instance_type", True, False,
                               "before_parameters allows mutated InstanceType/ImageId/VolumeSize if MaxPrice matches")
                    except (PermissionError, ValueError):
                        record("B1", "before_parameters_blocks_tampered_instance_type", True, True)

            # 1m. Approval file symlink / 0o644 rejected; run replay rejected via claim.json
            ap_file = tmp_root / "ap_good.json"
            ap_file.write_bytes(common.encode(valid_token))
            ap_file.chmod(0o644)
            try:
                launch.approved(ap_file, plan)
                record("B1", "world_readable_approval_rejected", True, False)
            except ValueError:
                record("B1", "world_readable_approval_rejected", True, True)
            ap_file.chmod(0o600)
            ap_link = tmp_root / "ap_link.json"
            ap_link.symlink_to(ap_file)
            try:
                launch.approved(ap_link, plan)
                record("B1", "symlink_approval_rejected", True, False)
            except (OSError, RuntimeError, ValueError):
                record("B1", "symlink_approval_rejected", True, True)

            # =================================================================
            # SECTION 2: B2 — Deadline & Budget Enforcement (Fake Clock + Stubber)
            # =================================================================
            with patch.dict(os.environ, {
                "AWS_ACCESS_KEY_ID": "mock", "AWS_SECRET_ACCESS_KEY": "mock", "AWS_SESSION_TOKEN": "mock"
            }):
                # 2a. SDK implicit retries disabled
                ec2_c, = common.aws_clients(plan["region"], "ec2", authority=auth_work)
                record("B2", "sdk_retries_disabled", 1, ec2_c._client_config.retries.get("total_max_attempts"))

                # 2b. Zero EC2 RunInstances after deadline via real botocore hooks + Stubber
                fake_now = [1881]  # only 119s left before deadline=2000
                with patch.object(authority_mod.time, "time", side_effect=lambda: fake_now[0]):
                    with Stubber(ec2_c) as stub:
                        stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-00000001"}]})
                        try:
                            ec2_c.run_instances(**req)
                            record("B2", "stubber_blocks_run_instances_under_120s", True, False)
                        except TimeoutError:
                            # Pending response untouched -> 0 requests reached Stubber
                            record("B2", "stubber_blocks_run_instances_under_120s", True, True)

                # 2c. Clock crosses deadline AFTER supervise pre-check, right at Stubber before-send
                fake_now = [1800]
                with patch.object(authority_mod.time, "time", side_effect=lambda: fake_now[0]):
                    ec2_d, = common.aws_clients(plan["region"], "ec2", authority=auth_work)
                    sent = []
                    with Stubber(ec2_d) as stub:
                        stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-00000001"}]})
                        # Advance clock to 2001 after supervise checks clock()=1800
                        sup_calls = [0]
                        def sup_clock():
                            sup_calls[0] += 1
                            if sup_calls[0] >= 2:
                                fake_now[0] = 2001
                            return 1800
                        try:
                            launch.supervise(ec2_d, Mock(), plan, boot, 2000, set(), token=valid_token,
                                             clock=sup_clock, sleep=Mock())
                        except TimeoutError:
                            pass
                        # Verify Stubber still has the unused pending response => 0 EC2 requests sent!
                        pending = len(stub._queue)
                        record("B2", "zero_ec2_after_deadline_at_sdk_hook", 1, pending,
                               "Stubber queue still has 1 unconsumed response -> 0 EC2 requests")

                # 2d. Retry after capacity rejection when deadline expires during describe_spot_instance_requests
                fake_now = [1800]
                with patch.object(authority_mod.time, "time", side_effect=lambda: fake_now[0]):
                    ec2_r, = common.aws_clients(plan["region"], "ec2", authority=auth_work)
                    with Stubber(ec2_r) as stub:
                        stub.add_client_error("run_instances", service_error_code="InsufficientInstanceCapacity")
                        stub.add_response("describe_instances", {"Reservations": []})
                        stub.add_response("describe_spot_instance_requests", {"SpotInstanceRequests": []})
                        stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-never"}]})
                        orig_dsir = ec2_r.describe_spot_instance_requests
                        def slow_dsir(**kw):
                            res = orig_dsir(**kw)
                            fake_now[0] = 2005  # deadline passed during Spot check!
                            return res
                        with patch.object(ec2_r, "describe_spot_instance_requests", side_effect=slow_dsir):
                            store_empty = Mock()
                            store_empty.keys.return_value = []
                            launch.supervise(ec2_r, store_empty, plan, boot, 2000, set(), token=valid_token,
                                             clock=lambda: fake_now[0], sleep=Mock())
                        # The second run_instances stub MUST remain unconsumed!
                        record("B2", "zero_retry_ec2_after_spot_check_deadline", 1, len(stub._queue))

                # 2e. Budget exceeded in claims rejected (deadline - start_at > runtime)
                over_claims = dict(exec_claims, deadline=exec_claims["start_at"] + plan["approved_runtime_seconds"] + 1)
                over_claims["cleanup_until"] = over_claims["deadline"] + 600
                over_token = sign_claims(priv_pem, over_claims)
                try:
                    authority_mod.Authority(over_token, plan, phase="work")
                    record("B2", "budget_runtime_exceeded_rejected", True, False)
                except ValueError:
                    record("B2", "budget_runtime_exceeded_rejected", True, True)

                # 2f. Cleanup phase allows TerminateInstances after deadline, blocks RunInstances
                with patch.object(authority_mod.time, "time", return_value=2050):
                    auth_clean = authority_mod.Authority(valid_token, plan, phase="cleanup")
                    ec2_cl, = common.aws_clients(plan["region"], "ec2", authority=auth_clean)
                    with Stubber(ec2_cl) as stub:
                        stub.add_response("terminate_instances", {"TerminatingInstances": []})
                        ec2_cl.terminate_instances(InstanceIds=["i-0123456789abcdef0"])
                        record("B2", "cleanup_allows_terminate_after_deadline", 0, len(stub._queue))
                        stub.add_response("run_instances", {"Instances": [{"InstanceId": "i-never"}]})
                        try:
                            ec2_cl.run_instances(**req)
                            record("B2", "cleanup_blocks_run_instances", True, False)
                        except PermissionError:
                            record("B2", "cleanup_blocks_run_instances", True, True)

                # 2g. Cleanup phase expired at cleanup_until
                with patch.object(authority_mod.time, "time", return_value=2600):
                    try:
                        authority_mod.Authority(valid_token, plan, phase="cleanup")
                        record("B2", "cleanup_expired_rejected", True, False)
                    except TimeoutError:
                        record("B2", "cleanup_expired_rejected", True, True)

                # 2h. Watchdog schedule verification
                sched_ok = {
                    "State": "ENABLED",
                    "FlexibleTimeWindow": {"Mode": "OFF"},
                    "ScheduleExpressionTimezone": "UTC",
                    "ScheduleExpression": "at(" + datetime.fromtimestamp(1910, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ")",
                    "Target": {
                        "Arn": exec_claims["watchdog"]["target"],
                        "Input": json.dumps({k: exec_claims[k] for k in authority_mod.WATCHDOG_FIELDS}),
                    },
                }
                sched_mock = Mock()
                sched_mock.get_schedule.return_value = dict(sched_ok)
                launch.check_watchdog(sched_mock, auth_work)
                record("B2", "watchdog_schedule_valid_accepted", True, True)
                for bad_name, patch_fn in (
                    ("disabled", lambda d: d | {"State": "DISABLED"}),
                    ("flex_on", lambda d: d | {"FlexibleTimeWindow": {"Mode": "FLEXIBLE"}}),
                    ("non_utc", lambda d: d | {"ScheduleExpressionTimezone": "America/New_York"}),
                    ("too_late", lambda d: d | {"ScheduleExpression": "at(" + datetime.fromtimestamp(1960, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ")"}),
                    ("too_early", lambda d: d | {"ScheduleExpression": "at(" + datetime.fromtimestamp(1850, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ")"}),
                    ("wrong_arn", lambda d: d | {"Target": dict(d["Target"], Arn=exec_claims["watchdog"]["target"].replace(":1", ":2"))}),
                    ("wrong_input", lambda d: d | {"Target": dict(d["Target"], Input=json.dumps({"run_id": "other"}))}),
                ):
                    sched_mock.get_schedule.return_value = patch_fn(sched_ok)
                    try:
                        launch.check_watchdog(sched_mock, auth_work)
                        record("B2", f"watchdog_rejects_{bad_name}", True, False)
                    except ValueError:
                        record("B2", f"watchdog_rejects_{bad_name}", True, True)

            # 2c2. Verify before-send hook itself fires independently of before-parameter-build (without Stubber short-circuit; socket fence guarantees 0 network)
            with patch.dict(os.environ, {
                "AWS_ACCESS_KEY_ID": "mock", "AWS_SECRET_ACCESS_KEY": "mock", "AWS_SESSION_TOKEN": "mock"
            }):
                bs_now = [1800]
                with patch.object(authority_mod.time, "time", side_effect=lambda: bs_now[0]):
                    ec2_bs, = common.aws_clients(plan["region"], "ec2", authority=auth_work)
                    def advance_after_param_build(**_):
                        bs_now[0] = 2001  # cross deadline AFTER before-parameter-build, BEFORE before-send!
                    ec2_bs.meta.events.register_last("before-parameter-build.ec2.RunInstances", advance_after_param_build)
                    try:
                        ec2_bs.run_instances(**req)
                        record("B2", "before_send_hook_blocks_after_param_build", True, False)
                    except TimeoutError:
                        record("B2", "before_send_hook_blocks_after_param_build", True, True)

                # 2i. CRITICAL REGRESSION CHECK: ba5_watchdog.handler in Lambda-like env (no local TRADING_DATA_DIR!)
                wd_event = {k: exec_claims[k] for k in authority_mod.WATCHDOG_FIELDS}
                with patch.dict(os.environ, {
                    "BA5_WATCHDOG_APPROVAL": common.encode(valid_token).decode(),
                    "TRADING_DATA_DIR": "",
                    "AWS_ACCESS_KEY_ID": "mock", "AWS_SECRET_ACCESS_KEY": "mock", "AWS_SESSION_TOKEN": "mock",
                }), patch.object(watchdog_mod.time, "time", return_value=2000), \
                     patch.object(authority_mod.time, "time", return_value=2000), \
                     patch.object(watchdog_mod.time, "sleep"):
                    try:
                        watchdog_mod.handler(wd_event, None)
                        record("B2", "watchdog_runs_in_lambda_without_local_hdd", True, True)
                    except RuntimeError as exc:
                        record("B2", "watchdog_runs_in_lambda_without_local_hdd", True, False,
                               f"ba5_watchdog.handler crashes in AWS Lambda: {exc}")

                # 2i2. Watchdog handler in mocked local-server env (checks deadline sleep & account match & terminate)
                ec2_wd = Mock()
                sts_wd = Mock()
                sts_wd.get_caller_identity.return_value = {"Account": plan["account"]}
                wd_clock = [1920]
                def wd_sleep_fn(secs):
                    wd_clock[0] += secs
                with patch.dict(os.environ, {
                    "BA5_WATCHDOG_APPROVAL": common.encode(valid_token).decode(),
                }), patch.object(watchdog_mod.time, "time", side_effect=lambda: wd_clock[0]), \
                     patch.object(watchdog_mod.time, "sleep", side_effect=wd_sleep_fn) as wd_sleep, \
                     patch.object(watchdog_mod, "aws_clients", return_value=(ec2_wd, sts_wd)), \
                     patch.object(watchdog_mod, "terminate") as wd_term:
                    out_wd = watchdog_mod.handler(wd_event, None)
                    record("B2", "watchdog_handler_waits_and_terminates_in_local_env",
                           (wd_event, 1, 1),
                           (out_wd, wd_sleep.call_count, wd_term.call_count))

                # 2j. Check check_infrastructure S3 lifecycle rule with extra Tag filter
                s3_inf, ec2_inf = Mock(), Mock()
                s3_inf.get_bucket_versioning.return_value = {}
                s3_inf.get_bucket_location.return_value = {"LocationConstraint": None}
                prefix = f"ba5/{plan['run_id']}/"
                s3_inf.get_bucket_lifecycle_configuration.return_value = {
                    "Rules": [
                        {"Status": "Enabled", "Filter": {"Prefix": prefix + "input/", "Tag": {"Key": "never", "Value": "set"}}, "Expiration": {"Days": 1}},
                        {"Status": "Enabled", "Filter": {"Prefix": prefix + "results/", "Tag": {"Key": "never", "Value": "set"}}, "Expiration": {"Days": 1}},
                    ]
                }
                ec2_inf.describe_images.return_value = {"Images": [{
                    "RootDeviceType": "ebs", "Architecture": "x86_64", "RootDeviceName": plan["device"],
                    "BlockDeviceMappings": [{"DeviceName": plan["device"], "Ebs": {}}],
                }]}
                try:
                    launch.check_infrastructure(ec2_inf, s3_inf, plan)
                    record("B2", "lifecycle_rejects_extra_tag_filter", True, False,
                           "check_infrastructure ignores extra Tag filter keys in lifecycle rule")
                except ValueError:
                    record("B2", "lifecycle_rejects_extra_tag_filter", True, True)

            # =================================================================
            # SECTION 3: B3 — Signed Inventory Forgery & Provenance
            # =================================================================
            # 3a. Tampered source hash, date > train_end, sealed date, omitted delisted source, metadata mismatch
            src_claims = make_train_source_claims(config, blob, meta)
            for label_t, mutator in (
                ("tampered_panel_sha", lambda c: dict(c, panel_sha256="0" * 64)),
                ("tampered_config_sha", lambda c: dict(c, config_sha256="0" * 64)),
                ("point_in_time_false", lambda c: dict(c, point_in_time=False)),
                ("source_after_train_end", lambda c: dict(c, sources=[dict(c["sources"][0], last_close="2023-11-07"), *c["sources"][1:]])),
                ("source_sealed_date", lambda c: dict(c, sources=[dict(c["sources"][0], last_close="2026-06-01"), *c["sources"][1:]])),
                ("source_bad_sha", lambda c: dict(c, sources=[dict(c["sources"][0], sha256="not-hex"), *c["sources"][1:]])),
                ("source_missing_delisted", lambda c: dict(c, sources=[c["sources"][0]])),
                ("source_empty_list", lambda c: dict(c, sources=[])),
                ("max_close_after_cutoff", lambda c: dict(c, max_close="2023-11-07")),
                ("rows_bool", lambda c: dict(c, rows=True)),
            ):
                tok = sign_claims(priv_pem, mutator(src_claims))
                try:
                    authority_mod.verify_train_source(tok, config, meta)
                    record("B3", label_t, True, False)
                except ValueError:
                    record("B3", label_t, True, True)

            # 3b. Forged signature on valid train_source claims
            forged_src = sign_claims(other_priv, src_claims)
            try:
                authority_mod.verify_train_source(forged_src, config, meta)
                record("B3", "forged_train_source_sig", True, False)
            except PermissionError:
                record("B3", "forged_train_source_sig", True, True)

            # 3c. General BA6 manifest tampering
            gen_dir = tmp_root / "ba6_gen"
            gen_dir.mkdir()
            gen_shard = gen_dir / "part0.parquet"
            gen_shard.write_bytes(b"unused")
            gen_unsigned = {
                "interface_version": "ba_interface/v1",
                "scope": "TRAIN",
                "market": "coin",
                "train_start": "2020-01-01",
                "train_end": "2023-11-06",
                "axes": {"example": {"slot": [0]}},
                "expected_ids": ["0123456789abcdef"],
                "shards": [{"file": "part0.parquet", "rows": 1, "sha256": common.digest(b"unused")}],
            }
            gen_claims = {
                "purpose": "ba6-train-results/v1",
                "manifest_sha256": common.digest(common.encode(gen_unsigned)),
                "point_in_time": True,
            }
            gen_signed = dict(gen_unsigned, train_source=sign_claims(priv_pem, gen_claims))
            gen_manifest_path = gen_dir / "manifest.json"
            gen_manifest_path.write_bytes(common.encode(gen_signed))
            # Verify valid signed manifest passes __init__
            b_ok = ingest_mod.Batch(gen_manifest_path)
            record("B3", "ba6_signed_general_manifest_accepted", 1, b_ok.count)

            # Tamper shard sha256 in manifest -> rejected
            tampered_gen = dict(gen_signed, shards=[{"file": "part0.parquet", "rows": 1, "sha256": "f" * 64}])
            tampered_path = gen_dir / "manifest_tampered.json"
            tampered_path.write_bytes(common.encode(tampered_gen))
            try:
                ingest_mod.Batch(tampered_path)
                record("B3", "ba6_tampered_manifest_rejected", True, False)
            except ValueError:
                record("B3", "ba6_tampered_manifest_rejected", True, True)

            # Replay ba5-train-source/v1 into general BA6 manifest -> rejected
            replay_gen = dict(gen_unsigned, train_source=source_token)
            replay_path = gen_dir / "manifest_replay.json"
            replay_path.write_bytes(common.encode(replay_gen))
            try:
                ingest_mod.Batch(replay_path)
                record("B3", "ba6_wrong_purpose_token_rejected", True, False)
            except ValueError:
                record("B3", "ba6_wrong_purpose_token_rejected", True, True)

            # 3d. REGRESSION CHECK: BA1-mode BA6 manifest with fabricated ba1_batch and fabricated shard reusing valid train_source!
            forged_ba1_dir = tmp_root / "ba6_forged_ba1"
            forged_ba1_dir.mkdir()
            ids_all = []
            parts_forged = []
            for num, expected_chunk in ba1_batch.chunks(config):
                pname = f"ba1_part_{num:08d}.parquet"
                fake_rows = [dict(id=cid, status="failed", error="forged") for cid, _ in expected_chunk]
                ba1_batch.write_chunk(forged_ba1_dir / pname, fake_rows, "FORGED_BATCH_ID_NOT_MATCHING_CODE")
                blob_p = (forged_ba1_dir / pname).read_bytes()
                ids_all.extend(cid for cid, _ in expected_chunk)
                parts_forged.append({"file": pname, "rows": len(expected_chunk), "sha256": common.digest(blob_p)})
            forged_manifest = {
                "interface_version": "ba_interface/v1",
                "scope": "TRAIN",
                "market": "coin",
                "train_start": meta["min_close"],
                "train_end": config["train_end"],
                "ba1_batch": "FORGED_BATCH_ID_NOT_MATCHING_CODE",
                "ba1_grid": config,
                "train_source": source_token,
                "prior_trials": 0,
                "axes": config["families"],
                "expected_ids": ids_all,
                "shards": parts_forged,
            }
            forged_m_path = forged_ba1_dir / "ba5_ba6_manifest.json"
            forged_m_path.write_bytes(common.encode(forged_manifest))
            try:
                b_forged = ingest_mod.Batch(forged_m_path)
                res_forged = report_mod.Analysis(b_forged).run()
                record("B3", "ba6_ba1_manifest_verifies_batch_identity_and_result_sig", True, False,
                       f"Accepted forged ba1_batch='FORGED_BATCH_ID_NOT_MATCHING_CODE' and unsigned shard hashes (cells={res_forged['cells_counted_in_denominator']})")
            except ValueError:
                record("B3", "ba6_ba1_manifest_verifies_batch_identity_and_result_sig", True, True)

        # =====================================================================
        # SECTION 4: M1 — Teardown Tag Isolation & Known-ID Bug Probe
        # =====================================================================
        # 4a. Foreign-tagged known instance NEVER terminated, even alongside matching instance
        ec2_m1 = Mock()
        good_tags = [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-sa11-test"}]
        bad_tags_proj = [{"Key": "Project", "Value": "OtherProj"}, {"Key": "BA5Run", "Value": "ba5-sa11-test"}]
        bad_tags_run = [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": "ba5-other-run"}]
        dup_tags = [*good_tags, {"Key": "BA5Run", "Value": "ba5-other-run"}]

        terminated_ids = []
        def mock_desc_known(InstanceIds):
            return {"Reservations": [{"Instances": [
                {"InstanceId": "i-0000000000000001", "State": {"Name": "running"}, "Tags": good_tags},
                {"InstanceId": "i-0000000000000002", "State": {"Name": "running"}, "Tags": bad_tags_proj},
                {"InstanceId": "i-0000000000000003", "State": {"Name": "running"}, "Tags": bad_tags_run},
                {"InstanceId": "i-0000000000000004", "State": {"Name": "running"}, "Tags": dup_tags},
            ]}]}
        ec2_m1.describe_instances.side_effect = mock_desc_known
        ec2_m1.terminate_instances.side_effect = lambda InstanceIds: terminated_ids.extend(InstanceIds)
        with patch.object(teardown, "resources", return_value=[]), \
             patch.object(teardown, "tagged", return_value=[]), \
             patch.object(teardown, "drop_orphans", return_value=True):
            try:
                teardown.terminate(
                    ec2_m1, "ba5-sa11-test",
                    ["i-0000000000000001", "i-0000000000000002", "i-0000000000000003", "i-0000000000000004"],
                    sleep=Mock(),
                )
            except RuntimeError:
                pass
        record("M1", "only_exact_tagged_known_terminated", ["i-0000000000000001"], terminated_ids)

        # 4b. Foreign-tagged volumes/ENIs/spot requests filtered out
        ec2_orph = Mock()
        vol_pages = [[{"Volumes": [
            {"VolumeId": "vol-0000000000000001", "State": "available", "Attachments": [], "Tags": good_tags},
            {"VolumeId": "vol-0000000000000002", "State": "available", "Attachments": [], "Tags": bad_tags_run},
        ]}]]
        eni_pages = [[{"NetworkInterfaces": [
            {"NetworkInterfaceId": "eni-0000000000000001", "Status": "available", "TagSet": good_tags},
            {"NetworkInterfaceId": "eni-0000000000000002", "Status": "available", "TagSet": bad_tags_proj},
        ]}]]
        ec2_orph.get_paginator.side_effect = lambda op: Mock(paginate=lambda **_: vol_pages[0] if op == "describe_volumes" else eni_pages[0])
        teardown.drop_orphans(ec2_orph, "ba5-sa11-test")
        del_vols = [c.kwargs["VolumeId"] for c in ec2_orph.delete_volume.call_args_list]
        del_enis = [c.kwargs["NetworkInterfaceId"] for c in ec2_orph.delete_network_interface.call_args_list]
        record("M1", "drop_orphans_exact_tags_only", (["vol-0000000000000001"], ["eni-0000000000000001"]), (del_vols, del_enis))

        # 4c. REGRESSION BUG PROBE (ba5_teardown.py:95):
        # If tag index lags (tagged()=[]), a running `known` instance is removed from `known` on attempt 0
        # and terminate() returns SUCCESS without ever confirming State == terminated!
        ec2_lag = Mock()
        ec2_lag.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"InstanceId": "i-0000000000000099", "State": {"Name": "running"}, "Tags": good_tags},
        ]}]}
        with patch.object(teardown, "resources", return_value=[]), \
             patch.object(teardown, "tagged", return_value=[]), \
             patch.object(teardown, "drop_orphans", return_value=True):
            try:
                teardown.terminate(ec2_lag, "ba5-sa11-test", ["i-0000000000000099"], sleep=Mock())
                record("M1", "terminate_confirms_known_terminated_under_tag_lag", True, False,
                       "ba5_teardown.py:95 drops running known instance via known.difference_update(visible), returning success without confirming termination!")
            except RuntimeError:
                record("M1", "terminate_confirms_known_terminated_under_tag_lag", True, True)

        # =====================================================================
        # SECTION 5: M2 — Spot Interruption, Resume, Duplicate Cost
        # =====================================================================
        # 5a. Non-capacity ClientError does NOT retry
        ec2_err = Mock()
        ec2_err.exceptions.ClientError = ClientError
        ec2_err.run_instances.side_effect = ClientError({"Error": {"Code": "RequestLimitExceeded"}}, "RunInstances")
        try:
            launch.supervise(ec2_err, Mock(), plan, boot, 2000, set(), clock=lambda: 1500, sleep=Mock())
        except ClientError:
            pass
        record("M2", "non_capacity_error_no_retry", 1, ec2_err.run_instances.call_count)

        # 5b. Accepted Spot launch followed by interruption (terminated) does NOT relaunch
        ec2_int = Mock()
        ec2_int.exceptions.ClientError = ClientError
        ec2_int.run_instances.return_value = {"Instances": [{"InstanceId": "i-0123456789abcdef0"}]}
        ec2_int.describe_instances.return_value = {"Reservations": [{"Instances": [
            {"State": {"Name": "terminated"}}
        ]}]}
        store_int = Mock()
        store_int.keys.return_value = []
        known_int = set()
        launch.supervise(ec2_int, store_int, plan, boot, 2000, known_int, clock=lambda: 1500, sleep=Mock())
        record("M2", "spot_interruption_no_duplicate_relaunch", (1, set()), (ec2_int.run_instances.call_count, known_int))

        # 5c. Capacity rejection retries once and checks pending spot requests
        ec2_cap = Mock()
        ec2_cap.exceptions.ClientError = ClientError
        ec2_cap.run_instances.side_effect = [
            ClientError({"Error": {"Code": "SpotMaxPriceTooLow"}}, "RunInstances"),
            {"Instances": [{"InstanceId": "i-0123456789abcdef1"}]},
        ]
        ec2_cap.describe_instances.return_value = {"Reservations": [{"Instances": [{"State": {"Name": "terminated"}}]}]}
        store_cap = Mock()
        store_cap.keys.return_value = []
        with patch.object(launch, "tagged", return_value=[]), \
             patch.object(launch, "resources", return_value=[]):
            launch.supervise(ec2_cap, store_cap, plan, boot, 2000, set(), clock=lambda: 1500, sleep=Mock())
        record("M2", "capacity_rejection_retries_safely", 2, ec2_cap.run_instances.call_count)

        # =====================================================================
        # SECTION 6: M3 — REAL End-to-End BA5 (Real BA1 Evaluator + Real ba5_evidence) -> Collect -> BA6
        # =====================================================================
        # 6a. Crypto REAL synthetic panel (1,100 days -> 1,000+ unique shifts, 2021 included, 1 delisted)
        c_days = [d.date() for d in pd.date_range("2020-10-01", "2023-11-06", freq="D")]
        c_syms = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "AVAXUSDT", "DELCOIN"]
        c_blob = make_synthetic_panel_parquet(
            c_days, c_syms, delisted_at={"DELCOIN": 600}, market="crypto", seed=101
        )
        c_panel_path = panel_dir / "sa11_e2e_crypto.parquet"
        c_panel_path.write_bytes(c_blob)
        c_meta = common.verify_panel_dates(c_blob, date(2023, 11, 6), require_all=True)
        c_config = {
            "market": "crypto",
            "train_end": "2023-11-06",
            "universe_modes": ["survivor_only", "with_delisted"],
            "survivorship_gap": 0.05,
            "null_draws": 1000,
            "checkpoint_groups": 1,
            "families": {
                "ba2_coin_funding_carry": {
                    "lb": [7], "k": [3], "rebal_step": [5], "weighting": ["equal"],
                }
            },
            "scenarios": [{"cost": c, "delay": d} for c, d in ((1, 0), (2, 0), (1, 1))],
            "panel": {
                "path": str(c_panel_path.relative_to(common.data("."))),
                "sha256": common.digest(c_blob),
                "universe": "um",
                "delisted": {"DELCOIN": "external/crypto/binance_delisted/delcoin.parquet"},
            },
        }
        c_cfg_path = tmp_root / "sa11_e2e_crypto_cfg.json"
        c_cfg_path.write_bytes(common.encode(c_config))
        c_spec = dict(spec, config=str(c_cfg_path), run_id="ba5-sa11-e2e-coin", shards=2)
        c_src_token = sign_claims(priv_pem, make_train_source_claims(c_config, c_blob, c_meta))

        with patch.object(authority_mod, "TRUST_KEY", pub_key), \
             patch.object(authority_mod.os, "fstat", root_fstat), \
             patch.object(authority_mod.time, "time", return_value=1200):
            c_plan, c_cfg, c_payloads, c_boot = launch.prepare(c_spec, source=c_src_token)
            c_store = common.Store(MemoryS3(), c_plan)
            c_expected = {f"ba1_part_{n:08d}.parquet": cells for n, cells in ba1_batch.chunks(c_cfg)}
            w0_dir, w1_dir, rec_dir = (tmp_root / d for d in ("e2e_c_w0", "e2e_c_w1", "e2e_c_rec"))
            w0_dir.mkdir()
            w1_dir.mkdir()
            # Run REAL ba5_evidence.main on shard 0/2, publish, restore on w1, run shard 1/2, publish
            evidence_mod.main([str(c_cfg_path), str(w0_dir), "0/2"])
            pub_set = set()
            worker.publish(c_store, w0_dir, c_expected, pub_set, c_plan["batch"])
            restored_set = worker.restore(c_store, w1_dir, c_expected, c_plan["batch"])
            evidence_mod.main([str(c_cfg_path), str(w1_dir), "1/2"])
            worker.publish(c_store, w1_dir, c_expected, restored_set, c_plan["batch"])
            collected_c = collect_mod.collect(c_store, c_cfg, rec_dir, c_plan["batch"], 2, source=c_src_token)
            ba6_batch_c = ingest_mod.Batch(rec_dir / collected_c["ba6_manifest"])
            ba6_res_c = report_mod.Analysis(ba6_batch_c).run()
            # Verify all 18 cells ran OK, full evidence survived (not missing null/benchmark/oos_checks), denominator=18
            # Inspect one normalized row from ba6_batch_c
            sample_rows_c = [r for r in ba6_batch_c.rows() if r["status"] == "OK" and r["universe_mode"] == "with_delisted"]
            if sample_rows_c:
                r0 = sample_rows_c[0]
                has_all_evidence = (
                    r0["benchmarks"].get("static_ew_sharpe") is not None
                    and r0["oos_checks"].get("time_first_half_sharpe") is not None
                    and r0["oos_checks"].get("symbol_half_a_sharpe") is not None
                    and r0["oos_checks"].get("ex_event_year") == 2021
                    and r0["null_stats"].get("null_skipped") is False
                    and r0["null_stats"].get("n_unique_sampled_shifts") == 1000
                    and type(r0["null_stats"].get("net_exceed")) is int
                    and type(r0["null_stats"].get("sharpe_exceed")) is int
                    and r0.get("daily_returns") is not None and len(r0["daily_returns"]) > 1000
                )
            else:
                has_all_evidence = False
            sample_err_c = [c.get("error") for c in collected_c.get("cells", [])[:3] if c.get("error")]
            record(
                "M3", "real_e2e_crypto_ba5_to_ba6",
                (6, {"ok": 6}, True, 0),
                (ba6_res_c["cells_counted_in_denominator"], collected_c["status_counts"],
                 has_all_evidence, ba6_res_c["g_candidates"]),
                f"errors={sample_err_c} gates={ {k: dict(v) for k, v in ba6_res_c['gate_counts'].items()} }",
            )

        # 6b. US ETF REAL synthetic panel (survivor_only, as supported by all BA2/BA4 US plugins)
        from hx_us import SYMBOLS as US_SYMBOLS
        u_days = [d.date() for d in pd.bdate_range("2014-01-02", "2018-10-26")]  # ~1,214 business days
        u_syms = list(US_SYMBOLS)
        u_blob = make_synthetic_panel_parquet(u_days, u_syms, market="us", seed=202)
        u_panel_path = panel_dir / "sa11_e2e_us.parquet"
        u_panel_path.write_bytes(u_blob)
        u_meta = common.verify_panel_dates(u_blob, date(2018, 10, 26), require_all=True)
        u_config = {
            "market": "us",
            "train_end": "2018-10-26",
            "universe_modes": ["survivor_only"],
            "survivorship_gap": 0.05,
            "null_draws": 1000,
            "checkpoint_groups": 1,
            "families": {
                "ba2_us_trend_regime": {
                    "fast_ma": [20], "slow_ma": [100], "risk_off": ["IEF"], "rebal_step": [21],
                }
            },
            "scenarios": [{"cost": c, "delay": d} for c, d in ((1, 0), (2, 0), (1, 1))],
            "panel": {
                "path": str(u_panel_path.relative_to(common.data("."))),
                "sha256": common.digest(u_blob),
                "universe": "etf",
                "delisted": {},
            },
        }
        u_cfg_path = tmp_root / "sa11_e2e_us_cfg.json"
        u_cfg_path.write_bytes(common.encode(u_config))
        u_spec = dict(spec, config=str(u_cfg_path), run_id="ba5-sa11-e2e-us", shards=1)
        u_src_token = sign_claims(priv_pem, make_train_source_claims(u_config, u_blob, u_meta))
        with patch.object(authority_mod, "TRUST_KEY", pub_key), \
             patch.object(authority_mod.os, "fstat", root_fstat), \
             patch.object(authority_mod.time, "time", return_value=1200):
            u_plan, u_cfg, _, _ = launch.prepare(u_spec, source=u_src_token)
            u_store = common.Store(MemoryS3(), u_plan)
            u_expected = {f"ba1_part_{n:08d}.parquet": cells for n, cells in ba1_batch.chunks(u_cfg)}
            uw_dir, urec_dir = tmp_root / "e2e_u_w", tmp_root / "e2e_u_rec"
            uw_dir.mkdir()
            evidence_mod.main([str(u_cfg_path), str(uw_dir), "0/1"])
            worker.publish(u_store, uw_dir, u_expected, set(), u_plan["batch"])
            collected_u = collect_mod.collect(u_store, u_cfg, urec_dir, u_plan["batch"], 1, source=u_src_token)
            ba6_batch_u = ingest_mod.Batch(urec_dir / collected_u["ba6_manifest"])
            ba6_res_u = report_mod.Analysis(ba6_batch_u).run()
            u_rows = [r for r in ba6_batch_u.rows() if r["status"] == "OK"]
            ur0 = u_rows[0] if u_rows else {"benchmarks": {}, "oos_checks": {}}
            us_has_60_40 = (ur0.get("benchmarks") or {}).get("static_60_40_sharpe") is not None
            us_sym_keys_present = "symbol_half_a_sharpe" in (ur0.get("oos_checks") or {})
            sample_err_u = [c.get("error") for c in collected_u.get("cells", [])[:3] if c.get("error")]
            record("M3", "real_e2e_us_60_40_benchmark_preserved", (3, {"ok": 3}, True),
                   (ba6_res_u["cells_counted_in_denominator"], collected_u["status_counts"], us_has_60_40),
                   f"errors={sample_err_u}")
            record("M3", "real_e2e_us_symbol_checks_handles_us_refs", True, us_sym_keys_present,
                   f"oos_checks keys={sorted((ur0.get('oos_checks') or {}).keys())}; ba5_evidence.symbol_checks omits US SYMBOLS refs unlike ba1_panel.symbol_excess")

        # =====================================================================
        # SECTION 7: M4 — Null p-value Grid & Exceed Count Audit
        # =====================================================================
        good_null = {
            "n_shifts": 1000, "n_unique_sampled_shifts": 1000,
            "null_resolution_warning": False, "null_skipped": False,
            "min_achievable_p": 1 / 1001, "net_exceed": 2, "sharpe_exceed": 5,
            "emp_p_net": 3 / 1001, "emp_p_sharpe": 6 / 1001,
        }
        record("M4", "valid_on_grid_p", 6 / 1001, gates_mod.null_p({"null_stats": good_null}))
        for lbl, bad_ns in (
            ("off_grid_0012", good_null | {"emp_p_net": 0.0012}),
            ("exceed_mismatch", good_null | {"net_exceed": 3}),
            ("exceed_bool", good_null | {"net_exceed": True}),
            ("exceed_neg", good_null | {"net_exceed": -1, "emp_p_net": 0.0}),
            ("exceed_gt_n", good_null | {"net_exceed": 1001, "emp_p_net": 1002 / 1001}),
            ("unique_lt_n", good_null | {"n_unique_sampled_shifts": 999}),
            ("n_lt_1000", good_null | {"n_shifts": 999, "n_unique_sampled_shifts": 999, "min_achievable_p": 1 / 1000, "emp_p_net": 3 / 1000, "emp_p_sharpe": 6 / 1000}),
            ("warning_true", good_null | {"null_resolution_warning": True}),
            ("warning_none", good_null | {"null_resolution_warning": None}),
            ("skipped_true", good_null | {"null_skipped": True}),
            ("skipped_none", good_null | {"null_skipped": None}),
            ("min_p_missing", {k: v for k, v in good_null.items() if k != "min_achievable_p"}),
            ("min_p_wrong", good_null | {"min_achievable_p": 0.002}),
            ("p_nan", good_null | {"emp_p_net": float("nan")}),
        ):
            record("M4", lbl, 1.0, gates_mod.null_p({"null_stats": bad_ns}))

        # =====================================================================
        # SECTION 8: m1 — Cost Estimator Accuracy
        # =====================================================================
        # 8a. Exact Fraction verification for estimate(3200, 4)
        est = cost_mod.estimate(3200, 4)
        exact_lo = Fraction(3200 * 2, 4 * 3600) + Fraction(1, 4)
        exact_hi = Fraction(3200 * 20, 4 * 3600) + Fraction(3, 4)
        price = Fraction(357, 1000)
        exp_row0 = (
            [round(float(exact_lo), 3), round(float(exact_hi), 3)],
            [round(float(exact_lo * price), 3), round(float(exact_hi * price), 3)],
            "compute_only",
            None,
            ["EBS", "S3", "network", "watchdog"],
        )
        obs_row0 = (
            est[0]["hours"], est[0]["compute_usd"], est[0]["estimate_scope"],
            est[0]["estimated_total_usd"], est[0]["excluded_costs"],
        )
        record("m1", "estimate_3200_4_exact", exp_row0, obs_row0)

        # 8b. Limits exact arithmetic across edge cases
        test_spec_lim = dict(spec, budget_usd="0.215", overhead_reserve_usd="0.10",
                             spot_usd_hour="0.30", attempts=2, timeout_seconds=1800)
        sec, ceil = cost_mod.limits(test_spec_lim)
        # (0.215 - 0.10) * 3600 / 0.30 = 1380; 1380 - 120 - 900 = 360; ceil = 0.215
        record("m1", "limits_exact_360s", (360, Decimal("0.215")), (sec, Decimal(ceil)))
        # Boundary: 179s rejected
        try:
            cost_mod.limits(dict(test_spec_lim, budget_usd="0.200"))  # affordable=1200 -> 1200-120-900=180 -> OK
            ok180 = True
        except ValueError:
            ok180 = False
        try:
            cost_mod.limits(dict(test_spec_lim, budget_usd="0.1999"))  # affordable=1198 -> 178 < 180 -> FAIL
            fail178 = False
        except ValueError:
            fail178 = True
        record("m1", "limits_min_runtime_boundary", (True, True), (ok180, fail178))

        # 8c. Non-terminating bid ceiling <= budget
        for bid_s, bud_s, res_s, att in (
            ("0.357", "1.00", "0.10", 2),
            ("0.714", "2.50", "0.25", 3),
            ("1.428", "5.00", "0.50", 6),
        ):
            s_i, c_i = cost_mod.limits(dict(spec, spot_usd_hour=bid_s, budget_usd=bud_s,
                                            overhead_reserve_usd=res_s, attempts=att, timeout_seconds=86400))
            record("m1", f"limits_ceiling_le_budget_{bid_s}", True, Decimal(c_i) <= Decimal(bud_s),
                   f"seconds={s_i}, ceiling={c_i}, budget={bud_s}")

        # 8d. estimate with workers=0
        try:
            cost_mod.estimate(3200, 0)
            record("m1", "estimate_zero_workers_handled", "ValueError", "no_error")
        except ZeroDivisionError:
            record("m1", "estimate_zero_workers_handled", "ValueError", "ZeroDivisionError",
                   "ba5_cost.estimate(cells, 0) raises ZeroDivisionError if called directly (guarded in launch.settings)")
        except ValueError:
            record("m1", "estimate_zero_workers_handled", "ValueError", "ValueError")

        # =====================================================================
        # SECTION 9: New Regression Hunts (Code Bundle, Mixed-Type Params, Secrets)
        # =====================================================================
        # 9a. Code bundle isolated import of ba5_evidence + hx_us.load_plugins
        bundle, _, _ = launch.code_bundle()
        iso_dir = tmp_root / "iso_bundle"
        with tarfile.open(fileobj=BytesIO(bundle)) as tf:
            for m in tf:
                t = iso_dir / m.name
                t.parent.mkdir(parents=True, exist_ok=True)
                t.write_bytes(tf.extractfile(m).read())
        res_iso = subprocess.run(
            [str(REPO / ".venv/bin/python"), "-B", "-c",
             "import ba5_worker, ba5_evidence, ba5_authority, ba2_registry, ba4_registry, hx_us; "
             "assert len(hx_us.load_plugins()) > 0"],
            cwd=iso_dir / "scratchpad/strategy_bt/harness",
            capture_output=True, text=True,
        )
        record("REG", "code_bundle_isolated_imports", 0, res_iso.returncode, res_iso.stderr.strip())

        # 9b. Multi-family BA1 shard with mixed int/float param name in _ba1_batches!
        mix_dir = tmp_root / "mix_ba1"
        mix_dir.mkdir()
        mix_cfg = {
            "market": "crypto",
            "train_end": "2023-11-06",
            "universe_modes": ["survivor_only", "with_delisted"],
            "survivorship_gap": 0.05,
            "null_draws": 1000,
            "checkpoint_groups": 10,
            "families": {
                "fam_int": {"thr": [1]},
                "fam_flt": {"thr": [1.5]},
            },
            "scenarios": [{"cost": 1, "delay": 0}],
            "panel": config["panel"],
        }
        mix_ids = []
        mix_parts = []
        mix_batch = "mix_batch"
        for num, expected_chunk in ba1_batch.chunks(mix_cfg):
            pname = f"ba1_part_{num:08d}.parquet"
            rows_p = [dict(id=cid, status="ok", metrics=dict(
                net=0.1, sharpe=1.0, mdd=0.1, forced_delist_exits=0, concentration=[0.4], benchmark=0.05,
                ba6=dict(version="ba5-ba6/v1", start="2020-01-01", end="2023-11-06",
                         benchmarks=dict(static_ew_net=0.05, static_ew_sharpe=0.3), oos_checks={},
                         daily_returns=[0.001] * 40, return_calendar_id="c"),
                null_net_exceed=0, null_sharpe_exceed=0, null_unique_shifts=1000,
                null_resolution_warning=False, null_min_p=1 / 1001,
            )) for cid, _ in expected_chunk]
            ba1_batch.write_chunk(mix_dir / pname, rows_p, mix_batch)
            mix_ids.extend(cid for cid, _ in expected_chunk)
            mix_parts.append({"file": pname, "rows": len(expected_chunk),
                              "sha256": common.digest((mix_dir / pname).read_bytes())})
        mix_src = sign_claims(priv_pem, {
            "purpose": "ba5-train-source/v1",
            "config_sha256": common.digest(common.encode(mix_cfg)),
            "panel_sha256": config["panel"]["sha256"],
            "market": "crypto", "train_end": "2023-11-06", "point_in_time": True,
            "min_close": "2020-01-01", "max_close": "2023-11-06", "rows": 100,
            "sources": [{"source": config["panel"]["delisted"]["SYN_DEL"], "sha256": "a" * 64, "last_close": "2023-11-06"}],
        })
        mix_manifest = {
            "interface_version": "ba_interface/v1", "scope": "TRAIN", "market": "coin",
            "train_start": "2020-01-01", "train_end": "2023-11-06",
            "ba1_batch": mix_batch, "ba1_grid": mix_cfg, "train_source": mix_src,
            "prior_trials": 0, "axes": mix_cfg["families"],
            "expected_ids": mix_ids, "shards": mix_parts,
        }
        mix_m_path = mix_dir / "ba5_ba6_manifest.json"
        mix_m_path.write_bytes(common.encode(mix_manifest))
        with patch.object(authority_mod, "TRUST_KEY", pub_key), \
             patch.object(authority_mod.os, "fstat", root_fstat):
            try:
                mb = ingest_mod.Batch(mix_m_path)
                m_rows = list(mb.rows())
                record("REG", "ba1_mixed_int_float_param_names", 4, len(m_rows))
            except Exception as exc:
                record("REG", "ba1_mixed_int_float_param_names", 4, type(exc).__name__, str(exc))

        # 9c. Secret pattern scan across all ba5_* and ba6_* files
        secret_pat = re.compile(r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9]{20,})")
        hits = []
        for fpath in sorted(HARNESS.glob("ba[56]_*")):
            txt = fpath.read_text(errors="replace")
            if secret_pat.search(txt):
                hits.append(fpath.name)
        record("REG", "secret_scan_zero_hits", [], hits)

        # 9d. IAM policy structure check (4 SA8 conditions + watchdog policy presence)
        iam = json.loads((HARNESS / "ba5_iam_policy.json").read_text())
        stmts = iam["launcher_identity_policy"]["Statement"]
        has_sched = any(s.get("Action") == "scheduler:GetSchedule" for s in stmts)
        has_lifecycle = any("s3:GetLifecycleConfiguration" in (s.get("Action") if isinstance(s.get("Action"), list) else [s.get("Action")]) for s in stmts)
        has_watchdog_policy = "watchdog_identity_policy" in iam
        record("REG", "iam_launcher_has_scheduler_and_lifecycle", (True, True), (has_sched, has_lifecycle))
        record("REG", "iam_includes_watchdog_policy", True, has_watchdog_policy,
               "ba5_iam_policy.json defines launcher/worker policies only; no watchdog Lambda identity/trust policy")

        # 9e. Real ba5_launch.execute() + ba5_worker.main() + claim.json replay block
        import time as _time_mod
        now_e2e = int(_time_mod.time())
        exec_claims_e2e = make_exec_claims(plan, start_at=now_e2e - 100, deadline=now_e2e + 600, cleanup_until=now_e2e + 1200)
        valid_token_e2e = sign_claims(priv_pem, exec_claims_e2e)
        with patch.object(authority_mod, "TRUST_KEY", pub_key), \
             patch.object(authority_mod.os, "fstat", root_fstat), \
             patch.dict(os.environ, {
                 "AWS_ACCESS_KEY_ID": "mock", "AWS_SECRET_ACCESS_KEY": "mock", "AWS_SESSION_TOKEN": "mock"
             }):
            # Execute with real Authority & real aws_clients hooks on ec2/sts/scheduler + MemoryS3
            mem_s3 = MemoryS3()
            mem_s3.get_bucket_versioning = lambda **_: {}
            mem_s3.get_bucket_location = lambda **_: {"LocationConstraint": None}
            mem_s3.get_bucket_lifecycle_configuration = lambda **_: {
                "Rules": [
                    {"Status": "Enabled", "Filter": {"Prefix": f"ba5/{plan['run_id']}/input/"}, "Expiration": {"Days": 1}},
                    {"Status": "Enabled", "Filter": {"Prefix": f"ba5/{plan['run_id']}/results/"}, "Expiration": {"Days": 1}},
                ]
            }
            ec2_e2e = Mock()
            ec2_e2e.exceptions.ClientError = ClientError
            ec2_e2e.describe_images.return_value = {"Images": [{
                "RootDeviceType": "ebs", "Architecture": "x86_64", "RootDeviceName": plan["device"],
                "BlockDeviceMappings": [{"DeviceName": plan["device"], "Ebs": {}}],
            }]}
            ec2_e2e.run_instances.return_value = {"Instances": [{"InstanceId": "i-0123456789abcdef0"}]}
            ec2_e2e.describe_instances.return_value = {"Reservations": [{"Instances": [
                {"InstanceId": "i-0123456789abcdef0", "State": {"Name": "terminated"},
                 "Tags": [{"Key": "Project", "Value": "CoinTradeBA5"}, {"Key": "BA5Run", "Value": plan["run_id"]}]}
            ]}]}
            ec2_e2e.get_paginator.side_effect = lambda op: Mock(paginate=lambda **_: [{
                "Reservations": [], "SpotInstanceRequests": [], "Volumes": [], "NetworkInterfaces": []
            }])
            sts_e2e = Mock()
            sts_e2e.get_caller_identity.return_value = {"Account": plan["account"]}
            sched_e2e = Mock()
            sched_e2e.get_schedule.return_value = {
                "State": "ENABLED", "FlexibleTimeWindow": {"Mode": "OFF"},
                "ScheduleExpressionTimezone": "UTC",
                "ScheduleExpression": "at(" + datetime.fromtimestamp(exec_claims_e2e["deadline"] - 90, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ")",
                "Target": {
                    "Arn": exec_claims_e2e["watchdog"]["target"],
                    "Input": json.dumps({k: exec_claims_e2e[k] for k in authority_mod.WATCHDOG_FIELDS}),
                },
            }

            def fake_aws_clients(region, *svcs, authority=None):
                # Run REAL aws_clients validation & hooks first!
                _ = common.aws_clients(region, *svcs, authority=authority)
                mapping = {"ec2": ec2_e2e, "s3": mem_s3, "sts": sts_e2e, "scheduler": sched_e2e}
                return tuple(mapping[s] for s in svcs)

            real_data = common.data
            e2e_runs_dir = tmp_root / "e2e_launch_runs"
            e2e_worker_dir = tmp_root / "e2e_worker_dir"
            e2e_worker_dir.mkdir()
            def redir_data(pth):
                s = str(pth)
                if s.startswith("cache/ba5_runs/"):
                    return real_data(e2e_runs_dir / Path(s).name)
                if s.startswith("cache/ba5_worker/"):
                    return real_data(e2e_worker_dir / Path(s).name)
                return real_data(pth)

            def run_real_worker_on_launch(**kwargs):
                # Verify worker.main with real Authority(phase="worker") restores/runs/publishes
                w_run = e2e_worker_dir / plan["run_id"]
                w_run.mkdir(parents=True, exist_ok=True)
                def fake_work_shards(store_w, output_w, expected_w, plan_w, cfg_w, dl_w):
                    for name, exp_cells in expected_w.items():
                        ba1_batch.write_chunk(
                            output_w / name,
                            [dict(id=cid, status="failed", error="synthetic") for cid, _ in exp_cells],
                            plan_w["batch"],
                        )
                    worker.publish(store_w, output_w, expected_w, set(), plan_w["batch"])
                    store_w.put("results/done.json", b'{"complete":true}', exclusive=True)
                with patch.object(worker, "aws_clients", side_effect=fake_aws_clients), \
                     patch.object(worker, "data", side_effect=redir_data), \
                     patch.object(worker, "work_shards", side_effect=fake_work_shards):
                    worker.main([
                        plan["region"], plan["bucket"], plan["account"], plan["run_id"],
                        str(exec_claims_e2e["deadline"]), plan["inputs"]["input/code.tar"]["sha256"],
                        common.encode(valid_token_e2e).decode(),
                    ])
                return {"Instances": [{"InstanceId": "i-0123456789abcdef0"}]}

            ec2_e2e.run_instances.side_effect = run_real_worker_on_launch
            with patch.object(launch, "aws_clients", side_effect=fake_aws_clients), \
                 patch.object(launch, "data", side_effect=redir_data), \
                 patch.object(launch, "terminate"):
                e2e_rep = launch.execute(plan, cfg, payloads, boot, valid_token_e2e)
                record("M3", "launch_worker_collect_purge_e2e_with_real_authority",
                       (True, {"failed": 12}, {f"ba5/{plan['run_id']}/claim.json"}),
                       (e2e_rep["complete"], e2e_rep["status_counts"], set(mem_s3.objects)))
                # Replay SAME run_id with SAME valid token MUST fail because claim.json persists!
                try:
                    launch.execute(plan, cfg, payloads, boot, valid_token_e2e)
                    record("B1", "same_run_id_replay_blocked_by_claim", True, False)
                except ValueError:
                    record("B1", "same_run_id_replay_blocked_by_claim", True, True)

        # 9f. BA6 statistical & surface sanity checks (Holm, Bonferroni, DSR, 2x2 corners)
        pvals = {"a": 0.001, "b": 0.002, "c": 0.01, "d": 0.04}
        adj = trials_mod.adjustments(pvals, 18, 2)
        holm_ok = all(
            math.isclose(adj[k][0], eb, abs_tol=1e-12)
            and math.isclose(adj[k][1], eh, abs_tol=1e-12)
            and adj[k][3] <= adj[k][2] + 1e-12
            for k, (eb, eh) in {
                "a": (0.018, 0.018), "b": (0.036, 0.034), "c": (0.18, 0.16), "d": (0.72, 0.60)
            }.items()
        )
        record("REG", "ba6_holm_bonferroni_invariants", True, holm_ok)
        surf = surface_mod.Surface({"x": [1, 2], "y": [1, 2]})
        corners_blocked = all(
            not surf.plateau(pt, {p: 2.0 for p in itertools.product(range(2), repeat=2)})["pass"]
            for pt in itertools.product(range(2), repeat=2)
        )
        record("REG", "ba6_2x2_corners_blocked", True, corners_blocked)

    summary = {
        "audit_lane": "SA11",
        "target_commit": subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, text=True).strip(),
        "cells_counted_in_denominator": 0,
        "aws_calls": 0,
        "spend_usd": 0,
        "holdout_bytes_read": 0,
        "sealed_bytes_read": 0,
        "total_checks": len(RESULTS),
        "passed_checks": sum(1 for r in RESULTS.values() if r["passed"]),
        "failed_checks": sum(1 for r in RESULTS.values() if not r["passed"]),
        "failures": {k: v for k, v in RESULTS.items() if not v["passed"]},
        "checks": RESULTS,
    }
    out_path = common.data("cache/sa11_audit_20261207.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    blob_out = json.dumps(summary, indent=2, sort_keys=True).encode() + b"\n"
    common.atomic(out_path, blob_out)
    sha = common.digest(blob_out)
    print(json.dumps({
        "out": str(out_path),
        "sha256": sha,
        "total": summary["total_checks"],
        "passed": summary["passed_checks"],
        "failed": summary["failed_checks"],
        "failures": list(summary["failures"].keys()),
    }, indent=2))
    for k, v in summary["failures"].items():
        print(f"FAIL {k}: expected={v['expected']!r} observed={v['observed']!r} detail={v['detail']}")


if __name__ == "__main__":
    run_audit()
