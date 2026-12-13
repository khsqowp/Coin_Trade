"""Frozen walk-forward split definitions, arms, groups, and rules for Z31 (r18)."""
from ba5_common import data

RUN = "r18"
SHARDS = 256
DEADLINE_SECONDS = 28800
SHUTDOWN_MINUTES = 660
GROUP_SIZE = 14
MAX_SETTINGS = 40_000
TRAIN_CUTOFF = "2023-11-06"
SNAPSHOT = "z8_k3_coin.parquet"
SNAPSHOT_SHA = "25a5e263baac03654095f5c025565d5647418a02a29b65f3ee9529f2da3f46a2"
SEED_SETTINGS = 5
SMOKE_INDICES = (5,)

GROUPS = ("G0_r3", "G1_r6", "G2_r7", "G3_r8", "G4_r10")
ALL_GROUPS = (*GROUPS, "G5_all")

# Four strictly chronological expanding splits inside coin TRAIN (2020-11-01..2023-11-01).
# Selection end index is always strictly less than evaluation start index (zero overlap).
# wf3_eval ends at index 1095 (synthetic liquidation row settling 2023-10-31 close).
SPLITS = (
    dict(
        split_id=0,
        name="wf0",
        sel_window="wf0_sel",
        sel_start=0,
        sel_stop=241,
        sel_dates=("2020-11-01", "2021-06-30"),
        eval_window="wf0_eval",
        eval_start=242,
        eval_stop=606,
        eval_dates=("2021-07-01", "2022-06-30"),
    ),
    dict(
        split_id=1,
        name="wf1",
        sel_window="wf1_sel",
        sel_start=0,
        sel_stop=425,
        sel_dates=("2020-11-01", "2021-12-31"),
        eval_window="wf1_eval",
        eval_start=426,
        eval_stop=790,
        eval_dates=("2022-01-01", "2022-12-31"),
    ),
    dict(
        split_id=2,
        name="wf2",
        sel_window="wf2_sel",
        sel_start=0,
        sel_stop=606,
        sel_dates=("2020-11-01", "2022-06-30"),
        eval_window="wf2_eval",
        eval_start=607,
        eval_stop=971,
        eval_dates=("2022-07-01", "2023-06-30"),
    ),
    dict(
        split_id=3,
        name="wf3",
        sel_window="wf3_sel",
        sel_start=0,
        sel_stop=790,
        sel_dates=("2020-11-01", "2022-12-31"),
        eval_window="wf3_eval",
        eval_start=791,
        eval_stop=1095,
        eval_dates=("2023-01-01", "2023-10-31"),
    ),
)

WINDOWS = {}
for _s in SPLITS:
    WINDOWS[_s["sel_window"]] = (_s["sel_start"], _s["sel_stop"], _s["sel_dates"])
    WINDOWS[_s["eval_window"]] = (_s["eval_start"], _s["eval_stop"], _s["eval_dates"])

# 7 arms per split x 4 splits = 28 arms per setting (= 2 Parquet parts of 14 cells).
ARMS = tuple(
    arm
    for s in SPLITS
    for arm in (
        (s["sel_window"], "full", 1, 1),
        (s["sel_window"], "full", 2, 1),
        (s["eval_window"], "full", 1, 1),
        (s["eval_window"], "full", 2, 1),
        (s["eval_window"], "full", 1, 2),
        (s["eval_window"], "symbol_0", 1, 1),
        (s["eval_window"], "symbol_1", 1, 1),
    )
)

SAMPLES = tuple(dict.fromkeys(f"{window}:{universe}" for window, universe, _, _ in ARMS))

# 20 pre-registered walk-forward selection rules (fixed before evaluating any WF cell).
RULES = (
    ("R01", "sel_base_excess", 1, False),
    ("R02", "sel_base_excess", 3, False),
    ("R03", "sel_base_excess", 5, False),
    ("R04", "sel_base_excess", 10, False),
    ("R05", "sel_cost2x_excess", 1, False),
    ("R06", "sel_cost2x_excess", 3, False),
    ("R07", "sel_cost2x_excess", 5, False),
    ("R08", "sel_cost2x_excess", 10, False),
    ("R09", "plateau_mean", 1, False),
    ("R10", "plateau_mean", 3, False),
    ("R11", "plateau_gated", 1, False),
    ("R12", "plateau_gated", 5, False),
    ("R13", "sel_min_sharpe", 1, False),
    ("R14", "sel_min_sharpe", 5, False),
    ("R15", "sel_calmar_excess", 1, False),
    ("R16", "sel_calmar_excess", 5, False),
    ("R17", "sel_mdd_defended", 1, False),
    ("R18", "sel_mdd_defended", 5, False),
    ("R19", "sel_cost2x_excess", 1, True),
    ("R20", "sel_cost2x_excess", 5, True),
)

FUNNEL_TRIALS = len(RULES) * len(SPLITS) * len(ALL_GROUPS)


def root():
    return data("cache/z31_20261214")
