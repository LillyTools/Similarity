import numpy as np
import pytest

from similarity.precise_slot_candidates import native_slot_pearson_candidates


def test_exact_centered_reference_window_is_found():
    rng = np.random.default_rng(4101)
    reference = rng.normal(size=420).astype(np.float32)
    width = 120
    start = (reference.size - width) // 2
    template = reference[start:start + width].copy()
    search = rng.normal(size=700).astype(np.float32)
    expected_offset = 311
    search[expected_offset:expected_offset + width] = template
    scores = native_slot_pearson_candidates(search, reference, window_length=width)
    assert int(np.argmax(scores)) == expected_offset
    assert float(scores[expected_offset]) == pytest.approx(1.0, abs=2e-6)


def test_matches_clamped_pearson_for_random_data():
    rng = np.random.default_rng(4102)
    search = rng.normal(size=177).astype(np.float32)
    reference = rng.normal(size=91).astype(np.float32)
    width = 37
    center = (reference.size - width) // 2
    template = reference[center:center + width].astype(np.float64)
    actual = native_slot_pearson_candidates(search, reference, window_length=width)
    expected = []
    for offset in range(search.size - width + 1):
        window = search[offset:offset + width].astype(np.float64)
        expected.append(np.clip(np.corrcoef(window, template)[0, 1], 0.0, 1.0))
    np.testing.assert_allclose(actual, expected, rtol=4e-6, atol=4e-6)


def test_negative_correlation_is_clamped_to_zero():
    reference = np.array([0.5, -1.0, 2.0, 3.0, -2.0, 4.0], dtype=np.float32)
    scores = native_slot_pearson_candidates(-reference, reference, window_length=reference.size)
    assert scores.shape == (1,)
    assert scores[0] == 0.0


def test_constant_windows_stay_finite_with_variance_floor():
    search = np.ones(80, dtype=np.float32)
    reference = np.ones(65, dtype=np.float32)
    scores = native_slot_pearson_candidates(search, reference, window_length=20)
    assert np.isfinite(scores).all()
    assert np.all(scores == 0.0)


def test_injected_precomputed_dot_products_match_direct_path():
    rng = np.random.default_rng(4103)
    search = rng.normal(size=250).astype(np.float32)
    reference = rng.normal(size=99).astype(np.float32)
    width = 51
    center = (reference.size - width) // 2
    template = reference[center:center + width].astype(np.float64)
    dots = np.correlate(search.astype(np.float64), template, mode='valid')
    direct = native_slot_pearson_candidates(search, reference, window_length=width)
    injected = native_slot_pearson_candidates(search, reference, window_length=width, dot_products=dots)
    np.testing.assert_array_equal(injected, direct)


def test_invalid_dot_product_length_is_rejected():
    with pytest.raises(ValueError):
        native_slot_pearson_candidates(np.ones(20), np.ones(15), window_length=5, dot_products=np.ones(4))


def test_streams_shorter_than_window_are_rejected():
    with pytest.raises(ValueError):
        native_slot_pearson_candidates(np.ones(10), np.ones(20), window_length=11)


def test_non_finite_features_are_rejected():
    values = np.ones(20, dtype=np.float32)
    values[3] = np.nan
    with pytest.raises(ValueError):
        native_slot_pearson_candidates(values, np.ones(20), window_length=10)