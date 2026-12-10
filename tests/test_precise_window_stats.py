import numpy as np
import pytest

from similarity.precise_window_stats import prepare_sliding_feature_statistics


def test_rolling_mean_and_inverse_std_for_simple_windows():
    values = np.array([1, 2, 3, 4], dtype=np.float32)
    result = prepare_sliding_feature_statistics(values, 2)
    np.testing.assert_allclose(result.window_mean, [1.5, 2.5, 3.5], atol=1e-6)
    np.testing.assert_allclose(result.variance, [0.25, 0.25, 0.25], atol=1e-6)
    np.testing.assert_allclose(result.inverse_standard_deviation, [2, 2, 2], atol=1e-6)


def test_constant_window_uses_native_variance_floor():
    values = np.full(5, 7.0, dtype=np.float32)
    result = prepare_sliding_feature_statistics(values, 3)
    np.testing.assert_allclose(result.variance, [1e-6, 1e-6, 1e-6], atol=1e-10)
    np.testing.assert_allclose(result.inverse_standard_deviation, [1000, 1000, 1000], rtol=2e-5)


def test_window_equal_to_input_returns_one_value():
    result = prepare_sliding_feature_statistics(np.array([1, 2, 3]), 3)
    assert result.window_mean.shape == (1,)


def test_non_finite_values_are_rejected():
    with pytest.raises(ValueError):
        prepare_sliding_feature_statistics(np.array([1, np.nan]), 1)


def test_bad_window_is_rejected():
    with pytest.raises(ValueError):
        prepare_sliding_feature_statistics(np.ones(4), 5)


def test_non_positive_variance_floor_is_rejected():
    with pytest.raises(ValueError):
        prepare_sliding_feature_statistics(np.ones(4), 2, variance_floor=0.0)
