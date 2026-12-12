import numpy as np
import pytest

from similarity.precise_precalculate import (
    PRECISE_PRECALCULATE_DEFAULT_WINDOW,
    PRECISE_PRECALCULATE_SLOT_COUNT,
    compare_precise_precalculated_slots,
    prepare_precise_precalculate_slots,
)


def _sample_byte_slots(length=312):
    rng = np.random.default_rng(9912)
    return np.vstack([
        rng.integers(0, 256, size=length, dtype=np.uint8)
        for _ in range(PRECISE_PRECALCULATE_SLOT_COUNT)
    ])


def test_precise_precalculate_widens_twelve_byte_slots_and_builds_rolling_stats():
    raw = _sample_byte_slots()
    prepared = prepare_precise_precalculate_slots(raw)

    assert prepared.slot_count == 12
    assert prepared.window_length == PRECISE_PRECALCULATE_DEFAULT_WINDOW
    for index in range(12):
        assert prepared.feature_vectors[index].dtype == np.float32
        np.testing.assert_array_equal(
            prepared.feature_vectors[index],
            raw[index].astype(np.float32),
        )
        assert prepared.statistics[index].window_mean.shape == (13,)
        assert prepared.statistics[index].inverse_standard_deviation.shape == (13,)
        assert prepared.statistics[index].variance.shape == (13,)


def test_precise_precalculate_matches_direct_rolling_statistics_reference():
    raw = _sample_byte_slots(length=305)
    prepared = prepare_precise_precalculate_slots(raw, window_length=300)

    for index in range(12):
        data = raw[index].astype(np.float32)
        windows = np.lib.stride_tricks.sliding_window_view(data, 300)
        expected_mean = windows.mean(axis=1, dtype=np.float64).astype(np.float32)
        expected_mean_square = (windows.astype(np.float64) ** 2).mean(
            axis=1
        ).astype(np.float32)
        expected_variance = np.maximum(
            expected_mean_square - expected_mean * expected_mean,
            np.float32(1e-6),
        )
        np.testing.assert_allclose(
            prepared.statistics[index].window_mean,
            expected_mean,
            rtol=0,
            atol=1e-5,
        )
        np.testing.assert_allclose(
            prepared.statistics[index].variance,
            expected_variance,
            rtol=0,
            atol=1e-4,
        )


def test_precise_precalculate_accepts_widened_integer_byte_descriptors():
    raw = _sample_byte_slots(length=300).astype(np.float32)
    prepared = prepare_precise_precalculate_slots(raw)
    for index in range(12):
        np.testing.assert_array_equal(prepared.feature_vectors[index], raw[index])


def test_precise_precalculate_rejects_non_byte_feature_values():
    raw = _sample_byte_slots(length=300).astype(np.float32)
    raw[0, 0] = 1.5
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(raw)

    raw[0, 0] = 256
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(raw)


def test_precise_precalculate_requires_twelve_equal_length_slots():
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(_sample_byte_slots(length=300)[:11])

    slots = [row.copy() for row in _sample_byte_slots(length=300)]
    slots[4] = slots[4][:-1]
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(slots)


def test_precise_precalculate_validates_window_length():
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(_sample_byte_slots(length=300), window_length=301)
    with pytest.raises(ValueError):
        prepare_precise_precalculate_slots(_sample_byte_slots(length=300), window_length=0)
    with pytest.raises(TypeError):
        prepare_precise_precalculate_slots(_sample_byte_slots(length=300), window_length=300.0)


def test_precalculated_comparison_matches_prepared_feature_comparison():
    from similarity.precise_prepared_comparison import compare_prepared_12_slot_features

    rng = np.random.default_rng(9913)
    first = rng.integers(0, 256, size=(12, 340), dtype=np.uint8)
    second = rng.integers(0, 256, size=(12, 332), dtype=np.uint8)
    first_prepared = prepare_precise_precalculate_slots(first)
    second_prepared = prepare_precise_precalculate_slots(second)

    actual = compare_precise_precalculated_slots(first_prepared, second_prepared)
    expected = compare_prepared_12_slot_features(
        first.astype(np.float32),
        second.astype(np.float32),
    )
    np.testing.assert_allclose(
        actual.forward_candidate_scores,
        expected.forward_candidate_scores,
        rtol=0,
        atol=2e-6,
    )
    np.testing.assert_allclose(
        actual.reverse_candidate_scores,
        expected.reverse_candidate_scores,
        rtol=0,
        atol=2e-6,
    )
    assert actual.score == pytest.approx(expected.score, abs=2e-6)


def test_precalculated_comparison_requires_matching_window_lengths():
    first = prepare_precise_precalculate_slots(_sample_byte_slots(length=310), window_length=300)
    second = prepare_precise_precalculate_slots(_sample_byte_slots(length=310), window_length=299)
    with pytest.raises(ValueError):
        compare_precise_precalculated_slots(first, second)



def test_buildbarks_pipeline_has_explicit_precalculate_adapter():
    from similarity.buildbarks_bands import (
        compare_buildbarks_precalculated_spectrum_frames,
        prepare_buildbarks_precalculated_slots,
    )

    rng = np.random.default_rng(9914)
    first_frames = rng.random((312, 2048), dtype=np.float32)
    second_frames = rng.random((307, 2048), dtype=np.float32)

    first_prepared = prepare_buildbarks_precalculated_slots(first_frames)
    second_prepared = prepare_buildbarks_precalculated_slots(second_frames)
    assert first_prepared.slot_count == 12
    assert second_prepared.slot_count == 12
    assert all(slot.dtype == np.float32 for slot in first_prepared.feature_vectors)

    actual = compare_buildbarks_precalculated_spectrum_frames(
        first_frames, second_frames
    )
    # Compare the adapter result with the same explicitly prepared feature
    # objects. Comparing against raw (un-precalculated) slots exercises a
    # different numerical path and is not a valid expected-value oracle.
    expected = compare_precise_precalculated_slots(first_prepared, second_prepared)
    np.testing.assert_allclose(
        actual.forward_candidate_scores,
        expected.forward_candidate_scores,
        rtol=0,
        atol=2e-6,
    )
    np.testing.assert_allclose(
        actual.reverse_candidate_scores,
        expected.reverse_candidate_scores,
        rtol=0,
        atol=2e-6,
    )
    assert actual.score == pytest.approx(expected.score, abs=2e-6)


def test_buildbarks_precalculate_adapter_respects_custom_window():
    from similarity.buildbarks_bands import prepare_buildbarks_precalculated_slots

    frames = np.random.default_rng(9915).random((315, 2048), dtype=np.float32)
    prepared = prepare_buildbarks_precalculated_slots(
        frames, window_length=250
    )
    assert prepared.window_length == 250
    assert prepared.statistics[0].window_mean.size == (
        prepared.feature_vectors[0].size - 250 + 1
    )
