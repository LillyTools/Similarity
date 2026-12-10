import numpy as np
import pytest

from similarity.audio_correlation import best_match, normalized_cross_correlation


def test_finds_inserted_template_at_exact_offset():
    rng = np.random.default_rng(123)
    template = rng.normal(size=128).astype(np.float32)
    signal = np.concatenate(
        [rng.normal(size=300), template, rng.normal(size=200)]
    ).astype(np.float32)

    scores = normalized_cross_correlation(signal, template)
    result = best_match(scores)

    assert result.offset == 300
    assert result.score == pytest.approx(1.0, abs=1e-5)


def test_negative_polarity_is_negative_correlation():
    template = np.asarray([1, 2, 4, 8, 16], dtype=np.float32)
    signal = np.concatenate([np.zeros(3), -template, np.zeros(2)]).astype(np.float32)

    scores = normalized_cross_correlation(signal, template)

    assert int(np.argmin(scores)) == 3
    assert float(scores[3]) == pytest.approx(-1.0, abs=1e-5)


def test_flat_template_returns_zero_scores():
    signal = np.arange(20, dtype=np.float32)
    template = np.ones(5, dtype=np.float32)

    scores = normalized_cross_correlation(signal, template)

    assert np.all(scores == 0.0)


def test_template_longer_than_signal_fails():
    with pytest.raises(ValueError):
        normalized_cross_correlation(np.ones(4), np.ones(5))
