"""Load the bounded and disjoint Z37 research inputs."""
from dataclasses import dataclass

from ba5_common import data
from z37_data import btc_spot, presample, train
from z43_model import features, outcomes


@dataclass(frozen=True)
class Market:
    panel: object
    spot: object
    values: object
    ready: object
    ranks: object
    returns: object
    audit: dict


def prepare(source, panel, spot, audit):
    values, ready = features(source, panel, spot)
    if values.shape != (*ready.shape, 49):
        raise ValueError("Z43 feature contract")
    ranks, returns = outcomes(panel, ready)
    return Market(panel, spot, values, ready, ranks, returns, audit)


def load(sample):
    data("cache")
    source, panel, _, audit = {"train": train, "early": presample}[sample]()
    spot, pin = btc_spot(panel.dates)
    return prepare(source, panel, spot, dict(audit, spot_sha=pin))
