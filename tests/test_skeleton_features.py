import numpy as np
import pytest

from similarity.skeleton_features import (
    SKELETON_BUCKET_SIZE,
    SKELETON_MAX_INPUT_SAMPLES,
    SKELETON_MINIMUM_INPUT_SAMPLES,
    SKELETON_OUTPUT_COUNT,
    calculate_skeleton_features,
)


def _native_expected_constant(value: float) -> np.float32:
    # For a constant x, native formula is sqrt(x^2/2 - (x/2)^2)=abs(x)/2.
    return np.float32(abs(value) / 2.0)


def test_skeleton_always_returns_100_values_and_uses_partial_final_bucket():
    samples = np.ones(SKELETON_MINIMUM_INPUT_SAMPLES, dtype=np.float32)
    result = calculate_skeleton_features(samples)

    assert result.values.shape == (100,)
    assert result.populated_bucket_count == 1
    assert result.processed_sample_count == SKELETON_MINIMUM_INPUT_SAMPLES
    np.testing.assert_array_equal(
        result.values[0], _native_expected_constant(1.0)
    )
    np.testing.assert_array_equal(result.values[1:], np.zeros(99, dtype=np.float32))


def test_skeleton_full_bucket_boundaries_use_fixed_6615_sample_width():
    samples = np.ones(SKELETON_BUCKET_SIZE * 3, dtype=np.float32)
    result = calculate_skeleton_features(samples)

    assert result.bucket_size == 6615
    assert result.populated_bucket_count == 3
    np.testing.assert_array_equal(
        result.values[:3],
        np.full(3, _native_expected_constant(1.0), dtype=np.float32),
    )
    np.testing.assert_array_equal(result.values[3:], np.zeros(97, dtype=np.float32))


def test_skeleton_constant_negative_samples_are_symmetric_in_moment_formula():
    samples = np.full(SKELETON_MINIMUM_INPUT_SAMPLES, -2.0, dtype=np.float32)
    result = calculate_skeleton_features(samples)
    np.testing.assert_array_equal(result.values[0], np.float32(1.0))


def test_skeleton_uses_scalar_float32_accumulation_and_factor_two():
    samples = np.array([0.0, 2.0, 0.0, 2.0] * 1024, dtype=np.float32)
    result = calculate_skeleton_features(samples)

    # S=4096, Q=8192, n=4096:
    # scale=1/8192; Q*scale - (S*scale)^2 = 1 - 0.25 = 0.75.
    np.testing.assert_allclose(
        result.values[0], np.float32(np.sqrt(0.75)), rtol=0, atol=1e-7
    )


def test_skeleton_caps_input_at_661500_samples():
    samples = np.ones(SKELETON_MAX_INPUT_SAMPLES + 4096, dtype=np.float32)
    result = calculate_skeleton_features(samples)
    assert result.processed_sample_count == SKELETON_MAX_INPUT_SAMPLES
    assert result.populated_bucket_count == SKELETON_OUTPUT_COUNT
    np.testing.assert_array_equal(
        result.values,
        np.full(SKELETON_OUTPUT_COUNT, np.float32(0.5), dtype=np.float32),
    )


def test_skeleton_requires_at_least_4096_samples():
    with pytest.raises(ValueError):
        calculate_skeleton_features(np.ones(4095, dtype=np.float32))


def test_skeleton_rejects_invalid_shapes_and_nonfinite_values():
    with pytest.raises(ValueError):
        calculate_skeleton_features(np.ones((64, 64), dtype=np.float32))
    with pytest.raises(ValueError):
        calculate_skeleton_features(
            np.full(SKELETON_MINIMUM_INPUT_SAMPLES, np.nan, dtype=np.float32)
        )
