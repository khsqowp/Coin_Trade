"""Decode an ordered seven-scenario r6 declaration."""
from base64 import b64decode, b64encode
import json
import zlib

from ba5_common import digest, encode
from z15_modules import catalog


def pack_points(points):
    return b64encode(zlib.compress(encode(points), level=9)).decode("ascii")



class Plan:
    def __init__(self, market, allocation, modules):
        if set(allocation) != {"families", "points"}:
            raise ValueError("invalid r6 allocation")
        self.families = tuple(map(tuple, allocation["families"]))
        decoder = zlib.decompressobj()
        raw = decoder.decompress(b64decode(allocation["points"], validate=True), 8 * 1024**2)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("invalid compressed r6 points")
        self.points = tuple(map(tuple, json.loads(raw)))
        self.market = market
        allowed = set(modules) | set(catalog(market))
        if (not self.points or len(set(self.points)) != len(self.points)
                or len(set(self.families)) != len(self.families)
                or not all(valid_family(combo, allowed) for combo in self.families)):
            raise ValueError("invalid or duplicate r6 families/points")
        for point in self.points:
            if len(point) != 4 or any(type(x) is not int for x in point):
                raise ValueError("invalid r6 coordinate")
            family, look, tick, top = point
            if not (0 <= family < len(self.families) and -160 <= tick <= 160 and 1 <= top <= 10):
                raise ValueError("r6 coordinate out of bounds")
            combo = self.families[family]
            varied = len(combo) < 7 or combo[0] == "k2_momentum"
            if not (5 <= look <= 60 if varied else look == 0):
                raise ValueError("invalid r6 observation window")

    def cell(self, ordinal, _modules):
        point, arm = divmod(ordinal, 7)
        family, look, tick, top = self.points[point]
        combo = self.families[family]
        values = dict(threshold=tick / 80, top_k=top)
        if look:
            values["lookback"] = look
        values["combination" if len(combo) >= 7 else "modules"] = list(combo)
        return values, arm

    def declaration(self):
        pin = digest(encode([self.families, self.points]))
        return dict(run_id="r6", market=self.market, points=len(self.points), sha256=pin)


def valid_family(combo, allowed):
    if combo in allowed or combo == ("k2_momentum", 1, False, "none", False, False, 1):
        return True
    if len(combo) != 9 or combo[:7] not in allowed or combo[:2] != ("k2_momentum", 1):
        return False
    axis, value = combo[7:]
    if axis == "atr":
        return combo[3] in ("none", "atr") and value in (1, 1.5, 2.5, 3, 4, 5)
    return axis == "hold" and value in (3, 5, 7, 15, 20, 30)
