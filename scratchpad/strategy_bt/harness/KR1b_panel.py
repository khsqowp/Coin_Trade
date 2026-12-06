"""Bounded Korean daily panel and close-time factor definitions."""
from dataclasses import dataclass

from KR1_audit import CUTOFF, INPUT, load_prices, np, pd, pq, require_within_trading_data

THRESHOLDS = ("limit", "25pct", "40pct")
FACTORS = (
    "reversal_1", "reversal_5", "reversal_10", "momentum_20", "momentum_63",
    "skip5_momentum_63", "low_vol_20", "low_vol_63", "low_downside_20",
    "high_close_63", "low_overnight_vol_20", "intraday_trend_20",
    "overnight_reversal_5", "volume_surge_5_20", "low_illiq_20",
)


@dataclass
class Panel:
    dates: pd.DatetimeIndex
    codes: pd.Index
    open: np.ndarray
    close: np.ndarray
    previous: np.ndarray
    value: np.ndarray
    valid: np.ndarray
    terminal: np.ndarray
    distressed: np.ndarray
    kospi: pd.Series
    audit: dict


def listing():
    path = require_within_trading_data(INPUT / "listing_krx_delisted.parquet")
    frame = pq.read_table(path, columns=["Symbol", "DelistingDate", "Reason", "ToSymbol"],
                          filters=[("DelistingDate", "<=", str(CUTOFF.date())),
                                   ("DelistingDate", ">=", "1996-01-30")]).to_pandas()
    frame.DelistingDate = pd.to_datetime(frame.DelistingDate)
    if frame.DelistingDate.isna().any() or (frame.DelistingDate > CUTOFF).any():
        raise ValueError("Invalid delisting date")
    reason = frame.Reason.fillna("").astype(str)
    successor = pd.to_numeric(frame.ToSymbol, errors="coerce").gt(0)
    merger = reason.str.contains("합병|완전자회사화")
    distress = reason.str.contains("부도|잠식|회생|회사정리|화의|감사의견|의견거절|영업활동정지|파산|상장주식수 미달|시가총액 미달")
    voluntary = reason.str.contains("상장폐지\\s*신청|^신청에 의한 상장폐지|자진|만료|중도 환수|등록.{0,5}취소.{0,3}신청")
    frame["category"] = np.select([merger, distress, voluntary, successor],
                                  ["merger", "distressed_or_unknown", "voluntary", "successor_only"],
                                  default="distressed_or_unknown")
    return frame


def load():
    current, removed = [load_prices("daily_stocks_" + label, ["code", "date", "open", "close", "volume"])
                        for label in ("current", "delisted")]
    prices = pd.concat([current, removed], ignore_index=True)
    if prices.duplicated(["date", "code"]).any():
        raise ValueError("Overlapping security/date")
    traded = prices.open.gt(0) & prices.volume.gt(0) & prices.close.gt(0)
    last_trade = prices.loc[traded].groupby("code").date.max()
    prices = prices[prices.date.isin(prices.loc[traded, "date"].unique())]
    dates = pd.DatetimeIndex(sorted(prices.date.unique()))
    codes = pd.Index(sorted(prices.code.unique()))
    markets = load_prices("daily_indices", ["code", "date", "open", "close"])
    kospi = markets[markets.code.eq("KS11")].set_index("date").close.reindex(dates)
    matrix = prices.set_index(["date", "code"])
    opens, close, volume = [matrix[field].unstack().reindex(index=dates, columns=codes)
                            .to_numpy(dtype=np.float32) for field in ("open", "close", "volume")]
    valid = (opens > 0) & (close > 0) & (volume > 0)
    previous = pd.DataFrame(np.where(valid, close, np.nan)).ffill().shift().to_numpy()
    events = listing()
    linked = events.Symbol.map(last_trade)
    # Use the reported effective date. A later observation under the same code
    # does not license an earlier sale or clear the event.
    terminal = np.zeros(valid.shape, bool)
    distressed = np.zeros(valid.shape, bool)
    for row in events.itertuples():
        day = dates.searchsorted(row.DelistingDate)
        col = codes.get_indexer([row.Symbol])[0]
        if day < len(dates) and col >= 0:
            terminal[day, col] = True
            distressed[day, col] |= row.category == "distressed_or_unknown"
    audit = dict(rows=len(prices), codes=len(codes), removed_codes=removed.code.nunique(),
                 delisting_records=len(events), linked_open=int(linked.notna().sum()),
                 missing_open=int(linked.isna().sum()), observed_after_effective=int((linked > events.DelistingDate).sum()),
                 delisting_categories=events.category.value_counts().to_dict(),
                 early_current_codes=current.loc[current.date.lt("2010"), "code"].nunique(),
                 early_removed_codes=removed.loc[removed.date.lt("2010"), "code"].nunique())
    return Panel(dates, codes, opens, close, previous, (opens + close) * .5 * volume,
                 valid, terminal, distressed, kospi, audit)


