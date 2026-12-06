"""Long-only open execution and cash accounting for KR1b."""
import numpy as np

BUY, SELL = .0020, .0043


def schedule(dates, start, stop, frequency, delay=0):
    period = dates.to_period(frequency)
    turns = 1 + np.flatnonzero(period[1:] != period[:-1])
    turns = turns[(turns >= max(1, start)) & (turns < stop)]
    return turns - 1, turns + delay


def targets(score, eligible, universe, equal=False):
    output = []
    for row, allowed in zip(score, eligible, strict=True):
        ids = np.flatnonzero(allowed & universe & np.isfinite(row))
        n = int(np.ceil(len(ids) * .1))
        if equal:
            output.append(ids)
        elif n:
            output.append(ids[np.argsort(-row[ids], kind="stable")[:n]])
        else:
            output.append(ids)
    return output


def pack(dense):
    rows, cols = np.nonzero(dense)
    counts = np.bincount(rows, minlength=len(dense))
    size = int(counts.max())
    assets = np.zeros((len(dense), size), dtype=np.int32)
    positions = np.zeros((len(dense), size))
    offsets = np.arange(len(rows)) - (np.cumsum(counts) - counts)[rows]
    assets[rows, offsets] = cols
    positions[rows, offsets] = dense[rows, cols]
    return assets, positions


def orders(positions, cash, wanted, fill, count, buy_fee, sell_fee):
    """Leave untradeable holdings in place and net turnover across rebalances."""
    nav = positions.sum(axis=1) + cash
    locked = positions[:, ~fill].sum(axis=1)
    # Unfillable stock allocations stay in cash. Any locked position consumes NAV.
    budget = np.maximum(nav - locked, 0) / np.maximum(count, 1)
    goal = np.where(wanted, budget[:, None], 0.)
    delta = np.where(fill, goal - positions, 0.)
    sold = np.maximum(-delta, 0)
    bought = np.maximum(delta, 0)
    cash = cash + sold.sum(axis=1) * (1 - sell_fee)
    need = bought.sum(axis=1) * (1 + buy_fee)
    fraction = np.minimum(1, np.divide(cash, need, out=np.ones_like(cash), where=need > 0))
    bought *= fraction[:, None]
    cash = np.maximum(cash - bought.sum(axis=1) * (1 + buy_fee), 0)
    return np.maximum(positions - sold + bought, 0), cash


def sparse_orders(assets, pos, desired, cash, fill, allowed, fees):
    """Rebalance only the union of held and desired names across replay paths."""
    n = len(cash)
    width = len(fill)
    row, slot = np.nonzero(pos)
    old = row * width + assets[row, slot]
    request_row, request_slot = np.nonzero(desired >= 0)
    codes = desired[request_row, request_slot]
    active = allowed[codes]
    new = request_row[active] * width + codes[active]
    keys, inverse = np.unique(np.concatenate([old, new]), return_inverse=True)
    paths, securities = np.divmod(keys, width)
    values = np.zeros(len(keys))
    values[inverse[:len(old)]] = pos[row, slot]
    wants = np.zeros(len(keys), bool)
    wants[inverse[len(old):]] = True
    can_fill = fill[securities]
    count = np.bincount(request_row, minlength=n)
    nav = np.bincount(paths, weights=values * can_fill, minlength=n) + cash
    goal = (np.maximum(nav, 0) / np.maximum(count, 1))[paths] * wants
    delta = np.where(can_fill, goal - values, 0)
    sold = np.maximum(-delta, 0)
    bought = np.maximum(delta, 0)
    buy_fee, sell_fee = fees
    cash = cash + np.bincount(paths, weights=sold, minlength=n) * (1 - sell_fee)
    need = np.bincount(paths, weights=bought, minlength=n) * (1 + buy_fee)
    fraction = np.minimum(1, np.divide(cash, need, out=np.ones_like(cash), where=need > 0))
    bought *= fraction[paths]
    cash = np.maximum(cash - np.bincount(paths, weights=bought, minlength=n) * (1 + buy_fee), 0)
    after = values - sold + bought
    traded = (int((bought > 1e-12).sum()), int((sold > 1e-12).sum()), int((~active).sum()))
    keep = after > 0
    counts = np.bincount(paths[keep], minlength=n)
    size = int(counts.max())
    offsets = np.arange(int(keep.sum())) - (np.cumsum(counts) - counts)[paths[keep]]
    packed_codes = np.zeros((n, size), np.int32)
    packed_values = np.zeros((n, size))
    packed_codes[paths[keep], offsets] = securities[keep]
    packed_values[paths[keep], offsets] = after[keep]
    return packed_codes, packed_values, cash, traded


