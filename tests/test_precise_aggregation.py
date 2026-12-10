import numpy as np
import pytest

from similarity.precise_aggregation import (
    precise_12_slot_bidirectional_score,
    precise_23_part_score,
)


def test_23_parts_same_best_offset_produces_full_score():
    values = np.zeros((23, 5), dtype=np.float32)
    values[:, 2] = 1.0
    result = precise_23_part_score(values)
    assert result.aligned_average_peak == pytest.approx(1.0)
    assert result.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.score == pytest.approx(1.0)


def test_23_parts_different_best_offsets_reduce_score():
    values = np.zeros((23, 23), dtype=np.float32)
    values[np.arange(23), np.arange(23)] = 1.0
    result = precise_23_part_score(values)
    assert result.aligned_average_peak == pytest.approx(1.0 / 23.0, rel=2e-6)
    assert result.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.score == pytest.approx((1.0 / 23.0) ** 4, rel=2e-5)


def test_23_parts_negative_mean_is_clamped_to_zero():
    values = -np.ones((23, 4), dtype=np.float32)
    assert precise_23_part_score(values).score == 0.0


def test_12_slots_bidirectional_full_alignment_produces_full_score():
    forward = np.zeros((12, 8), dtype=np.float32)
    reverse = np.zeros((12, 8), dtype=np.float32)
    forward[:, 3] = 1.0
    reverse[:, 3] = 1.0
    result = precise_12_slot_bidirectional_score(forward, reverse)
    assert result.forward.aligned_average_peak == pytest.approx(1.0)
    assert result.reverse.aligned_average_peak == pytest.approx(1.0)
    assert result.forward.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.reverse.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.score == pytest.approx(1.0)


def test_12_slots_directional_misalignment_reduces_score():
    forward = np.zeros((12, 12), dtype=np.float32)
    reverse = np.zeros((12, 12), dtype=np.float32)
    forward[np.arange(12), np.arange(12)] = 1.0
    reverse[np.arange(12), (np.arange(12) + 1) % 12] = 1.0
    result = precise_12_slot_bidirectional_score(forward, reverse)
    assert result.forward.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.reverse.mean_of_segment_peaks == pytest.approx(1.0)
    assert result.forward.aligned_average_peak == pytest.approx(1.0 / 12.0, rel=2e-6)
    assert result.reverse.aligned_average_peak == pytest.approx(1.0 / 12.0, rel=2e-6)
    assert result.score == pytest.approx(1.0 / 144.0, rel=2e-5)


def test_wrong_number_of_segments_is_rejected():
    with pytest.raises(ValueError):
        precise_23_part_score(np.zeros((22, 5), dtype=np.float32))


def test_non_finite_candidates_are_rejected():
    values = np.zeros((23, 3), dtype=np.float32)
    values[0, 0] = np.nan
    with pytest.raises(ValueError):
        precise_23_part_score(values)


def test_12_slot_directions_can_have_different_candidate_counts():
    forward = np.zeros((12, 5), dtype=np.float32)
    reverse = np.zeros((12, 9), dtype=np.float32)
    forward[:, 2] = 1.0
    reverse[:, 6] = 1.0
    result = precise_12_slot_bidirectional_score(forward, reverse)
    assert result.forward.aligned_average_peak == pytest.approx(1.0)
    assert result.reverse.aligned_average_peak == pytest.approx(1.0)
    assert result.score == pytest.approx(1.0)
