"""Independent implementation of the recovered native 12-slot candidate stage.

This function starts after the native cross-product helper has produced raw
sliding dot products. It mirrors the observed SIMD operation order without
assigning unsupported statistical meanings to the additional input vectors.
"""
from __future__ import annotations

import numpy as np


def _finite_vector(values: np.ndarray, name: str) -> np.ndarray:
    vector = np.asarray(values, dtype=np.float32)
    if vector.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if vector.size == 0:
        raise ValueError(f"{name} must not be empty")
    if not np.isfinite(vector).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.ascontiguousarray(vector, dtype=np.float32)


def compose_precise_slot_candidates(
    dot_products: np.ndarray,
    template_length: int,
    center_vector: np.ndarray,
    center_scalar: float,
    scale_vector: np.ndarray,
    scale_scalar: float,
) -> np.ndarray:
    """Build one descriptor slot candidate vector using native operation order.

    The disassembled call sequence establishes these float32 operations:

        candidates = dot_products * float32(1 / template_length)
        candidates -= center_vector * center_scalar
        candidates *= scale_vector
        candidates *= scale_scalar
        candidates = max(candidates, 0)
        candidates = min(candidates, 1.25)

    The four center/scale operands are deliberately named neutrally. Their
    exact statistical or feature meanings have not yet been proven from the
    executable. This reconstructs the candidate stage, not feature extraction.
    """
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

    # Native path first forms a float32 reciprocal and then scales the vector.
    reciprocal = np.float32(np.float32(1.0) / np.float32(template_length))
    candidates = np.multiply(dots, reciprocal, dtype=np.float32)

    centered = np.multiply(center, np.float32(center_scalar), dtype=np.float32)
    np.subtract(candidates, centered, out=candidates)
    np.multiply(candidates, scale, out=candidates)
    np.multiply(candidates, np.float32(scale_scalar), out=candidates)
    np.maximum(candidates, np.float32(0.0), out=candidates)
    np.minimum(candidates, np.float32(1.25), out=candidates)
    return candidates
