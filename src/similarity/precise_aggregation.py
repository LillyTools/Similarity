"""Independent implementation of the recovered native Precise reducers.

Inputs to these functions are the per-alignment candidate arrays produced by
an upstream correlation routine. They are not decoded audio and they are not
feature extractors. The equations mirror the native add/max/mean/reduction
flow recovered from the uploaded Similarity.exe disassembly.

The upstream CorrelatePearson / per-slot candidate equations remain separate
and are not claimed to be reconstructed here.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


PRECISE_23_PARTS = 23
PRECISE_12_SLOTS = 12
PRECISE_23_SCALE = np.float32(1.0 / 23.0)
PRECISE_12_SCALE = np.float32(1.0 / 12.0)
SCORE_EPSILON = np.float32(1e-6)


@dataclass(frozen=True, slots=True)
class DirectionMetrics:
    """Two metrics calculated for one set of corresponding feature segments."""

    aligned_average_peak: float
    mean_of_segment_peaks: float
    segment_peaks: np.ndarray
    accumulated_candidates: np.ndarray


@dataclass(frozen=True, slots=True)
class Precise23Result:
    """Recovered 23-part aggregation and final score components."""

    score: float
    aligned_average_peak: float
    mean_of_segment_peaks: float
    segment_peaks: np.ndarray
    accumulated_candidates: np.ndarray


@dataclass(frozen=True, slots=True)
class Precise12Result:
    """Recovered bidirectional 12-slot aggregation and final score components."""

    score: float
    forward: DirectionMetrics
    reverse: DirectionMetrics


def _candidate_matrix(values: np.ndarray, expected_rows: int, name: str) -> np.ndarray:
    matrix = np.asarray(values, dtype=np.float32)
    if matrix.ndim != 2:
        raise ValueError(f"{name} must be a 2D array (segments, candidate offsets)")
    if matrix.shape[0] != expected_rows:
        raise ValueError(f"{name} must contain exactly {expected_rows} segments")
    if matrix.shape[1] == 0:
        raise ValueError(f"{name} must contain at least one candidate offset")
    if not np.isfinite(matrix).all():
        raise ValueError(f"{name} contains NaN or infinity; sanitize upstream first")
    return np.ascontiguousarray(matrix)


def _direction_metrics(candidate_scores: np.ndarray, scale: np.float32) -> DirectionMetrics:
    """Apply the observed per-row MAX, in-place row SUM, then MAX reduction."""
    # The native helper records one maximum from every row before combining it
    # with the common aligned-candidate accumulator.
    peaks = np.max(candidate_scores, axis=1).astype(np.float32, copy=False)

    # Native 0x140001c80 is an elementwise in-place float-array addition. Keep
    # the same row-by-row accumulation order rather than using a tree reduction.
    accumulated = np.zeros(candidate_sc