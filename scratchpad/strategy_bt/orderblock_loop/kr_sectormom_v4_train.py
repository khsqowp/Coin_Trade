"""SECTORMOM V4 TRAIN-only monthly execution with segregated cash reservations."""

from dataclasses import dataclass
from math import fsum

from kr_slot_train import BUY_RATE, SELL_RATE, _cutoff_day, _price
from metrics import trade_metrics

SECTORS = ("091160", "091170", "091180", "102960", "102970", "117460", "117680", "117700")
BOND = "114260"
ASSETS = (*SECTORS, BOND)
RETRIES = 5


@dataclass
class Position:
    units: float
    cost: float


class Book:
    def __init__(self):
        self.cash = 1.0
        self.positions = {}
        self.sells = {}
        self.targets = {}
        self.buys = {}
        self.log = []
        self.returns = []
        self.orders = self.failures = 0
        self.bond_attempts = 0
        self.bond_buy_attempts = 0

    def sell(self, day, symbol, price, value=None, *, evaluation=False):
        position = self.positions[symbol]
        gross = position.units * price
        fraction = 1.0 if value is None else min(1.0, value / (gross * (1 - SELL_RATE)))
        amount = gross * fraction
        cost = position.cost * fraction
        self.cash += amount * (1 - SELL_RATE)
        net = amount * (1 - SELL_RATE) / cost - 1
        self.log.append({"day": day.isoformat(), "symbol": symbol, "side": "sell",
                         "notional": amount, "fee": amount * SELL_RATE,
                         "net_return": net, "evaluation": evaluation})
        self.returns.append(net)
        if fraction == 1:
            del self.positions[symbol]
        else:
            position.units *= 1 - fraction
            position.cost *= 1 - fraction

    def buy(self, day, symbol, price, budget):
        budget = min(budget, self.cash)
        if budget <= 1e-12:
            return 0.0
        amount = budget / (1 + BUY_RATE)
        position = self.positions.setdefault(symbol, Position(0.0, 0.0))
        position.units += amount / price
        position.cost += budget
        self.cash -= budget
        self.log.append({"day": day.isoformat(), "symbol": symbol, "side": "buy",
                         "notional": amount, "fee": amount * BUY_RATE})
        return budget

    def mark(self, marks):
        return self.cash + fsum(p.units * marks[s] for s, p in self.positions.items())

    def reset_targets(self, selected, nav, k):
        self.sells = {s: 0 for s in self.positions if s != BOND and s not in selected}
        self.targets = {s: nav / k for s in selected if s not in self.positions}
        self.buys = {s: (0, 0.0) for s in self.targets}
        self.bond_attempts = 0
        self.bond_buy_attempts = 0
        self.orders += len(self.sells) + len(self.buys)

    def execute(self, day, opens):
        for symbol, tries in list(self.sells.items()):
            if opens[symbol] is not None:
                self.sell(day, symbol, opens[symbol])
                del self.sells[symbol]
            elif tries + 1 >= RETRIES:
                self.failures += 1
                del self.sells[symbol]
            else:
                self.sells[symbol] += 1
        self._fund_and_buy(day, opens)

    def _fund_and_buy(self, day, opens):
        # Keep successful partial targets eligible for later delayed-sale proceeds.
        reserved = sum(value for _, value in self.buys.values())
        need = sum(self.targets.values()) - self.cash
        sold_bond = False
        if need > 1e-12 and BOND in self.positions and self.bond_attempts < RETRIES:
            if self.bond_attempts == 0:
                self.orders += 1
            if opens[BOND] is not None:
                self.sell(day, BOND, opens[BOND], need)
                self.bond_attempts = RETRIES
                sold_bond = True
            else:
                self.bond_attempts += 1
                if self.bond_attempts == RETRIES:
                    self.failures += 1
        for symbol, (tries, own) in list(self.buys.items()):
            reserved -= own
            budget = min(self.targets[symbol], max(0.0, self.cash - reserved))
            if opens[symbol] is not None:
                spent = self.buy(day, symbol, opens[symbol], budget)
                self.targets[symbol] -= spent
                if self.targets[symbol] <= 1e-12:
                    del self.targets[symbol]
                    del self.buys[symbol]
                elif self.sells or (BOND in self.positions and self.bond_attempts < RETRIES):
                    self.buys[symbol] = (0, 0.0)
                else:
                    self.failures += 1
                    del self.targets[symbol]
                    del self.buys[symbol]
            elif tries + 1 >= RETRIES:
                self.failures += 1
                del self.targets[symbol]
                del self.buys[symbol]
            else:
                self.buys[symbol] = (tries + 1, budget)
                reserved += budget
        free = self.cash - reserved
        if free > 1e-12 and not sold_bond and self.bond_buy_attempts < RETRIES:
            if not self.bond_buy_attempts:
                self.orders += 1
            if opens[BOND] is None:
                self.bond_buy_attempts += 1
                if self.bond_buy_attempts == RETRIES:
                    self.failures += 1
            else:
                self.buy(day, BOND, opens[BOND], free)
                self.bond_buy_attempts = 0


def _valid_open(current, previous):
    price = _price(current.open) if current else None
    prior = _price(previous.close) if previous else None
    return price if price and prior and .70 <= price / prior <= 1.30 else None


def run_sectormom(panel, sessions, *, end_ms, lookback_months, k):
    cutoff = _cutoff_day(end_ms)
    days = tuple(sessions)
    if (lookback_months not in (3, 6, 12) or k not in (2, 3)
            or not days or tuple(sorted(set(days))) != days or days[-1] > cutoff
            or not set(panel) <= set(days)):
        raise ValueError("invalid fixed SECTORMOM TRAIN setting or calendar")
    book, daily, target = Book(), [], None
    started = False
    for i, day in enumerate(days):
        current = panel.get(day, {})
        prior = panel.get(days[i - 1], {}) if i else {}
        opens = {s: _valid_open(current.get(s), prior.get(s)) for s in ASSETS}
        if target is not None:
            marks = {s: opens[s] or _price(prior[s].close) for s in book.positions}
            book.reset_targets(target, book.mark(marks), k)
            target = None
            started = True
        if started and i < len(days) - 1:
            book.execute(day, opens)
        closes = {s: _price(current[s].close) for s in book.positions}
        if any(value is None for value in closes.values()):
            raise ValueError("ACCT_FAIL")
        if i == len(days) - 1:
            for symbol in list(book.positions):
                book.sell(day, symbol, closes[symbol], evaluation=True)
        daily.append((day, book.mark(closes)))
        lag = 21 * lookback_months
        if i >= lag and i + 1 < len(days) and day.month != days[i + 1].month:
            anchor = panel[days[i - lag]]
            scores = {s: _price(current[s].close) / _price(anchor[s].close) - 1 for s in SECTORS}
            target = [s for s in sorted(SECTORS, key=lambda s: (-scores[s], s))[:k] if scores[s] > 0]
    return {"label": "TRAIN_ONLY_NOT_G", "status": "DATA_BLOCKED" if book.orders and
            book.failures / book.orders > .05 else "REFERENCE_ONLY",
            "daily": tuple(daily), "ledger": tuple(book.log),
            "metrics": trade_metrics(book.returns), "failures": book.failures,
            "orders": book.orders}
