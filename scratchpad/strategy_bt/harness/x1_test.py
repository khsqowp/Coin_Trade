"""Self-tests for the X1 early-period panel: alignment, causality and frozen-module parity."""
from __future__ import annotations

import copy
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "orderblock_loop")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ba2_loaders import compute_pit_liquidity_mask
import CR2_factors
import k3_pilot
import x1_panel as X
from k3_exec import Views

SRC = X.load_source()
PANEL, FIELDS = X.k3_objects(SRC)


class AlignmentTest(unittest.TestCase):
    def test_calendar_is_contiguous_and_adjacent_to_main_start(self):
        days = SRC.dates
        self.assertEqual(str(days[0].date()), "2019-12-31")
        self.assertEqual(str(days[-1].date()), "2020-10-31")
        steps = np.diff(days.tz_localize(None).values.astype("datetime64[D]"))
        self.assertTrue((steps == np.timedelta64(1, "D")).all())
        main_start = pd.Timestamp(k3_pilot.WINDOWS["coin"][0], tz="UTC")
        self.assertEqual(days[-1] + pd.Timedelta(days=1), main_start)  # no gap and no overlap with main TRAIN

    def test_shapes_and_finite_settlements(self):
        t1, n = SRC.opens.shape
        self.assertEqual(SRC.closes.shape, (t1, n))
        self.assertEqual(SRC.highs.shape[0], t1 - 1)
        self.assertEqual(PANEL.settlements.shape, (t1, 3, n))
        self.assertTrue(np.isfinite(PANEL.settlements).all())

    def test_funding_midnight_slot_matches_source_events(self):
        events = SRC.funding_events
        midnight = events[(events.scheduled_ms % X.DAY_MS == 0) & events.settlement_per_unit.notna()]
        sample = midnight.sample(40, random_state=20261207)
        col = {s: j for j, s in enumerate(SRC.symbols)}
        for row in sample.itertuples(index=False):
            d = (row.scheduled_ms - SRC.index_ms[0]) // X.DAY_MS
            if 0 <= d < len(SRC.dates) - 1:
                self.assertAlmostEqual(SRC.settlements[d, 0, col[row.symbol]], row.settlement_per_unit, places=12)

    def test_stored_eligibility_is_reproduced_from_inputs(self):
        t = SRC.closes.shape[0] - 1
        redo = compute_pit_liquidity_mask(SRC.qvol_eff, SRC.closes[:-1], SRC.tradable[:-1])
        self.assertTrue(np.array_equal(redo, SRC.eligible[:t]))


class CausalityTest(unittest.TestCase):
    def test_k3_view_uses_only_completed_rows(self):
        day = 120
        base = Views(PANEL, FIELDS).at(day, ("close", "high", "low"))
        poisoned = {k: np.where(np.arange(len(v))[:, None] > day, 1e9, v) if np.ndim(v) == 2 else v
                    for k, v in FIELDS.items()}
        view = Views(PANEL, poisoned).at(day, ("close", "high", "low"))
        for name in ("close", "high", "low"):
            np.testing.assert_array_equal(np.asarray(base.history(name), dtype=float),
                                          np.asarray(view.history(name), dtype=float))

    def test_cr2_factor_scores_and_beta_are_causal(self):
        blank = pd.DataFrame(np.full(SRC.closes[:-1].shape, np.nan), columns=SRC.symbols)
        cr = X.cr3_objects(SRC, PANEL)
        scores, beta, _ = CR2_factors.factors(cr.panel, blank, blank, blank, members=True)
        t = 150
        future = copy.copy(SRC)
        future.closes = SRC.closes.copy()
        future.closes[t + 2:] *= 3.0
        future.funding = SRC.funding.copy()
        future.funding[t + 1:] = 0.5
        future.qvol_eff = SRC.qvol_eff.copy()
        future.qvol_eff[t + 1:] *= 7.0
        future.highs = SRC.highs.copy()
        future.highs[t + 1:] *= 2.0
        cr_mod = X.cr3_objects(future, PANEL)
        scores2, beta2, _ = CR2_factors.factors(cr_mod.panel, blank, blank, blank, members=True)
        self.assertTrue(np.allclose(scores["funding"][:t + 1], scores2["funding"][:t + 1], equal_nan=True))
        self.assertTrue(np.allclose(beta[:t + 1], beta2[:t + 1], equal_nan=True))

    def test_regime_label_is_causal_and_warmup_is_63_rows(self):
        gross = X.btc_gross(SRC)
        labels = X.regime_labels(gross)
        cut = 200
        bumped = gross.copy()
        bumped.iloc[cut:] *= 0.2
        relabel = X.regime_labels(bumped)
        self.assertTrue((labels.iloc[:cut] == relabel.iloc[:cut]).all())
        self.assertEqual(int((labels == "warmup").sum()), 63)
        self.assertNotEqual(labels.loc["2020-03-12"], "warmup")


if __name__ == "__main__":
    unittest.main(verbosity=2)
