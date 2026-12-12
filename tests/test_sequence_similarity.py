import numpy as np
import pytest

from similarity.sequence_similarity import native_uint16_sequence_similarity


def test_identical_nonempty_sequence_has_similarity_one():
    sequence = np.array([2, 5, 7, 11], dtype=np.uint16)
    assert native_uint16_sequence_similarity(sequence, sequence) == np.float32(1.0)


def test_sequence_similarity_is_symmetric():
    first = np.array([1, 2, 3, 4], dtype=np.uint16)
    second = np.array([1, 3, 4], dtype=np.uint16)
    assert native_uint16_sequence_similarity(first, second) == (
        native_uint16_sequence_similarity(second, first)
    )


def test_reordered_sequence_retains_matching_singleton_subsequences():
    first = np.array([1, 2], dtype=np.uint16)
    second = np.array([2, 1], dtype=np.uint16)
    # Two singleton occurrences match in each direction; neither length-2
    # substring matches. Total occurrences = 3 + 3.
    assert native_uint16_sequence_similarity(first, second) == np.float32(2.0 / 3.0)


def test_repeated_occurrences_are_counted_per_occurrence():
    first = np.array([7, 7], dtype=np.uint16)
    second = np.array([7], dtype=np.uint16)
    # Both singleton occurrences in first and the singleton in second match.
    # first also has a length-two substring, which does not match.
    assert native_uint16_sequence_similarity(first, second) == np.float32(3.0 / 4.0)


def test_longer_matching_subsequence_occurrences_are_counted():
    first = np.array([1, 2, 3], dtype=np.uint16)
    second = np.array([0, 1, 2, 3, 4], dtype=np.uint16)
    result = native_uint16_sequence_similarity(first, second)
    assert 0.0 < result < 1.0
    assert native_uint16_sequence_similarity(first, second) == (
        native_uint16_sequence_similarity(second, first)
    )


def test_no_matching_subsequences_returns_zero():
    first = np.array([1, 2], dtype=np.uint16)
    second = np.array([8, 9], dtype=np.uint16)
    assert native_uint16_sequence_similarity(first, second) == np.float32(0.0)


def test_empty_sequence_returns_zero():
    assert native_uint16_sequence_similarity(
        np.array([], dtype=np.uint16), np.array([1], dtype=np.uint16)
    ) == np.float32(0.0)
    assert native_uint16_sequence_similarity(
        np.array([], dtype=np.uint16), np.array([], dtype=np.uint16)
    ) == np.float32(0.0)


def test_sequence_requires_uint16_range_integer_values():
    with pytest.raises(ValueError):
        native_uint16_sequence_similarity(
            np.array([-1], dtype=np.int32), np.array([1], dtype=np.int32)
        )
    with pytest.raises(ValueError):
        native_uint16_sequence_similarity(
            np.array([65536], dtype=np.int32), np.array([1], dtype=np.int32)
        )
    with pytest.raises(TypeError):
        native_uint16_sequence_similarity(
            np.array([1.0]), np.array([1], dtype=np.uint16)
        )
    with pytest.raises(ValueError):
        native_uint16_sequence_similarity(
            np.ones((2, 2), dtype=np.uint16), np.ones(4, dtype=np.uint16)
        )
