"""Decode an ordered seven-scenario r5 declaration."""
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
            raise ValueError("invalid r5 allocation")
        self.families = tuple(map(tuple, allocation["families"]))
        decoder = zlib.decompressobj()
        raw = decoder.decompress(b64decode(allocation["points"], validate=True), 8 * 1024**2)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("invalid compressed r5 points")
        self.points = tuple(map(tuple, json.loads(raw)))
        self.market = market
        allowed = set(modules) | set(catalog(market))
        if (not self.points or len(set(self.points)) != len(self.points)
                or len(set(self.families)) != len(self.families)
                or not set(self.families) <= allowed):
            raise ValueError("invalid or duplicate r5 families/points")
        for point in self.points:
            if len(point) != 4 or any(type(x) is not int for x in point):
                raise ValueError("invalid r5 coordinate")
            family, look, tick, top = point
            if not (0 <= family < len(self.families) and -160 <= tick <= 160 and 1 <= top <= 10):
                raise ValueError("r5 coordinate out of bounds")
            combo = self.families[family]
            varied = len(combo) != 7 or combo[0] == "k2_momentum"
            if not (5 <= look <= 60 if varied else look == 0):
                raise ValueError("invalid r5 observation window")

    def cell(self, ordinal, _modules):
        point, arm = divmod(ordinal, 7)
        family, look, tick, top = self.points[point]
        combo = self.families[family]
        values = dict(threshold=tick / 80, top_k=top)
        if look:
            values["lookback"] = look
        values["combination" if len(combo) == 7 else "modules"] = list(combo)
        return values, arm

    def declaration(self):
        pin = digest(encode([self.families, self.points]))
        return dict(run_id="r5", market=self.market, points=len(self.points), sha256=pin)
