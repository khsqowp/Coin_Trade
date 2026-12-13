"""Frozen, ordered r17 coin execution-axis grid anchored on the 46 r6-r10 KEEP plateaus."""
from itertools import islice, product

from ba5_common import data

RUN = "r17"
LIQUIDITY = "z30_liquidity.npz"
LIQUIDITY_SHA = "27141233c2e71c99aae85e33dddedaf0d90c630fc192c6028a736c761a3adcaf"
LIQUIDITY_BYTES = 272158

PERIODS = (1, 2, 3, 5, 7)
SCHEDULES = tuple((p, o) for p in PERIODS for o in range(p))  # 18 schedules
LIQ_QUANTILES = (0, 20, 40, 50, 60, 75)  # 6 PIT 21d rolling median qvol_eff percentile cuts
MAX_POSITIONS = (1, 2, 3, 5, 7, 10)  # 6 K2 top_k caps
MAX_WEIGHTS = (100, 50, 35, 25, 20, 10)  # 6 per-asset weight caps (%)

# 46 unique r6-r10 KEEP representatives from z20 (clusters: 3), z21 (KEEP: 20),
# z22 (KEEP: 5), z23 (KEEP: 18), interleaved across lanes.
# Format: (source_id, lane, run, (lookback, tick_x320, default_top_k, combo_or_modules), overlay_or_None)
# Overlay format when present: (source, family, window, tick_x2, smooth, steps)
ANCHORS = (
    ("5d66f4f0a1c7b6ec2a366e5ffcd3a1e5527a146a22dc0f07f48344ca94592bb6", "z20", "r6", (20, 420, 1, ("k2_momentum", 1, True, "none", True, True, 0, "hold", 3)), None),
    ("65d176b1916736b78eb11d27c15f159a0a00b15e171f76e5a9d220c7dab6a92a", "z21", "r7a", (20, 568, 1, ()), ("btc", "ma", 20, 0, 3, 0)),
    ("b380fdb32818bce0a3cac19bc000c635efb25003f57371220112abde5226b7c4", "z22", "r8", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("breadth", "ma", 20, 100, 3, 0)),
    ("0067657b8f8ff7e2905b6d498653e81f6c97ec8ffaeda5de2427827e787ee80d", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, 2, 2, 2)),
    ("088c94a159efa5b2e2167b38aa125e8a0af82ec1fa34e6d1ec63849cd4824be0", "z20", "r3", (22, 352, 1, ()), None),
    ("25f200827331cfb52177624c56a1eaef70dda60f079814b5506f358c6e8eb245", "z21", "r7a", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("btc", "trend", 20, 0, 3, 0)),
    ("d6eae399af420da16873de37d7f8b739c7190f3b0d0ab47935d307e99db780a0", "z22", "r8", (20, 568, 1, ()), ("breadth", "high", 20, 40, 3, 0)),
    ("9a79e5646be9013533776b32e2d5be22524d8603e7c981e9961ef003e05c9abf", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "ma", 10, -2, 2, 4)),
    ("4c6110951bfa9df7ef0788abca56eb9d49fa55c7eb5c1743e33951dfd8d27f57", "z20", "r3", (15, 144, 2, ()), None),
    ("012e20371f20fb4e2d6a5b263ebb25febf87e2a9e73002051ca94e08d12d7382", "z21", "r7b", (16, 144, 3, ()), ("btc", "drawdown", 20, -24, 3, 0)),
    ("cbdb63bf950e3523a51c61d0f9081efdedcc00877dbc6867d1d35e552a3eb064", "z22", "r8", (24, 620, 1, ("funding",)), ("breadth", "ma", 20, 100, 3, 0)),
    ("67649a2c32a6699ce731096e8b47017796495634726689cf14619c5453905767", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "drawdown", 38, -24, 1, 2)),
    ("81266e02ed6d8a2314a94216182d38edfc46fd7fb4ba1c648fb8f17b2e270ecf", "z21", "r7b", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "vol", 20, 90, 3, 0)),
    ("f3f5102bcc2c0ef6b4f2be35e038909ffefed3e6de2881821eafd72f9b38afc4", "z22", "r8", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("breadth", "high", 20, 40, 3, 0)),
    ("16d3d84ba7d74e6e7229a713d5479fd76b28a02fc0abdf7be0c1cff1c2e4d497", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -4, 4, 2)),
    ("975ad6b77af6577a7b0834605482ee53f47253b20d6bb320331f4123146bf3b8", "z21", "r7b", (24, 620, 1, ("funding",)), ("btc", "combo", 20, 0, 3, 0)),
    ("49a74a884f1fef58f1684f158aa0141c03c45e1e593a558262bed6be0cb731b7", "z22", "r8", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("breadth", "high", 20, 40, 3, 0)),
    ("40344af49d6a2a86519ddaeac2586f41ad249a98d91ce4e322cd6f4fa069728b", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 23, -12, 2, 2)),
    ("cc616951f003598ad1d616a905ce68a188453b91dd8e133ef038d29924399c86", "z21", "r7b", (20, 568, 1, ()), ("btc", "combo", 20, 0, 3, 0)),
    ("594c5c10f7fa8ef54b75b792b642b684f4a06386d511043ef390bc6f58b97258", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 23, -4, 1, 2)),
    ("900c6ae98791c4dffbb21684bead6ee98d4446b1a45a4c022bdcdc44736fda7a", "z21", "r7a", (20, 568, 1, ()), ("btc", "trend", 20, 0, 3, 0)),
    ("a5042b002bcb3ea78d0b8367fa26866e16dda4521b38523cd54e1968caba4105", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 23, 0, 1, 2)),
    ("3db72d316021d22b4f032ff6e990bf7c6e749d9cfc19768af9866690f42db59c", "z21", "r7b", (20, 568, 1, ()), ("btc", "vol", 20, 90, 3, 0)),
    ("c599060baea2ea3b7fa753a5f2faeed18e93c02b03da46e9c320ccc3b1587026", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -14, 2, 4)),
    ("95c523b3a33402c63802f698ee0b630befe99e28154192020a95ffff0841c9d8", "z21", "r7b", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("btc", "combo", 20, 0, 3, 0)),
    ("c901a17b5489eb98de32505b21c768eff21718fae911c85776458e58f554a30c", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, 2, 1, 0)),
    ("5bc5e1249f310eb9cd4988f2ffa36842e26780d611b5d0cf5d303a8d848a7e99", "z21", "r7a", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("btc", "ma", 20, 0, 3, 0)),
    ("cc64bd6d238847d49fa66f9252c1de2b8dcc0fc00e9d9c95ad0e135f7d326836", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, 0, 4, 2)),
    ("644636b403ce0e1e9148842eb95052fc661ba8d6d80d364af5f534856296f629", "z21", "r7b", (20, 500, 1, ("k2_momentum", 1, True, "none", True, True, 0)), ("btc", "vol", 20, 90, 3, 0)),
    ("cf99c0e28294edcb3e6919c4298da282447b095a41023511ab2bfd88b091e44e", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -6, 2, 2)),
    ("8186e929d3f7367db399173fb99f9f1dd3158992f9f5c7284f27b424ad1b4204", "z21", "r7b", (16, 144, 3, ()), ("btc", "combo", 20, 0, 3, 0)),
    ("cfe2cec349b6a621275d51961418dfa77814dd0c34287263bc4cfcf2a86f44f3", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -10, 2, 2)),
    ("fc1194b16c49d401438cd13899b2b83a01f8d17f3edda60a8dcd046524e8f033", "z21", "r7a", (16, 144, 3, ()), ("btc", "ma", 20, 0, 3, 0)),
    ("e7c4866d605f32f46188c8f514d000fb9bf7cb1e64d78d419d890ba7c0a5c043", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -2, 2, 2)),
    ("37344c028e150dae10792ec1e31bd0a45030a63d6f303b2b611ea924c76158a3", "z21", "r7b", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "combo", 20, 0, 3, 0)),
    ("ef7e2d6ea34fff6e046780f9d97269c8851008858eaa75651d3095605a0df252", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, -2, 1, 4)),
    ("a5ca5635d2c34053c19dd5a8b70bfe375e4af027cf6aba90752ed12fdf55a589", "z21", "r7b", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "drawdown", 20, -24, 3, 0)),
    ("f6d64ac38c8d5f92be1960e004a94b9a8a538a26dfb97f4145bc0cdedb8fae29", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, 2, 2, 0)),
    ("221c910b74c45bbc281527cead71b75a46c16d6eebed7b50c7b14480ca529a44", "z21", "r7a", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "ma", 20, 0, 3, 0)),
    ("f83e6a137d945096f58489183ae08e5caf68bb32245b1ac6674a135a170753b6", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 10, 2, 1, 2)),
    ("829447ddabdb12c663def38f6c04c08939795b0f0f26b8709085396d3954071b", "z21", "r7a", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "trend", 20, 0, 3, 0)),
    ("f9ec0725d24d460cc6cccc066a69ebd18a2b54633a7000484aa5b80858d62f3c", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "ma", 10, -4, 4, 4)),
    ("dc618496199ab553d9a546cca59724314cba5eafaf80560baf5c8ba829ccc833", "z21", "r7a", (24, 620, 1, ("funding",)), ("btc", "ma", 20, 0, 3, 0)),
    ("ff662ecf7bf1d9f7cbc97dac7f120cd475018ccef3a045d143bc503f57a0230b", "z23", "r10", (20, 188, 1, ("k2_momentum", 1, True, "atr", True, True, 1)), ("btc", "ma", 10, -2, 2, 0)),
    ("be114f6dc30fd26dc84060a1ac9f170380ed5aa73e863c84effa9b3cecbace27", "z21", "r7a", (24, 620, 1, ("funding",)), ("btc", "trend", 20, 0, 3, 0)),
    ("928f784b6f8ca5a98ce72e68417fbd5a71037f577a57eadc09d6950a6f3af40c", "z21", "r7b", (24, 620, 1, ("funding",)), ("btc", "vol", 20, 90, 3, 0)),
)

