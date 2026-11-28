"""Audit position-state and wallet-reconciliation fields in Wonyotti's public files."""

from __future__ import annotations

import csv
import os
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


DATA_ROOT = Path("/Users/user/CODE/Coin_Trade/trading_data")
RAW_ROOT = DATA_ROOT / "external/crypto/wonyotti_bitmex/raw"
EXECUTION_FILES = (
    "aoa-execution-2018-03-01-2018-12-31.csv",
    "aoa-execution-2019-01-01-2020-12-31.csv",
    "aoa-execution-2021-01-01-2021-06-30.csv",
    "aoa-execution-2021-07-01-2021-12-31.csv",
)
WALLET_FILE = "aoa-wallet-2018-03-01-2021-12-31.csv"
WALLET_FIELDS = (
    "date", "transactid", "currency", "amount", "walletbalance",
    "timestamp", "transacttime", "transacttype", "transactstatus",
)
POSITION_FIELDS = {
    "strategy", "currentqty", "positionqty", "realisedpnl", "realizedpnl",
    "fundingrate", "fundingamount", "positionid", "direction",
}


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _is_blank(row: dict[str, str | None]) -> bool:
    return not any((value or "").strip() for value in row.values())


def _replay_position_events(
    events: list[tuple[str, str, str, int, Decimal]], *, reverse_equal_time: bool = False
) -> dict[str, int | Decimal]:
    ordered = sorted(events, key=lambda event: (event[0], event[1]))
    if reverse_equal_time:
        reversed_order: list[tuple[str, str, str, int, Decimal]] = []
        offset = 0
        while offset < len(ordered):
            end = offset + 1
            while end < len(ordered) and ordered[end][0] == ordered[offset][0]:
                end += 1
            reversed_order.extend(reversed(ordered[offset:end]))
            offset = end
        ordered = reversed_order
    position = Decimal(0)
    funding_match = funding_mismatch = 0
    settlements_zeroed = settlement_mismatch = completed_cycles = 0
    for _, _, kind, direction, qty in ordered:
        if kind == "Trade":
            before = position
            position += direction * qty
            if before != 0 and (position == 0 or before * position < 0):
                completed_cycles += 1
        elif kind == "Funding":
            if abs(position) == abs(qty):
                funding_match += 1
            else:
                funding_mismatch += 1
        elif kind == "Settlement":
            before = position
            position += direction * qty
            if position == 0:
                settlements_zeroed += 1
                if before != 0:
                    completed_cycles += 1
            else:
                settlement_mismatch += 1
    return {
        "end_position": position,
        "funding_match": funding_match,
        "funding_mismatch": funding_mismatch,
        "settlements_zeroed": settlements_zeroed,
        "settlement_mismatch": settlement_mismatch,
        "completed_cycles": completed_cycles,
    }


