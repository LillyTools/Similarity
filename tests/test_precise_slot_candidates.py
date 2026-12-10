import numpy as np
import pytest

from similarity.precise_slot_candidates import compose_precise_slot_candidates


def test_native_operation_order_and_centering():
    dots = np.array([24, 48, 72], dtype=np.float32)
    center = np.array([1, 2, 3], dtype=np.float32)
    scale = np.array([2, 2, 2], dtype=np.float32)
    actual = compose_precise_slot_candidates(dots, 12, center, 1.0, scale, 0.5)
    expected = np.array([1, 1.25, 1.25], dtype=np.float32)
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6)


def test_native_lower_and_upper_clamps():
    dots = np.array([-10, 10, 100], dtype=np.float32)
    zeros = np.zeros(3, dtype=np.float32)
    ones = np.ones(3, dtype=np.float32)
    actual = compose_precise_slot_candidates(dots, 1, zeros, 0.0, ones, 1.0)
    np.testing.assert_array_equal(actual, np.array([0, 1.25, 1.25], dtype=np.float32))


def test_candidate_vectors_must_have_equal_lengths():
    with pytest.raises(ValueError):
        compose_precise_slot_candidates(np.ones(3), 2, np.ones(2), 0.0, np.ones(3), 1.0)


def test_template_length_must_be_positive():
    with pytest.raises(ValueError):
        compose_precise_slot_candidates(np.ones(2), 0, np.ones(2), 0.0, np.ones(2), 1.0)


def test_non_finite_scalars_are_rejected():
    with pytest.raises(ValueError):
        compose_precise_slot_candidates(np.ones(2), 2, np.ones(2), np.nan, np.ones(2), 1.0)


def test_non_finite_candidate_inputs_are_rejected():
    dots = np.array([1.0, np.inf], dtype=np.float32)
    with pytest.raises(ValueError):
        compose_precise_slot_candidates(dots, 2, np.ones(2), 0.0, np.ones(2), 1.0)
