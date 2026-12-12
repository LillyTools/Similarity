import numpy as np
import pytest

from similarity.precise_prepared_comparison import (
    compare_prepared_12_slot_features,
    compare_prepared_23_part_features,
)


def test_23_part_prepared_features_recover_same_offset_score():
    rng = np.random.default_rng(2301)
    template_parts = rng.normal(size=(23, 120)).astype(np.float32)
    data_parts = rng.normal(size=(23, 145)).astype(np.float32)
    expected_offset = 9
    for index in range(23):
        data_parts[index, expected_offset:expected_offset + 120] = template_parts[index]

    result = compare_prepared_23_part_features(
        data_parts.reshape(-1),
        template_parts.reshape(-1),
    )

    assert result.candidate_scores.shape == (23, 26)
    assert np.all(np.argmax(result.candidate_scores, axis=1) == expected_offset)
    assert result.score == pytest.approx(1.0, abs=2e-6)
    assert result.data_part_length == 145
    assert result.template_part_length == 120


def test_23_part_partition_remainders_are_ignored():
    rng = np.random.default_rng(2302)
    template_parts = rng.normal(size=(23, 80)).astype(np.float32)
    data_parts = rng.normal(size=(23, 90)).astype(np.float32)
    data_parts[:, 4:84] = template_parts

    first = np.concatenate([data_parts.reshape(-1), np.array([11.0, 12.0, 13.0], dtype=np.float32)])
    second = np.concatenate([template_parts.reshape(-1), np.array([21.0, 22.0], dtype=np.float32)])
    baseline = compare_prepared_23_part_features(first, second)

    changed_first = first.copy()
    changed_second = second.copy()
    changed_first[-3:] = 1e6
    changed_second[-2:] = -1e6
    changed = compare_prepared_23_part_features(changed_first, changed_second)

    assert baseline.ignored_data_tail == 3
    assert baseline.ignored_template_tail == 2
    np.testing.assert_array_equal(changed.candidate_scores, baseline.candidate_scores)
    assert changed.score == pytest.approx(baseline.score)


def test_23_part_inputs_are_reordered_longer_first():
    rng = np.random.default_rng(2303)
    template = rng.normal(size=23 * 70).astype(np.float32)
    data = rng.normal(size=23 * 90).astype(np.float32)
    expected = compare_prepared_23_part_features(data, template)
    reversed_order = compare_prepared_23_part_features(template, data)

    assert expected.inputs_swapped is False
    assert reversed_order.inputs_swapped is True
    np.testing.assert_allclose(reversed_order.candidate_scores, expected.candidate_scores)
    assert reversed_order.score == pytest.approx(expected.score)


def test_23_part_rejects_vectors_too_short_to_partition():
    with pytest.raises(ValueError):
        compare_prepared_23_part_features(np.ones(22), np.ones(22))


def test_12_slot_identical_prepared_features_produce_full_score():
    rng = np.random.default_rng(1201)
    slots = np.stack(
        [rng.normal(size=360).astype(np.float32) for _ in range(12)],
        axis=0,
    )
    result = compare_prepared_12_slot_features(slots, slots.copy())

    assert result.forward_candidate_scores.shape == (12, 61)
    assert result.reverse_candidate_scores.shape == (12, 61)
    assert result.score == pytest.approx(1.0, abs=3e-5)


def test_12_slot_accepts_sequence_of_vectors():
    rng = np.random.default_rng(1202)
    first = [rng.normal(size=340).astype(np.float32) for _ in range(12)]
    second = [row.copy() for row in first]
    result = compare_prepared_12_slot_features(first, second, window_length=100)
    assert result.forward_candidate_scores.shape == (12, 241)
    assert result.reverse_candidate_scores.shape == (12, 241)
    assert result.score == pytest.approx(1.0, abs=3e-5)


def test_12_slot_requires_exactly_twelve_equal_length_descriptors():
    with pytest.raises(ValueError):
        compare_prepared_12_slot_features(np.ones((11, 320)), np.ones((11, 320)))
    with pytest.raises(ValueError):
        compare_prepared_12_slot_features(
            [np.ones(320) for _ in range(11)] + [np.ones(321)],
            [np.ones(320) for _ in range(12)],
        )


def test_12_slot_rejects_non_finite_values_and_short_windows():
    invalid = [np.ones(320, dtype=np.float32) for _ in range(12)]
    invalid[3][10] = np.nan
    with pytest.raises(ValueError):
        compare_prepared_12_slot_features(invalid, [np.ones(320) for _ in range(12)])
    with pytest.raises(ValueError):
        compare_prepared_12_slot_features(
            np.ones((12, 299)),
            np.ones((12, 299)),
        )
