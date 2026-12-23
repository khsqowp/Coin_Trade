# F11 prereg: long BTC, short liquid alts, forward observation (2026-12-23)

Idea comes from results already seen (alts lagged BTC in V11, V13, U1), so nothing on data through 2026-12-23 is evidence. Only the forward record counts.

- Position: BTC perpetual long 1.0 plus, in equal weights, the 30 largest other USDT-M perpetuals by median quote volume of the last 30 days (at least 90 daily bars; stablecoins, index and non-crypto contracts excluded) short 0.5 in total. Rebalanced on the first day of each month at the next daily open. 0.10% one way plus actual funding.
- A delisted coin is closed at its last price. No stop rule, no filter, no parameter search.
- Forward window: 2026-12-24..2027-12-31, one review. Keep only if CAGR is above BTC hold and MDD is not worse than BTC hold.
- Descriptive history 2020-04..2026-11 is computed once, labelled SEEN, to show the squeeze risk; it cannot promote or change the rule.

## A1 (2026-12-23, before any forward day)
- The position is first entered at the 2026-12-24 open, then rebalanced on the first day of each month.
- Non-crypto includes every Binance TRADIFI_PERPETUAL contract, identified by contract type.
