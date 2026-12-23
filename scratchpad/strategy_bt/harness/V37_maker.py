import csv, io, json, os, sys, zipfile
import numpy as np
import pandas as pd

HARN = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARN)
import V26_B as B  # noqa: E402  daily panel + V26 grid (TRAIN only)
import V27_cost as V  # noqa: E402  rot_positions (no main run on import)

TD = os.environ["TRADING_DATA_DIR"]
K1 = os.path.join(TD, "external/crypto/binance_um_1h_train")
OUT = os.path.join(TD, "cache/v37_train")
os.makedirs(OUT, exist_ok=True)
T, N, idx, cols = B.T, B.N, B.idx, B.cols
COL = {c: i for i, c in enumerate(cols)}
D0 = pd.Timestamp("2020-01-01")
assert idx[0] == D0
NH = T * 24
MAKER_BP, TAKER_BP = 2.0, 5.0
SLIPS = [2.0, 5.0]
WAITS = [1, 4, 12]
SEL = np.asarray((idx >= "2020-03-01") & (idx <= "2021-12-31"))
CHK = np.asarray((idx >= "2022-01-01") & (idx <= "2023-10-31"))
HALVES = {"select": SEL, "check": CHK}


def load_hourly():
    HO, HH, HL, HC = (np.full((NH, N), np.nan) for _ in range(4))
    base = D0.value // 10**6
    off_grid = 0
    n = 0
    for r in csv.DictReader(open(os.path.join(K1, "MANIFEST.csv"))):
        s = r["symbol"]
        i = COL.get(s)
        if i is None:
            continue
        p = os.path.join(K1, "data/futures/um/monthly/klines", s, "1h", f"{s}-1h-{r['month']}.zip")
        with zipfile.ZipFile(p) as z, z.open(z.namelist()[0]) as fh:
            for row in csv.reader(io.TextIOWrapper(fh, encoding="utf-8")):
                if not row or not row[0].isdigit():
                    continue
                ot = int(row[0])
                assert ot < 10**13, "unexpected timestamp unit"
                d = ot - base
                if d % 3600000:
                    off_grid += 1
                    continue
                h = d // 3600000
                if 0 <= h < NH:
                    HO[h, i], HH[h, i], HL[h, i], HC[h, i] = float(row[1]), float(row[2]), float(row[3]), float(row[4])
                    n += 1
    return HO, HH, HL, HC, n, off_grid


def window(HH, HL, HC, W):
    H3L, H3H, H3C = HL.reshape(T, 24, N), HH.reshape(T, 24, N), HC.reshape(T, 24, N)
    nan = np.isnan(H3L[:, :W]).sum(1) + np.isnan(H3H[:, :W]).sum(1) + np.isnan(H3C[:, W - 1])
    comp = nan == 0
    return comp, H3L[:, :W].min(1), H3H[:, :W].max(1), H3C[:, W - 1]


def compound(x):
    return float(np.prod(1 + x) - 1)


