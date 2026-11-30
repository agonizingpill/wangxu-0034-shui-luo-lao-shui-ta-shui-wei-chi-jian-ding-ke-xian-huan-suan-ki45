"""Construct a monotone PCHIP curve and disallow extrapolation beyond checked marks."""
from hashlib import sha256
import json

import numpy as np
from scipy.interpolate import PchipInterpolator

from core.errors import DomainError


def fingerprint(rows):
    return sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()


def build(rows, limits):
    x = np.array([float(point["tick"]) for point in rows])
    y = np.array([float(point["certified_mm"]) for point in rows])
    if len(x) < 5 or np.any(np.diff(y) <= 0):
        raise DomainError(409, "Need five ordered rod heights with no reversed or repeated levels")
    if y[0] > limits["low_level_mm"] or y[-1] < limits["high_level_mm"]:
        raise DomainError(409, "Reference coverage misses the tower's approved level range")
    interp = PchipInterpolator(x, y, extrapolate=False)
    return {
        "method": "pchip", "reference_count": len(rows), "reference_sha256": fingerprint(rows),
        "ticks": x.tolist(), "segment_coefficients": interp.c.T.tolist(), "level_span_mm": [float(y[0]), float(y[-1])],
    }


def convert(model, tick):
    ticks = model["ticks"]
    if not ticks[0] <= tick <= ticks[-1]:
        raise DomainError(409, "Observed graduation is outside the reference coverage")
    interval = min(len(ticks) - 2, int(np.searchsorted(ticks, tick, side="right")) - 1)
    offset = tick - ticks[interval]
    return float(np.polyval(model["segment_coefficients"][interval], offset))
