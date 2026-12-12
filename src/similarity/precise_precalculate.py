"""Recovered byte-to-float and rolling-stat preparation for Precise 12-slot data.

Native CalculatePrecise widens each of twelve byte descriptors to float32,
then prepares rolling mean and inverse-standard-deviation vectors for each
slot. This module exposes that preprocessing step independently from pairwise
candidate generation.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .precise_aggregation import Precise12Result, precise_12_slot_bidirectional_score
from .precise_slot_candidates import compose_precise_slot_candidates
from .precise_window_stats import SlidingFeatureStatistics, prepare_sliding_feature_statistics

PRECISE_PRECALCULATE_SLOT_COUNT = 12
PRECISE_PRECALCULATE_DEFAULT_WINDOW = 300


@dataclass(frozen=True, slots=True)
class PrecisePrecalculatedSlots:
    """One side's twelve float descriptors and native-style rolling stats."""

    feature_vectors: tuple[np.ndarray, ...]
    statistics: tuple[SlidingFeatureStatistics, ...]
    window_length: int

    @property
    def slot_count(self) -> int:
        return len(self.feature_vectors)


@dataclass(frozen=True, slots=True)
class PrecisePrecalculatedComparison:
    """Bidirectional comparison result from two pre-calculated 12-slot sets."""

    aggregation: Precise12Result
    forward_candidate_scores: np.ndarray
    reverse_candidate_scores: np.ndarray

    @property
    def score(self) -> float:
        return self.aggregation.score


def _byte_descriptor(values: np.ndarray, name: str) -> np.ndarray:
    raw = np.asarray(values)
    if raw.ndim != 1 or raw.size == 0:
        raise ValueError(f"{name} must be a non-empty one-dimensional descriptor")

    if raw.dtype.kind == "f":
        if not np.isfinite(raw).all():
            raise ValueError(f"{name} must contain only finite values")
        if np.any(raw < 0.0) or np.any(raw > 255.0):
            raise ValueError(f"{name} values must be in the byte range [0, 255]")
        if np.any(raw != np.floor(raw)):
            raise ValueError(f"{name} must contain integer-valued byte features")
    elif raw.dtype.kind in "iu":
        if raw.size and (np.min(raw) < 0 or np.max(raw) > 255):
            raise ValueError(f"{name} values must be in the byte range [0, 255]")
    else:
        raise TypeError(f"{name} must contain integer byte values")

    # The native 0x140001ce0 conversion is unsigned-byte -> float32.
    return np.ascontiguousarray(raw.astype(np.uint8, copy=False).astype(np.float32))


def _slot_rows(values: Sequence[np.ndarray] | np.ndarray) -> tuple[np.ndarray, ...]:
    if isinstance(values, np.ndarray):
        if values.ndim != 2:
            raise ValueError("slot matrix must have shape (12, feature_count)")
        if values.shape[0] != PRECISE_PRECALCULATE_SLOT_COUNT:
            raise ValueError("slot matrix must contain exactly 12 rows")
        rows = tuple(values[index] for index in range(PRECISE_PRECALCULATE_SLOT_COUNT))
    else:
        try:
            if len(values) != PRECISE_PRECALCULATE_SLOT_COUNT:
                raise ValueError("slot sequence must contain exactly 12 descriptors")
            rows = tuple(values)
        except TypeError as exc:
            raise TypeError("slots must be a (12, N) matrix or a 12-item sequence") from exc

    converted = tuple(
        _byte_descriptor(row, f"slots[{index}]")
        for index, row in enumerate(rows)
    )
    lengths = {row.size for row in converted}
    if len(lengths) != 1:
        raise ValueError("all twelve descriptors must have the same length")
    return converted


def prepare_precise_precalculate_slots(
    slots: Sequence[np.ndarray] | np.ndarray,
    *,
    window_length: int = PRECISE_PRECALCULATE_DEFAULT_WINDOW,
) -> PrecisePrecalculatedSlots:
    """Widen twelve byte descriptors and calculate their rolling statistics.

    The native preprocessing path:
      1. converts each unsigned-byte feature descriptor to float32;
      2. uses a rolling window of M=300 in this executable;
      3. calculates rolling mean and mean-square values, both divided by M;
      4. calculates variance = max(mean_square - mean**2, 1e-6);
      5. stores inverse standard deviation = 1/sqrt(variance).

    This is an independent reference. The current rolling-stat helper uses
    float64 prefix sums for stable accumulation and therefore does not claim
    bit-identical SIMD/IPP results.
    """
    if isinstance(window_length, bool) or not isinstance(window_length, (int, np.integer)):
        raise TypeError("window_length must be an integer")
    width = int(window_length)
    if width <= 0:
        raise ValueError("window_length must be positive")

    features = _slot_rows(slots)
    if features[0].size < width:
        raise ValueError("every descriptor must be at least window_length samples long")

    statistics = tuple(
        prepare_sliding_feature_statistics(vector, width)
        for vector in features
    )
    return PrecisePrecalculatedSlots(
        feature_vectors=features,
        statistics=statistics,
        window_length=width,
    )


def _directional_slot_candidates(
    search: PrecisePrecalculatedSlots,
    reference: PrecisePrecalculatedSlots,
) -> np.ndarray:
    if search.window_length != reference.window_length:
        raise ValueError("both pre-calculated inputs must use the same window length")

    width = search.window_length
    rows: list[np.ndarray] = []
    for index in range(PRECISE_PRECALCULATE_SLOT_COUNT):
        search_features = search.feature_vectors[index]
        reference_features = reference.feature_vectors[index]
        reference_stats = reference.statistics[index]
        search_stats = search.statistics[index]

        centered_start = (reference_features.size - width) // 2
        reference_window = reference_features[centered_start:centered_start + width]
        dots = np.correlate(
            search_features.astype(np.float64),
            reference_window.astype(np.float64),
            mode="valid",
        )
        candidate = compose_precise_slot_candidates(
            dots,
            width,
            search_stats.window_mean,
            float(reference_stats.window_mean[centered_start]),
            search_stats.inverse_standard_deviation,
            float(reference_stats.inverse_standard_deviation[centered_start]),
        )
        rows.append(candidate)

    return np.stack(rows, axis=0).astype(np.float32, copy=False)


def compare_precise_precalculated_slots(
    first: PrecisePrecalculatedSlots,
    second: PrecisePrecalculatedSlots,
) -> PrecisePrecalculatedComparison:
    """Run the native-style bidirectional comparison on pre-calculated slots.

    This mirrors the two calls to the native 12-slot comparison wrapper:
    one direction uses first as the search side, then the inputs are reversed.
    Each slot's reference window is center-aligned at floor((N-M)/2).
    """
    if first.slot_count != PRECISE_PRECALCULATE_SLOT_COUNT:
        raise ValueError("first must contain exactly twelve prepared slots")
    if second.slot_count != PRECISE_PRECALCULATE_SLOT_COUNT:
        raise ValueError("second must contain exactly twelve prepared slots")
    if first.window_length != second.window_length:
        raise ValueError("both pre-calculated inputs must use the same window length")

    forward = _directional_slot_candidates(first, second)
    reverse = _directional_slot_candidates(second, first)
    aggregation = precise_12_slot_bidirectional_score(forward, reverse)
    return PrecisePrecalculatedComparison(
        aggregation=aggregation,
        forward_candidate_scores=forward,
        reverse_candidate_scores=reverse,
    )
