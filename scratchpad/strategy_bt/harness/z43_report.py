"""Render the locked Z43 diagnostics without evaluating any new cells."""
import json
from collections import Counter
from pathlib import Path

from hashlib import sha256
from itertools import product
from research_paths import require_within_trading_data as data

ROOT = Path("cache/z43_20261214")
FAMILY = tuple(product(("ridge", "gbm"), (1, 7), ("long", "spread"), (6, 12)))
REFERENCES = ("btc", "btc_cash", "equal")


def digest(blob):
    return sha256(blob).hexdigest()


def pct(num):
    return f"{100*num:+.2f}"


def main():
    folder = data(ROOT / "evaluation")
    def read(name):
        return json.loads(data(folder / (name + ".json")).read_bytes())
    train, result, ledger = map(read, ("train_final", "result", "trial_ledger"))
    assert train["model_sha"] == digest(data(folder / "frozen_models.json").read_bytes())
    for name, pin in ledger["source"].items():
        assert digest(Path(__file__).with_name(name).read_bytes()) == pin
    states = Counter(r["state"] for r in ledger["rows"])
    assert len(ledger["rows"]) == len({r["cell_id"] for r in ledger["rows"]}) == 274
    assert states == {"SCREENED": 274}, states
    rows = {(r["group"], *r["cell"]): r["result"] for r in train["train"]}
    pre = {tuple(r["cell"]): r["result"] for r in result["early"]}
    decisions = {tuple(r["cell"]): r for r in result["decisions"]}
    assert set(pre) == set(decisions) == set(FAMILY)
    print("장부", states, "재학습", len(train["history"]), Counter(
        tuple(h["parameters"].items()) for h in train["history"]))
    print("확증 종목", result["audit"]["input_symbols"] - len(result["audit"]["excluded_funding"]))
    for r in ledger["rows"]:
        if r["key"][0] != "inner" and r["key"][1] == "full" and len(r["key"]) == 4:
            print(*r["key"], pct(r["metrics"]["net"]))
    print("TRAIN 후보", sum(d["train_candidate"] for d in decisions.values()),
          "확증", sum(d["confirmed"] for d in decisions.values()))
    print("최소 p", min(rows["full", *c]["p"] for c in FAMILY))
    for sample in (rows, pre):
        full = [sample["full", *c] if sample is rows else sample[c] for c in FAMILY]
        print("순익 양수, 세 기준 우위, 동시 충족", sum(r["full"]["net"] > 0 for r in full),
              sum(min(r["full"]["excess"].values()) > 0 for r in full),
              sum(r["full"]["net"] > 0 and min(r["full"]["excess"].values()) > 0 for r in full))
    for c in FAMILY:
        m, h, rule, cost = c
        tr, e, d = rows["full", *c], pre[c], decisions[c]
        label = f"{m.upper()} {h}일 {'롱' if rule == 'long' else '롱숏'} {cost}"
        def excess(seg):
            return "/".join(pct(seg["excess"][k]) for k in REFERENCES)
        def floor(seg):
            return pct(min(seg["excess"].values()))
        def group(g, fee=cost):
            return floor(rows[g, m, h, rule, fee]["full"])
        print("A|", label, pct(tr["full"]["net"]), excess(tr["full"]), pct(tr["mdd"]),
              f'{tr["ic"]:.4f} ({tr["ic_days"]})', f'{d["holm"]:.4g}',
              pct(e["full"]["net"]), excess(e["full"]), f'{e["ic"]:.4f} ({e["ic_days"]})',
              f'{d["early_holm"]:.4g}', "통과" if d["confirmed"] else "탈락", sep="|")
        print("B|", label, "/".join(map(floor, tr["halves"])),
              group("symbol_0")+"/"+group("symbol_1"), group("delay", 6),
              "/".join(pct(a["net"]) for a in tr["annual"].values()),
              pct(tr["annual"]["2022"]["excess"]["btc"]), floor(tr["without_2021"]),
              "/".join(pct(v) for v in tr["positive_log_year_share"].values()) or "양수 연도 없음",
              sep="|")


if __name__ == "__main__":
    main()
