import numpy as np
import pytest

from similarity.content_comparison import (
    CONTENT_DEFLECTION_LENGTH,
    CONTENT_GLOBAL_SPECTRUM_LENGTH,
    CONTENT_SKELETON_LENGTH,
    compare_content_features,
    native_scalar_pearson,
)


def _base_inputs():
    rng = np.random.default_rng(20261212)
    return (
        rng.normal(size=CONTENT_GLOBAL_SPECTRUM_LENGTH).astype(np.float32),
        rng.normal(size=CONTENT_SKELETON_LENGTH).astype(np.float32),
        rng.normal(size=CONTENT_DEFLECTION_LENGTH).astype(np.float32),
    )


def _compare(first, second):
    return compare_content_features(
        first[0], second[0], first[1], second[1], first[2], second[2]
    )


def test_native_scalar_pearson_identical_and_inverted_vectors():
    values = np.linspace(-2.0, 3.0, 100, dtype=np.float32)
    assert native_scalar_pearson(values, values) == np.float32(1.0)
    assert native_scalar_pearson(values, -values) == np.float32(-1.0)


def test_native_scalar_pearson_zero_variance_native_special_cases():
    constant = np.full(32, 2.5, dtype=np.float32)
    other = np.arange(32, dtype=np.float32)
    assert native_scalar_pearson(constant, constant) == np.float32(1.0)
    assert native_scalar_pearson(constant, other) == np.float32(0.0)


def test_content_identical_feature_sets_score_one():
    global_values, skeleton, deflection = _base_inputs()
    result = compare_content_features(
        global_values,
        global_values,
        skeleton,
        skeleton,
        deflection,
        deflection,
    )
    assert result.score == np.float32(1.0)
    assert result.global_spectrum_correlation == np.float32(1.0)
    assert result.skeleton_correlation == np.float32(1.0)
    assert result.deflection_correlation == np.float32(1.0)


def test_content_score_uses_weighted_squared_absolute_correlations():
    global_a, skeleton_a, deflection_a = _base_inputs()
    global_b = -global_a
    skeleton_b = skeleton_a
    deflection_b = -deflection_a

    result = compare_content_features(
        global_a,
        global_b,
        skeleton_a,
        skeleton_b,
        deflection_a,
        deflection_b,
    )
    # The native comparator abs()s every component before weighting.
    assert result.score == np.float32(1.0)


def test_content_single_component_weights():
    rng = np.random.default_rng(713)
    global_a = rng.normal(size=2048).astype(np.float32)
    skeleton_a = rng.normal(size=100).astype(np.float32)
    deflection_a = rng.normal(size=10).astype(np.float32)

    orthogonal = np.roll(skeleton_a, 1)
    # Build a non-constant zero-correlation pair by centering and Gram-Schmidt.
    x = np.arange(100, dtype=np.float64)
    x -= x.mean()
    y = np.arange(100, dtype=np.float64) ** 2
    y -= y.mean()
    y -= (np.dot(x, y) / np.dot(x, x)) * x
    skeleton_zero_corr = y.astype(np.float32)
    zeros10 = np.zeros(10, dtype=np.float32)
    zeros2048 = np.zeros(2048, dtype=np.float32)

    # Global spectrum contributes sqrt(0.6) when only that component correlates.
    global_only = compare_content_features(
        global_a, global_a, skeleton_zero_corr, x.astype(np.float32),
        zeros10, np.arange(10, dtype=np.float32)
    )
    assert global_only.score == pytest.approx(np.sqrt(0.6), abs=2e-6)

    skeleton_only = compare_content_features(
        zeros2048, np.arange(2048, dtype=np.float32),
        skeleton_a, skeleton_a,
        zeros10, np.arange(10, dtype=np.float32)
    )
    assert skeleton_only.score == pytest.approx(np.sqrt(0.2), abs=2e-6)


def test_content_missing_or_wrong_global_spectrum_length_returns_zero():
    _, skeleton, deflection = _base_inputs()
    result = compare_content_features(
        np.zeros(2047, dtype=np.float32),
        np.zeros(2048, dtype=np.float32),
        skeleton, skeleton, deflection, deflection,
    )
    assert result.score == np.float32(0.0)
    assert result.global_spectrum_correlation == np.float32(0.0)


def test_content_rejects_invalid_skeleton_or_deflection_lengths():
    global_values, skeleton, deflection = _base_inputs()
    with pytest.raises(ValueError):
        compare_content_features(
            global_values, global_values,
            skeleton[:-1], skeleton,
            deflection, deflection,
        )
    with pytest.raises(ValueError):
        compare_content_features(
            global_values, global_values,
            skeleton, skeleton,
            deflection[:-1], deflection,
        )


def test_content_rejects_nonfinite_component_data():
    global_values, skeleton, deflection = _base_inputs()
    bad = skeleton.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError):
        compare_content_features(
            global_values, global_values,
            bad, skeleton,
            deflection, deflection,
        )


def test_native_scalar_pearson_rejects_empty_or_mismatched_lengths():
    with pytest.raises(ValueError):
        native_scalar_pearson(np.ones(0), np.ones(0))
    with pytest.raises(ValueError):
        native_scalar_pearson(np.ones(3), np.ones(4))
