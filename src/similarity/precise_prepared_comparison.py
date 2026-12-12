"""Pairwise comparison of already-prepared Similarity Precise feature data.

This module joins the recovered per-candidate math to the recovered aggregation
stages. It does not decode PCM or build the upstream FFT/descriptor features.
The 23-part and 12-slot layouts are kept separate because the executable has
two distinct prepared-data paths and their semantic relationship is unresolved.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .native_pearson import correlate_pearson_candidates
from .precise_aggregation import (
    Precise12Result,
    Precise23Result,
    precise_12_slot_bidirectional_score,
    precise_23_part_score,
)
from .precise_slot_candidates import native_slot_pearson_candidates

PRECISE_23_PARTS = 23
PRECISE_12_SLOTS = 12
NATIVE_SLOT_WINDOW_LENGTH = 300


@dataclass(frozen=True, slots=True)
class Prepared23Comparison:
    """Result for the native 23-part prepared-vector comparison path."""

    aggregation: Precise23Result
    candidate_scores: np.ndarray
    data_part_length: int
    template_part_length: int
    ignored_data_tail: int
    ignored_template_tail: int
    inputs_swapped: bool

    @property
    def score(self) -> float:
        return self.aggregation.score


@dataclass(frozen=True, slots=True)
class Prepared12Comparison:
    """Result for the native bidirectional 12-slot prepared-feature path."""

    aggregation: Precise12Result
    forward_candidate_scores: np.ndarray
    reverse_candidate_scores: np.ndarray

    @property
    def score(self) -> float:
        return self.aggregation.score


def _feature_vector(values: np.ndarray, name: str) -> np.ndarray:
    result = np.asarray(values, dtype=np.float32)
    if result.ndim != 1 or result.size == 0:
        raise ValueError(f"{name} must be a non-empty one-dimensional vector")
    if not np.isfinite(result).all():
        raise ValueError(f"{name} must contain only finite values")
    return np.ascontiguousarray(result)


def compare_prepared_23_part_features(
    first: np.ndarray,
    second: np.ndarray,
) -> Prepared23Comparison:
    """Compare two prepared feature vectors using the recovered 23-part path.

    The native helper chooses the longer vector as data and the shorter as
    template, divides each length by 23 using integer floor division, then
    compares corresponding contiguous partitions. Any remainder after the
    23 complete partitions is not included in this path.

    For each partition p:
        C[p] = CorrelatePearson(data[p*LD:(p+1)*LD],
                                template[p*LT:(p+1)*LT])

    The 23 candidate vectors are passed to the independently reconstructed
    native add/max/mean reducer. Inputs must already be prepared feature
    vectors; they are not decoded audio or raw PCM samples.
    """
    left = _feature_vector(first, "first")
    right = _feature_vector(second, "second")

    swapped = left.size < right.size
    data, template = (right, left) if swapped else (left, right)

    data_part_length = data.size // PRECISE_23_PARTS
    template_part_length = template.size // PRECISE_23_PARTS
    if data_part_length <= 0 or template_part_length <= 0:
        raise ValueError("both feature vectors must contain at least 23 samples")
    if data_part_length < template_part_length:
        # This should only be possible for unusual lengths around a partition
        # boundary; the native comparison helper requires non-negative offsets.
        raise ValueError("the longer vector produces a shorter 23-part segment")

    candidate_count = data_part_length - template_part_length + 1
    if candidate_count <= 0:
        raise ValueError("each data partition must be at least as long as its template partition")

    rows: list[np.ndarray] = []
    for part_index in range(PRECISE_23_PARTS):
        data_start = part_index * data_part_length
        template_start = part_index * template_part_length
        data_part = data[data_start:data_start + data_part_length]
        template_part = template[template_start:template_start + template_part_length]
        if data_part.size != data_part_length or template_part.size != template_part_length:
            raise RuntimeError("partition boundary calculation produced an incomplete segment")
        rows.append(correlate_pearson_candidates(data_part, template_part))

    candidates = np.stack(rows, axis=0).astype(np.float32, copy=False)
    aggregation = precise_23_part_score(candidates)
    return Prepared23Comparison(
        aggregation=aggregation,
        candidate_scores=candidates,
        data_part_length=data_part_length,
        template_part_length=template_part_length,
        ignored_data_tail=data.size - data_part_length * PRECISE_23_PARTS,
        ignored_template_tail=template.size - template_part_length * PRECISE_23_PARTS,
        inputs_swapped=swapped,
    )


def _slot_vectors(values: Sequence[np.ndarray] | np.ndarray, name: str) -> tuple[np.ndarray, ...]:
    if isinstance(values, np.ndarray):
        if values.ndim != 2:
            raise ValueError(f"{name} must have shape (12, feature_count)")
        if values.shape[0] != PRECISE_12_SLOTS:
            raise ValueError(f"{name} must contain exactly 12 slots")
        rows = tuple(values[index] for index in range(PRECISE_12_SLOTS))
    else:
        try:
            if len(values) != PRECISE_12_SLOTS:
                raise ValueError(f"{name} must contain exactly 12 slots")
            rows = tuple(values)
        except TypeError as exc:
            raise TypeError(f"{name} must be a 12-item sequence or a 2D NumPy array") from exc

    result = tuple(_feature_vector(row, f"{name}[{index}]") for index, row in enumerate(rows))
    lengths = {row.size for row in result}
    if len(lengths) != 1:
        raise ValueError(f"all feature vectors in {name} must have the same length")
    return result


def compare_prepared_12_slot_features(
    first_slots: Sequence[np.ndarray] | np.ndarray,
    second_slots: Sequence[np.ndarray] | np.ndarray,
    *,
    window_length: int = NATIVE_SLOT_WINDOW_LENGTH,
) -> Prepared12Comparison:
    """Compare two sets of twelve prepared feature descriptors.

    Each direction builds one positive-Pearson candidate row per slot using
    the native centered reference window and rolling search statistics. The
    forward/reverse candidate matrices then enter the recovered bidirectional
    12-slot reducer.

    The slot order must correspond between the two inputs. The exact semantic
    mapping of the twelve native descriptors is not established, so this API
    deliberately calls them slots rather than assigning Bark-band names.
    """
    first = _slot_vectors(first_slots, "first_slots")
    second = _slot_vectors(second_slots, "second_slots")

    if isinstance(window_length, bool) or not isinstance(window_length, (int, np.integer)):
        raise TypeError("window_length must be an integer")
    if window_length <= 0:
        raise ValueError("window_length must be positive")
    width = int(window_length)
    if any(row.size < width for row in first + second):
        raise ValueError("every slot must be at least window_length samples long")

    forward_rows = [
        native_slot_pearson_candidates(search, reference, window_length=width)
        for search, reference in zip(first, second)
    ]
    reverse_rows = [
        native_slot_pearson_candidates(search, reference, window_length=width)
        for search, reference in zip(second, first)
    ]

    forward = np.stack(forward_rows, axis=0).astype(np.float32, copy=False)
    reverse = np.stack(reverse_rows, axis=0).astype(np.float32, copy=False)
    aggregation = precise_12_slot_bidirectional_score(forward, reverse)
    return Prepared12Comparison(
        aggregation=aggregation,
        forward_candidate_scores=forward,
        reverse_candidate_scores=reverse,
    )
