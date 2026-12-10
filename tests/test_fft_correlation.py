import numpy as np
import pytest

from similarity.fft_correlation import (
    fft_cross_correlation_sums,
    fft_normalized_cross_correlation,
)
from similarity.audio_correlation import normalized_cross_correlation


@pytest.mark.parametrize("template_length", [1, 2, 31, 127, 256, 510, 512])
def test_fft_dot_products_match_direct_correlation(template_length):
    rng = np.random.default_rng(1000 + template_length)
    signal = rng.normal(size=4097).astype(np.float32)
    template = rng.normal(size=template_length).astype(np.float32)
    actual = fft_cross_correlation_sums(signal, template)
    expected = np.correlate(
        signal.astype(np.float64),
        template.astype(np.float64),
        mode="valid",
    )
    np.testing.assert_allclose(actual, expected, rtol=2e-5, atol=2e-5)


def test_fft_scores_match_direct_scores():
    rng = np.random.default_rng(55)
    template = rng.normal(size=213).astype(np.float32)
    signal = rng.normal(size=8000).astype(np.float32)
    signal[4000 : 4000 + template.size] = template
    expected = normalized_cross_correlation(signal, template)
    actual = fft_normalized_cross_correlation(signal, template)
    np.testing.assert_allclose(actual, expected, rtol=2e-5, atol=2e-5)
    assert int(np.argmax(actual)) == 4000


def test_fft_constant_template_returns_zero():
    signal = np.arange(2048, dtype=np.float32)
    template = np.ones(64, dtype=np.float32)
    scores = fft_normalized_cross_correlation(signal, template)
    assert np.all(scores == 0.0)


def test_fft_template_larger_than_fft_fails():
    with pytest.raises(ValueError):
        fft_cross_correlation_sums(np.ones(1024), np.ones(513))


def test_full_fft_cross_products_match_direct():
    from similarity.fft_correlation import fft_cross_correlation_sums_full

    rng = np.random.default_rng(6012)
    for signal_length, template_length in [(31, 1), (97, 13), (512, 129), (4097, 511)]:
        signal = rng.normal(size=signal_length).astype(np.float32)
        template = rng.normal(size=template_length).astype(np.float32)
        actual = fft_cross_correlation_sums_full(signal, template)
        expected = np.correlate(signal.astype(np.float64), template.astype(np.float64), mode="valid")
        np.testing.assert_allclose(actual, expected, rtol=2e-5, atol=2e-5)


def test_full_fft_cross_products_accept_explicit_power_of_two_size():
    from similarity.fft_correlation import fft_cross_correlation_sums_full

    signal = np.arange(20, dtype=np.float32)
    template = np.arange(5, dtype=np.float32)
    expected = np.correlate(signal, template, mode="valid")
    actual = fft_cross_correlation_sums_full(signal, template, fft_size=32)
    np.testing.assert_allclose(actual, expected, rtol=1e-6, atol=1e-6)


def test_full_fft_rejects_transform_too_small_or_non_power_of_two():
    from similarity.fft_correlation import fft_cross_correlation_sums_full

    with pytest.raises(ValueError):
        fft_cross_correlation_sums_full(np.ones(20), np.ones(5), fft_size=16)
    with pytest.raises(ValueError):
        fft_cross_correlation_sums_full(np.ones(20), np.ones(5), fft_size=30)


def test_full_fft_pearson_results_can_feed_native_normalizer():
    from similarity.fft_correlation import fft_cross_correlation_sums_full
    from similarity.native_pearson import correlate_pearson_candidates

    rng = np.random.default_rng(7002)
    signal = rng.normal(size=900).astype(np.float32)
    template = rng.normal(size=201).astype(np.float32)
    signal[333:333 + template.size] = template
    dot_products = fft_cross_correlation_sums_full(signal, template)
    actual = correlate_pearson_candidates(signal, template, dot_products=dot_products)
    assert int(np.argmax(actual)) == 333
    assert float(actual[333]) == pytest.approx(1.0, abs=2e-5)