# 16 pre-fixed representative settings: first 14 form the balanced local measurement seed
# matching the 18-schedule period mix (1xP1, 2xP2, 2xP3, 4xP5, 5xP7) across all 4 lanes and axes.
FIXED_REPRESENTATIVES = (
    (0, 1, 0, 20, 3, 50),
    (1, 2, 0, 40, 2, 50),
    (2, 2, 1, 50, 5, 35),
    (3, 3, 0, 60, 3, 35),
    (4, 3, 2, 75, 1, 100),
    (5, 5, 0, 0, 7, 25),
    (6, 5, 1, 20, 10, 20),
    (7, 5, 3, 40, 2, 50),
    (8, 5, 4, 50, 5, 25),
    (9, 7, 0, 60, 3, 35),
    (10, 7, 1, 75, 7, 20),
    (11, 7, 3, 0, 10, 10),
    (12, 7, 5, 20, 1, 50),
    (13, 7, 6, 40, 5, 25),
    (14, 7, 2, 50, 3, 35),
    (15, 3, 1, 40, 5, 25),
)


def root():
    return data("cache/z30_20261214")


def is_valid_point(point):
    if len(point) != 6 or any(type(v) is not int for v in point):
        return False
    anchor, period, offset, liq_q, max_pos, max_w = point
    if (not 0 <= anchor < len(ANCHORS)
            or period not in PERIODS or not 0 <= offset < period
            or liq_q not in LIQ_QUANTILES
            or max_pos not in MAX_POSITIONS
            or max_w not in MAX_WEIGHTS):
        return False
    if period == 1 and offset == 0 and liq_q == 0 and max_w == 100:
        # Exclude bare momentum (top_k scanned in r3/r5/r6/r9/r11) and exact baseline overlays.
        _, _, _, core, overlay = ANCHORS[anchor]
        if overlay is None or max_pos == core[2]:
            return False
    return True


def coordinate(point):
    anchor, period, offset, liq_q, max_pos, max_w = point
    source_id, _, _, core, overlay = ANCHORS[anchor]
    return source_id, core, overlay, period, offset, liq_q, max_pos, max_w


def settings():
    seen = set()
    for point in FIXED_REPRESENTATIVES:
        if not is_valid_point(point):
            raise ValueError(f"invalid fixed representative: {point}")
        seen.add(point)
        yield point
    for anchor in range(len(ANCHORS)):
        for (period, offset), liq_q, max_pos, max_w in product(
            SCHEDULES, LIQ_QUANTILES, MAX_POSITIONS, MAX_WEIGHTS
        ):
            point = (anchor, period, offset, liq_q, max_pos, max_w)
            if point not in seen and is_valid_point(point):
                yield point


def prefix(count):
    points = list(islice(settings(), count))
    if len(points) != count:
        raise ValueError("r17 grid exhausted")
    return points
