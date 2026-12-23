# E7_PREREG_FORWARD_F3 (written 2026-12-23, FROZEN before the first forward day)

Name: F3 = BTC buy and hold, benchmark only (not a candidate for a PASS).
Clock: same as F1 (2026-12-24 00:00 UTC start). Entry at the 2026-12-24 00:00 UTC open, one-time 6 bp entry cost, no exit cost in the window. Mark = perp mark_price from crypto_funding.jsonl (fallback: last crypto_perp trade price in the same minute, recorded as fallback).
No decision gate. Used only as the comparison line in every read. A PASS of F1 or F2 is NOT evidence of beating B&H; the B&H comparison is reported as a number, not a gate.
