# V14 prereg: momentum rotation and its regime overlay on a point-in-time universe (2026-12-23, before it was run)

Why: Z_SURVIVORSHIP_20261223.md lists registry 65/78 (14/3/8 rotation, paper-running) and 80 (design C overlay) as not yet measured for the coin-list effect. Both were selected on data through 2026-10, so these are kill tests: they can REJECT, never PASS.

- V14-A: the 14/3/8 long-short rule (registry 78 baseline). V14-B: design C of registry 80 (K=12, R=2, as documented in docs/research/regime.md). No parameter change.
- Universe: as in V12_PREREG (point-in-time top 45 by 30-day median quote volume, delisted included, stablecoins, index and non-crypto contracts excluded, at least 30 daily bars; design C may require more for its own warm-up).
- Costs 0.10% one way plus actual funding; all rebalance offsets averaged.
- First reproduce the reported figure on the fixed list (25% relative on net, V9 gate); otherwise NOT_EVALUABLE.
- Window 2023-11-01..2026-11-30, run once. REJECT if net CAGR is not above zero, or if BTC hold plus half the sleeve has a lower CAGR than BTC hold, at 10bp or at 20bp. Otherwise FORWARD_CANDIDATE.
- Reported, not deciding: 2022-01..2023-10, the fixed list on the window, MDD, Sharpe, per year.
