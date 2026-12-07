"""FX10 synthetic regressions for SA10."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import struct
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
import pytest

import ba1_batch
import ba1_panel
from ba2_adapters import ba2_coin_panel_to_ba1_panel, ba2_coin_panel_to_ba3_arrays
from ba2_eval import simulate_coin_weights
from ba2_loaders import require_comment_free_npz
from ba2_smoke_run import apply_batch_post_processing
import ba3_run
import ba4_registry
from ba4_signals import ranked_weights
from ba4_test import synthetic_us
from research_paths import require_within_trading_data
from sa10_audit import _make_consistent_coin_panel


def test_forged_footer_rejected_before_zipfile():
    archive = BytesIO()
    np.savez(archive, closes=np.ones((3, 16000)), index_ms=np.arange(3))
    require_comment_free_npz(archive)
    with ZipFile(archive, "a") as zf:
        price = zf.getinfo("closes.npy")
        name_len, extra_len = struct.unpack_from("<HH", archive.getvalue(), price.header_offset + 26)
        payload_start = price.header_offset + 30 + name_len + extra_len
        payload_end = payload_start + price.compress_size
        forged_offset = payload_start + 128
        zf.comment = b"PAD" + struct.pack(
            "<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 16384, forged_offset, 0)

    class TracedArchive(BytesIO):
        def read(self, n=-1):
            start = self.tell()
            data = super().read(n)
            assert min(self.tell(), payload_end) <= max(start, payload_start), "read synthetic price payload"
            return data

    def reject_without_payload_read():
        with pytest.raises(ValueError):
            require_comment_free_npz(TracedArchive(archive.getvalue()))

    reject_without_payload_read()
    archive.seek(-22, 2)
    footer_offset = archive.tell()
    archive.write(struct.pack(
        "<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, footer_offset - forged_offset, forged_offset, 0))
    reject_without_payload_read()
    archive.seek(-22, 2)
    archive.write(struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 2, 2, 0xffffffff, forged_offset, 0))
    reject_without_payload_read()


def trial(k, draws=1000, mode="with_delisted", warning=False, **extra):
    return dict(market="coin", status="OK", universe_mode=mode, metrics={},
                null_stats=dict(n_shifts=draws, n_unique_sampled_shifts=draws,
                                n_unique_possible_shifts=draws, null_skipped=False,
                                null_resolution_warning=warning, min_achievable_p=1/(draws+1),
                                emp_p_net=k/(draws+1), emp_p_sharpe=k/(draws+1)), **extra)


@pytest.mark.parametrize("kind", ["survivor", "short", "failed", "uncounted"])
def test_ineligible_ba2_rows_do_not_relax_holm(kind):
    target = trial(40)
    if kind == "survivor":
        other = trial(1, mode="survivor_only")
    elif kind == "short":
        other = trial(1, draws=50, warning=True)
    elif kind == "failed":
        other = trial(1)
        other["status"] = "FAILED"
    else:
        other = trial(1, counts_in_denominator=False)
    rows = [target, other]
    if kind == "uncounted":
        rows.append(trial(1001))
    assert apply_batch_post_processing(rows) == 2
    assert target["post_processing"]["holm_p_net"] == pytest.approx(80/1001)
    assert not target["post_processing"]["null_pass"]


def test_off_grid_null():
    row = trial(1)
    row["null_stats"]["emp_p_net"] = .0012
    with pytest.raises(ValueError):
        apply_batch_post_processing([row])


def test_ba1_survivors_and_unresolved_do_not_relax_holm():
    modes = ["survivor_only", "with_delisted"]
    config = dict(market="crypto", universe_modes=modes, survivorship_gap=.05,
                  scenarios=[{}], prior_trials=14)
    cells = [dict(mode=mode, cost=1, delay=0, pair_id="pair", contract={"universe_mode": mode})
             for mode in modes * 2]
    metrics = dict(net=.2, excess=.1, time=[.1, .1], symbols=[.1, .1],
                   concentration=[.5], dsr={})
    rows = [dict(status="ok", metrics=dict(metrics, null_exceed=k, null_resolution_warning=warn))
            for k, warn in ((0, False), (2, False), (0, False), (0, True))]
    output = require_within_trading_data(Path("cache"))
    with patch.object(ba1_batch, "grid_size", return_value=4), patch.object(
            ba1_batch, "chunks", return_value=[(0, list(enumerate(cells)))]), patch.object(
            ba1_batch, "read_chunk", return_value=rows):
        result = ba1_batch.aggregate(config, output, 1, "synthetic")
    assert result["cells_counted_in_denominator"] == 4
    assert result["correction_denominator"] == 18
    assert result["cells"][1]["holm"] == pytest.approx(54/1001)
    assert not result["cells"][1]["gates"]["holm"]


def test_ba3_held_delisting_uses_close():
    source = _make_consistent_coin_panel()
    j = next(i for i, date in enumerate(source.delist_day) if date is not None)
    dd = source.delist_day[j]
    source.settlements[dd + 1, 0, j] = .4
    data = ba2_coin_panel_to_ba3_arrays(source)
    assert data["retire"][dd + 1, j]
    assert data["opens"][dd + 1, j] == source.closes[dd, j]
    assert data["settlements"][dd + 1, 0, j] == 0
    source.settlements[dd + 1, 0, j] = 0
    data = ba2_coin_panel_to_ba3_arrays(source)
    panel = ba3_run.Panel("coin", **dict(data, symbols=tuple(data["symbols"]))).validate()
    tape = np.full_like(panel.opens, np.nan)
    tape[dd - 2] = 0
    tape[dd - 2, j] = 1
    nav, _ = ba3_run.fixed_weights(panel, tape[None, :, :], .0006, 1)
    expected = simulate_coin_weights(source, np.array([dd - 2]), tape[[dd - 2]])["nav"]
    assert nav[0, -1] == pytest.approx(expected[-1], abs=1e-12)


def test_ba1_holds_through_gap_and_uses_terminal_marks():
    source = _make_consistent_coin_panel()
    panel = ba2_coin_panel_to_ba1_panel(source)
    np.testing.assert_array_equal(panel.values["active"][:-1], source.tradable[:-1])
    survivor = np.flatnonzero(~np.asarray(source.is_delisted_symbol))
    np.testing.assert_array_equal(panel.values["open"][-1, survivor], source.mark_opens[-1, survivor])
    holdings = np.flatnonzero(source.tradable[199] & ~source.tradable[200])
    assert len(holdings)
    weights = np.zeros((2, source.n_symbols))
    weights[0, holdings[0]] = .5
    weights[1, survivor[0]] = -.5
    days = np.array([198, 199])
    engine = ba1_panel.Execution(panel, "crypto", .0006, 1, source.symbols)
    nav = engine.run(days, weights)
    expected = simulate_coin_weights(source, days, weights)["nav"]
    np.testing.assert_allclose(nav, expected, atol=1e-12)


def test_snapshot_has_all_signal_fields():
    source = _make_consistent_coin_panel()
    arrays = ba3_run.coin_snapshot_arrays(source)
    for name in ba3_run.COIN_SIGNAL_FIELDS:
        np.testing.assert_array_equal(arrays[name], getattr(source, name))


def test_ba3_slice_keeps_signal_fields_aligned():
    src = _make_consistent_coin_panel()
    arrays = ba2_coin_panel_to_ba3_arrays(src)
    panel = ba3_run.Panel("coin", **dict(arrays, symbols=src.symbols),
                          signal_fields={name: getattr(src, name) for name in ba3_run.COIN_SIGNAL_FIELDS})
    cols = [3, 1, 0]
    sub = panel.slice(10, 100, cols).validate()
    for name, values in sub.signal_fields.items():
        np.testing.assert_array_equal(values, getattr(src, name)[10:99, cols])


@pytest.mark.parametrize("name", ["ba4_coin_vol_breakout", "ba4_us_etf_breadth_trend"])
def test_warmup_at_first_observable_score(name):
    spec = ba4_registry.get_plugin(name)
    window = max(spec.axes["lb"])
    assert spec.warmup == window
    if spec.market == "coin":
        source = _make_consistent_coin_panel()
        trend = np.broadcast_to(np.exp(np.arange(len(source.dates))[:, None] ** 2 / 1e5),
                                source.closes.shape)
        source = replace(source, closes=trend, eligible=np.ones_like(source.eligible),
                         tradable=np.ones_like(source.tradable))
    else:
        source = synthetic_us()
        closes = source.adj_closes.copy()
        closes[:] = np.broadcast_to(np.exp(np.arange(len(closes))[:, None] / 1000), closes.shape)
        source = replace(source, adj_closes=closes)
    weights = spec.weights_fn(source, np.array([window - 1, window]), dict(lb=window, k=1, rebal_step=1))
    risk_columns = [i for i, symbol in enumerate(source.symbols) if symbol != "IEF"]
    assert not weights[0, risk_columns].any()
    assert weights[1, risk_columns].sum() == 1.


LONG_SHORT = [spec for spec in ba4_registry.NEW_PLUGINS if not spec.long_only]


@pytest.mark.parametrize("spec", LONG_SHORT, ids=lambda spec: spec.name)
def test_long_short_direction(spec):
    source = _make_consistent_coin_panel(520)
    # Baseline direction signatures lock long/short orientation for every family.
    from hashlib import sha256

    days = np.arange(spec.warmup, source.n_complete)
    weights = spec.weights_fn(source, days, spec.default_params)
    assert np.any(weights > 0) and np.any(weights < 0)
    assert sha256(np.sign(weights).astype("int8").tobytes()).hexdigest() == DIRECTION[spec.name]

    def inverted(feature, days, params, score, **kwargs):
        return ranked_weights(feature, days, params, lambda f, n: -score(f, n), **kwargs)

    with patch.object(ba4_registry, "ranked_weights", side_effect=inverted):
        flipped = spec.weights_fn(source, days, spec.default_params)
    assert sha256(np.sign(flipped).astype("int8").tobytes()).hexdigest() != DIRECTION[spec.name]


DIRECTION = {
    "ba4_coin_funding_change": "40b733616d673203fba41d2dd4c0de48d9bde86b6fae2a63f933b590dddc5d42",
    "ba4_coin_basis_momentum": "47335abaa38af062f845dc68e41326acb2ade668ee9e7960ff8b1ab92ad5e64c",
    "ba4_coin_gap_fade": "1490bba8f73dccf289572c5373da093019bc2398c8dae47528ddfaeeda8c30be",
    "ba4_coin_liquidity_growth": "95ccd1d0f8770cd83e422c86abb5852806808dba5b920513a7d24c90b9de039d",
    "ba4_coin_beta_defensive": "ac98aff6ae036d80bad8b0913e2e3d79ec369f9acbf007239df80e012f44a32d",
    "ba4_coin_residual_momentum": "55dfacdafce86cf5583ca1df2a63e9b724ff656e500998fc33e557deac204431",
    "ba4_coin_year_high": "1fb215742684a0320706cb6289d9085e34662eef107b94f0b3dbf804d5e8c708",
    "ba4_coin_mean_reversion": "a037986c07cb0a280dde601d7a24dfc412a218f63683c911ff79aab1ce93797d",
    "ba4_coin_funding_dispersion": "df4d193413c496e2c164fc67a86eb73a4b4920fcaedaabe68b34cddfe2a897b1",
    "ba4_coin_amihud_reversal": "12e3aeac260e96c3e0cba537da5e9407f5b162dfde18917f5eb77c7052f2764c",
    "ba4_coin_spot_perp_divergence": "9cbdc47fd59cfcee31ea8c8c0967addd204a9e18f72b2c34465dbce630ae0604",
}