def eval_cfg(P, L, Wins):
    g, f, tu = B.pnl_parts(P, L)
    gr_all = g + f
    H = np.zeros_like(P)
    H[L:] = P[:T - L]
    dH = np.diff(np.vstack([np.zeros((1, N)), H]), axis=0)[:T - 1]
    A = np.abs(dH)
    R = B.Off[:T - 1]
    side = np.sign(dH)
    z = np.zeros(A.shape, bool)
    variants = {"taker_next_open_5bp": (np.full(A.shape, TAKER_BP), z, z, z, np.zeros(A.shape))}
    for W in WAITS:
        comp, lo, hi, Mc = Wins[W]
        comp, lo, hi, Mc = comp[:T - 1], lo[:T - 1], hi[:T - 1], Mc[:T - 1]
        ok = comp & np.isfinite(R) & (side != 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            fill = ok & (((side > 0) & (lo < R)) | ((side < 0) & (hi > R)))
            rem = ok & ~fill
            move = np.nan_to_num(side * (Mc - R) / R * 1e4)
        for sl in SLIPS:
            c = np.full(A.shape, TAKER_BP)
            c = np.where(fill, MAKER_BP, c)
            c = np.where(rem, TAKER_BP + move + sl, c)
            variants[f"maker_w{W}h_slip{int(sl)}bp"] = (c, fill, rem, ok, move)
    out = {}
    for hn, mk in HALVES.items():
        m = mk[:T - 1]
        gr = gr_all[m]
        out[hn] = {"gross_ret": compound(gr), "turnover_ann": float(A[m].sum(1).mean() * 365)}
        tot = A[m].sum()
        for name, v in variants.items():
            c = v[0][m]
            cost_day = (A[m] * c).sum(1) / 1e4
            e = {"net_ret": compound(gr - cost_day), "allin_oneway_bp": float((A[m] * c).sum() / tot)}
            if name != "taker_next_open_5bp":
                fill, rem, ok = v[1][m], v[2][m], v[3][m]
                move = v[4][m]
                vf = (A[m] * fill).sum()
                vr = (A[m] * rem).sum()
                e["fill_vol_share"] = float(vf / tot)
                e["covered_vol_share"] = float((A[m] * ok).sum() / tot)
                e["drift_filled_bp"] = float((A[m] * fill * move).sum() / vf) if vf > 0 else None
                e["remainder_move_bp"] = float((A[m] * rem * move).sum() / vr) if vr > 0 else None
                e["remainder_move_median_bp"] = float(np.median(move[rem])) if rem.any() else None
                e["remainder_vol_share"] = float(vr / tot)
            out[hn][name] = e
    return out


def main():
    HO, HH, HL, HC, nrows, off = load_hourly()
    Ov = B.Ov
    m = np.isfinite(Ov[:T - 1]) & np.isfinite(HO[0:24 * (T - 1):24])
    match = float(np.mean(np.abs(Ov[:T - 1][m] - HO[0:24 * (T - 1):24][m]) <= 1e-9 * np.abs(Ov[:T - 1][m]) + 1e-12)) if m.any() else None
    print(f"1h rows loaded {nrows}, off-grid rows skipped {off}, daily-open vs 1h-open match share {match}", flush=True)
    Wins = {W: window(HH, HL, HC, W) for W in WAITS}
    cover = {W: float(Wins[W][0][:T - 1][CHK[:T - 1] | SEL[:T - 1]].mean()) for W in WAITS}
    print("window complete share by W (SEL|CHK days, all coins):", cover, flush=True)
    cfgs = {}
    for cfg in B.configs:
        if cfg["id"] in ("B00", "B05"):
            L, K, a, Rr = (cfg[k] for k in B.PARAM_KEYS)
            cfgs[cfg["id"]] = B.positions(B.Ov, B.Qv, B.Fv, L, K, a, Rr)
    cfgs["ROT14_L8S8_R3"] = V.rot_positions()
    res = {}
    for name, P in cfgs.items():
        res[name] = {f"lag{L}": eval_cfg(P, L, Wins) for L in (1, 2)}
        b = res[name]["lag1"]["select"]["taker_next_open_5bp"]
        print(name, "lag1 SELECT taker5 net", round(b["net_ret"], 6), flush=True)
    # validation against V27 stored SELECT numbers (same SELECT mask)
    v27 = {r["id"]: r for r in json.load(open(os.path.join(TD, "cache/v27_train/results.json")))["strategies"]}
    val = {}
    for name in cfgs:
        for L in (1, 2):
            ours = res[name][f"lag{L}"]["select"]["taker_next_open_5bp"]["net_ret"]
            ref = v27[name][f"lag{L}"]["select"]["net_5bp"]
            val[f"{name}_lag{L}"] = abs(ours - ref)
    print("validation max |SELECT taker5 net - V27 stored|:", max(val.values()), flush=True)
    rep = {"prereg": "docs/research/V37_PREREG_maker.md", "chk_end": "2023-10-31", "maker_bp": MAKER_BP,
           "taker_bp": TAKER_BP, "slips_bp": SLIPS, "waits_h": WAITS, "hourly_rows": nrows,
           "off_grid_rows": off, "open_match_share": match, "window_complete_share": cover,
           "validation_max_abs_diff_vs_v27_select": max(val.values()), "configs": res}
    json.dump(rep, open(os.path.join(OUT, "results.json"), "w"), indent=1)
    print("wrote", os.path.join(OUT, "results.json"), flush=True)


if __name__ == "__main__":
    main()
