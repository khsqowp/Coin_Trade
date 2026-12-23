# Coin data used beyond the operating manual (recorded 2026-12-24, needs a user decision)

OPERATING_MANUAL section 3 (items 3-4): coin data after 2023-11-06 is TEST, used once per frozen candidate that passed G1-G7; data from 2026-06-01 is sealed.

What happened: on 2026-12-23 the user ordered the period opened ("연다"), in the context of the M2 holdout (M5_PREREG). The research lead then read it as a general opening. V8-V15, the rotation diagnostics, F11/F13 descriptive runs and the capacity check used 2023-11..2026-11, including the sealed months, for rules that had not passed G1-G7.

Consequences
- None of those results is G evidence.
- Those rules cannot use this window as a clean TEST again.
- Forward records from 2026-12-24 are unaffected.

Status: no new use of the window until the user says which reading applies. V21 (carry) is held before its run. December 2026 performance is not computed.

## Two further reads past the limits (early 2026-12-24)

- The V30 agent printed the first 300 bytes of one 2026-03 funding file while checking its header. Coin TEST range; the values were not used in any computation. It also ran three one-liners without `safe_run`.
- The V31 agent read one line past 2018-10-26 to confirm its loader stopped; it was not parsed or kept (US holdout).
