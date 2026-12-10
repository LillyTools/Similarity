"""Independent implementation of recovered native Precise Pearson candidates.

Inputs are prepared one-dimensional feature arrays, not decoded PCM. This
module recreates the per-offset normalization and native result cleanup.
The native cross-product helper and audio feature builder are separate stages.
"""
from __future__ import annotations

import numpy as np


def _vector(values: np.ndarray, name: str) -> np.ndarray:
    data = np.asarray(values, dtype=np.float32)
    if data.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if data.size == 0:
        raise ValueError(f"{name} must not be empty")
    if not np.isfinite(data).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.ascontiguousarray(data, dtype=np.float32)


def correlate_pearson_candidates(data: np.ndarray, template: np.ndarray, *, dot_products: np.ndarray | None = None) -> np.ndarray:
    """Return one native-style Pearson candidate for each valid template offset.

    data has length N and must be at least as long as template (length M).
    Optional dot_products allows a CPU FFT/OpenCL backend to supply its sliding
    dot-product vector without changing the recovered Pearson normalization.

    numerator = M*dot[k] - sum_x[k]*sum_y
    var_x = max(M*sum_x2[k] - sum_x[k]**2, 0)
    var_y = max(M*sum_y2 - sum_y**2, 0)
    score = numerator / (sqrt(var_x) * sqrt(var_y))

    Non-finite division results become zero. The native output clamp is [-1, 1].
    Float64 intermediates are used for numerical stability; output is float32.
    """
    x32 = _vector(data, "data")
    y32 = _vector(template, "template")
    if y32.size > x32.size:
        raise ValueError("template must not be longer than data")

    x = x32.astype(np.float64, copy=False)
    y = y32.astype(np.float64, copy=False)
    m = int(y.size)
    count = x.size - m + 1

    prefix_x = np.empty(x.size + 1, dtype=np.float64)
    prefix_x2 = np.empty(x.size + 1, dtype=np.float64)
    prefix_x[0] = prefix_x2[0] = 0.0
    np.cumsum(x, dtype=np.float64, out=prefix_x[1:])
    np.cumsum(x * x, dtype=np.float64, out=prefix_x2[1:])
    starts = np.arange(count, dtype=np.int64)
    sum_x = prefix_x[starts + m] - prefix_x[starts]
    sum_x2 = prefix_x2[starts + m] - prefix_x2[starts]
    sum_y = float(np.sum(y, dtype=np.float64))
    sum_y2 = float(np.dot(y, y))

    if dot_products is None:
        dots = np.correlate(x, y, mode="valid")
    else:
        dots = np.asarray(dot_products, dtype=np.float64)
        if dots.ndim != 1 or dots.size != count:
            raise ValueError(f"dot_products must contain exactly {count} values")
        if not np.isfinite(dots).all():
            raise ValueError("dot_products must contain only finite values")

    numerator = m * dots - sum_x * sum_y
    var_x = m * sum_x2 - sum_x * sum_x
    var_y = max(m * sum_y2 - sum_y * sum_y, 0.0)
    np.maximum(var_x, 0.0, out=var_x)
    denominator = np.sqrt(var_x) * np.sqrt(var_y)

    scores = np.zeros(count, dtype=np.float64)
    valid = denominator > 0.0
    scores[valid] = numerator[valid] / denominator[valid]
    scores[~np.isfinite(scores)] = 0.0
    np.clip(scores, -1.0, 1.0, out=scores)
    return scores.astype(np.float32)



def correlate_pearson_candidates_auto(
    data: np.ndarray,
    template: np.ndarray,
    *,
    mode: int = 0,
) -> tuple[np.ndarray, object]:
    """Select a direct/full/tiled dot-product route, then apply native Pearson.

    The route planner mirrors the observed policy of native dispatch target 5,
    but the selected dot-product implementations are independent NumPy/SciPy
    implementations. Inputs must already be prepared feature arrays.
    """
    from .fft_correlation import adaptive_cross_correlation_sums

    dots, plan = adaptive_cross_correlation_sums(data, template, mode=mode)
    scores = correlate_pearson_candidates(data, template, dot_products=dots)
    return scores, plan
