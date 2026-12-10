import numpy as np
import pytest

from similarity.native_pearson import correlate_pearson_candidates
from similarity.fft_correlation import fft_cross_correlation_sums


def test_finds_exactly_inserted_template():
    rng = np.random.default_rng(20261210)
    template = rng.normal(size=173).astype(np.float32)
    data = rng.normal(size=2048).astype(np.float32)
    data[777:777 + template.size] = template
    scores = correlate_pearson_candidates(data, template)
    assert int(np.argmax(scores)) == 777
    assert float(scores[777]) == pytest.approx(1.0, abs=2e-6)


def test_matches_direct_pearson_formula_for_random_inputs():
    rng = np.random.default_rng(712)
    data = rng.normal(size=511).astype(np.float32)
    template = rng.normal(size=91).astype(np.float32)
    scores = correlate_pearson_candidates(data, template)
    expected = []
    for start in range(data.size - template.size + 1):
        a = data[start:start + template.size].astype(np.float64)
        b = template.astype(np.float64)
        expected.append(np.corrcoef(a, b)[0, 1])
    np.testing.assert_allclose(scores, expected, rtol=3e-6, atol=3e-6)


def test_negative_polarity_returns_minus_one():
    template = np.array([1, 3, 2, 7, 4, 9], dtype=np.float32)
    assert correlate_pearson_candidates(-template, template)[0] == pytest.approx(-1.0, abs=2e-6)


def test_constant_template_is_sanitized_to_zero():
    data = np.arange(50, dtype=np.float32)
    template = np.ones(8, dtype=np.float32)
    assert np.all(correlate_pearson_candidates(data, template) == 0.0)


def test_constant_window_is_sanitized_to_zero():
    data = np.r_[np.ones(8), np.arange(10)].astype(np.float32)
    template = np.arange(5, dtype=np.float32)
    assert correlate_pearson_candidates(data, template)[0] == 0.0


def test_one_candidate_when_lengths_match():
    values = np.array([0.5, -0.5, 2, 3, 1], dtype=np.float32)
    scores = correlate_pearson_candidates(values, values)
    assert scores.shape == (1,)
    assert scores[0] == pytest.approx(1.0, abs=2e-6)


def test_template_longer_than_data_is_rejected():
    with pytest.raises(ValueError):
        correlate_pearson_candidates(np.ones(4), np.ones(5))


def test_non_finite_input_is_rejected():
    with pytest.raises(ValueError):
        correlate_pearson_candidates(np.array([1, np.nan]), np.ones(1))


def test_precomputed_cross_products_match_internal_reference():
    rng = np.random.default_rng(81)
    data = rng.normal(size=100).astype(np.float32)
    template = rng.normal(size=15).astype(np.float32)
    raw_dots = np.correlate(data.astype(np.float64), template.astype(np.float64), mode="valid")
    direct = correlate_pearson_candidates(data, template)
    injected = correlate_pearson_candidates(data, template, dot_products=raw_dots)
    np.testing.assert_array_equal(injected, direct)


def test_precomputed_cross_product_length_is_validated():
    with pytest.raises(ValueError):
        correlate_pearson_candidates(np.ones(10), np.ones(3), dot_products=np.ones(2))


def test_512_point_fft_dot_products_feed_native_pearson():
    rng = np.random.default_rng(9917)
    template = rng.normal(size=173).astype(np.float32)
    data = rng.normal(size=4096).astype(np.float32)
    data[1921:1921 + template.size] = template

    fft_dots = fft_cross_correlation_sums(data, template, fft_size=512)
    fft_scores = correlate_pearson_candidates(data, template, dot_products=fft_dots)
    direct_scores = correlate_pearson_candidates(data, template)

    np.testing.assert_allclose(fft_scores, direct_scores, rtol=3e-5, atol=3e-5)
    assert int(np.argmax(fft_scores)) == 1921
    assert float(fft_scores[1921]) == pytest.approx(1.0, abs=2e-5)


def test_native_upper_bound_is_one():
    data = np.array([1, 2, 3], dtype=np.float32)
    template = np.array([1, 2, 3], dtype=np.float32)
    deliberately_large_dot = np.array([1000.0], dtype=np.float64)
    score = correlate_pearson_candidates(data, template, dot_products=deliberately_large_dot)
    assert score[0] == pytest.approx(1.0)



def test_auto_pearson_pipeline_uses_tiled_route():
    from similarity.native_pearson import correlate_pearson_candidates_auto

    rng = np.random.default_rng(9112)
    template = rng.normal(size=1000).astype(np.float32)
    data = rng.normal(size=6000).astype(np.float32)
    data[2317:2317 + template.size] = template

    scores, plan = correlate_pearson_candidates_auto(data, template)
    assert plan.strategy == "tiled_dft"
    assert plan.fft_size == 2048
    assert int(np.argmax(scores)) == 2317
    assert scores[2317] == pytest.approx(1.0, abs=3e-5)