def marks(panel, threshold):
    limit = (np.where(panel.dates < "2015-06-15", .15, .30)[:, None]
             if threshold == "limit" else (.25 if threshold == "25pct" else .40))
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = panel.open / panel.previous
        close_ratio = panel.close / panel.previous
        session = panel.close / panel.open
    unusual_open = panel.valid & (np.abs(gap - 1) > limit + 1e-6)
    unusual_close = panel.valid & (np.abs(close_ratio - 1) > limit + 1e-6)
    event = unusual_open | unusual_close
    overnight = np.where(panel.valid & np.isfinite(gap) & ~unusual_open, gap, 1)
    intraday = np.where(unusual_close & ~unusual_open, 1 / overnight,
                        np.where(panel.valid & ~event, session, 1))
    eligible = (panel.valid & ~event & ~panel.terminal
                & (panel.close >= 1000) & (panel.value >= 100_000_000))
    buy = panel.valid & ~unusual_open & ~panel.terminal
    return overnight.astype("f"), intraday.astype("f"), buy, eligible, event


def factor_values(panel, over, intra, event, signals):
    # Rolling history is only indexed at completed signal closes.
    with np.errstate(divide="ignore", invalid="ignore"):
        log = pd.DataFrame(np.where(panel.valid & ~event & np.isfinite(panel.previous),
                                    np.log(over * intra), np.nan))
        overnight = pd.DataFrame(np.where(panel.valid & ~event, np.log(over), np.nan))
        intraday = pd.DataFrame(np.where(panel.valid & ~event, np.log(intra), np.nan))
        value = pd.DataFrame(np.where(panel.valid & ~event, panel.value, np.nan))
    def roll(frame, n, method):
        return getattr(frame.rolling(n, min_periods=max(1, int(n * .8))), method)()
    def sampled(frame):
        return frame.to_numpy()[signals].astype("f")
    for n in (1, 5, 10):
        yield f"reversal_{n}", sampled(-roll(log, n, "sum"))
    for n in (20, 63):
        yield f"momentum_{n}", sampled(roll(log, n, "sum"))
    yield "skip5_momentum_63", sampled(roll(log, 58, "sum").shift(5))
    for n in (20, 63):
        yield f"low_vol_{n}", sampled(-roll(log, n, "std"))
    yield "low_downside_20", sampled(-roll(log.clip(upper=0).pow(2), 20, "mean"))
    # Relative high on an event-neutralized price path.
    adjusted = log.fillna(0).cumsum()
    yield "high_close_63", sampled(adjusted - roll(adjusted, 63, "max"))
    yield "low_overnight_vol_20", sampled(-roll(overnight, 20, "std"))
    yield "intraday_trend_20", sampled(roll(intraday, 20, "sum"))
    yield "overnight_reversal_5", sampled(-roll(overnight, 5, "sum"))
    yield "volume_surge_5_20", sampled(roll(value, 5, "mean") / roll(value, 20, "mean"))
    yield "low_illiq_20", sampled(-roll(log.abs() / (value / 100_000_000), 20, "mean"))
