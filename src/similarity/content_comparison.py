"""Independent reference for the three-part CompareFile feature score.

The native helper at 0x1409073d0 compares a global weighted spectrum, a
100-value Skeleton descriptor, and a 10-value FFTDeflection descriptor.
The three scalar correlations are absolute-valued and combined with weights
0.6, 0.2, and 0.2 under a square root.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

CONTENT_GLOBAL_SPECTRUM_LENGTH = 2048
CONTENT_SKELETON_LENGTH = 100
CONTENT_DEFLECTION_LENGTH = 10

CONTENT_GLOBAL_SPECTRUM_WEIGHT = np.float32(0.6000000238418579)
CONTENT_SKELETON_WEIGHT = np.float32(0.20000000298023224)
CONTENT_DEFLECTION_WEIGHT = np.float32(0.20000000298023224)


@dataclass(frozen=True, slots=True)
class ContentComparison:
    """Native-like comparison output and its three component correlations."""

    score: np.float32
    global_spectrum_correlation: np.float32
    skeleton_correlation: np.float32
    deflection_correlation: np.float32

    @property
    def absolute_component_correlations(self) -> tuple[np.float32, np.float32, np.float32]:
        return (
            np.float32(abs(self.global_spectrum_correlation)),
            np.float32(abs(self.skeleton_correlation)),
            np.float32(abs(self.deflection_correlation)),
        )


def native_scalar_pearson(first: np.ndarray, second: np.ndarray) -> np.float32:
    """Reference the scalar helper at 0x1408fbae0.

    For n samples:
        numerator = n*dot(x,y) - sum(x)*sum(y)
        var_x = max(n*sum(x*x) - sum(x)^2, 0)
        var_y = max(n*sum(y*y) - sum(y)^2, 0)
        r = numerator / (sqrt(var_x)*sqrt(var_y))

    The native exceptional cases are important:
    - both variances zero -> 1.0;
    - exactly one variance zero -> 0.0;
    - invalid/non-finite division -> 0.0;
    - otherwise clamp Pearson to [-1, 1].

    This is a formula-level reference using float64 reductions. The original
    uses CPU-dispatched float32/IPP arithmetic, so final low bits may differ.
    """
    x32 = np.asarray(first, dtype=np.float32)
    y32 = np.asarray(second, dtype=np.float32)
    if x32.ndim != 1 or y32.ndim != 1:
        raise ValueError("Pearson inputs must be one-dimensional")
    if x32.size == 0 or x32.size != y32.size:
        raise ValueError("Pearson inputs must have the same non-zero length")
    if not np.isfinite(x32).all() or not np.isfinite(y32).all():
        raise ValueError("Pearson inputs must contain only finite values")

    x = x32.astype(np.float64)
    y = y32.astype(np.float64)
    n = int(x.size)

    sum_x = float(np.sum(x, dtype=np.float64))
    sum_y = float(np.sum(y, dtype=np.float64))
    sum_x2 = float(np.dot(x, x))
    sum_y2 = float(np.dot(y, y))
    dot_xy = float(np.dot(x, y))

    numerator = n * dot_xy - sum_x * sum_y
    variance_x = max(n * sum_x2 - sum_x * sum_x, 0.0)
    variance_y = max(n * sum_y2 - sum_y * sum_y, 0.0)

    if variance_x == 0.0 and variance_y == 0.0:
        return np.float32(1.0)
    if variance_x == 0.0 or variance_y == 0.0:
        return np.float32(0.0)

    denominator = np.sqrt(variance_x) * np.sqrt(variance_y)
    if not np.isfinite(denominator) or denominator <= 0.0:
        return np.float32(0.0)

    score = numerator / denominator
    if not np.isfinite(score):
        return np.float32(0.0)
    return np.float32(np.clip(score, -1.0, 1.0))


def _component_vector(values: np.ndarray, expected_length: int, name: str) -> np.ndarray:
    data = np.asarray(values, dtype=np.float32)
    if data.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if data.size != expected_length:
        raise ValueError(f"{name} must contain exactly {expected_length} values")
    if not np.isfinite(data).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.ascontiguousarray(data, dtype=np.float32)


def compare_content_features(
    first_global_spectrum: np.ndarray,
    second_global_spectrum: np.ndarray,
    first_skeleton: np.ndarray,
    second_skeleton: np.ndarray,
    first_deflection: np.ndarray,
    second_deflection: np.ndarray,
) -> ContentComparison:
    """Calculate the native three-component CompareFile feature score.

    Expected descriptor lengths are 2048 global-spectrum values, 100
    Skeleton values, and 10 FFTDeflection values. The native helper returns
    zero when either feature object is absent or either global spectrum does
    not contain exactly 2048 float values. This explicit API receives arrays,
    so callers represent a missing feature object/global vector by passing an
    empty global vector; in that case the result is all zeros.

    Formula, preserving the native float32 weighting order:
        score = min(1, sqrt(
            0.6*abs(r_global)^2 +
            0.2*abs(r_skeleton)^2 +
            0.2*abs(r_deflection)^2
        ))
    """
    first_global = np.asarray(first_global_spectrum, dtype=np.float32)
    second_global = np.asarray(second_global_spectrum, dtype=np.float32)
    if (
        first_global.ndim != 1
        or second_global.ndim != 1
        or first_global.size != CONTENT_GLOBAL_SPECTRUM_LENGTH
        or second_global.size != CONTENT_GLOBAL_SPECTRUM_LENGTH
    ):
        zero = np.float32(0.0)
        return ContentComparison(zero, zero, zero, zero)

    first_global = _component_vector(
        first_global, CONTENT_GLOBAL_SPECTRUM_LENGTH, "first_global_spectrum"
    )
    second_global = _component_vector(
        second_global, CONTENT_GLOBAL_SPECTRUM_LENGTH, "second_global_spectrum"
    )
    first_sk = _component_vector(
        first_skeleton, CONTENT_SKELETON_LENGTH, "first_skeleton"
    )
    second_sk = _component_vector(
        second_skeleton, CONTENT_SKELETON_LENGTH, "second_skeleton"
    )
    first_def = _component_vector(
        first_deflection, CONTENT_DEFLECTION_LENGTH, "first_deflection"
    )
    second_def = _component_vector(
        second_deflection, CONTENT_DEFLECTION_LENGTH, "second_deflection"
    )

    global_corr = np.float32(
        abs(native_scalar_pearson(first_global, second_global))
    )
    skeleton_corr = np.float32(
        abs(native_scalar_pearson(first_sk, second_sk))
    )
    deflection_corr = np.float32(
        abs(native_scalar_pearson(first_def, second_def))
    )

    global_term = np.float32(
        np.float32(global_corr * CONTENT_GLOBAL_SPECTRUM_WEIGHT) * global_corr
    )
    skeleton_term = np.float32(
        np.float32(skeleton_corr * CONTENT_SKELETON_WEIGHT) * skeleton_corr
    )
    deflection_term = np.float32(
        np.float32(deflection_corr * CONTENT_DEFLECTION_WEIGHT) * deflection_corr
    )
    total = np.float32(
        np.float32(global_term + skeleton_term) + deflection_term
    )
    score = np.float32(np.sqrt(max(float(total), 0.0)))
    score = np.float32(min(float(score), 1.0))

    return ContentComparison(
        score=score,
        global_spectrum_correlation=global_corr,
        skeleton_correlation=skeleton_corr,
        deflection_correlation=deflection_corr,
    )