def audit_execution_files(paths: tuple[Path, ...]) -> dict[str, object]:
    fields_seen: set[str] = set()
    counts: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    duplicate_exec_ids = 0
    exec_ids: set[str] = set()
    order_metrics: dict[str, dict[str, int]] = {}
    trade_symbols: set[str] = set()
    trade_fee_nonblank: Counter[str] = Counter()
    fee_type_counts: Counter[str] = Counter()
    exec_comm_sums: defaultdict[str, Decimal] = defaultdict(Decimal)
    trade_fee_abs_by_liquidity: defaultdict[str, Decimal] = defaultdict(Decimal)
    position_events: defaultdict[str, list[tuple[str, str, str, int, Decimal]]] = defaultdict(list)
    for path in paths:
        prev = {name: None for name in ("timestamp", "transacttime")}
        metric = Counter()
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                raise ValueError(f"Missing CSV header: {path.name}")
            fields_seen.update(name.lower() for name in reader.fieldnames)
            for row in reader:
                kind = (row.get("exectype") or "").strip()
                counts[f"rows:{kind or '<blank>'}"] += 1
                if kind in {"Trade", "Funding", "Settlement"}:
                    value = _decimal((row.get("execcomm") or "").strip())
                    if value is not None:
                        exec_comm_sums[kind] += value
                if kind != "Trade":
                    if kind not in {"Funding", "Settlement"}:
                        continue
                if kind in {"Trade", "Funding", "Settlement"}:
                    symbol = (row.get("symbol") or "").strip()
                    timestamp = (row.get("transacttime") or "").strip()
                    exec_id = (row.get("execid") or "").strip()
                    side = (row.get("side") or "").strip()
                    qty = _decimal((row.get("lastqty") or "").strip()) or Decimal(0)
                    direction = 1 if side == "Buy" else -1 if side == "Sell" else 0
                    position_events[symbol].append((timestamp, exec_id, kind, direction, qty))
                if kind != "Trade":
                    continue
                trade_symbols.add((row.get("symbol") or "").strip())
                liquidity = (row.get("lastliquidityind") or "<blank>").strip()
                fee_type_counts[liquidity] += 1
                fee_value = _decimal((row.get("execcomm") or "").strip())
                if fee_value is not None:
                    trade_fee_abs_by_liquidity[liquidity] += abs(fee_value)
                for name in ("timestamp", "transacttime", "execid"):
                    value = (row.get(name) or "").strip()
                    missing[name] += not bool(value)
                    if name != "execid" and value:
                        if prev[name] is not None:
                            metric[f"{name}_reversals"] += value < prev[name]
                            metric[f"{name}_ties"] += value == prev[name]
                        prev[name] = value
                exec_id = (row.get("execid") or "").strip()
                if exec_id:
                    duplicate_exec_ids += exec_id in exec_ids
                    exec_ids.add(exec_id)
                for name in ("commission", "execcomm", "execcost"):
                    trade_fee_nonblank[name] += bool((row.get(name) or "").strip())
        order_metrics[path.name] = dict(metric)
    positions: dict[str, Decimal] = {}
    funding_match = funding_mismatch = settlements_zeroed = settlement_mismatch = 0
    reverse_tie_funding_match = reverse_tie_funding_mismatch = 0
    reverse_tie_settlements_zeroed = reverse_tie_settlement_mismatch = 0
    reverse_tie_end_positions: dict[str, Decimal] = {}
    closed_cycles_after_first = 0
    cycles_seen: Counter[str] = Counter()
    for symbol, events in position_events.items():
        baseline = _replay_position_events(events)
        reverse_tie = _replay_position_events(events, reverse_equal_time=True)
        position = baseline["end_position"]
        positions[symbol] = position
        funding_match += int(baseline["funding_match"])
        funding_mismatch += int(baseline["funding_mismatch"])
        settlements_zeroed += int(baseline["settlements_zeroed"])
        settlement_mismatch += int(baseline["settlement_mismatch"])
        reverse_tie_funding_match += int(reverse_tie["funding_match"])
        reverse_tie_funding_mismatch += int(reverse_tie["funding_mismatch"])
        reverse_tie_settlements_zeroed += int(reverse_tie["settlements_zeroed"])
        reverse_tie_settlement_mismatch += int(reverse_tie["settlement_mismatch"])
        reverse_tie_end_positions[symbol] = reverse_tie["end_position"]
        cycles_seen[symbol] = int(baseline["completed_cycles"])
        closed_cycles_after_first += max(0, cycles_seen[symbol] - 1)
    return {
        "row_types": dict(counts),
        "trade_symbol_count": len(trade_symbols),
        "trade_missing_fields": dict(missing),
        "duplicate_exec_ids": duplicate_exec_ids,
        "fee_field_nonblank_trade_rows": dict(trade_fee_nonblank),
        "trade_fee_type_counts": dict(fee_type_counts),
        "exec_comm_sums_by_type_raw_units": {
            key: str(value) for key, value in sorted(exec_comm_sums.items())
        },
        "trade_exec_comm_abs_by_liquidity_raw_units": {
            key: str(value) for key, value in sorted(trade_fee_abs_by_liquidity.items())
        },
        "missing_position_fields": sorted(POSITION_FIELDS - fields_seen),
        "present_relevant_fields": sorted(
            fields_seen & {"timestamp", "transacttime", "execid", "trdmatchid", "execcomm", "execcost", "commission"}
        ),
        "trade_time_order_by_file": order_metrics,
        "position_replay_from_flat_assumption": {
            "funding_quantity_match_mismatch": [funding_match, funding_mismatch],
            "settlements_zeroed_mismatch": [settlements_zeroed, settlement_mismatch],
            "reverse_order_inside_equal_timestamp_funding_match_mismatch": [
                reverse_tie_funding_match, reverse_tie_funding_mismatch
            ],
            "reverse_order_inside_equal_timestamp_settlement_zeroed_mismatch": [
                reverse_tie_settlements_zeroed, reverse_tie_settlement_mismatch
            ],
            "symbols_with_nonzero_end_inventory": sum(value != 0 for value in positions.values()),
            "nonzero_end_inventory_by_symbol": {
                symbol: str(value) for symbol, value in sorted(positions.items()) if value != 0
            },
            "reverse_equal_time_order_produces_same_terminal_inventory": positions == reverse_tie_end_positions,
            "symbols_with_any_timestamp_id_key_missing": sum(
                any(not ts or not exec_id for ts, exec_id, _, _, _ in events)
                for events in position_events.values()
            ),
            "flat_to_flat_cycles_after_first_cycle_count": closed_cycles_after_first,
            "initial_inventory_assumed_flat": True,
        },
    }


