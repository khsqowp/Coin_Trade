"""Deterministic stratified enumeration of representative subsets."""
from itertools import islice
from math import comb, gcd

from ba5_common import digest, encode
from z27_worker import canonical


def unrank(rank, size, n):
    members = []
    for i in range(n):
        if not size:
            break
        width = comb(n-i-1, size-1)
        if rank < width:
            members.append(i)
            size -= 1
        else:
            rank -= width
    return members


def settings(roster):
    n = len(roster)
    groups = [group for _, group in roster]
    states = {}
    for size in range(2, min(8, n) + 1):
        total = comb(n, size)
        seed = digest(encode(["Z27/r14", size, roster]))
        step = int(seed[:16], 16) % total or 1
        while gcd(step, total) != 1:
            step += 1
        states[size] = total, step, int(seed[16:32], 16) % total
    for index in range(max(state[0] for state in states.values())):
        for size, (total, step, offset) in states.items():
            if index >= total:
                continue
            members = unrank((offset + index*step) % total, size, n)
            sizes = [sum(groups[j] == groups[i] for j in members) for i in members]
            for mode in (0, 1, 2, 3):
                if mode != 1 or min(sizes) != max(sizes):
                    yield canonical((mode, *members), groups)


def points(roster, limit):
    return list(islice(settings(roster), limit))
