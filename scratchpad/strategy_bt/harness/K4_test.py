"""K4 boundary, mutation and full-calendar tests. No real holdout files."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).absolute().parent))

import K4_runner as runner
import K4_access as access
import K4_eval as ev
from research_paths import require_trading_data_dir
import numpy as np
import pandas as pd

NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)
NAMES = sorted(["BTCUSDT"] + [f"ALT{i:02d}USDT" for i in range(14)])
RFC_PUBLIC = bytes.fromhex("302a300506032b6570032100"
                           "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
RFC_SIGNATURE = bytes.fromhex("92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
                             "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")


def manifest_rows():
    return {"target": access.TARGET, "universe": NAMES, "pit_evidence_sha256": access.digest(b"evidence"),
            "coverage": "BINANCE_UM_USDT_PERPETUAL_ALL_PIT_PLUS_BTC_SPOT",
            "partitions": [{"file": p, "start": start, "end": end, "bytes": 1, "sha256": "1" * 64}
                           for p, start, end in access.periods()]}


def pack(value):
    return json.dumps(value).encode()


def approval(freeze):
    return {"issuer": access.ISSUER, "target": access.TARGET, "freeze_id": access.digest(freeze),
            "start": str(access.START), "end": str(access.END),
            "issued_at": "2026-12-05T00:00:00Z", "expires_at": "2026-12-07T00:00:00Z"}


def panel():
    dates = pd.date_range(access.WARMUP, access.END)
    shape = (len(dates), len(NAMES))
    r = np.random.default_rng(51)
    close = np.exp(np.cumsum(r.normal(0, .025, shape), axis=0)) * 100
    op = close * np.exp(r.normal(0, .008, shape))
    return SimpleNamespace(dates=dates, symbols=NAMES, opens=op, closes=close,
                           qvol_eff=r.uniform(1, 10, shape), funding=r.normal(0, .001, shape),
                           at_open=r.normal(0, .003, shape), intraday=r.normal(0, .003, shape),
                           open_ok=np.ones(shape, bool), close_ok=np.ones(shape, bool),
                           spot_open=op[:, -1], spot_close=close[:, -1])


class AccessTests(unittest.TestCase):
    def test_unenrolled_no_scope(self):
        with patch.object(runner, "scoped_dir") as scoped:
            with self.assertRaises(PermissionError):
                runner.run_holdout()
            scoped.assert_not_called()

    def test_environment_and_path_options(self):
        path = os.environ["TRADING_DATA_DIR"]
        with patch.dict(os.environ, {"TRADING_DATA_DIR": path + "/cache"}):
            with patch.object(runner, "scoped_dir") as scoped:
                with self.assertRaises(RuntimeError):
                    runner.run_holdout()
                scoped.assert_not_called()
        with patch.object(runner.sys, "argv", ["k4", "holdout", "--approval", "another.json"]):
            with self.assertRaises(SystemExit):
                runner.main()

    def test_trust_anchor_verifies_real_ed25519(self):
        import base64
        pem = b"-----BEGIN PUBLIC KEY-----\n" + base64.b64encode(RFC_PUBLIC) + b"\n-----END PUBLIC KEY-----\n"
        with patch.object(access, "OWNER_PUBLIC_KEY_PEM", pem):
            access.verify_signature(b"\x72", RFC_SIGNATURE)
            with self.assertRaises(PermissionError):
                access.verify_signature(b"\x73", RFC_SIGNATURE)

    def test_approval_metadata(self):
        freeze = b"{}"
        claim = approval(freeze)
        access.validate_approval(pack(claim), access.digest(freeze), NOW)
        for name, value in (("issuer", "other"), ("target", "other"), ("freeze_id", "other"),
                            ("start", "2023-11-08"), ("end", "2026-06-01"),
                            ("expires_at", "2026-12-05T12:00:00Z"),
                            ("issued_at", "2026-11-01T12:00:00Z")):
            with self.subTest(name=name), self.assertRaises(PermissionError):
                access.validate_approval(pack(claim | {name: value}), access.digest(freeze), NOW)
        with self.assertRaises(ValueError):
            access.strict_json(b'{"x":1,"x":2}')

    def test_calendar_file_allowlist(self):
        good = manifest_rows()
        access.validate_manifest(pack(good))
        for change in ({"file": "K4_other.npz"}, {"file": "../K4_other.npz"},
                       {"start": "2023-10-15"}, {"end": "2026-06-01"}):
            m = manifest_rows()
            m["partitions"][2].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                access.validate_manifest(pack(m))
        good["partitions"].pop(3)
        with self.assertRaises(ValueError):
            access.validate_manifest(pack(good))

    def test_draft_will_not_freeze(self):
        with self.assertRaisesRegex(ValueError, "not frozen"):
            access.frozen_document(pack(manifest_rows()))

    def test_links_alternative_filename_and_reservation_race(self):
        # Retain the tiny synthetic fixture and the irreversible reservation for audit.
        root = require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))
        fixture = Path(tempfile.mkdtemp(prefix="K4_synthetic_access_", dir=root))
        target = fixture / "K4_other.json"
        target.write_bytes(b"one")
        (fixture / "K4_symlink.json").symlink_to(target.name)
        (fixture / "K4_hardlink.json").hardlink_to(target)
        fd = os.open(fixture, os.O_DIRECTORY)
        try:
            with self.assertRaises(FileNotFoundError):
                access.read_flat(fd, "K4_owner_approval.json", 99)
            with self.assertRaises(OSError):
                access.read_flat(fd, "K4_symlink.json", 99)
            with self.assertRaises(ValueError):
                access.read_flat(fd, "K4_hardlink.json", 99)
            def attempt():
                try:
                    access.create_record(fd, "K4_holdout_consumed.json", {"simulated_abort": True})
                except FileExistsError:
                    return False
                return True
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sorted(pool.map(lambda _: attempt(), range(2))), [False, True])
            self.assertFalse(attempt())
        finally:
            os.close(fd)

    def test_metadata_checked_before_payload_and_reservation(self):
        freeze = pack({"signed": True})
        payload = pack(approval(freeze))
        good = manifest_rows()
        names = {"K4_owner_approval.json": payload, "K4_owner_approval.sig": b"verified separately",
                 "K4_freeze.json": freeze, "K4_panel_manifest.json": pack(good),
                 "K4_panel_pit_evidence.json": b"evidence"}
        with patch.object(access, "OWNER_PUBLIC_KEY_PEM", b"test"), \
             patch.object(access, "verify_signature"), patch.object(access, "datetime") as clock, \
             patch.object(access, "read_flat", side_effect=lambda fd, name, *args: names[name]) as read, \
             patch.object(access, "frozen_document", return_value={"signed": False}) as live, \
             patch.object(access, "create_record") as reserve:
            clock.now.return_value = NOW
            clock.strptime.side_effect = datetime.strptime
            with self.assertRaisesRegex(ValueError, "mismatch"):
                access.authorize_and_reserve(1)
            reserve.assert_not_called()
            self.assertEqual({call.args[1] for call in read.call_args_list}, set(names))
            live.return_value = {"signed": True}
            self.assertEqual(access.authorize_and_reserve(1)[1], access.digest(freeze))
            reserve.assert_called_once()
            self.assertEqual(reserve.call_args.args[2]["cells_counted_in_denominator"], 1)
            good["partitions"][-1]["file"] = "K4_other.npz"
            names["K4_panel_manifest.json"] = pack(good)
            with self.assertRaises(ValueError):
                access.authorize_and_reserve(1)
            reserve.assert_called_once()


class ExecutionTests(unittest.TestCase):
    def test_panel_partition_rejects_calendar_gap(self):
        p = panel()
        _, start, end = next(access.periods())
        count = (pd.Timestamp(end) - pd.Timestamp(start)).days + 1
        values = {k: getattr(p, k)[:count] for k in ev.FIELDS}
        for dates in (p.dates[:count], p.dates[1:count + 1]):
            buffer = BytesIO()
            np.savez(buffer, dates=dates.strftime("%Y-%m-%d").to_numpy(dtype="U10"),
                     symbols=NAMES, **values)
            raw = buffer.getvalue()
            row = {"start": start, "end": end, "sha256": access.digest(raw)}
            if dates[0] == p.dates[0]:
                self.assertEqual(ev.decode(raw, row, NAMES)["opens"].shape[0], count)
            else:
                with self.assertRaisesRegex(ValueError, "UTC date"):
                    ev.decode(raw, row, NAMES)

    def test_pit_retirement_and_adverse_price(self):
        p = panel()
        for field in ("opens", "closes"):
            getattr(p, field)[:] = 100
        p.at_open[:] = p.intraday[:] = 0
        i = p.dates.get_loc(str(access.START))
        p.qvol_eff[i + 1:i + 4, :2] = 0
        p.open_ok[i + 1:i + 5, :2] = False
        weights = np.zeros((1, 2, len(NAMES)))
        weights[0, 0, 0] = 1
        weights[0, 1, 1] = -1
        retired = ev.retirement(p.qvol_eff)
        self.assertFalse(retired[i + 2, 0])
        self.assertTrue(retired[i + 3, 0])
        base = ev.simulate(p, retired, np.array([i - 1]), weights, fee=0)
        stress = ev.simulate(p, retired, np.array([i - 1]), weights, fee=0, haircut=.30)
        np.testing.assert_array_equal(base.exits[:5], 0)
        np.testing.assert_array_equal(base.exits[5], [1, 1])
        np.testing.assert_allclose(stress.nav[5], [.7, .7], atol=1e-14)
        p.open_ok[i + 5:, :2] = False
        stuck = ev.simulate(p, retired, np.array([i - 1]), weights, fee=0)
        self.assertTrue(stuck.unresolved.all())
        np.testing.assert_allclose(stuck.nav[-1], [.7, .7], atol=1e-14)
        np.testing.assert_array_equal(stuck.nav[:5], base.nav[:5])

    def test_future_mutation_keeps_signal_prefix(self):
        p = panel()
        ret = np.zeros((access.END - access.START).days + 1)
        before_regimes = ev.regime_evidence(p, p.qvol_eff > 0, ret)
        p.closes[-1] *= 5
        p.funding[-1] *= -1
        self.assertEqual(before_regimes, ev.regime_evidence(p, p.qvol_eff > 0, ret))
        cutoff = 120
        before = ev.signals(p, ev.retirement(p.qvol_eff))
        p.closes[cutoff:] *= 5
        p.qvol_eff[cutoff:] = 0
        p.funding[cutoff:] *= -1
        after = ev.signals(p, ev.retirement(p.qvol_eff))
        np.testing.assert_allclose(before[0][:, :cutoff], after[0][:, :cutoff], equal_nan=True)
        for a, b in zip(before[1:], after[1:], strict=True):
            np.testing.assert_allclose(a[:cutoff], b[:cutoff], equal_nan=True)

    def test_synthetic_full_evaluation(self):
        p = panel()
        result = ev.evaluate(p)
        self.assertEqual(result["dates"][0], str(access.START))
        self.assertEqual(result["dates"][-1], str(access.END))
        self.assertEqual(len(result["dates"]), (access.END - access.START).days + 1)
        self.assertEqual(result["cells_counted_in_denominator"], 1)
        self.assertEqual(result["shift_paths"], 1000)
        self.assertEqual(result["distinct_shift_offsets"], len(result["dates"]))
        self.assertEqual(set(result["rows"]), set(access.CELLS))
        row = result["rows"]["K4-01"]
        market = row["split_equal_weight"]
        for split in ("time", "symbol"):
            expected = all(ev.beats(a, b) for a, b in
                           zip(row[f"{split}_halves"], market[split], strict=True))
            self.assertEqual(row["gates"][f"{split}_market"], expected)
        attrib = row["attribution"]["base"]
        self.assertAlmostEqual(attrib["direction"] + attrib["carry"] - attrib["cost"],
                               row["scenarios"]["base"]["net"])
        self.assertIn(row["regimes"]["strength"], ("consistent", "weak"))
        json.dumps(result, allow_nan=False)


class TrainRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = runner.load_train()

    def test_reference_path(self):
        rows = runner.train_replay(*self.inputs)
        self.assertEqual(set(rows), {"funding-2d"})
        row = rows["funding-2d"]
        self.assertLessEqual(max(row["max_absolute_errors"].values()), 1e-10)
        attrib = row["attribution"]
        self.assertAlmostEqual(attrib["direction"] + attrib["carry"] - attrib["cost"],
                               row["replayed"]["base"]["net"])

    def test_five_accounting_mutations(self):
        from CR3_account import trace

        def delay(dp, days, w, **kw):
            return trace(dp, days, w, lag=0, **kw)

        def direction(dp, days, w, **kw):
            return trace(dp, days, -w, **kw)

        def funding(dp, days, w, **kw):
            p = replace(dp.panel, settlements=-dp.panel.settlements)
            return trace(replace(dp, panel=p), days, w, **kw)

        def zero_cost(dp, days, w, **kw):
            return trace(dp, days, w, fee=0, **kw)

        def delist_mark(dp, days, w, **kw):
            prices = dp.mark_closes.copy()
            for col, day in enumerate(dp.delist_day):
                if day is not None:
                    prices[day, col] *= 1.05
            return trace(replace(dp, mark_closes=prices), days, w, **kw)

        for mutation in (delay, direction, funding, zero_cost, delist_mark):
            with self.subTest(mutation=mutation.__name__), self.assertRaisesRegex(AssertionError, "regression"):
                runner.train_replay(*self.inputs, accounting=mutation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
