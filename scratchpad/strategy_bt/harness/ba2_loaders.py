"""BA2 universe loaders (survivor_only & with_delisted) and strictly causal PIT liquidity filter.

Imports frozen harness modules read-only (never edits hx_coin, hx_us, lane_t_us_etf, CR2_panel, c1_universe).
Enforces fail-closed TRADING_DATA_DIR and TRAIN cutoff checks:
  - Coin TRAIN <= 2023-11-06 (D1+C1 aligned panel ends at 2023-10-31 close / 2023-11-01 liquidation)
  - US ETF TRAIN <= 2018-10-26
  - KR TRAIN cutoff reference <= 2018-10-26 (verified in REPORT_KR1_20261206.md)
  - Sealed data >= 2026-06-01: strictly forbidden (0 bytes read).
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
AWS_SPRINT = HERE.parent / "aws_sprint"
ORDERBLOCK = HERE.parent / "orderblock_loop"
for _p in (str(ORDERBLOCK), str(AWS_SPRINT), str(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from research_paths import require_trading_data_dir, require_within_trading_data
import c1_universe as C1  # read-only import
import CR2_panel  # read-only import
import hx_us  # read-only import

INTERFACE_VERSION = "ba_interface/v1"
COIN_TRAIN_CUTOFF = "2023-11-06"
COIN_PANEL_LAST_CLOSE = "2023-10-31"
US_TRAIN_CUTOFF = "2018-10-26"
KR_TRAIN_CUTOFF = "2018-10-26"
SEALED_START = "2026-06-01"

COIN_TRAIN_CUTOFF_TS = pd.Timestamp(COIN_TRAIN_CUTOFF, tz="UTC")
US_TRAIN_CUTOFF_TS = pd.Timestamp(US_TRAIN_CUTOFF)
SEALED_START_UTC = pd.Timestamp(SEALED_START, tz="UTC")
SEALED_START_NAIVE = pd.Timestamp(SEALED_START)

VALID_COIN_MODES = ("survivor_only", "with_delisted")
VALID_US_MODES = ("survivor_only",)


def trading_data_root() -> Path:
    """Fail-closed validation of TRADING_DATA_DIR."""
    return require_trading_data_dir(os.environ.get("TRADING_DATA_DIR"))


def assert_train_dates_coin(dates: pd.DatetimeIndex) -> None:
    """Reject any coin timestamp beyond TRAIN cutoff or into sealed region."""
    if len(dates) == 0:
        raise ValueError("Empty coin date index")
    dmax = pd.Timestamp(dates.max())
    if dmax.tzinfo is None:
        dmax = dmax.tz_localize("UTC")
    if dmax >= SEALED_START_UTC:
        raise ValueError(f"Sealed data access blocked: max date {dmax} >= {SEALED_START}")
    if dmax > COIN_TRAIN_CUTOFF_TS:
        raise ValueError(f"Coin holdout access blocked: max date {dmax} > {COIN_TRAIN_CUTOFF}")


def assert_train_dates_us(dates: pd.DatetimeIndex) -> None:
    """Reject any US timestamp beyond TRAIN cutoff or into sealed region."""
    if len(dates) == 0:
        raise ValueError("Empty US date index")
    dmax = pd.Timestamp(dates.max())
    if dmax.tzinfo is not None:
        dmax = dmax.tz_convert("UTC").tz_localize(None)
    if dmax >= SEALED_START_NAIVE:
        raise ValueError(f"Sealed data access blocked: max date {dmax} >= {SEALED_START}")
    if dmax > US_TRAIN_CUTOFF_TS:
        raise ValueError(f"US holdout access blocked: max date {dmax} > {US_TRAIN_CUTOFF}")


def compute_pit_liquidity_mask(
    qvol_eff: np.ndarray,
    closes: np.ndarray,
    tradable_complete: np.ndarray,
    *,
    min_qvol_usd: float = 1_000_000.0,
    window: int = 21,
    min_obs_7d: int = 6,
) -> np.ndarray:
    """Strictly causal point-in-time (PIT) liquidity and tradability mask.

    For each day d and symbol i, eligible[d, i] depends ONLY on rows <= d:
      1. tradable_complete[d, i] is True, closes[d, i] > 0, qvol_eff[d, i] > 0
      2. Count of positive-volume tradable observations in [d-6 .. d] >= min_obs_7d
      3. Rolling median of positive qvol_eff in [d-window+1 .. d] >= min_qvol_usd
         (when min_qvol_usd > 0; if min_qvol_usd == 0, any positive qvol passes)
    """
    qvol = np.asarray(qvol_eff, dtype=float)
    cl = np.asarray(closes, dtype=float)
    tr = np.asarray(tradable_complete, dtype=bool)
    if qvol.shape != cl.shape or qvol.shape != tr.shape or qvol.ndim != 2:
        raise ValueError(f"Mismatched shapes: qvol={qvol.shape}, cl={cl.shape}, tr={tr.shape}")
    if min_qvol_usd < 0 or window < 1 or min_obs_7d < 1:
        raise ValueError("Invalid PIT liquidity filter parameters")

    active_now = tr & np.isfinite(cl) & (cl > 0.0) & np.isfinite(qvol) & (qvol > 0.0)
    q_clean = pd.DataFrame(np.where(active_now, qvol, np.nan))
    obs_7d = q_clean.rolling(7, min_periods=1).count().to_numpy(dtype=float)
    ok_obs = obs_7d >= float(min_obs_7d)
    if min_qvol_usd <= 0.0:
        return active_now & ok_obs
    med_liq = q_clean.rolling(window, min_periods=min(min_obs_7d, window)).median().to_numpy(dtype=float)
    ok_liq = np.isfinite(med_liq) & (med_liq >= float(min_qvol_usd))
    return active_now & ok_obs & ok_liq


@dataclass(frozen=True)
class CoinUniversePanel:
    """Unified crypto UM panel supporting both survivor_only and with_delisted modes."""
    mode: str                                 # "survivor_only" | "with_delisted"
    symbols: tuple[str, ...]
    index_ms: np.ndarray                      # (T+1,) int64
    dates: pd.DatetimeIndex                   # (T+1,) UTC; last row is liquidation open
    opens: np.ndarray                         # (T+1, N)
    highs: np.ndarray                         # (T, N)
    lows: np.ndarray                          # (T, N)
    closes: np.ndarray                        # (T+1, N)
    volume: np.ndarray                        # (T, N)
    qvol_eff: np.ndarray                      # (T, N)
    settlements: np.ndarray                   # (T+1, 3, N)
    funding: np.ndarray                       # (T, N)
    tradable: np.ndarray                      # (T+1, N) bool
    mark_opens: np.ndarray                    # (T+1, N)
    mark_closes: np.ndarray                   # (T+1, N)
    delist_day: tuple[int | None, ...]        # length N
    is_delisted_symbol: tuple[bool, ...]      # length N
    spot_closes: np.ndarray                   # (T, N) float64, NaN where unavailable
    eligible: np.ndarray                      # (T, N) bool (strictly causal PIT mask)
    btc_idx: int
    min_qvol_usd: float
    provenance: dict[str, Any]

    @property
    def n_complete(self) -> int:
        return int(self.highs.shape[0])

    @property
    def n_symbols(self) -> int:
        return len(self.symbols)

    @property
    def scope_label(self) -> str:
        return "TRAIN_ONLY_NOT_G"

    @property
    def g_eligible(self) -> bool:
        return False

    def copy(self) -> "CoinUniversePanel":
        return CoinUniversePanel(
            mode=self.mode,
            symbols=self.symbols,
            index_ms=self.index_ms.copy(),
            dates=self.dates.copy(),
            opens=self.opens.copy(),
            highs=self.highs.copy(),
            lows=self.lows.copy(),
            closes=self.closes.copy(),
            volume=self.volume.copy(),
            qvol_eff=self.qvol_eff.copy(),
            settlements=self.settlements.copy(),
            funding=self.funding.copy(),
            tradable=self.tradable.copy(),
            mark_opens=self.mark_opens.copy(),
            mark_closes=self.mark_closes.copy(),
            delist_day=self.delist_day,
            is_delisted_symbol=self.is_delisted_symbol,
            spot_closes=self.spot_closes.copy(),
            eligible=self.eligible.copy(),
            btc_idx=self.btc_idx,
            min_qvol_usd=self.min_qvol_usd,
            provenance=dict(self.provenance),
        )


@dataclass(frozen=True)
class UsEtfUniversePanel:
    """Approved 11-ETF US panel (TRAIN <= 2018-10-26, read-only wrap of hx_us.load_panel)."""
    mode: str                                 # "survivor_only"
    symbols: tuple[str, ...]
    dates: pd.DatetimeIndex                   # (T,)
    adj_opens: pd.DataFrame                   # (T, N)
    adj_closes: pd.DataFrame                  # (T, N)
    raw_opens: pd.DataFrame                   # (T, N)
    raw_closes: pd.DataFrame                  # (T, N)
    delisted_panel_available: bool
    provenance: dict[str, Any]

    @property
    def n_complete(self) -> int:
        return int(len(self.adj_closes))

    @property
    def n_symbols(self) -> int:
        return len(self.symbols)

    @property
    def scope_label(self) -> str:
        return "TRAIN_ONLY_NOT_G"

    @property
    def g_eligible(self) -> bool:
        return False

    def copy(self) -> "UsEtfUniversePanel":
        return UsEtfUniversePanel(
            mode=self.mode,
            symbols=self.symbols,
            dates=self.dates.copy(),
            adj_opens=self.adj_opens.copy(),
            adj_closes=self.adj_closes.copy(),
            raw_opens=self.raw_opens.copy(),
            raw_closes=self.raw_closes.copy(),
            delisted_panel_available=self.delisted_panel_available,
            provenance=dict(self.provenance),
        )


def _load_extended_spot_closes(
    um_symbols: tuple[str, ...],
    um_index_ms: np.ndarray,
    d1_spot_df: pd.DataFrame,
) -> tuple[np.ndarray, dict[str, str]]:
    """Align D1 spot (64 syms) + C1 OOS spot (25 syms) strictly <= 2023-10-31 onto UM grid."""
    n_complete = len(um_index_ms) - 1
    spot_df = d1_spot_df.copy()
    spot_df.index = um_index_ms[:-1]
    extra_sources: dict[str, str] = {}

    cohort_spot = C1.discover_binance_universes()["all_spot"]
    extra_spot = tuple(s for s in cohort_spot if s not in C1.USED_SPOT_SYMBOLS)
    tag = C1._cache_key("spot", extra_spot, False)
    c1_spot_npz = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_spot_{tag}.npz")
    c1_spot_meta = require_within_trading_data(C1.c1_cache_dir() / f"c1_panel_spot_{tag}.meta.json")
    if c1_spot_npz.is_file() and c1_spot_meta.is_file():
        meta = json.loads(c1_spot_meta.read_text(encoding="utf-8"))
        if meta.get("symbols") == list(extra_spot) and meta.get("last_open_ms") == C1.LAST_OPEN:
            with np.load(c1_spot_npz, allow_pickle=False) as cspot:
                sp_cl = cspot["closes"][:-1]
                sp_tr = cspot["tradable"][:-1]
                n_sp_total = int(cspot["closes"].shape[0])
                day_ms = 86_400_000
                sp_idx = int(C1.LAST_OPEN) - np.arange(n_sp_total - 1, -1, -1, dtype=np.int64) * day_ms
                offset = int(np.searchsorted(sp_idx, um_index_ms[0]))
                if offset + n_complete <= len(sp_idx) - 1 and np.array_equal(
                    sp_idx[offset : offset + n_complete], um_index_ms[:-1]
                ):
                    for col_i, sym in enumerate(extra_spot):
                        if sym in um_symbols and (sym not in spot_df.columns or spot_df[sym].isna().all()):
                            vals = np.where(
                                sp_tr[offset : offset + n_complete, col_i],
                                sp_cl[offset : offset + n_complete, col_i],
                                np.nan,
                            )
                            spot_df[sym] = vals
            root = trading_data_root()
            extra_sources[str(c1_spot_npz.relative_to(root))] = sha256(c1_spot_npz.read_bytes()).hexdigest()

    aligned = spot_df.reindex(columns=um_symbols).to_numpy(dtype=float)
    aligned = np.where(np.isfinite(aligned) & (aligned > 0.0), aligned, np.nan)
    return aligned, extra_sources


def _verify_delisted_manifest(root: Path, d1_meta_path: Path) -> dict[str, Any]:
    """Verify trading_data/external/crypto/binance_delisted/MANIFEST.csv matches D1 metadata."""
    delist_manifest = require_within_trading_data(
        root / "external/crypto/binance_delisted/MANIFEST.csv"
    )
    if not delist_manifest.is_file():
        raise FileNotFoundError(f"Missing Binance delisted manifest: {delist_manifest}")
    actual_sha = sha256(delist_manifest.read_bytes()).hexdigest()
    meta = json.loads(d1_meta_path.read_text(encoding="utf-8"))
    expected_sha = meta.get("manifest_sha256")
    if actual_sha != expected_sha:
        raise ValueError(
            f"binance_delisted/MANIFEST.csv SHA mismatch: {actual_sha[:12]} != {str(expected_sha)[:12]}"
        )
    if meta.get("last_price_date") != COIN_PANEL_LAST_CLOSE or meta.get("archive_month_max") != "2023-10":
        raise ValueError("Unexpected D1 archive month / last_price_date")
    return {
        "binance_delisted_manifest": str(delist_manifest.relative_to(root)),
        "binance_delisted_manifest_sha256": actual_sha,
        "verified_archives": int(meta.get("verified_archives", 0)),
        "last_price_date": meta["last_price_date"],
    }


def load_coin_universe(
    mode: str = "with_delisted",
    *,
    min_qvol_usd: float = 1_000_000.0,
    liq_window: int = 21,
    min_obs_7d: int = 6,
) -> CoinUniversePanel:
    """Load TRAIN-only Binance UM coin universe in survivor_only or with_delisted mode.

    Both modes share the exact same UTC calendar (2020-11-01..2023-10-31 complete days +
    2023-11-01 liquidation row), enabling exact apples-to-apples paired survivorship comparison.
    """
    if mode not in VALID_COIN_MODES:
        raise ValueError(f"Unsupported coin universe mode: {mode!r} (expected {VALID_COIN_MODES})")
    root = trading_data_root()
    d1_meta_path = require_within_trading_data(root / "d1_panel_20261206.json")
    manifest_info = _verify_delisted_manifest(root, d1_meta_path)

    dynamic, spot_df, _btc_open, sources = CR2_panel.load_panel()
    panel = dynamic.panel
    assert_train_dates_coin(panel.dates)

    delisted_set = set(dynamic.injected)
    all_symbols = tuple(panel.symbols)
    spot_full, spot_sources = _load_extended_spot_closes(all_symbols, panel.index_ms, spot_df)
    sources.update(spot_sources)

    if mode == "survivor_only":
        keep_idx = np.array([i for i, s in enumerate(all_symbols) if s not in delisted_set], dtype=int)
    else:
        keep_idx = np.arange(len(all_symbols), dtype=int)

    symbols = tuple(all_symbols[i] for i in keep_idx)
    if "BTCUSDT" not in symbols:
        raise ValueError("BTCUSDT missing from coin universe")
    btc_idx = symbols.index("BTCUSDT")

    opens = panel.opens[:, keep_idx].copy()
    highs = panel.highs[:, keep_idx].copy()
    lows = panel.lows[:, keep_idx].copy()
    closes = panel.closes[:, keep_idx].copy()
    volume = panel.volume[:, keep_idx].copy()
    qvol_eff = panel.qvol_eff[:, keep_idx].copy()
    settlements = panel.settlements[:, :, keep_idx].copy()
    funding = panel.funding[:, keep_idx].copy()
    tradable = dynamic.tradable[:, keep_idx].copy()
    mark_opens = dynamic.mark_opens[:, keep_idx].copy()
    mark_closes = dynamic.mark_closes[:, keep_idx].copy()
    delist_day = tuple(dynamic.delist_day[i] for i in keep_idx)
    is_delisted_symbol = tuple(symbols[k] in delisted_set for k in range(len(symbols)))
    spot_closes = spot_full[:, keep_idx].copy()

    eligible = compute_pit_liquidity_mask(
        qvol_eff=qvol_eff,
        closes=closes[:-1],
        tradable_complete=tradable[:-1],
        min_qvol_usd=min_qvol_usd,
        window=liq_window,
        min_obs_7d=min_obs_7d,
    )

    provenance = {
        "interface_version": INTERFACE_VERSION,
        "mode": mode,
        "train_cutoff": COIN_TRAIN_CUTOFF,
        "panel_start": str(panel.dates[0].date()),
        "panel_last_complete_close": str(panel.dates[-2].date()),
        "panel_liquidation_open": str(panel.dates[-1].date()),
        "n_symbols": len(symbols),
        "n_survivor_symbols": sum(not x for x in is_delisted_symbol),
        "n_delisted_symbols": sum(is_delisted_symbol),
        "n_spot_basis_covered": int(np.isfinite(spot_closes).any(axis=0).sum()),
        "min_qvol_usd": float(min_qvol_usd),
        "liq_window": int(liq_window),
        "min_obs_7d": int(min_obs_7d),
        "delisted_manifest": manifest_info,
        "sources_sha256": sources,
    }
    return CoinUniversePanel(
        mode=mode,
        symbols=symbols,
        index_ms=panel.index_ms.copy(),
        dates=panel.dates.copy(),
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=delist_day,
        is_delisted_symbol=is_delisted_symbol,
        spot_closes=spot_closes,
        eligible=eligible,
        btc_idx=btc_idx,
        min_qvol_usd=float(min_qvol_usd),
        provenance=provenance,
    )


def load_us_etf_universe(mode: str = "survivor_only") -> UsEtfUniversePanel:
    """Load approved 11-ETF US TRAIN panel (<= 2018-10-26) via frozen hx_us.load_panel."""
    if mode not in VALID_US_MODES:
        raise ValueError(f"Unsupported US ETF mode: {mode!r} (expected {VALID_US_MODES})")
    _ = trading_data_root()
    raw_o, raw_c, adj_o, adj_c, qa = hx_us.load_panel()
    assert_train_dates_us(adj_c.index)
    assert_train_dates_us(adj_o.index)
    symbols = tuple(str(c) for c in adj_c.columns)
    provenance = {
        "interface_version": INTERFACE_VERSION,
        "mode": mode,
        "train_cutoff": US_TRAIN_CUTOFF,
        "kr_train_cutoff_ref": KR_TRAIN_CUTOFF,
        "panel_start": str(adj_c.index[0].date()),
        "panel_end": str(adj_c.index[-1].date()),
        "n_sessions": int(len(adj_c)),
        "n_symbols": len(symbols),
        "delisted_panel_available": False,
        "note": "No local US delisted ETF panel; labeled TRAIN_ONLY_NOT_G.",
        "qa": qa,
    }
    return UsEtfUniversePanel(
        mode=mode,
        symbols=symbols,
        dates=adj_c.index.copy(),
        adj_opens=adj_o.copy(),
        adj_closes=adj_c.copy(),
        raw_opens=raw_o.copy(),
        raw_closes=raw_c.copy(),
        delisted_panel_available=False,
        provenance=provenance,
    )


def slice_coin_panel_prefix(panel: CoinUniversePanel, end_day_inclusive: int) -> CoinUniversePanel:
    """Truncate a CoinUniversePanel to complete days [0 .. end_day_inclusive] with recomputed PIT mask.

    Used by automated prefix-truncation causality tests to verify that no plugin or filter
    depends on any information after end_day_inclusive.
    """
    m = int(end_day_inclusive) + 1
    if m < 1 or m > panel.n_complete:
        raise ValueError(f"Invalid end_day_inclusive={end_day_inclusive} for n_complete={panel.n_complete}")
    opens = np.vstack([panel.opens[:m], panel.closes[m - 1 : m]])
    closes = np.vstack([panel.closes[:m], panel.closes[m - 1 : m]])
    mark_opens = np.vstack([panel.mark_opens[:m], panel.mark_closes[m - 1 : m]])
    mark_closes = np.vstack([panel.mark_closes[:m], panel.mark_closes[m - 1 : m]])
    tradable = np.vstack([panel.tradable[:m], np.zeros((1, panel.n_symbols), dtype=bool)])
    settlements = np.concatenate([panel.settlements[:m], np.zeros((1, 3, panel.n_symbols), dtype=float)])
    delist_day = tuple(d if (d is not None and d < m) else None for d in panel.delist_day)
    liq_win = int(panel.provenance.get("liq_window", 21))
    min_obs_7d = int(panel.provenance.get("min_obs_7d", 6))
    eligible = compute_pit_liquidity_mask(
        qvol_eff=panel.qvol_eff[:m],
        closes=panel.closes[:m],
        tradable_complete=panel.tradable[:m],
        min_qvol_usd=panel.min_qvol_usd,
        window=liq_win,
        min_obs_7d=min_obs_7d,
    )
    return CoinUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        index_ms=panel.index_ms[: m + 1].copy(),
        dates=panel.dates[: m + 1].copy(),
        opens=opens,
        highs=panel.highs[:m].copy(),
        lows=panel.lows[:m].copy(),
        closes=closes,
        volume=panel.volume[:m].copy(),
        qvol_eff=panel.qvol_eff[:m].copy(),
        settlements=settlements,
        funding=panel.funding[:m].copy(),
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=delist_day,
        is_delisted_symbol=panel.is_delisted_symbol,
        spot_closes=panel.spot_closes[:m].copy(),
        eligible=eligible,
        btc_idx=panel.btc_idx,
        min_qvol_usd=panel.min_qvol_usd,
        provenance=dict(panel.provenance),
    )


def slice_us_panel_prefix(panel: UsEtfUniversePanel, end_day_inclusive: int) -> UsEtfUniversePanel:
    """Truncate a UsEtfUniversePanel to sessions [0 .. end_day_inclusive] for causality testing."""
    m = int(end_day_inclusive) + 1
    if m < 1 or m > panel.n_complete:
        raise ValueError(f"Invalid end_day_inclusive={end_day_inclusive} for n_complete={panel.n_complete}")
    return UsEtfUniversePanel(
        mode=panel.mode,
        symbols=panel.symbols,
        dates=panel.dates[:m].copy(),
        adj_opens=panel.adj_opens.iloc[:m].copy(),
        adj_closes=panel.adj_closes.iloc[:m].copy(),
        raw_opens=panel.raw_opens.iloc[:m].copy(),
        raw_closes=panel.raw_closes.iloc[:m].copy(),
        delisted_panel_available=panel.delisted_panel_available,
        provenance=dict(panel.provenance),
    )


def make_synthetic_coin_panel(
    *,
    n_days: int = 180,
    n_survivors: int = 10,
    n_delisted: int = 3,
    seed: int = 20261207,
    mode: str = "with_delisted",
    min_qvol_usd: float = 1_000_000.0,
) -> CoinUniversePanel:
    """Deterministic synthetic CoinUniversePanel with realistic delisting collapses for tests."""
    if mode not in VALID_COIN_MODES:
        raise ValueError(f"Invalid mode: {mode}")
    rng = np.random.default_rng(seed)
    n_tot = n_survivors + (n_delisted if mode == "with_delisted" else 0)
    surv_names = ["BTCUSDT"] + [f"SURV{i:02d}USDT" for i in range(1, n_survivors)]
    delist_names = [f"DELIST{i:02d}USDT" for i in range(n_delisted)] if mode == "with_delisted" else []
    symbols = tuple(surv_names + delist_names)

    dates = pd.date_range("2021-01-01", periods=n_days + 1, freq="D", tz="UTC")
    index_ms = (dates.astype("int64") // 10**6).to_numpy()
    rets = rng.normal(0.0005, 0.03, size=(n_days + 1, n_tot))
    opens = 100.0 * np.exp(np.cumsum(rets, axis=0))
    closes = opens * np.exp(rng.normal(0.0, 0.015, size=(n_days + 1, n_tot)))
    closes[-1] = opens[-1]
    highs = np.maximum(opens[:-1], closes[:-1]) * (1.0 + rng.uniform(0.002, 0.03, size=(n_days, n_tot)))
    lows = np.minimum(opens[:-1], closes[:-1]) * (1.0 - rng.uniform(0.002, 0.03, size=(n_days, n_tot)))
    qvol_eff = rng.uniform(2_000_000.0, 50_000_000.0, size=(n_days, n_tot))
    volume = qvol_eff / closes[:-1]
    funding = rng.normal(0.0003, 0.0006, size=(n_days, n_tot))
    settlements = np.zeros((n_days + 1, 3, n_tot), dtype=float)
    settlements[:-1, :, :] = (funding / 3.0)[:, None, :] * closes[:-1, None, :]
    spot_closes = closes[:-1] * np.exp(rng.normal(0.0, 0.003, size=(n_days, n_tot)))
    tradable = np.ones((n_days + 1, n_tot), dtype=bool)
    tradable[-1, :] = False

    delist_day_list: list[int | None] = [None] * n_tot
    is_delisted_list = [False] * n_tot
    if mode == "with_delisted":
        for j in range(n_delisted):
            col = n_survivors + j
            is_delisted_list[col] = True
            dd = min(n_days - 10, max(50, int(n_days * (0.45 + 0.15 * j))))
            delist_day_list[col] = dd
            # Simulate severe collapse over the 5 days leading into delisting
            for k in range(max(1, dd - 4), dd + 1):
                opens[k, col] = closes[k - 1, col] * 0.72
                closes[k, col] = opens[k, col] * 0.65
                highs[k, col] = max(opens[k, col], closes[k, col]) * 1.02
                lows[k, col] = min(opens[k, col], closes[k, col]) * 0.95
                spot_closes[k, col] = closes[k, col] * 1.01
            tradable[dd + 1 :, col] = False
            opens[dd + 1 :, col] = np.nan
            closes[dd + 1 :, col] = np.nan
            highs[dd + 1 :, col] = np.nan
            lows[dd + 1 :, col] = np.nan
            qvol_eff[dd + 1 :, col] = np.nan
            volume[dd + 1 :, col] = np.nan
            funding[dd + 1 :, col] = 0.0
            settlements[dd + 1 :, :, col] = 0.0
            spot_closes[dd + 1 :, col] = np.nan

    mark_opens = pd.DataFrame(opens).ffill().to_numpy(dtype=float)
    mark_closes = pd.DataFrame(closes).ffill().to_numpy(dtype=float)
    eligible = compute_pit_liquidity_mask(
        qvol_eff=qvol_eff,
        closes=closes[:-1],
        tradable_complete=tradable[:-1],
        min_qvol_usd=min_qvol_usd,
        window=21,
        min_obs_7d=6,
    )
    return CoinUniversePanel(
        mode=mode,
        symbols=symbols,
        index_ms=index_ms,
        dates=dates,
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        volume=volume,
        qvol_eff=qvol_eff,
        settlements=settlements,
        funding=funding,
        tradable=tradable,
        mark_opens=mark_opens,
        mark_closes=mark_closes,
        delist_day=tuple(delist_day_list),
        is_delisted_symbol=tuple(is_delisted_list),
        spot_closes=spot_closes,
        eligible=eligible,
        btc_idx=0,
        min_qvol_usd=float(min_qvol_usd),
        provenance={"synthetic": True, "mode": mode, "seed": seed, "liq_window": 21, "min_obs_7d": 6},
    )
