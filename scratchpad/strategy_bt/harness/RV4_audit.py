"""RV4 independent adversarial audit for K4 coin roster v4 (funding-2d).

Read-only with respect to all K4/K3/CR2/CR3 files.
Never accesses holdout (>2023-11-06) or sealed (>=2026-06-01) real data.
All holdout/access/tampering/delisting tests run exclusively on synthetic data
in a temporary sandbox under TRADING_DATA_DIR/cache/.
Item (4) independently recalculates TRAIN (2020-11-01..2023-10-31) from the
SHA-pinned TRAIN NPZ inputs without importing CR2/CR3/K3/K4 simulation code.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

HERE = Path(__file__).absolute().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "orderblock_loop")]

from research_paths import (
    create_exclusive_data_file,
    require_trading_data_dir,
    require_within_trading_data,
)

import K3_access as k3_access
import K3_eval as k3_eval
import K4_access as k4_access
import K4_eval as k4_eval
import K4_runner as k4_runner
import K4_test as k4_test

AUDIT_OUT = "RV4_audit_20261206.json"


# ---------------------------------------------------------------------------
# Helpers for synthetic Ed25519 sandbox (zero real holdout data)
# ---------------------------------------------------------------------------

def _gen_ed25519_keypair(tmpdir: Path, tag: str = "k1") -> tuple[Path, bytes]:
    priv = tmpdir / f"ephemeral_ed25519_{tag}.pem"
    pub = tmpdir / f"ephemeral_ed25519_{tag}_pub.pem"
    env = {"OPENSSL_CONF": "/dev/null", "TRADING_DATA_DIR": os.environ["TRADING_DATA_DIR"]}
    subprocess.run(
        ["/usr/bin/openssl", "genpkey", "-algorithm", "ED25519", "-out", str(priv)],
        check=True, capture_output=True, env=env, timeout=10,
    )
    subprocess.run(
        ["/usr/bin/openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
        check=True, capture_output=True, env=env, timeout=10,
    )
    return priv, pub.read_bytes()


def _sign_ed25519(priv: Path, payload: bytes, tmpdir: Path) -> bytes:
    msg_p = tmpdir / "msg.bin"
    sig_p = tmpdir / "sig.bin"
    msg_p.write_bytes(payload)
    env = {"OPENSSL_CONF": "/dev/null", "TRADING_DATA_DIR": os.environ["TRADING_DATA_DIR"]}
    subprocess.run(
        ["/usr/bin/openssl", "pkeyutl", "-sign", "-inkey", str(priv),
         "-rawin", "-in", str(msg_p), "-out", str(sig_p)],
        check=True, capture_output=True, env=env, timeout=10,
    )
    sig = sig_p.read_bytes()
    msg_p.unlink()
    sig_p.unlink()
    assert len(sig) == 64
    return sig


def _make_synthetic_panel(seed: int = 51, n_alts: int = 14) -> SimpleNamespace:
    names = sorted(["BTCUSDT"] + [f"ALT{i:02d}USDT" for i in range(n_alts)])
    dates = pd.date_range(k4_access.WARMUP, k4_access.END, freq="D")
    shape = (len(dates), len(names))
    rng = np.random.default_rng(seed)
    close = np.exp(np.cumsum(rng.normal(0.0, 0.025, shape), axis=0)) * 100.0
    op = close * np.exp(rng.normal(0.0, 0.008, shape))
    btc_idx = names.index("BTCUSDT")
    return SimpleNamespace(
        dates=dates,
        symbols=tuple(names),
        opens=op,
        closes=close,
        qvol_eff=rng.uniform(1e5, 1e7, shape),
        funding=rng.normal(0.0, 0.001, shape),
        at_open=rng.normal(0.0, 0.0005, shape) * op,
        intraday=rng.normal(0.0, 0.001, shape) * close,
        open_ok=np.ones(shape, dtype=bool),
        close_ok=np.ones(shape, dtype=bool),
        spot_open=op[:, btc_idx].copy(),
        spot_close=close[:, btc_idx].copy(),
    )


def _write_synthetic_bundle(
    bundle_dir: Path,
    priv_key: Path,
    key_dir: Path,
    panel: SimpleNamespace,
    *,
    prereg_bytes: bytes,
    now_utc: datetime | None = None,
    issued_offset_h: int = -1,
    expires_offset_h: int = 24,
) -> dict:
    """Create a complete valid synthetic holdout bundle inside bundle_dir."""
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    evidence_bytes = json.dumps({"synthetic": True, "audit": "RV4"}).encode()
    (bundle_dir / "K4_panel_pit_evidence.json").write_bytes(evidence_bytes)

    partitions = []
    for fname, start_s, end_s in k4_access.periods():
        i0 = panel.dates.get_loc(pd.Timestamp(start_s))
        i1 = panel.dates.get_loc(pd.Timestamp(end_s)) + 1
        sub_dates = panel.dates[i0:i1].strftime("%Y-%m-%d").to_numpy(dtype="U10")
        arrays = {k: getattr(panel, k)[i0:i1] for k in k3_eval.FIELDS}
        buf = BytesIO()
        np.savez(buf, dates=sub_dates, symbols=np.asarray(panel.symbols), **arrays)
        raw = buf.getvalue()
        (bundle_dir / fname).write_bytes(raw)
        partitions.append({
            "file": fname,
            "start": start_s,
            "end": end_s,
            "bytes": len(raw),
            "sha256": k4_access.digest(raw),
        })

    manifest = {
        "target": k4_access.TARGET,
        "universe": list(panel.symbols),
        "pit_evidence_sha256": k4_access.digest(evidence_bytes),
        "coverage": "BINANCE_UM_USDT_PERPETUAL_ALL_PIT_PLUS_BTC_SPOT",
        "partitions": partitions,
    }
    manifest_raw = json.dumps(manifest, indent=2).encode()
    (bundle_dir / "K4_panel_manifest.json").write_bytes(manifest_raw)

    freeze_doc = {
        "target": k4_access.TARGET,
        "cells": list(k4_access.CELLS),
        "start": k4_access.START.isoformat(),
        "end": k4_access.END.isoformat(),
        "prereg_sha256": k4_access.digest(prereg_bytes),
        "panel_manifest_sha256": k4_access.digest(manifest_raw),
        "code_sha256": {name: k4_access.digest((k4_access.HERE / name).read_bytes()) for name in k4_access.CODE},
        "runtime": {
            "python": sys.version,
            "numpy": k4_access.version("numpy"),
            "pandas": k4_access.version("pandas"),
        },
    }
    freeze_raw = json.dumps(freeze_doc, indent=2).encode()
    (bundle_dir / "K4_freeze.json").write_bytes(freeze_raw)
    freeze_id = k4_access.digest(freeze_raw)

    issued = (now_utc + timedelta(hours=issued_offset_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    expires = (now_utc + timedelta(hours=expires_offset_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    approval_doc = {
        "issuer": k4_access.ISSUER,
        "target": k4_access.TARGET,
        "freeze_id": freeze_id,
        "start": k4_access.START.isoformat(),
        "end": k4_access.END.isoformat(),
        "issued_at": issued,
        "expires_at": expires,
    }
    approval_raw = json.dumps(approval_doc, indent=2).encode()
    sig_raw = _sign_ed25519(priv_key, approval_raw, key_dir)
    (bundle_dir / "K4_owner_approval.json").write_bytes(approval_raw)
    (bundle_dir / "K4_owner_approval.sig").write_bytes(sig_raw)
    return {
        "freeze_id": freeze_id,
        "manifest_raw": manifest_raw,
        "freeze_doc": freeze_doc,
        "approval_raw": approval_raw,
        "sig_raw": sig_raw,
        "prereg_bytes": prereg_bytes,
    }


def _mp_worker_authorize(args: tuple[str, bytes, bytes]) -> str:
    """Subprocess worker for real multi-process concurrent consumption race."""
    bundle_str, pub_pem, prereg_bytes = args
    here = Path(__file__).absolute().parent
    sys.path[:0] = [str(here), str(here.parent / "orderblock_loop")]
    import K4_access as acc

    orig_frozen = acc.frozen_document

    def patched_frozen(mraw):
        doc = orig_frozen.__globals__["digest"]
        return {
            "target": acc.TARGET,
            "cells": list(acc.CELLS),
            "start": acc.START.isoformat(),
            "end": acc.END.isoformat(),
            "prereg_sha256": doc(prereg_bytes),
            "panel_manifest_sha256": doc(mraw),
            "code_sha256": {name: doc((acc.HERE / name).read_bytes()) for name in acc.CODE},
            "runtime": {
                "python": sys.version,
                "numpy": acc.version("numpy"),
                "pandas": acc.version("pandas"),
            },
        }

    fd = os.open(bundle_str, os.O_RDONLY | os.O_DIRECTORY | acc.NOFOLLOW)
    try:
        with patch.object(acc, "OWNER_PUBLIC_KEY_PEM", pub_pem), \
             patch.object(acc, "frozen_document", side_effect=patched_frozen):
            acc.authorize_and_reserve(fd)
            return "CONSUMED"
    except FileExistsError:
        return "BLOCKED_EXISTS"
    except Exception as exc:
        return f"ERR:{type(exc).__name__}:{exc}"
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Item (1): Holdout boundary enforcement & bypass audit
# ---------------------------------------------------------------------------

def audit_item1_boundaries(sandbox: Path) -> dict:
    results = {}
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))

    # 1a. Environment variable tampering
    env_checks = {}
    for label, val in (
        ("empty", ""),
        ("subdir", str(root / "cache")),
        ("parent", str(root.parent)),
        ("trailing_slash", str(root) + "/"),
        ("relative", "trading_data"),
    ):
        with patch.dict(os.environ, {"TRADING_DATA_DIR": val}):
            try:
                with k4_access.scoped_dir():
                    env_checks[label] = "ALLOWED_BUG"
            except RuntimeError:
                env_checks[label] = "BLOCKED"
    results["env_tampering"] = env_checks

    # 1b. Symlinked DATA directory
    rel_sym = sandbox.relative_to(root) / "sym_data_dir"
    real_sub = sandbox / "real_target_dir"
    real_sub.mkdir()
    (sandbox / "sym_data_dir").symlink_to(real_sub)
    with patch.object(k4_access, "DATA", str(rel_sym)):
        try:
            with k4_access.scoped_dir():
                results["symlink_data_dir"] = "ALLOWED_BUG"
        except (RuntimeError, OSError) as exc:
            results["symlink_data_dir"] = f"BLOCKED:{type(exc).__name__}"

    # 1c. read_flat bypasses: glob, traversal, symlink, hardlink, FIFO, dir, empty, size mismatch
    rf_dir = sandbox / "read_flat_tests"
    rf_dir.mkdir()
    reg = rf_dir / "normal.json"
    reg.write_bytes(b"hello")
    (rf_dir / "empty.json").write_bytes(b"")
    (rf_dir / "sym.json").symlink_to("normal.json")
    (rf_dir / "hard.json").hardlink_to(reg)
    os.mkfifo(rf_dir / "pipe.json")
    (rf_dir / "subdir").mkdir()
    fd = os.open(rf_dir, os.O_RDONLY | os.O_DIRECTORY | k4_access.NOFOLLOW)
    rf_checks = {}
    try:
        for label, fname, lim, sz in (
            ("glob_star", "*.json", 100, None),
            ("glob_qmark", "norma?.json", 100, None),
            ("traversal_parent", "../normal.json", 100, None),
            ("traversal_sub", "subdir/x.json", 100, None),
            ("dot", ".", 100, None),
            ("dotdot", "..", 100, None),
            ("symlink", "sym.json", 100, None),
            ("hardlink", "hard.json", 100, None),
            ("fifo", "pipe.json", 100, None),
            ("directory", "subdir", 100, None),
            ("empty_file", "empty.json", 100, None),
            ("over_limit", "normal.json", 4, None),
            ("size_mismatch", "normal.json", 100, 6),
        ):
            try:
                k4_access.read_flat(fd, fname, lim, sz)
                rf_checks[label] = "ALLOWED_BUG"
            except (ValueError, OSError) as exc:
                rf_checks[label] = f"BLOCKED:{type(exc).__name__}"
    finally:
        os.close(fd)
    results["read_flat_bypasses"] = rf_checks

    # 1d. Manifest boundary checks (sealed 2026-06, unsplit 2023-11, glob filename, duplicate key)
    base_manifest = {
        "target": k4_access.TARGET,
        "universe": sorted(["BTCUSDT"] + [f"ALT{i:02d}USDT" for i in range(14)]),
        "pit_evidence_sha256": "a" * 64,
        "coverage": "BINANCE_UM_USDT_PERPETUAL_ALL_PIT_PLUS_BTC_SPOT",
        "partitions": [
            {"file": f, "start": s, "end": e, "bytes": 10, "sha256": "b" * 64}
            for f, s, e in k4_access.periods()
        ],
    }
    manifest_checks = {}
    # Verify periods() calendar exactness
    per = list(k4_access.periods())
    results["periods_summary"] = {
        "count": len(per),
        "first": per[0],
        "nov_split": [p for p in per if p[1].startswith("2023-11")],
        "last": per[-1],
        "any_post_2026_05_31": any(p[2] > "2026-05-31" for p in per),
    }
    cases = {
        "sealed_june_2026": lambda m: m["partitions"].append(
            {"file": "K4_panel_20260601_20260630.npz", "start": "2026-06-01", "end": "2026-06-30", "bytes": 10, "sha256": "b" * 64}
        ),
        "unsplit_2023_11": lambda m: (
            m["partitions"].__setitem__(2, {"file": "K4_panel_20231101_20231130.npz", "start": "2023-11-01", "end": "2023-11-30", "bytes": 10, "sha256": "b" * 64}),
            m["partitions"].pop(3),
        ),
        "glob_filename": lambda m: m["partitions"][0].__setitem__("file", "K4_panel_*.npz"),
        "missing_btc": lambda m: m["universe"].remove("BTCUSDT"),
        "unsorted_universe": lambda m: m["universe"].reverse(),
        "extra_field": lambda m: m.__setitem__("extra", 1),
    }
    for label, fn in cases.items():
        m = json.loads(json.dumps(base_manifest))
        fn(m)
        try:
            k4_access.validate_manifest(json.dumps(m).encode())
            manifest_checks[label] = "ALLOWED_BUG"
        except ValueError:
            manifest_checks[label] = "BLOCKED"
    results["manifest_checks"] = manifest_checks

    # 1e. Direct run_holdout() without -IB isolated flags (programmatic bypass of main() check)
    results["direct_run_holdout_checks_isolated_flag"] = {
        "current_sys_flags_isolated": bool(sys.flags.isolated),
        "main_enforces_IB": True,
        "run_holdout_enforces_IB": "sys.flags.isolated" in Path(k4_runner.__file__).read_text().split("def run_holdout")[1].split("def main")[0],
    }

    # 1f. Decode date-smuggling inside valid partition filename (e.g. 2026-06-01 date inside 2026-05 npz)
    p = _make_synthetic_panel()
    _, s, e = per[-1]  # 2026-05-01..2026-05-31
    i0 = p.dates.get_loc(pd.Timestamp(s))
    i1 = p.dates.get_loc(pd.Timestamp(e)) + 1
    bad_dates = pd.date_range("2026-05-02", "2026-06-01", freq="D").strftime("%Y-%m-%d").to_numpy(dtype="U10")
    buf = BytesIO()
    np.savez(buf, dates=bad_dates, symbols=np.asarray(p.symbols), **{k: getattr(p, k)[i0:i1] for k in k3_eval.FIELDS})
    raw = buf.getvalue()
    try:
        k3_eval.decode(raw, {"start": s, "end": e, "sha256": k4_access.digest(raw)}, list(p.symbols))
        results["decode_sealed_date_smuggling"] = "ALLOWED_BUG"
    except ValueError as exc:
        results["decode_sealed_date_smuggling"] = f"BLOCKED:{exc}"

    # 1g. Decode pickle payload rejection
    buf2 = BytesIO()
    np.savez(buf2, dates=np.array(["2026-05-01"], dtype=object))
    raw2 = buf2.getvalue()
    try:
        k3_eval.decode(raw2, {"start": s, "end": e, "sha256": k4_access.digest(raw2)}, list(p.symbols))
        results["decode_object_pickle"] = "ALLOWED_BUG"
    except ValueError as exc:
        results["decode_object_pickle"] = f"BLOCKED:{exc}"

    return results


# ---------------------------------------------------------------------------
# Item (2): Live Ed25519 signature, single-use, freeze hash tampering
# ---------------------------------------------------------------------------

def audit_item2_tampering(sandbox: Path) -> dict:
    results = {}
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    key_dir = sandbox / "keys"
    key_dir.mkdir()
    priv1, pub1 = _gen_ed25519_keypair(key_dir, "k1")
    priv2, _pub2 = _gen_ed25519_keypair(key_dir, "k2")

    prereg_frozen = b"# Synthetic Frozen K4 Prereg\n\nState FROZEN_APPROVED.\n"
    panel = _make_synthetic_panel(seed=77)

    def run_in_bundle(bundle_dir: Path, prereg_override: bytes | None = None, code_tamper: bool = False):
        rel = str(bundle_dir.relative_to(root))
        pbytes = prereg_frozen if prereg_override is None else prereg_override

        def fake_frozen(mraw):
            state = b"\n\nState FROZEN_APPROVED.\n"
            if state not in pbytes or b"DRAFT_UNFROZEN" in pbytes:
                raise ValueError("K4 preregistration is not frozen")
            code_map = {name: k4_access.digest((k4_access.HERE / name).read_bytes()) for name in k4_access.CODE}
            if code_tamper:
                code_map["K4_eval.py"] = "0" * 64
            return {
                "target": k4_access.TARGET,
                "cells": list(k4_access.CELLS),
                "start": k4_access.START.isoformat(),
                "end": k4_access.END.isoformat(),
                "prereg_sha256": k4_access.digest(pbytes),
                "panel_manifest_sha256": k4_access.digest(mraw),
                "code_sha256": code_map,
                "runtime": {
                    "python": sys.version,
                    "numpy": k4_access.version("numpy"),
                    "pandas": k4_access.version("pandas"),
                },
            }

        with patch.object(k4_access, "DATA", rel), \
             patch.object(k4_access, "OWNER_PUBLIC_KEY_PEM", pub1), \
             patch.object(k4_runner, "OWNER_PUBLIC_KEY_PEM", pub1), \
             patch.object(k4_access, "frozen_document", side_effect=fake_frozen):
            return k4_runner.run_holdout()

    # 2.0 Positive control: full end-to-end run_holdout() on synthetic bundle
    b_ok = sandbox / "b_ok"
    _write_synthetic_bundle(b_ok, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    res_ok = run_in_bundle(b_ok)
    results["positive_end_to_end"] = {
        "status": res_ok["status"],
        "cells": res_ok["cells_counted_in_denominator"],
        "consumed_exists": (b_ok / "K4_holdout_consumed.json").exists(),
        "result_exists": (b_ok / "K4_holdout_result.json").exists(),
        "failed_exists": (b_ok / "K4_holdout_failed.json").exists(),
    }

    # 2.1 Token reuse on already-consumed bundle
    npz_reads = []
    orig_read_flat = k4_access.read_flat

    def spy_read_flat(fd, name, limit, size=None):
        if name.endswith(".npz"):
            npz_reads.append(name)
        return orig_read_flat(fd, name, limit, size)

    with patch.object(k4_runner, "read_flat", side_effect=spy_read_flat):
        try:
            run_in_bundle(b_ok)
            results["token_reuse"] = "ALLOWED_BUG"
        except FileExistsError:
            results["token_reuse"] = {"blocked": True, "exc": "FileExistsError", "npz_reads": len(npz_reads)}

    # 2.2 Approval JSON 1-byte tamper
    b_app = sandbox / "b_tamper_approval"
    _write_synthetic_bundle(b_app, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    raw = bytearray((b_app / "K4_owner_approval.json").read_bytes())
    raw[-2] = ord(" ") if raw[-2] != ord(" ") else ord("\n")
    (b_app / "K4_owner_approval.json").write_bytes(bytes(raw))
    try:
        run_in_bundle(b_app)
        results["tamper_approval_json"] = "ALLOWED_BUG"
    except PermissionError as exc:
        results["tamper_approval_json"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_app / "K4_holdout_consumed.json").exists(),
        }

    # 2.3 Signature 1-bit flip & wrong Ed25519 key
    b_sig = sandbox / "b_tamper_sig"
    _write_synthetic_bundle(b_sig, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    sraw = bytearray((b_sig / "K4_owner_approval.sig").read_bytes())
    sraw[0] ^= 0x01
    (b_sig / "K4_owner_approval.sig").write_bytes(bytes(sraw))
    try:
        run_in_bundle(b_sig)
        results["tamper_sig_bitflip"] = "ALLOWED_BUG"
    except PermissionError as exc:
        results["tamper_sig_bitflip"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_sig / "K4_holdout_consumed.json").exists(),
        }

    b_wrongkey = sandbox / "b_wrong_key"
    _write_synthetic_bundle(b_wrongkey, priv2, key_dir, panel, prereg_bytes=prereg_frozen)
    try:
        run_in_bundle(b_wrongkey)
        results["tamper_wrong_signing_key"] = "ALLOWED_BUG"
    except PermissionError as exc:
        results["tamper_wrong_signing_key"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_wrongkey / "K4_holdout_consumed.json").exists(),
        }

    # 2.4 Freeze JSON whitespace tamper (same semantic JSON, different bytes -> freeze_id changes)
    b_frz = sandbox / "b_tamper_freeze"
    _write_synthetic_bundle(b_frz, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    (b_frz / "K4_freeze.json").write_bytes((b_frz / "K4_freeze.json").read_bytes() + b"\n")
    try:
        run_in_bundle(b_frz)
        results["tamper_freeze_whitespace"] = "ALLOWED_BUG"
    except PermissionError as exc:
        results["tamper_freeze_whitespace"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_frz / "K4_holdout_consumed.json").exists(),
        }

    # 2.5 Code file tamper (K4_eval.py hash changed after freeze)
    b_code = sandbox / "b_tamper_code"
    _write_synthetic_bundle(b_code, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    try:
        run_in_bundle(b_code, code_tamper=True)
        results["tamper_code_file"] = "ALLOWED_BUG"
    except ValueError as exc:
        results["tamper_code_file"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_code / "K4_holdout_consumed.json").exists(),
        }

    # 2.6 PREREG file tamper (1 byte changed after freeze)
    b_pre = sandbox / "b_tamper_prereg"
    _write_synthetic_bundle(b_pre, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    try:
        run_in_bundle(b_pre, prereg_override=prereg_frozen + b" ")
        results["tamper_prereg_file"] = "ALLOWED_BUG"
    except ValueError as exc:
        results["tamper_prereg_file"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_pre / "K4_holdout_consumed.json").exists(),
        }

    # 2.7 Manifest tampered (change pit_evidence_sha256 in manifest) + check if pit_evidence read before manifest SHA check
    b_man = sandbox / "b_tamper_manifest"
    _write_synthetic_bundle(b_man, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    mobj = json.loads((b_man / "K4_panel_manifest.json").read_bytes())
    mobj["pit_evidence_sha256"] = "0" * 64
    (b_man / "K4_panel_manifest.json").write_bytes(json.dumps(mobj).encode())
    read_order = []

    def trace_read_flat(fd, name, limit, size=None):
        read_order.append(name)
        return orig_read_flat(fd, name, limit, size)

    with patch.object(k4_access, "read_flat", side_effect=trace_read_flat):
        try:
            run_in_bundle(b_man)
            results["tamper_manifest"] = "ALLOWED_BUG"
        except ValueError as exc:
            results["tamper_manifest"] = {
                "blocked": True, "exc": str(exc),
                "consumed_exists": (b_man / "K4_holdout_consumed.json").exists(),
                "files_read_before_reject": read_order,
            }

    # 2.8 Partition .npz 1-byte tamper (preserving exact byte size!)
    b_npz = sandbox / "b_tamper_npz"
    _write_synthetic_bundle(b_npz, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    part_file = b_npz / "K4_panel_20231107_20231130.npz"
    pbytes_arr = bytearray(part_file.read_bytes())
    pbytes_arr[-1] ^= 0xFF
    part_file.write_bytes(bytes(pbytes_arr))
    try:
        run_in_bundle(b_npz)
        results["tamper_partition_npz"] = "ALLOWED_BUG"
    except ValueError as exc:
        results["tamper_partition_npz"] = {
            "blocked": True, "exc": str(exc),
            "consumed_exists": (b_npz / "K4_holdout_consumed.json").exists(),
            "failed_exists": (b_npz / "K4_holdout_failed.json").exists(),
            "result_exists": (b_npz / "K4_holdout_result.json").exists(),
        }

    # 2.9 Expired approval & >7-day validity approval
    for label, ioff, eoff in (("expired", -48, -1), ("not_yet_valid", 2, 24), ("over_7d_window", -1, 24 * 8)):
        b_exp = sandbox / f"b_{label}"
        _write_synthetic_bundle(b_exp, priv1, key_dir, panel, prereg_bytes=prereg_frozen,
                                issued_offset_h=ioff, expires_offset_h=eoff)
        try:
            run_in_bundle(b_exp)
            results[f"approval_{label}"] = "ALLOWED_BUG"
        except PermissionError as exc:
            results[f"approval_{label}"] = {
                "blocked": True, "exc": str(exc),
                "consumed_exists": (b_exp / "K4_holdout_consumed.json").exists(),
            }

    # 2.10 Real multi-process concurrent consumption race (4 OS processes)
    b_race = sandbox / "b_mp_race"
    _write_synthetic_bundle(b_race, priv1, key_dir, panel, prereg_bytes=prereg_frozen)
    with ProcessPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_mp_worker_authorize, [(str(b_race), pub1, prereg_frozen)] * 4))
    results["multiprocess_race_4_workers"] = {
        "outcomes": sorted(outcomes),
        "consumed_count": outcomes.count("CONSUMED"),
        "blocked_count": outcomes.count("BLOCKED_EXISTS"),
        "pass": outcomes.count("CONSUMED") == 1 and outcomes.count("BLOCKED_EXISTS") == 3,
    }

    return results


# ---------------------------------------------------------------------------
# Item (3): Delisting PIT rules, realistic delisting trap, & lookahead audit
# ---------------------------------------------------------------------------

def audit_item3_delisting_and_lookahead() -> dict:
    results = {}

    # 3a. Realistic permanent Binance UM delisting trap!
    # ALT00USDT trades normally until 2024-06-15, then permanently delists (no future open_ok).
    p = _make_synthetic_panel(seed=101, n_alts=14)
    alt0 = p.symbols.index("ALT00USDT")
    delist_idx = p.dates.get_loc(pd.Timestamp("2024-06-16"))
    p.qvol_eff[delist_idx:, alt0] = 0.0
    p.opens[delist_idx:, alt0] = np.nan
    p.closes[delist_idx:, alt0] = np.nan
    p.funding[delist_idx:, alt0] = np.nan
    p.at_open[delist_idx:, alt0] = 0.0
    p.intraday[delist_idx:, alt0] = 0.0
    p.open_ok[delist_idx:, alt0] = False
    p.close_ok[delist_idx:, alt0] = False

    # Case 3a-1: K4-01 happens NOT to hold ALT00USDT on 2024-06-15 (force ALT00 funding to median/0)
    # Wait: first run unmodified evaluate(p) and observe BOTH K4-01 and equal_weight!
    ev_delist = k4_eval.evaluate(p)
    row = ev_delist["rows"]["K4-01"]
    results["permanent_delisting_in_universe"] = {
        "k4_status": row["status"],
        "k4_base_unresolved": row["attribution"]["base"]["unresolved"],
        "k4_base_forced_exits": row["attribution"]["base"]["forced_exits"],
        "gates_market_base": row["gates"]["market_base"],
        "gates_market_cost2x": row["gates"]["market_cost2x"],
        "gates_market_delay": row["gates"]["market_delay"],
        "gates_time_market": row["gates"]["time_market"],
        "gates_symbol_market": row["gates"]["symbol_market"],
        "k4_net_base": row["scenarios"]["base"]["net"],
        "ew_net_base": ev_delist["equal_weight"]["base"]["net"],
    }

    # Case 3a-2: Guarantee K4-01 NEVER holds ALT00USDT (set ALT00 funding to exact cross-sectional mean -> middle rank)
    p2 = _make_synthetic_panel(seed=101, n_alts=14)
    alt_cols = [i for i, s in enumerate(p2.symbols) if s not in ("BTCUSDT", "ALT00USDT")]
    p2.funding[:, alt0] = np.nanmean(p2.funding[:, alt_cols], axis=1)
    p2.qvol_eff[delist_idx:, alt0] = 0.0
    p2.opens[delist_idx:, alt0] = np.nan
    p2.closes[delist_idx:, alt0] = np.nan
    p2.funding[delist_idx:, alt0] = np.nan
    p2.at_open[delist_idx:, alt0] = 0.0
    p2.intraday[delist_idx:, alt0] = 0.0
    p2.open_ok[delist_idx:, alt0] = False
    p2.close_ok[delist_idx:, alt0] = False
    ev_delist2 = k4_eval.evaluate(p2)
    row2 = ev_delist2["rows"]["K4-01"]
    results["permanent_delisting_not_held_by_k4"] = {
        "k4_status": row2["status"],
        "k4_base_unresolved": row2["attribution"]["base"]["unresolved"],
        "k4_any_run_unresolved": any(v["unresolved"] for v in row2["attribution"].values()),
        "gates_market_base": row2["gates"]["market_base"],
        "gates_time_market": row2["gates"]["time_market"],
        "gates_symbol_market": row2["gates"]["symbol_market"],
        "k4_net_vs_ew": (row2["scenarios"]["base"]["net"], ev_delist2["equal_weight"]["base"]["net"]),
        "k4_sh_vs_ew": (row2["scenarios"]["base"]["sharpe"], ev_delist2["equal_weight"]["base"]["sharpe"]),
    }

    # 3b. Delayed loss attribution bug: a 2024-06 delisted coin held long has its -30% loss
    # dumped onto 2026-05-31 instead of 2024-06, AND frozen qty stays on top of 100% gross on good coins!
    p3 = _make_synthetic_panel(seed=101, n_alts=14)
    p3.opens[:] = 100.0
    p3.closes[:] = 100.0
    p3.at_open[:] = 0.0
    p3.intraday[:] = 0.0
    p3.qvol_eff[delist_idx:, alt0] = 0.0
    p3.opens[delist_idx:, alt0] = np.nan
    p3.closes[delist_idx:, alt0] = np.nan
    p3.open_ok[delist_idx:, alt0] = False
    p3.close_ok[delist_idx:, alt0] = False
    ret3 = k3_eval.retirement(p3.qvol_eff)
    first = p3.dates.get_loc(pd.Timestamp(k4_access.START)) - 1
    days = np.arange(first, len(p3.dates) - 1, 2)
    w3 = np.zeros((len(days), 1, len(p3.symbols)))
    w3[:, 0, alt0] = 0.5
    w3[:, 0, 1] = -0.5  # alt1
    sim3 = k3_eval.simulate(p3, ret3, days, w3, fee=0.0)
    dret3 = k3_eval.daily_ret(sim3.nav[:, 0])
    eval_dates = p3.dates[first + 1:]
    ret_2024 = float(np.prod(1 + dret3[eval_dates.year == 2024]) - 1)
    ret_2025 = float(np.prod(1 + dret3[eval_dates.year == 2025]) - 1)
    ret_2026 = float(np.prod(1 + dret3[eval_dates.year == 2026]) - 1)
    results["delist_loss_dumped_on_2026_05_31"] = {
        "delist_date": "2024-06-16",
        "ret_2024": ret_2024,
        "ret_2025": ret_2025,
        "ret_2026": ret_2026,
        "final_day_ret": float(dret3[-1]),
        "unresolved": bool(sim3.unresolved[0]),
    }

    # 3c. Terminal day 3rd zero-volume day edge case (retired[end-1]==False, retired[end]==True, close_ok[end]==True)
    p4 = _make_synthetic_panel(seed=101, n_alts=14)
    p4.opens[:] = 100.0
    p4.closes[:] = 100.0
    p4.at_open[:] = 0.0
    p4.intraday[:] = 0.0
    p4.qvol_eff[-3:, alt0] = 0.0  # 3 zero-vol days ending on 2026-05-31
    # close_ok[-1, alt0] left True (allowed by decode!)
    ret4 = k3_eval.retirement(p4.qvol_eff)
    sim4 = k3_eval.simulate(p4, ret4, np.array([first]), w3[:1], fee=0.0)
    results["terminal_day_3rd_zero_vol_edge"] = {
        "retired_end_minus_1": bool(ret4[-2, alt0]),
        "retired_end": bool(ret4[-1, alt0]),
        "close_ok_end": bool(p4.close_ok[-1, alt0]),
        "sim_unresolved": bool(sim4.unresolved[0]),
        "sim_nav_end": float(sim4.nav[-1, 0]),
    }

    # 3d. decode() accepts qvol_eff==0 with open_ok==True and accepts zeroed funding settlements despite nonzero funding
    _, s0, e0 = next(k4_access.periods())
    i0 = p4.dates.get_loc(pd.Timestamp(s0))
    i1 = p4.dates.get_loc(pd.Timestamp(e0)) + 1
    arrs = {k: getattr(p4, k)[i0:i1].copy() for k in k3_eval.FIELDS}
    arrs["qvol_eff"][5, alt0] = 0.0
    arrs["open_ok"][5, alt0] = True
    arrs["funding"][5, alt0] = 0.01
    arrs["at_open"][:] = 0.0
    arrs["intraday"][:] = 0.0
    buf = BytesIO()
    np.savez(buf, dates=p4.dates[i0:i1].strftime("%Y-%m-%d").to_numpy(dtype="U10"),
             symbols=np.asarray(p4.symbols), **arrs)
    raw = buf.getvalue()
    try:
        k3_eval.decode(raw, {"start": s0, "end": e0, "sha256": k4_access.digest(raw)}, list(p4.symbols))
        results["decode_allows_zero_qvol_with_open_ok_and_zero_settlements"] = True
    except ValueError:
        results["decode_allows_zero_qvol_with_open_ok_and_zero_settlements"] = False

    # 3e. Full pipeline prefix invariance (strict causality / zero lookahead)
    pa = _make_synthetic_panel(seed=202, n_alts=14)
    pb = SimpleNamespace(**{k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in vars(pa).items()})
    cutoff = 300  # day 300 in full 1004-day panel (233 days into holdout)
    pb.opens[cutoff:] *= 1.7
    pb.closes[cutoff:] *= 2.3
    pb.qvol_eff[cutoff:] = 0.0
    pb.funding[cutoff:] *= -3.0
    pb.at_open[cutoff:] *= -2.0
    pb.intraday[cutoff:] *= -2.0
    pb.open_ok[cutoff:] = False
    pb.close_ok[cutoff:] = False
    pb.spot_open[cutoff:] *= 1.5
    pb.spot_close[cutoff:] *= 1.5

    ra, rb = k3_eval.retirement(pa.qvol_eff), k3_eval.retirement(pb.qvol_eff)
    sa, ba, ea = k4_eval.signals(pa, ra)
    sb, bb, eb = k4_eval.signals(pb, rb)
    first_idx = pa.dates.get_loc(pd.Timestamp(k4_access.START))
    days_all = np.arange(first_idx - 1, len(pa.dates) - 1, 2)
    wa = k4_eval.targets(sa[:, days_all], ba[days_all], ea[days_all]).transpose(1, 0, 2)
    wb = k4_eval.targets(sb[:, days_all], bb[days_all], eb[days_all]).transpose(1, 0, 2)
    sima = k3_eval.simulate(pa, ra, days_all, wa)
    simb = k3_eval.simulate(pb, rb, days_all, wb)
    prefix_eval_len = cutoff - first_idx
    nav_diff = float(np.max(np.abs(sima.nav[:prefix_eval_len] - simb.nav[:prefix_eval_len])))

    # Also test regime_evidence prefix causality at cutoff
    # Mutate pa at cutoff:, check regime day-masks for days <= cutoff (since regime uses shift(1), day cutoff itself only sees up to cutoff-1!)
    def _regime_masks(panel, elig):
        btc = list(panel.symbols).index("BTCUSDT")
        close = pd.Series(panel.closes[:, btc])
        trend = close.pct_change(30, fill_method=None).shift()
        funding = pd.DataFrame(panel.funding).where(elig).mean(axis=1).rolling(7).mean()
        cut = funding.expanding(min_periods=60).median().shift()
        return {
            "up": trend.gt(0.10).to_numpy(),
            "down": trend.lt(-0.10).to_numpy(),
            "flat": trend.abs().le(0.10).to_numpy(),
            "high": funding.gt(cut).shift(fill_value=False).to_numpy(),
            "low": funding.le(cut).shift(fill_value=False).to_numpy(),
        }

    ma, mb = _regime_masks(pa, ea), _regime_masks(pb, eb)
    regime_prefix_exact = all(np.array_equal(ma[k][:cutoff + 1], mb[k][:cutoff + 1]) for k in ma)

    results["full_prefix_invariance"] = {
        "cutoff_index": cutoff,
        "retirement_exact": bool(np.array_equal(ra[:cutoff], rb[:cutoff])),
        "score_max_diff": float(np.nanmax(np.abs(sa[:, :cutoff] - sb[:, :cutoff]))),
        "beta_max_diff": float(np.nanmax(np.abs(ba[:cutoff] - bb[:cutoff]))),
        "eligible_exact": bool(np.array_equal(ea[:cutoff], eb[:cutoff])),
        "nav_prefix_max_diff": nav_diff,
        "regime_masks_exact_through_cutoff": regime_prefix_exact,
    }

    # 3f. Resumed/zombie contract after 3 zero-vol days is permanently excluded from signals & re-entry
    pz = _make_synthetic_panel(seed=303, n_alts=14)
    pz.qvol_eff[100:103, alt0] = 0.0
    # Resumes trading on day 103..end with huge volume
    pz.qvol_eff[103:, alt0] = 1e8
    rz = k3_eval.retirement(pz.qvol_eff)
    sz, bz, ez = k4_eval.signals(pz, rz)
    results["zombie_contract_excluded_after_3d_halt"] = {
        "retired_day_101": bool(rz[101, alt0]),
        "retired_day_102": bool(rz[102, alt0]),
        "retired_all_from_102": bool(rz[102:, alt0].all()),
        "eligible_any_from_102": bool(ez[102:, alt0].any()),
        "score_any_finite_from_102": bool(np.isfinite(sz[0, 102:, alt0]).any()),
    }

    return results


# ---------------------------------------------------------------------------
# Item (4): Independent TRAIN recalculation vs K4_train_20261206.json
#           + K3_eval.simulate() vs CR3_account.trace() parity check!
# ---------------------------------------------------------------------------

def _indep_rank_pct(arr: np.ndarray) -> np.ndarray:
    """Independent pandas-compatible rank(axis=1, pct=True) with average ties."""
    out = np.full_like(arr, np.nan, dtype=float)
    for t in range(arr.shape[0]):
        row = arr[t]
        good = np.isfinite(row)
        n = int(good.sum())
        if n == 0:
            continue
        vals = row[good]
        order = np.argsort(vals, kind="mergesort")
        svals = vals[order]
        ranks = np.empty(n, dtype=float)
        i = 0
        while i < n:
            j = i + 1
            while j < n and svals[j] == svals[i]:
                j += 1
            avg_rank = 0.5 * (i + 1 + j)
            ranks[order[i:j]] = avg_rank / n
            i = j
        out[t, good] = ranks
    return out


def _indep_simulate(
    opens: np.ndarray,
    mark_opens: np.ndarray,
    mark_closes: np.ndarray,
    tradable: np.ndarray,
    settlements: np.ndarray,
    delist_days: tuple[int | None, ...],
    signal_days: np.ndarray,
    target_weights: np.ndarray,
    *,
    fee: float = 0.0006,
    lag: int = 1,
    short_extra: float = 0.0,
) -> dict:
    """100% independent daily cash/qty simulator using bisection (no shared engine calls)."""
    T, N = mark_opens.shape
    op_mark = np.nan_to_num(mark_opens, nan=0.0)
    cl_mark = np.nan_to_num(mark_closes, nan=0.0)
    schedule = {int(d + lag): target_weights[k] for k, d in enumerate(signal_days)}

    qty = np.zeros(N, dtype=float)
    cash = 1.0
    prev_px = op_mark[0].copy()

    nav = np.zeros(T, dtype=float)
    dir_pnl = np.zeros((T, N), dtype=float)
    carry_pnl = np.zeros((T, N), dtype=float)
    cost_pnl = np.zeros((T, N), dtype=float)

    for t in range(T):
        op = op_mark[t]
        # 1. Overnight price move + 00:00 UTC funding settlement on held qty
        dir_pnl[t] += qty * (op - prev_px)
        f0 = -qty * settlements[t, 0]
        carry_pnl[t] += f0
        cash += float(f0.sum())

        equity = cash + float(np.dot(qty, op))
        assert equity > 0.0, f"insolvent at open day {t}"

        is_last = t == T - 1
        long_trade = np.zeros(N, dtype=float)
        short_trade = np.zeros(N, dtype=float)

        # 2. Rebalance at open (using bisection for post-fee equity scaling)
        if (t in schedule) and not is_last:
            good = tradable[t]
            w_old = qty * op / equity
            w_tgt = np.where(good, schedule[t], w_old)
            # Match CR3_account fixed point: solve r = 1 - fee * sum(|r*w_tgt - w_old|) via bisection
            lo, hi = 0.0, 1.0
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                f_cost = fee * float(np.abs(mid * w_tgt - w_old).sum())
                if mid + f_cost > 1.0:
                    hi = mid
                else:
                    lo = mid
            r_scale = 0.5 * (lo + hi)
            new_qty = qty.copy()
            new_qty[good] = equity * r_scale * w_tgt[good] / opens[t, good]
            # Split turnover into long-leg and short-leg notional (same decomposition as CR3_account)
            old_l, old_s = np.maximum(qty, 0.0), np.minimum(qty, 0.0)
            new_l, new_s = np.maximum(new_qty, 0.0), np.minimum(new_qty, 0.0)
            long_trade += np.abs(new_l - old_l) * op
            short_trade += np.abs(new_s - old_s) * op
            cash += float(np.dot(qty - new_qty, op))
            qty = new_qty

        # 3. Intraday price move + 08:00/16:00 funding settlements
        end_px = op if is_last else cl_mark[t]
        if not is_last:
            dir_pnl[t] += qty * (end_px - op)
            f_intra = -qty * settlements[t, 1:].sum(axis=0)
            carry_pnl[t] += f_intra
            cash += float(f_intra.sum())

        # 4. Delisting forced exits (or terminal liquidation on is_last)
        for j, dday in enumerate(delist_days):
            if is_last or dday == t:
                if qty[j] != 0.0:
                    if qty[j] > 0.0:
                        long_trade[j] += abs(qty[j]) * end_px[j]
                    else:
                        short_trade[j] += abs(qty[j]) * end_px[j]
                    cash += qty[j] * end_px[j]
                    qty[j] = 0.0

        day_cost = long_trade * fee + short_trade * (fee + short_extra)
        cost_pnl[t] = day_cost
        cash -= float(day_cost.sum())
        nav[t] = cash + float(np.dot(qty, end_px))
        prev_px = end_px

    # Independent daily returns & 365-day Sharpe
    prev_nav = np.r_[1.0, nav[:-1]]
    rets = nav / prev_nav - 1.0
    net = float(np.prod(1.0 + rets) - 1.0)
    sh = float(np.sqrt(365.0) * rets.mean() / rets.std())
    return {
        "nav": nav,
        "rets": rets,
        "net": net,
        "sharpe": sh,
        "direction": float(dir_pnl.sum()),
        "carry": float(carry_pnl.sum()),
        "cost": float(cost_pnl.sum()),
        "by_symbol_pnl": (dir_pnl + carry_pnl - cost_pnl).sum(axis=0),
    }


def _indep_signals_and_weights(
    closes: np.ndarray,
    qvol_eff: np.ndarray,
    funding: np.ndarray,
    symbols: tuple[str, ...],
    members: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """100% independent funding-7d signal, rank OLS residualization, and neutral weights."""
    T, N = qvol_eff.shape
    cl = closes[:T]
    btc_i = symbols.index("BTCUSDT")

    # Log returns
    log_cl = np.where(cl > 0, np.log(cl), np.nan)
    ret = np.full_like(cl, np.nan)
    ret[1:] = log_cl[1:] - log_cl[:-1]
    btc_r = ret[:, btc_i]

    # Rolling 28d sample covariance / variance for BTC beta (pandas ddof=1)
    beta = np.full((T, N), np.nan)
    vol = np.full((T, N), np.nan)
    liq = np.full((T, N), np.nan)
    fund7 = np.full((T, N), np.nan)
    avail = np.zeros((T, N), dtype=bool)
    pos_q = np.where(qvol_eff > 0, qvol_eff, np.nan)
    log_q = np.where(pos_q > 0, np.log(pos_q), np.nan)
    f_obs = np.where(np.isfinite(cl), funding, np.nan)

    for t in range(T):
        if t >= 6:
            q7 = pos_q[t - 6:t + 1]
            cnt7 = np.isfinite(q7).sum(axis=0)
            avail[t] = np.isfinite(cl[t]) & (cnt7 >= 6)
            avail[t, btc_i] = False
            if members is not None:
                avail[t] &= members
            f_win = f_obs[t - 6:t + 1]
            f_ok = np.isfinite(f_win).all(axis=0)
            fund7[t, f_ok] = -f_win[:, f_ok].mean(axis=0)
        if t >= 20:
            r21 = ret[t - 20:t + 1]
            r_ok = np.isfinite(r21).all(axis=0)
            vol[t, r_ok] = r21[:, r_ok].std(axis=0, ddof=1)
            q21 = log_q[t - 20:t + 1]
            q_ok = np.isfinite(q21).all(axis=0)
            liq[t, q_ok] = np.median(q21[:, q_ok], axis=0)
        if t >= 27:
            b_win = btc_r[t - 27:t + 1]
            if np.isfinite(b_win).all():
                b_var = float(np.var(b_win, ddof=1))
                if b_var > 0:
                    r28 = ret[t - 27:t + 1]
                    ok28 = np.isfinite(r28).all(axis=0)
                    bm = b_win.mean()
                    rm = r28[:, ok28].mean(axis=0)
                    cov = ((r28[:, ok28] - rm) * (b_win[:, None] - bm)).sum(axis=0) / 27.0
                    beta[t, ok28] = cov / b_var

    # Cross-sectional rank OLS residualization
    y = _indep_rank_pct(np.where(avail, fund7, np.nan))
    x1 = _indep_rank_pct(np.where(avail, vol, np.nan))
    x2 = _indep_rank_pct(np.where(avail, liq, np.nan))
    scores = np.full((T, N), np.nan)
    for t in range(T):
        good = np.isfinite(y[t]) & np.isfinite(x1[t]) & np.isfinite(x2[t])
        if good.sum() >= 6 and np.ptp(y[t, good]) > 0:
            X = np.column_stack([np.ones(good.sum()), x1[t, good], x2[t, good]])
            coef = np.linalg.lstsq(X, y[t, good], rcond=None)[0]
            err = y[t, good] - X @ coef
            if np.ptp(err) > 1e-10:
                scores[t, good] = err

    # Portfolio targets on every 2nd day
    days = np.arange(0, T - 1, 2)
    weights = np.zeros((len(days), N), dtype=float)
    for idx_d, d in enumerate(days):
        valid = np.isfinite(scores[d]) & avail[d] & np.isfinite(beta[d])
        cnt = int(valid.sum())
        if cnt < 6:
            continue
        k = max(cnt // 3, 1)
        order = np.argsort(np.where(valid, scores[d], np.inf), kind="stable")
        rank = np.argsort(order)
        top = valid & (rank >= cnt - k)
        bot = valid & (rank < k)
        sel = top | bot
        raw = top.astype(float) - bot.astype(float)
        b_sel = np.where(sel, beta[d], 0.0)
        b_cent = np.where(sel, b_sel - b_sel.sum() / (2.0 * k), 0.0)
        var = float((b_cent ** 2).sum())
        slope = float((raw * b_cent).sum()) / max(var, 1e-12)
        w = raw - slope * b_cent
        gross = float(np.abs(w).sum())
        if gross > 1e-10:
            weights[idx_d] = w / gross
    return days, weights, avail


def audit_item4_independent_train() -> dict:
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    k4_json_path = require_within_trading_data(root / "K4_train_20261206.json")
    k4_json = json.loads(k4_json_path.read_text())
    pins = k4_json["sources_sha256"]

    # Verify all pinned TRAIN inputs and strict <= 2023-11-06 date boundary
    for rel, expected_sha in pins.items():
        p = require_within_trading_data(root / rel)
        actual_sha = sha256(p.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f"SHA mismatch on {rel}")

    d1_meta = json.loads((root / "d1_panel_20261206.json").read_text())
    c1_meta = json.loads((root / "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.meta.json").read_text())
    assert d1_meta["last_price_date"] == "2023-10-31"
    assert c1_meta["last_open_ms"] <= int(pd.Timestamp("2023-11-06T00:00:00Z").value // 10**6)

    d1_npz = root / "d1_daily_panels_20261206.npz"
    c1_npz = root / "cache/c1_oos/c1_panel_um_e9f138698db9a4b5.npz"
    n = 1095  # 2020-11-01..2023-10-31
    with np.load(d1_npz, allow_pickle=False) as d, np.load(c1_npz, allow_pickle=False) as c:
        idx_ms = d["um_index_ms"]
        dates = pd.to_datetime(idx_ms, unit="ms", utc=True)
        assert dates[-2].strftime("%Y-%m-%d") == "2023-10-31"
        assert dates[-1].strftime("%Y-%m-%d") == "2023-11-01"
        symbols = tuple(d["um_symbols"]) + tuple(c1_meta["symbols"])
        opens = np.concatenate((d["um_opens"][:n], c["opens"][:n]), axis=-1)
        closes = np.concatenate((d["um_closes"][:n], c["closes"][:n]), axis=-1)
        qvol = np.concatenate((d["um_qvol_eff"][:n], c["qvol_eff"][:n]), axis=-1)
        funding = np.concatenate((d["um_funding"][:n], c["funding"][:n]), axis=-1)
        settlements = np.concatenate((d["um_settlements"][:n], c["settlements"][:n]), axis=-1)
        tradable = np.concatenate((d["um_tradable"][:n], c["tradable"][:n]), axis=-1)
        mark_opens = np.concatenate((d["um_mark_opens"][:n], c["mark_opens"][:n]), axis=-1)
        mark_closes = np.concatenate((d["um_mark_closes"][:n], c["mark_closes"][:n]), axis=-1)
        delist_days = tuple(None if i < 0 else int(i) for i in d["um_delist_day"]) + (None,) * len(c1_meta["symbols"])

    final_px = np.where(tradable[-1], closes[-1], mark_closes[-1])
    opens_f = np.vstack((opens, final_px))
    closes_f = np.vstack((closes, final_px))
    mark_opens_f = pd.DataFrame(np.vstack((mark_opens, final_px))).ffill().to_numpy()
    mark_closes_f = pd.DataFrame(np.vstack((mark_closes, final_px))).ffill().to_numpy()
    settlements_f = np.concatenate((settlements, np.zeros_like(settlements[:1])))
    tradable_f = np.vstack((tradable, np.zeros((1, len(symbols)), dtype=bool)))
    tradable_f &= np.isfinite(opens_f) & (opens_f > 0)

    days, w_base, _ = _indep_signals_and_weights(closes_f, qvol, funding, symbols)
    zero_sett = np.zeros_like(settlements_f)

    sim_base = _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_base)
    top3_idx = sorted(range(len(symbols)), key=lambda j: sim_base["by_symbol_pnl"][j], reverse=True)[:3]
    top3_syms = [symbols[j] for j in top3_idx]
    keep_mask = np.array([s not in top3_syms for s in symbols], dtype=bool)
    _, w_top3, _ = _indep_signals_and_weights(closes_f, qvol, funding, symbols, members=keep_mask)

    indep_runs = {
        "base": sim_base,
        "2x": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_base, fee=0.0012),
        "3x": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_base, fee=0.0018),
        "delay": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_base, lag=2),
        "short_slip": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_base, short_extra=0.002),
        "no_carry": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, zero_sett, delist_days, days, w_base),
        "top3_removed": _indep_simulate(opens_f, mark_opens_f, mark_closes_f, tradable_f, settlements_f, delist_days, days, w_top3),
    }

    ref = k4_json["rows"]["funding-2d"]
    diffs = {}
    for k, r in indep_runs.items():
        diffs[k] = {
            "indep_net": r["net"],
            "k4_net": ref["replayed"][k]["net"],
            "abs_diff_net": abs(r["net"] - ref["replayed"][k]["net"]),
            "indep_sharpe": r["sharpe"],
            "k4_sharpe": ref["replayed"][k]["sharpe"],
            "abs_diff_sharpe": abs(r["sharpe"] - ref["replayed"][k]["sharpe"]),
        }
    attrib_diff = {
        k: {
            "indep": sim_base[k],
            "k4": ref["attribution"][k],
            "abs_diff": abs(sim_base[k] - ref["attribution"][k]),
        }
        for k in ("direction", "carry", "cost")
    }

    # Also cross-check holdout engine (K3_eval.simulate) vs TRAIN engine (CR3_account / indep)
    # on the EXACT SAME TRAIN panel (2020-11-01..2023-10-31)!
    # Notice: K3_eval uses 3-day no-trade retirement + terminal close on last day, whereas TRAIN used
    # ex-post delist_day + extra pseudo-day 1095 for terminal fee. Let's measure the exact divergence!
    train_panel_k3 = SimpleNamespace(
        dates=dates[:-1].tz_localize(None),
        symbols=symbols,
        opens=opens,
        closes=closes,
        qvol_eff=qvol,
        funding=funding,
        at_open=settlements[:, 0, :],
        intraday=settlements[:, 1:, :].sum(axis=1),
        open_ok=tradable_f[:-1],
        close_ok=np.isfinite(closes) & (closes > 0),
        spot_open=np.ones(n),
        spot_close=np.ones(n),
    )
    retired_tr = k3_eval.retirement(train_panel_k3.qvol_eff)
    sc_tr, beta_tr, elig_tr = k4_eval.signals(train_panel_k3, retired_tr)
    w_k4_tr = k4_eval.targets(sc_tr[:, days], beta_tr[days], elig_tr[days]).transpose(1, 0, 2)
    with patch.object(k3_eval, "START", date(2020, 11, 1)):
        k3_sim_base = k3_eval.simulate(train_panel_k3, retired_tr, days, w_k4_tr)
        k3_sim_short = k3_eval.simulate(train_panel_k3, retired_tr, days, w_k4_tr, extra=0.002)
    k3_base_stats = k3_eval.measure(k3_eval.daily_ret(k3_sim_base.nav[:, 0]))
    k3_short_stats = k3_eval.measure(k3_eval.daily_ret(k3_sim_short.nav[:, 0]))

    # Also test equal_weight on the real TRAIN panel with K3_eval.simulate!
    ew_tr = k4_eval.benchmark_weights(elig_tr[days])
    with patch.object(k3_eval, "START", date(2020, 11, 1)):
        k3_sim_ew = k3_eval.simulate(train_panel_k3, retired_tr, days, ew_tr)
    k3_ew_stats = k3_eval.measure(k3_eval.daily_ret(k3_sim_ew.nav[:, 0]))

    return {
        "train_dates": [dates[0].strftime("%Y-%m-%d"), dates[-2].strftime("%Y-%m-%d")],
        "n_symbols": len(symbols),
        "top3_symbols": top3_syms,
        "scenario_diffs": diffs,
        "max_scenario_abs_diff": max(max(v["abs_diff_net"], v["abs_diff_sharpe"]) for v in diffs.values()),
        "attribution_diffs": attrib_diff,
        "max_attribution_abs_diff": max(v["abs_diff"] for v in attrib_diff.values()),
        "k3_holdout_engine_on_real_train_panel": {
            "k4_01_base_net": k3_base_stats["net"],
            "k4_01_base_sharpe": k3_base_stats["sharpe"],
            "k4_01_base_unresolved": bool(k3_sim_base.unresolved[0]),
            "k4_01_base_forced_exits": int(k3_sim_base.exits[:, 0].sum()),
            "k4_01_base_bad": bool(k3_sim_base.bad[0]),
            "k4_01_short_net": k3_short_stats["net"],
            "k4_01_short_unresolved": bool(k3_sim_short.unresolved[0]),
            "equal_weight_net": k3_ew_stats["net"],
            "equal_weight_sharpe": k3_ew_stats["sharpe"],
            "equal_weight_unresolved": bool(k3_sim_ew.unresolved[0]),
            "equal_weight_bad": bool(k3_sim_ew.bad[0]),
            "equal_weight_forced_exits": int(k3_sim_ew.exits[:, 0].sum()),
            "retired_contracts_count": int(retired_tr[-1].sum()),
            "retired_contracts": [symbols[j] for j in np.flatnonzero(retired_tr[-1])],
        },
    }


# ---------------------------------------------------------------------------
# Item (5): Mutation testing of K4_test.py against ACTUAL holdout code!
# ---------------------------------------------------------------------------

def _run_k4_test_suite(sandbox: Path) -> dict:
    """Run K4_test suite redirecting mkdtemp into sandbox so trading_data stays clean."""
    orig_mkdtemp = tempfile.mkdtemp

    def safe_mkdtemp(*args, **kwargs):
        kwargs["dir"] = sandbox
        return orig_mkdtemp(*args, **kwargs)

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(k4_test)
    res = unittest.TestResult()
    with patch.object(tempfile, "mkdtemp", side_effect=safe_mkdtemp):
        suite.run(res)
    return {
        "run": res.testsRun,
        "failures": [str(t[0]) for t in res.failures],
        "errors": [str(t[0]) for t in res.errors],
        "passed_all": res.wasSuccessful(),
    }


def audit_item5_mutations(sandbox: Path) -> dict:
    baseline = _run_k4_test_suite(sandbox)
    mutations = {}

    # M1: Remove 1-bar lag in ACTUAL holdout simulator (K3_eval.simulate lag=1 -> lag=0)
    orig_sim = k3_eval.simulate

    def m_no_lag(panel, retired, days, weights, fee=k3_eval.FEE, lag=1, extra=0, haircut=0):
        return orig_sim(panel, retired, days, weights, fee=fee, lag=0, extra=extra, haircut=haircut)

    with patch.object(k4_eval, "simulate", side_effect=m_no_lag), \
         patch.object(k3_eval, "simulate", side_effect=m_no_lag):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_remove_1bar_lag"] = {"caught": not r["passed_all"], "failed": r["failures"] + r["errors"]}

    # M2: Flip direction in ACTUAL holdout targets (K4_eval.targets returns -portfolio)
    orig_tgt = k4_eval.targets

    def m_flip_dir(score, beta, eligible):
        return -orig_tgt(score, beta, eligible)

    with patch.object(k4_eval, "targets", side_effect=m_flip_dir):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_flip_direction"] = {"caught": not r["passed_all"], "failed": r["failures"] + r["errors"]}

    # M3: Flip funding sign in ACTUAL holdout simulator
    def m_flip_funding(panel, retired, days, weights, fee=k3_eval.FEE, lag=1, extra=0, haircut=0):
        flipped = SimpleNamespace(**(vars(panel) | {"at_open": -panel.at_open, "intraday": -panel.intraday}))
        return orig_sim(flipped, retired, days, weights, fee=fee, lag=lag, extra=extra, haircut=haircut)

    with patch.object(k4_eval, "simulate", side_effect=m_flip_funding), \
         patch.object(k3_eval, "simulate", side_effect=m_flip_funding):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_flip_funding_sign"] = {"caught": not r["passed_all"], "failed": r["failures"] + r["errors"]}

    # M4: Zero trading fees in ACTUAL holdout simulator
    def m_zero_fee(panel, retired, days, weights, fee=k3_eval.FEE, lag=1, extra=0, haircut=0):
        return orig_sim(panel, retired, days, weights, fee=0.0, lag=lag, extra=0.0, haircut=haircut)

    with patch.object(k4_eval, "simulate", side_effect=m_zero_fee), \
         patch.object(k3_eval, "simulate", side_effect=m_zero_fee):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_zero_fees"] = {"caught": not r["passed_all"], "failed": r["failures"] + r["errors"]}

    # M5: Disable retirement haircut inside evaluate() ONLY (haircut=0 in scenario dict)
    orig_eval = k4_eval.evaluate

    def m_zero_haircut_in_eval(panel):
        def no_hc_sim(p, retired, days, weights, fee=k3_eval.FEE, lag=1, extra=0, haircut=0):
            return orig_sim(p, retired, days, weights, fee=fee, lag=lag, extra=extra, haircut=0.0)
        with patch.object(k4_eval, "simulate", side_effect=no_hc_sim):
            return orig_eval(panel)

    with patch.object(k4_eval, "evaluate", side_effect=m_zero_haircut_in_eval):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_disable_retirement_haircut_in_evaluate"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    # M6: Weaken yearly 70% concentration gate to 99%
    orig_yearly = k3_eval.yearly

    def m_loose_yearly(ret, dates):
        out = orig_yearly(ret, dates)
        out["pass"] = True
        return out

    with patch.object(k4_eval, "yearly", side_effect=m_loose_yearly):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_disable_70pct_yearly_gate"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    # M7: Disable circular shift & random null gates (always return p=0.001)
    orig_null_p = k3_eval.null_p

    def m_fake_null_p(sample, actual):
        return {"net": 0.001, "sharpe": 0.001}

    with patch.object(k4_eval, "null_p", side_effect=m_fake_null_p):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_fake_null_p_always_pass"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    # M8: Introduce 1-day lookahead into BTC trend inside regime_evidence (drop .shift() on trend)
    def m_leaky_regime(panel, eligible, ret):
        btc = list(panel.symbols).index("BTCUSDT")
        close = pd.Series(panel.closes[:, btc])
        trend = close.pct_change(30, fill_method=None)  # LOOKAHEAD: no .shift()!
        funding = pd.DataFrame(panel.funding).where(eligible).mean(axis=1).rolling(7).mean()
        cutoff = funding.expanding(min_periods=60).median().shift()
        funding_states = {"high": funding.gt(cutoff), "low": funding.le(cutoff)}
        trend_states = {"up": trend.gt(.10), "down": trend.lt(-.10), "flat": trend.abs().le(.10)}
        stats = {}
        for state, trend_mask in trend_states.items():
            for label, funding_mask in funding_states.items():
                sample = ret[(trend_mask & funding_mask.shift(fill_value=False)).to_numpy()[-len(ret):]]
                stats[f"{state}_{label}"] = {
                    "days": len(sample), "mean_net_bp": float(sample.mean() * 1e4) if len(sample) else None,
                    **(k3_eval.measure(sample) if len(sample) else {"net": None, "sharpe": None}),
                }
        def test(keys, predicate):
            if min(stats[k]["days"] for k in keys) < 30:
                return "insufficient"
            return "consistent" if predicate(*(stats[k]["mean_net_bp"] for k in keys)) else "miss"
        checks = {name: test((name,), lambda x: x > 0) for name in ("up_high", "up_low", "flat_high", "flat_low")}
        checks["down_low_near_zero"] = test(("down_low",), lambda x: abs(x) <= 5)
        for state in ("up", "flat"):
            checks[f"{state}_high_over_low"] = test((f"{state}_high", f"{state}_low"), lambda h, l: h > l)
        return {"states": stats, "predictions": checks,
                "unclassified_days": len(ret) - sum(state["days"] for state in stats.values()),
                "strength": "consistent" if all(x == "consistent" for x in checks.values()) else "weak"}

    with patch.object(k4_eval, "regime_evidence", side_effect=m_leaky_regime):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_regime_trend_lookahead"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    # M9: Break K3_eval.bootstrap (always return 0.0001)
    with patch.object(k4_eval, "bootstrap", return_value=0.0001):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_fake_bootstrap_p"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    # M10: Break K4_eval.signals retired exclusion (pass retired AFTER factors like K3 instead of before)
    def m_k3_style_signals(panel, retired, members=True):
        scores, beta, eligible = k3_eval.signals(panel, retired, members)
        return scores[:1], beta, eligible

    with patch.object(k4_eval, "signals", side_effect=m_k3_style_signals):
        r = _run_k4_test_suite(sandbox)
        mutations["holdout_retired_not_excluded_before_ranks"] = {
            "caught": not r["passed_all"], "failed": r["failures"] + r["errors"],
        }

    caught_n = sum(1 for v in mutations.values() if v["caught"])
    return {
        "k4_test_baseline": baseline,
        "holdout_mutations_tested": len(mutations),
        "holdout_mutations_caught": caught_n,
        "holdout_mutations_missed": len(mutations) - caught_n,
        "details": mutations,
    }


def main():
    root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
    cache_dir = require_within_trading_data(root / "cache")
    cache_dir.mkdir(parents=True, exist_ok=True)
    sandbox = Path(tempfile.mkdtemp(prefix="rv4_sandbox_", dir=cache_dir))
    try:
        report = {
            "status": "AUDIT_ONLY_NOT_G",
            "cells_counted_in_denominator": 0,
            "holdout_real_bytes_read": 0,
            "item1_boundaries": audit_item1_boundaries(sandbox),
            "item2_tampering": audit_item2_tampering(sandbox),
            "item3_delisting_lookahead": audit_item3_delisting_and_lookahead(),
            "item4_independent_train": audit_item4_independent_train(),
            "item5_mutations": audit_item5_mutations(sandbox),
        }
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)

    out_path = require_within_trading_data(root / AUDIT_OUT)
    if out_path.exists():
        out_path.unlink()
    with os.fdopen(create_exclusive_data_file(Path(AUDIT_OUT)), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(report, indent=2))
    print(f"\nSAVED: {out_path} SHA256={sha256(out_path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