def padded(book):
    result = np.full((len(book), max(map(len, book), default=0)), -1, dtype=np.int32)
    for i, ids in enumerate(book):
        result[i, :len(ids)] = ids
    return result


def simulate(panel, market, start, stop, fill_days, book, shifts, loss=1., cost=1.):
    """Batch replay of circularly shifted signal books under identical execution."""
    over, intra, fill, eligible, _ = market
    lookup = book if isinstance(book, np.ndarray) else padded(book)
    shifts = np.asarray(shifts)
    n = len(shifts)
    audit = dict(terminal_positions=0, stressed_positions=0, gross_terminal_value=0.,
                 buys=0, sells=0, blocked_entry_requests=0)
    if stop <= start:
        raise ValueError("Empty period")
    nassets = len(panel.codes)
    cash = np.ones(n)
    assets = np.empty((n, 0), dtype=np.int32)
    pos = np.empty((n, 0))
    nav = np.ones((stop-start+1, n))
    rows = np.arange(n)[:, None]
    turn = {day: i for i, day in enumerate(fill_days) if start <= day < stop}
    for day in range(start, stop):
        expired = panel.terminal[day, assets]
        if expired.any():
            stressed = panel.distressed[day, assets]
            recovery = np.where(stressed, 1 - loss, 1)
            proceeds = np.where(expired, pos * recovery, 0)
            audit["terminal_positions"] += int(np.count_nonzero(expired & (pos > 0)))
            audit["stressed_positions"] += int(np.count_nonzero(stressed & (pos > 0)))
            audit["gross_terminal_value"] += float(proceeds.sum())
            cash += proceeds.sum(axis=1) * (1 - SELL * cost)
            pos[expired] = 0
        pos *= over[day, assets]
        if day in turn:
            index = turn[day]
            desired_ids = (lookup[index] if lookup.ndim == 3
                           else lookup[(index - shifts) % len(book)])
            allowed = fill[day] & eligible[day - 1]
            if n > 1:
                assets, pos, cash, traded = sparse_orders(assets, pos, desired_ids, cash,
                                                          fill[day], allowed, (BUY * cost, SELL * cost))
                audit["buys"] += traded[0]
                audit["sells"] += traded[1]
                audit["blocked_entry_requests"] += traded[2]
            else:
                wants = np.zeros((n, nassets + 1), bool)
                wants[rows, desired_ids] = True
                wanted = wants[:, :-1]
                audit["blocked_entry_requests"] += int(wanted[:, ~allowed].sum())
                dense = np.zeros((n, nassets))
                np.add.at(dense, (rows, assets), pos)
                after, cash = orders(dense, cash, wanted & allowed, fill[day],
                                     wanted.sum(axis=1), BUY * cost, SELL * cost)
                audit["buys"] += int((after > dense + 1e-12).sum())
                audit["sells"] += int((after < dense - 1e-12).sum())
                assets, pos = pack(after)
        pos *= intra[day, assets]
        nav[day-start+1] = cash + pos.sum(axis=1)
    # Only the last actually tradable close can be used for final mark liquidation.
    nav[-1] -= SELL * cost * np.where(fill[stop-1, assets], pos, 0).sum(axis=1)
    ret = np.divide(nav[1:], nav[:-1], out=np.ones_like(nav[1:]), where=nav[:-1] > 0) - 1
    if not np.isfinite(ret).all() or (ret < -1.00000001).any():
        raise ValueError("Invalid portfolio NAV")
    return ret, audit