def audit_wallet(path: Path) -> dict[str, object]:
    rows: list[dict[str, str]] = []
    counts: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    amount_sums: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
    transact_ids: set[str] = set()
    duplicate_ids = 0
    date_reversals = 0
    previous_date: str | None = None
    date_balances: dict[str, list[Decimal]] = defaultdict(list)
    balance_events: list[tuple[str, str, Decimal, Decimal, str, str]] = []
    daily_pnl: defaultdict[str, Decimal] = defaultdict(Decimal)
    daily_recorded_flows: defaultdict[str, Decimal] = defaultdict(Decimal)
    pnl_values: list[Decimal] = []
    flow_sums: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
    amount_status_sums: defaultdict[tuple[str, str, str], Decimal] = defaultdict(Decimal)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("Missing wallet CSV header")
        fields = {name.lower() for name in reader.fieldnames}
        if not set(WALLET_FIELDS).issubset(fields):
            raise ValueError("Wallet CSV lacks preregistered fields")
        for row in reader:
            counts["physical_rows"] += 1
            if _is_blank(row):
                counts["blank_rows"] += 1
                continue
            selected = {name: (row.get(name) or "").strip() for name in WALLET_FIELDS}
            rows.append(selected)
            counts[f"type:{selected['transacttype'] or '<blank>'}"] += 1
            counts[f"status:{selected['transactstatus'] or '<blank>'}"] += 1
            counts[f"currency:{selected['currency'] or '<blank>'}"] += 1
            for name, value in selected.items():
                missing[name] += not bool(value)
            txid = selected["transactid"]
            if txid:
                duplicate_ids += txid in transact_ids
                transact_ids.add(txid)
            date_value = selected["date"]
            if previous_date is not None:
                date_reversals += date_value < previous_date
            previous_date = date_value
            amount = _decimal(selected["amount"])
            if amount is not None:
                amount_sums[(selected["transacttype"], selected["currency"])] += amount
                amount_status_sums[(selected["transacttype"], selected["transactstatus"], selected["currency"])] += amount
                if selected["transacttype"] == "RealisedPNL" and selected["transactstatus"] == "Completed":
                    pnl_values.append(amount)
                    daily_pnl[selected["date"]] += amount
                if (
                    selected["transacttype"] == "Deposit" and selected["transactstatus"] == "Completed"
                ) or (
                    selected["transacttype"] == "RealisedPNL" and selected["transactstatus"] == "Completed"
                ) or (
                    selected["transacttype"] == "Withdrawal" and selected["transactstatus"] == "Completed"
                ):
                    flow_sums[(selected["transacttype"], selected["currency"])] += amount
            balance = _decimal(selected["walletbalance"])
            if balance is not None:
                date_balances[selected["date"]].append(balance)
            if amount is not None and balance is not None:
                balance_events.append((
                    selected["date"], selected["timestamp"], amount, balance,
                    selected["transacttype"], selected["transactstatus"],
                ))
                if selected["transactstatus"] == "Completed" and selected["transacttype"] in {
                    "Deposit", "RealisedPNL", "Withdrawal"
                }:
                    daily_recorded_flows[selected["date"]] += amount
    if not rows:
        raise ValueError("Wallet CSV has no populated records")
    balances = [_decimal(row["walletbalance"]) for row in rows]
    amounts = [_decimal(row["amount"]) for row in rows]
    if any(value is None for value in balances + amounts):
        raise ValueError("Wallet numeric fields contain unparseable values")
    last_day = max(date_balances)
    first_day = min(date_balances)
    final_balance = date_balances[last_day][-1]
    realized_total = flow_sums[("RealisedPNL", "XBt")]
    deposits_total = sum((value for (kind, currency), value in flow_sums.items() if kind == "Deposit" and currency == "XBt"), Decimal(0))
    completed_withdrawals = sum((value for (kind, currency), value in flow_sums.items() if kind == "Withdrawal" and currency == "XBt"), Decimal(0))
    net_recorded_flows = deposits_total + realized_total + completed_withdrawals
    all_status_cashflows = sum(
        (value for (kind, currency), value in amount_sums.items()
         if kind in {"Deposit", "RealisedPNL", "Withdrawal"} and currency == "XBt"),
        Decimal(0),
    )
    winners = sum(value > 0 for value in pnl_values)
    losers = sum(value < 0 for value in pnl_values)
    zeroes = sum(value == 0 for value in pnl_values)
    gross_profit = sum((value for value in pnl_values if value > 0), Decimal(0))
    gross_loss = -sum((value for value in pnl_values if value < 0), Decimal(0))
    running = peak = max_drawdown = Decimal(0)
    for day in sorted(daily_pnl):
        running += daily_pnl[day]
        peak = max(peak, running)
        max_drawdown = max(max_drawdown, peak - running)
    daily_positive = [value for value in daily_pnl.values() if value > 0]
    daily_negative = [value for value in daily_pnl.values() if value < 0]
    daily_gross_profit = sum(daily_positive, Decimal(0))
    daily_gross_loss = -sum(daily_negative, Decimal(0))
    balances_constant_days = sum(len(set(values)) == 1 for values in date_balances.values())
    same_day_pairs = [
        (previous, current)
        for previous, current in zip(balance_events, balance_events[1:])
        if previous[0] == current[0]
    ]
    same_day_balance_deltas = [current[3] - previous[3] for previous, current in same_day_pairs]
    same_day_cashflow_pairs = [
        (previous, current) for previous, current in same_day_pairs
        if current[5] == "Completed" and current[4] in {"Deposit", "RealisedPNL", "Withdrawal"}
    ]
    single_balance_by_day = {
        day: values[-1] for day, values in date_balances.items() if len(set(values)) == 1
    }
    daily_balance_flow_residuals = []
    prior_day: str | None = None
    for day in sorted(single_balance_by_day):
        if prior_day is not None and date.fromisoformat(day) - date.fromisoformat(prior_day) == timedelta(days=1):
            balance_change = single_balance_by_day[day] - single_balance_by_day[prior_day]
            daily_balance_flow_residuals.append(
                balance_change - daily_recorded_flows[day]
            )
        prior_day = day
    return {
        "physical_rows": counts["physical_rows"],
        "blank_rows": counts["blank_rows"],
        "populated_rows": len(rows),
        "types": {key[5:]: value for key, value in counts.items() if key.startswith("type:")},
        "statuses": {key[7:]: value for key, value in counts.items() if key.startswith("status:")},
        "currencies": {key[9:]: value for key, value in counts.items() if key.startswith("currency:")},
        "missing_selected_fields": dict(missing),
        "duplicate_transact_ids": duplicate_ids,
        "date_range": [rows[0]["date"], rows[-1]["date"]],
        "date_order_reversals": date_reversals,
        "amount_sums_by_type_currency": {
            f"{kind}|{currency}": str(amount)
            for (kind, currency), amount in sorted(amount_sums.items())
        },
        "amount_sums_by_type_status_currency": {
            f"{kind}|{status}|{currency}": str(amount)
            for (kind, status, currency), amount in sorted(amount_status_sums.items())
        },
        "daily_snapshot_days": len(date_balances),
        "days_with_one_repeated_walletbalance": balances_constant_days,
        "days_with_multiple_walletbalance_values": sum(
            len(set(values)) > 1 for values in date_balances.values()
        ),
        "same_day_adjacent_walletbalance_delta_count": len(same_day_balance_deltas),
        "same_day_adjacent_walletbalance_delta_zero_count": sum(
            value == 0 for value in same_day_balance_deltas
        ),
        "same_day_adjacent_walletbalance_delta_equals_current_row_amount_count": sum(
            current[3] - previous[3] == current[2] for previous, current in same_day_pairs
        ),
        "same_day_completed_cashflow_balance_delta_pair_count": len(same_day_cashflow_pairs),
        "same_day_completed_cashflow_balance_delta_equals_amount_count": sum(
            current[3] - previous[3] == current[2]
            for previous, current in same_day_cashflow_pairs
        ),
        "daily_balance_flow_residual_count": len(daily_balance_flow_residuals),
        "daily_balance_flow_residual_zero_count": sum(
            value == 0 for value in daily_balance_flow_residuals
        ),
        "daily_balance_flow_residual_abs_sum": str(
            sum((abs(value) for value in daily_balance_flow_residuals), Decimal(0))
        ),
        "daily_balance_flow_residual_signed_sum": str(
            sum(daily_balance_flow_residuals, Decimal(0))
        ),
        "daily_balance_flow_residual_max_abs": str(
            max((abs(value) for value in daily_balance_flow_residuals), default=Decimal(0))
        ),
        "final_walletbalance_date": last_day,
        "final_walletbalance": str(final_balance),
        "first_walletbalance_date": first_day,
        "first_walletbalance_values_on_date": sorted({str(value) for value in date_balances[first_day]}),
        "first_day_completed_cashflows": str(daily_recorded_flows[first_day]),
        "deposit_realized_withdrawal_flow_sum": str(net_recorded_flows),
        "wallet_flow_reconciliation_difference": str(final_balance - net_recorded_flows),
        "opening_balance_implied_by_completed_flow_identity": str(final_balance - net_recorded_flows),
        "opening_balance_directly_observed": False,
        "all_status_deposit_realized_withdrawal_sum": str(all_status_cashflows),
        "all_status_sum_vs_final_balance_difference": str(final_balance - all_status_cashflows),
        "realized_pnl_event_count": len(pnl_values),
        "realized_pnl_positive_negative_zero_events": [winners, losers, zeroes],
        "realized_pnl_event_win_rate": str(Decimal(winners) / len(pnl_values)) if pnl_values else None,
        "realized_pnl_gross_profit": str(gross_profit),
        "realized_pnl_gross_loss_abs": str(gross_loss),
        "realized_pnl_profit_factor": str(gross_profit / gross_loss) if gross_loss else None,
        "realized_pnl_daily_close_max_drawdown_amount": str(max_drawdown),
        "realized_pnl_active_day_count": len(daily_pnl),
        "realized_pnl_positive_negative_zero_days": [
            len(daily_positive), len(daily_negative),
            sum(value == 0 for value in daily_pnl.values()),
        ],
        "realized_pnl_daily_gross_profit": str(daily_gross_profit),
        "realized_pnl_daily_gross_loss_abs": str(daily_gross_loss),
        "realized_pnl_daily_profit_factor": str(
            daily_gross_profit / daily_gross_loss
        ) if daily_gross_loss else None,
        "realized_pnl_total": str(realized_total),
        "time_precision_shape_counts": dict(Counter(
            re.sub(r"\d", "9", row["timestamp"]) for row in rows
        )),
    }


def main() -> None:
    if os.environ.get("TRADING_DATA_DIR") != str(DATA_ROOT):
        raise SystemExit("TRADING_DATA_DIR must equal the canonical repository data root")
    paths = tuple(RAW_ROOT / name for name in EXECUTION_FILES)
    wallet = RAW_ROOT / WALLET_FILE
    if any(not path.is_file() for path in paths) or not wallet.is_file():
        raise SystemExit("A preregistered public source file is missing")
    print({"execution": audit_execution_files(paths), "wallet": audit_wallet(wallet)})


if __name__ == "__main__":
    main()
