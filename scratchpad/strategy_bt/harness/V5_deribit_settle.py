#!/usr/bin/env python3
"""V5 phase 1: Deribit daily delivery (settlement) index prices for BTC options.
history.deribit.com returns 400 for the settlement-history and delivery-price methods, so this
uses the same free public API on www.deribit.com (get_delivery_prices, index btc_usd). Writes a raw
gz and a CSV of delivery_price per date; dates before 2019-01-01 or on/after 2026-12-01 are dropped."""
import csv, gzip, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import V5_deribit as C

WWW = "https://www.deribit.com/api/v2/public"

def main():
    C.BASE = WWW
    rows, offset = [], 0
    while True:
        data = C.get("get_delivery_prices", index_name="btc_usd", offset=offset, count=1000)["data"]
        rows.extend(data)
        if not data:
            break
        offset += len(data)
    raw = os.path.join(C.OUT, "raw", "delivery_prices_btc_usd.json.gz")
    with gzip.open(raw, "wt", encoding="utf-8") as f:
        json.dump(rows, f)
    keep = sorted({(r["date"], r["delivery_price"]) for r in rows if "2019-01-01" <= r["date"] < "2026-12-01"})
    with open(os.path.join(C.OUT, "delivery_prices_btc_usd.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date_utc", "delivery_price_usd"])
        w.writerows(keep)
    C.log(f"delivery prices: raw_rows={len(rows)} kept_dates={len(keep)} first={keep[0][0]} last={keep[-1][0]}")
    C.log(f"manifest files: {C.write_manifest()}")

if __name__ == "__main__":
    main()
