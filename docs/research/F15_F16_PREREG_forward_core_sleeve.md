# F15 and F16 prereg: BTC core plus rotation, forward observation (2026-12-24)

Definitions exactly as in V25 family D (scratchpad/strategy_bt/harness/V25_D.py), F12 sleeve rules, 10bp and 20bp.

- F15 = D2_ws0.5_core: 0.5 BTC scaled by the F4 four-signal share, plus 0.5 rotation sleeve.
- F16 = D2_ws0.5_sleeve_long_leg: 0.5 BTC held, plus 0.5 rotation sleeve whose long weights are scaled by the F4 share.
- Forward window: from the first complete day after 2026-12-24 freeze (2026-12-25) to 2027-12-31, one review. Keep only if total return is above BTC hold and MDD is smaller than BTC hold, at 10bp and at 20bp.
- History before the window is not evidence. No orders, no change to any running process.

## A1 (2026-12-24, before any forward day)
The BTC core and the BTC hold benchmark are spot holdings with no funding. "MDD smaller" means smaller in magnitude.
