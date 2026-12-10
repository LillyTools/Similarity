"""Independent reconstruction of the native 12-slot positive Pearson stage."""
from __future__ import annotations
import numpy as np
from .precise_window_stats import prepare_sliding_feature_statistics

def _finite_vector(values: np.ndarray, name: str) -> np.ndarray:
    vector = np.asarray(values, dtype=np.float32)
    if vector.ndim != 1 or vector.size == 0:
        raise ValueError(f"{name} must be a non-empty one-dimensional vector")
    if not np.isfinite(vector).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.ascontiguousarray(vector, dtype=np.float32)

def compose_precise_slot_candidates(dot_products, template_length, center_vector, center_scalar, scale_vector, scale_scalar):
    """Apply the native float32 sequence to already-prepared operands."""
    if isinstance(template_length, bool) or not isinstance(template_length, (int, np.integer)):
        raise TypeError("template_length must be an integer")
    if template_length <= 0:
        raise ValueError("template_length must be positive")
    dots = _finite_vector(dot_products, "dot_products")
    center = _finite_vector(center_vector, "center_vector")
    scale = _finite_vector(scale_vector, "scale_vector")
    if dots.size != center.size or dots.size != scale.size:
        raise ValueError("all candidate vectors must have the same length")
    if not np.isfinite(center_scalar) or not np.isfinite(scale_scalar):
        raise ValueError("center_scalar and scale_scalar must be finite")
    reciprocal = np.float32(np.float32(1.0) / np.float32(template_length))
    candidates = np.multiply(dots, reciprocal, dtype=np.float32)
    centered = np.multiply(center, np.float32(center_scalar), dtype=np.float32)
    np.subtract(candidates, centered, out=candidates)
    np.multiply(candidates, scale, out=candidates)
    np.multiply(candidates, np.float32(scale_scalar), out=candidates)
    np.maximum(candidates, np.float32(0.0), out=candidates)
    np.minimum(candidates, np.float32(1.0), out=candidates)
    return candidates

def native_slot_pearson_candidates(search_features, reference_features, *, window_length=300, dot_products=None):
    """Calculate one direction of the native 12-slot candidate vector.

    The reference is center-aligned at floor((len(reference)-M)/2). The search
    stream is scanned at every valid offset. Rolling means and inverse standard
    deviations are built for both streams by helper 0x1408f06e0.

    candidate[k] = clamp(Pearson(search[k:k+M], centered_reference_window), 0, 1)

    dot_products may be raw sliding dot products from a CPU FFT or OpenCL FFT.
    """
    search = _finite_vector(search_features, "search_features")
    reference = _finite_vector(reference_features, "reference_features")
    if isinstance(window_length, bool) or not isinstance(window_length, (int, np.integer)):
        raise TypeError("window_length must be an integer")
    if window_length <= 0:
        raise ValueError("window_length must be positive")
    if search.size < window_length or reference.size < window_length:
        raise ValueError("both streams must be at least window_length samples")
    width = int(window_length)
    search_stats = prepare_sliding_feature_statistics(search, width)
    reference_stats = prepare_sliding_feature_statistics(reference, width)
    reference_start = (reference.size - width) // 2
    ref_mean = float(reference_stats.window_mean[reference_start])
    ref_inverse_std = float(reference_stats.inverse_standard_deviation[reference_start])
    if dot_products is None:
        reference_window = reference[reference_start:reference_start + width]
        dots = np.correlate(search.astype(np.float64), reference_window.astype(np.float64), mode="valid")
    else:
        dots = dot_products
    return compose_precise_slot_candidates(
        dots, width, search_stats.window_mean, ref_mean,
        search_stats.inverse_standard_deviation, ref_inverse_std,
    )
