"""Missing-price sensitivity for a scheduled rebalanced PIT equal-weight book."""
import numpy as np
import pandas as pd

from US2_run import SUFFIX


def terminal_proxy(pit, panel):
    """Suffix month near an observed exit is a proxy for historical ID termination."""
    result = np.zeros(pit.shape, dtype=bool)
    exits = pit.shift(1, fill_value=False) & ~pit
    for j, ticker in enumerate(pit.columns):
        match = SUFFIX.search(ticker)
        if not match:
            continue
        month = pd.Period(match[1][:4] + "-" + match[1][4:], freq="M")
        candidates = np.flatnonzero(exits.iloc[:, j])
        for i in candidates:
            if abs(pit.index[i].to_period("M").ordinal - month.ordinal) <= 1:
                if pd.isna(panel.iat[i, j]):
                    result[i, j] = True
                break
    return result


def cohort_audit(pit, panel, events):
    entries = pit & ~pit.shift(1, fill_value=False)
    priced = panel.notna().to_numpy()
    result = {}
    for name, rows in {"initial_snapshot": np.arange(len(pit)) == 0,
                       "subsequent_entries": np.arange(len(pit)) > 0}.items():
        cohorts = []
        for i, j in zip(*np.nonzero(entries.to_numpy() & rows[:, None])):
            exits = np.flatnonzero(~pit.iloc[i + 1:, j].to_numpy())
            end = i + 1 + exits[0] if exits.size else len(pit)
            cohorts.append((priced[i, j], priced[i:end, j].any(),
                            end < len(pit), end < len(pit) and events[end, j]))
        a = np.asarray(cohorts, dtype=bool).reshape(-1, 4)
        result[name] = dict(episodes=len(a), quoted_at_entry=int(a[:, 0].sum()),
                            any_quote_during_episode=int(a[:, 1].sum()),
                            exited=int(a[:, 2].sum()), terminal_proxy=int(a[:, 3].sum()),
                            terminal_proxy_with_any_quote=int((a[:, 1] & a[:, 3]).sum()))
    return result


def rebalance_signals(days, freq):
    period = days.to_period(freq)
    return np.flatnonzero(period[:-1] != period[1:])


def simulate(pit, quoted, ratios, term, signals, cost, delay=0, quoted_only=False):
    """Mark at the open, remove terminal loss, then rebalance from prior close."""
    fills = {i + 1 + delay: i for i in signals if i + 1 + delay < len(pit)}
    weights = np.zeros(pit.shape[1])
    cash = 1.
    daily = np.zeros(len(pit))
    losses = daily.copy()
    for i in range(1, len(pit)):
        marked = weights * ratios[i]
        losses[i] = marked[term[i]].sum()
        marked[term[i]] = 0
        nav = marked.sum() + cash
        if i in fills:
            selected = pit[fills[i]].copy() & ~term[i]
            if quoted_only:
                selected &= quoted[i]
            target = selected / max(1, selected.sum())
            fee = cost * np.abs(nav * target - marked).sum()
            weights = target * (nav - fee)
            cash = (1 - target.sum()) * (nav - fee)
            nav -= fee
        else:
            weights = marked
        daily[i] = nav - 1
        weights /= nav
        cash /= nav
    return daily, losses


def stats(r):
    wealth = np.r_[1., np.cumprod(1 + r)]
    sd = r.std()
    return dict(net=float(wealth[-1] - 1),
                sharpe=float(np.sqrt(252) * r.mean() / sd) if sd else 0.,
                mdd=float(np.max(1 - wealth / np.maximum.accumulate(wealth))))


def circular_test(r, benchmark, shifts):
    # Relative Sharpe measures timing alignment. Compounded relative wealth is
    # invariant to circular permutation and is therefore excluded from this test.
    actual = stats(r - benchmark)["sharpe"]
    null = np.array([stats(np.roll(r, int(s)) - benchmark)["sharpe"] for s in shifts])
    return dict(draws=len(shifts), distinct_shifts=len(set(shifts)), statistic=actual,
                p=float((1 + (null >= actual).sum()) / (len(null) + 1)))


