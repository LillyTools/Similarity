"""Independent implementation of recovered 12-slot rolling statistics.

The native helper 0x1408f06e0 builds rolling first- and second-moment arrays,
normalizes both using a caller-derived divisor, then computes a variance-like
array and its inverse standard deviation. The divisor remains explicit because
its complete caller-side semantic mapping has not yet been traced.
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True, slots=True)
class SlidingFeatureStatistics:
    window_mean: np.ndarray
    inverse_standard_deviation: np.ndarray
    variance: np.ndarray


def prepare_sliding_feature_statistics(
    values: np.ndarray,
    window_length: int,
    normalization_divisor: float,
    *,
    variance_floor: float = 1e-6,
) -> SlidingFeatureStatistics:
    """Build the rolling mean-like and inverse-standard-deviation arrays.

    For each valid window:
        mean = sum(window) / normalization_divisor
        mean_square = sum(window**2) / normalization_divisor
        variance = max(mean_square - mean**2, variance_floor)
        inverse_std = 1 / sqrt(variance)

    The native helper calculates rolling sums, divides both moment arrays by
    one caller-derived scalar, floors the resulting variance-like values at
    1e-6, then takes square root and reciprocal. Float64 prefix sums are used
    here for a stable independent reference; returned arrays are float32.
    """
    data = np.asarray(values, dtype=np.float32)
    if data.ndim != 1 or data.size == 0:
        raise ValueError("values must be a non-empty one-dimensional array")
    if not np.isfinite(data).all():
        raise ValueError("values must contain only finite values")
    if isinstance(window_length, bool) or not isinstance(window_length, (int, np.integer)):
        raise TypeError("window_length must be an integer")
    if window_length <= 0 or window_length > data.size:
        raise ValueError("window_length must be in [1, len(values)]")
    if not np.isfinite(normalization_divisor) or normalization_divisor <= 0:
        raise ValueError("normalization_divisor must be positive and finite")
    if not np.isfinite(variance_floor) or variance_floor <= 0:
        raise ValueError("variance_floor must be positive and finite")

    x = data.astype(np.float64, copy=False)
    width = int(window_length)
    prefix = np.empty(x.size + 1, dtype=np.float64)
    prefix_sq = np.empty(x.size + 1, dtype=np.float64)
    prefix[0] = 0.0
    prefix_sq[0] = 0.0
    np.cumsum(x, dtype=np.float64, out=prefix[1:])
    np.cumsum(x * x, dtype=np.float64, out=prefix_sq[1:])
    starts = np.arange(x.size - width + 1, dtype=np.int64)
    window_sums = prefix[starts + width] - prefix[starts]
    window_square_sums = prefix_sq[starts + width] - prefix_sq[starts]

    divisor = float(np.float32(normalization_divisor))
    means = (window_sums / divisor).astype(np.float32)
    mean_squares = (window_square_sums / divisor).astype(np.float32)
    variance = np.subtract(mean_squares, means * means, dtype=np.float32)
    np.maximum(variance, np.float32(variance_floor), out=variance)
    standard_deviation = np.sqrt(variance, dtype=np.float32)
    inverse_std = np.divide(np.float32(1.0), standard_deviation, dtype=np.float32)

    return SlidingFeatureStatistics(
        window_mean=means,
        inverse_standard_deviation=inverse_std,
        variance=variance,
    )
