"""Compute the minimum-cost monotonic mapping between cue and screen mark sequences."""
from statistics import median


def warp(reference, replay):
    n, m = len(reference), len(replay)
    table = [[float("inf")] * (m + 1) for _ in range(n + 1)]
    parents = {}
    table[0][0] = 0.0
    for i, origin in enumerate(reference, 1):
        for j, observed in enumerate(replay, 1):
            span_a = origin["ms"] - reference[0]["ms"]
            span_b = observed["ms"] - replay[0]["ms"]
            sample_cost = abs(origin["intensity"] - observed["intensity"]) + min(abs(span_a - span_b) / 1200, 1) * .35
            previous = min(((i - 1, j - 1), (i - 1, j), (i, j - 1)),
                           key=lambda link: table[link[0]][link[1]] + (0 if link == (i-1, j-1) else .12))
            penalty = 0 if previous == (i-1, j-1) else .12
            table[i][j] = table[previous[0]][previous[1]] + sample_cost + penalty
            parents[i, j] = previous
    mapping = []
    point = n, m
    while point != (0, 0):
        i, j = point
        mapping.append([i - 1, j - 1, replay[j-1]["ms"] - reference[i-1]["ms"]])
        point = parents[point]
    mapping.reverse()
    lags = [item[2] for item in mapping]
    estimated = median(lags)
    return {"average_cost": table[n][m] / len(mapping), "median_lag_ms": estimated,
            "maximum_jitter_ms": max(abs(actual - estimated) for actual in lags),
            "mapping": mapping}
