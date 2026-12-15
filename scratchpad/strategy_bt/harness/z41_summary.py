"""Render fixed Z41 comparisons from the private ledger without rerunning any cell."""
import json
from collections import Counter
from ba5_common import data


def read(name):
    return json.loads(data(f"cache/z41_20261214/{name}.json").read_bytes())


def pct(value):
    return "—" if value is None else f"{value * 100:.2f}"


def main():
    ledger = read("trial_ledger")
    verdict = read("train_verdict")
    decisions = read("decisions")
    assert len(verdict) == len(decisions) == 33
    assert all(all(b[k] == v for k, v in a.items()) for a, b in zip(verdict, decisions))
    rows = {str(r["key"]): r["metrics"] for r in ledger["rows"]}
    assert len(rows) == len({r["cell_id"] for r in ledger["rows"]}) == 252
    print(Counter(r["state"] for r in ledger["rows"]))
    print(Counter(k for r in decisions for k, v in r["checks"].items() if v))
    print([sum(r[k] for r in decisions) for k in ("train_pass", "early_pass", "confirmed")])
    for sample in ("train", "early"):
        print(sample, len(read(sample + "_sources")), read(sample + "_diagnostics"))
        for cost in (6, 12):
            print(cost, [rows[str([sample, "full", cost, 0, k])]["net"]
                         for k in ("btc", "btc_cash", "equal")])
    print("|가설|순수익|BTC 대비|반반 대비|동일가중 대비|12bp|1시간 지연|회전 합|시간 양쪽|종목 양쪽|2022 순수익|2022 BTC 대비|최대 연도·비중|Holm|사전 6bp|사전 12bp|사전 Holm|독립 확증|")
    print("|" + "---|" * 18)
    for record in decisions:
        cell = record["cell"]

        def get(sample="train", fee=6, delay=0):
            return rows[str([sample, "full", fee, delay, cell])]

        m = get()
        annual = m["years"]["2022"]
        values = [m["full"]["net"], *(m["full"]["excess"][k] for k in ("btc", "btc_cash", "equal")),
                  get(fee=12)["full"]["net"], get(delay=1)["full"]["net"]]
        early = [get("early", fee).get("full", {}).get("net") for fee in (6, 12)]
        checks = record["checks"]
        line = [" ".join(map(str, cell)), *map(pct, values), f'{m["turnover"]:.1f}',
                *("O" if checks[k] else "X" for k in ("time", "symbols")),
                pct(annual["net"]), pct(annual["excess"]["btc"]),
                f'{m["top_year"]}·{pct(m["concentration"])}', f'{record["adjusted"][0]:.4g}',
                *map(pct, early), f'{record["early_holm"]:.4g}',
                "통과" if record["confirmed"] else "탈락" if record["early_available"] else "자료 부족"]
        print("|" + "|".join(line) + "|")
    print("hours", get()["hours"], get("early")["hours"])
    print("min adjusted", [min(r["adjusted"][i] for r in decisions) for i in range(3)])


if __name__ == "__main__":
    main()
