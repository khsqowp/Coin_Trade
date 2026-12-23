import json
R = json.load(open("trading_data/cache/v27_train/results.json"))["strategies"]
rows = ["| id | half | gross 0bp (L1) | turnover/yr (x) | BE L1 | BE L2 | L1 5bp | L1 10bp | L2 5bp | L2 10bp |", "|---|---|---|---|---|---|---|---|---|---|"]
for e in R:
    for h in ("select", "check"):
        l1, l2 = e["lag1"][h], e["lag2"][h]
        cells = [e["id"], h, "%+.1f" % (100 * l1["gross_ret"]), "%.1f" % l1["turnover_ann"],
                 "%+.1f" % l1["breakeven_bp"], "%+.1f" % l2["breakeven_bp"],
                 "%+.1f" % (100 * l1["net_5bp"]), "%+.1f" % (100 * l1["net_10bp"]),
                 "%+.1f" % (100 * l2["net_5bp"]), "%+.1f" % (100 * l2["net_10bp"])]
        rows.append("| " + " | ".join(cells) + " |")
with open("docs/research/V27_RESULT.md", "a", encoding="utf-8") as f:
    f.write("\n".join(rows) + "\n")
print("rows", len(rows) - 2, "strategies", len(R))
