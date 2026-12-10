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
