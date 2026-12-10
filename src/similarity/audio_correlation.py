"""CPU reference implementation of Pearson-normalized cross-correlation.

The operation scans a short feature sequence (template) across a longer feature
sequence (signal), returning one normalized score for every valid alignment.
It is suitable for comparing already-decoded, already-featured audio data. It
is not an audio decoder or a complete acoustic-fingerprint extractor.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class MatchResult:
    """Best alignment found in a correlation score vector."""

    offset: int
    score: float


def _as_audio_vector(values: np.ndarray, name: str) -> np.ndarray:
    array = np.asarray(values, dtype=np.float32)
    if array.ndim != 1:
        raise ValueError(f"{name} must be a one-dimensional array")
    if array.size == 0:
        raise ValueError(f"{name} must not be empty")
    if not np.isfinite(array).all():
        raise ValueError(f"{name} contains NaN or infinity")
    return np.ascontiguousarray(array)


def normalized_cross_correlation(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    epsilon: float = 1e-12,
) -> np.ndarray:
    """Return Pearson-normalized correlation for all valid template offsets.

    The result is in [-1, 1]. Constant or numerically flat windows are assigned
    a score of 0 instead of producing NaN/Inf. Inputs are feature sequences;
    callers may pass decoded samples or spectral features.
    """
    x = _as_audio_vector(signal, "signal").astype(np.float64, copy=False)
    y = _as_audio_vector(template, "template").astype(np.float64, copy=False)
    if y.size > x.size:
        raise ValueError("template cannot be longer than signal")
    if epsilon <= 0 or not np.isfinite(epsilon):
        raise ValueError("epsilon must be a positive finite number")

    window = int(y.size)
    count = x.size - window + 1
    dot = np.correlate(x, y, mode="valid")

    prefix_sum = np.empty(x.size + 1, dtype=np.float64)
    prefix_square_sum = np.empty(x.size + 1, dtype=np.float64)
    prefix_sum[0] = 0.0
    prefix_square_sum[0] = 0.0
    np.cumsum(x, dtype=np.float64, out=prefix_sum[1:])
    np.cumsum(x * x, dtype=np.float64, out=prefix_square_sum[1:])

    starts = np.arange(count, dtype=np.int64)
    sum_x = prefix_sum[starts + window] - prefix_sum[starts]
    sum_x2 = prefix_square_sum[starts + window] - prefix_square_sum[starts]
    sum_y = float(np.sum(y, dtype=np.float64))
    sum_y2 = float(np.dot(y, y))
    mean_y = sum_y / window
    variance_y = sum_y2 - (sum_y * sum_y / window)

    covariance = dot - (sum_x * mean_y)
    variance_x = sum_x2 - ((sum_x * sum_x) / window)
    denominator_squared = variance_x * variance_y

    scores = np.zeros(count, dtype=np.float64)
    valid = (variance_x > epsilon) & (variance_y > epsilon) & (denominator_squared > epsilon)
    scores[valid] = covariance[valid] / np.sqrt(denominator_squared[valid])
    np.clip(scores, -1.0, 1.0, out=scores)
    return scores.astype(np.float32)


def best_match(scores: np.ndarray, *, absolute: bool = False) -> MatchResult:
    """Return the highest-scoring alignment from a correlation vector."""
    values = np.asarray(scores, dtype=np.float32)
    if values.ndim != 1 or values.size == 0:
        raise ValueError("scores must be a non-empty one-dimensional array")
    if not np.isfinite(values).all():
        raise ValueError("scores contains NaN or infinity")
    target = np.abs(values) if absolute else values
    offset = int(np.argmax(target))
    return MatchResult(offset=offset, score=float(values[offset]))