def cell(pit, quoted, ratios, events, spy, days, freq, group, scenario, shifts):
    signals = rebalance_signals(days, freq)
    term = events if scenario == "terminal_minus_100" else np.zeros_like(events)
    args = (pit, quoted, ratios, term, signals)
    kw = dict(quoted_only=scenario == "quoted_only")
    base, losses = simulate(*args, .001, **kw)
    doubled, _ = simulate(*args, .002, **kw)
    delayed, _ = simulate(*args, .001, delay=1, **kw)
    windows = {"all": np.ones(len(days), bool), "2005_2011": days.year <= 2011,
               "2012_2018": days.year >= 2012, "ex_2008": days.year != 2008,
               "2018": days.year == 2018}
    metrics = {label: {k: stats(r[mask]) for k, r in
                      dict(base=base, cost_2x=doubled, delay_1bar=delayed, spy=spy).items()}
               for label, mask in windows.items()}
    annual = {str(y): stats(base[days.year == y])["net"] for y in sorted(set(days.year))}
    common = {k: stats(r)["net"] for k, r in
              dict(base=base, cost_2x=doubled, delay_1bar=delayed).items()}
    return dict(frequency=freq, group=group, scenario=scenario, metrics=metrics,
                annual_net=annual, null=circular_test(base, spy, shifts),
                terminal_loss_days=int(np.count_nonzero(losses)),
                terminal_loss_sum=float(losses.sum()), all_cost_delay_net=common)


def evaluate(pit, panel, spy, audit):
    if audit["coverage"]["all"]["coverage"] >= .85:
        raise RuntimeError("US2 missing-price branch requires coverage below 85%")
    days = pit.index
    events = terminal_proxy(pit, panel)
    audit["cohorts"] = cohort_audit(pit, panel, events)
    audit["era_coverage"] = {}
    for label, mask in {"2005_2011": days.year <= 2011, "2012_2018": days.year >= 2012}.items():
        den = int(pit.to_numpy()[mask].sum())
        num = int((pit & panel.notna()).to_numpy()[mask].sum())
        audit["era_coverage"][label] = dict(member_days=den, priced_member_days=num,
                                           coverage=num / den)
    mark = panel.ffill()
    ratios = mark.div(mark.shift()).fillna(1.).to_numpy()
    spy_r = spy.pct_change(fill_method=None).fillna(0.).to_numpy()
    quoted = panel.notna().to_numpy()
    rng = np.random.default_rng(20261206)
    perm = rng.permutation(pit.shape[1])
    half = len(perm) // 2
    groups = {"all": np.arange(len(perm)), "half_a": perm[:half], "half_b": perm[half:]}
    shifts = rng.choice(np.arange(1, len(days)), 1000, replace=False)
    rows = []
    for group, ix in groups.items():
        for freq in ("W-FRI", "M"):
            for scenario in ("hold_zero", "terminal_minus_100", "quoted_only"):
                rows.append(cell(pit.to_numpy()[:, ix], quoted[:, ix], ratios[:, ix],
                                 events[:, ix], spy_r, days, freq, group, scenario, shifts))
    matched = {(r["frequency"], r["group"], r["scenario"]): r for r in rows}
    for r in rows:
        ew = matched[r["frequency"], r["group"], "hold_zero"]
        r["gates"] = {
            "two_eras_beat_spy_and_hold_zero_ew": all(
                all(r["metrics"][era]["base"][k] > max(r["metrics"][era]["spy"][k],
                    ew["metrics"][era]["base"][k]) for k in ("net", "sharpe"))
                for era in ("2005_2011", "2012_2018")),
            "cost_delay_beat_spy_and_hold_zero_ew": all(
                r["metrics"]["all"][s]["net"] > max(r["metrics"]["all"]["spy"]["net"],
                    ew["metrics"]["all"][s]["net"]) for s in ("cost_2x", "delay_1bar")),
            "circular_p05": r["null"]["p"] <= .05,
            "circular_bonferroni_this_lane": r["null"]["p"] * len(rows) <= .05,
            "coverage_85": False,
        }
    for r in rows:
        a, b = (matched[r["frequency"], h, r["scenario"]] for h in ("half_a", "half_b"))
        r["gates"]["both_symbol_halves"] = all(
            x["gates"]["two_eras_beat_spy_and_hold_zero_ew"]
            and x["gates"]["cost_delay_beat_spy_and_hold_zero_ew"] for x in (a, b)
        )
    return dict(audit=audit, status="TRAIN_ONLY_NOT_G", cells_counted_in_denominator=len(rows),
                seed=20261206, cells=rows)
