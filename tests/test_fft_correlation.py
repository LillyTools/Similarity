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



def test_tiled_fft_matches_direct_for_varied_lengths():
    from similarity.fft_correlation import fft_cross_correlation_sums_tiled

    rng = np.random.default_rng(817)
    for signal_length, template_length in [(35, 3), (129, 17), (8192, 257), (5003, 1000)]:
        signal = rng.normal(size=signal_length).astype(np.float32)
        template = rng.normal(size=template_length).astype(np.float32)
        actual = fft_cross_correlation_sums_tiled(signal, template)
        expected = np.correlate(
            signal.astype(np.float64), template.astype(np.float64), mode="valid"
        )
        np.testing.assert_allclose(actual, expected, rtol=3e-5, atol=3e-5)


def test_native_target5_auto_planner_selects_observed_routes():
    from similarity.fft_correlation import plan_native_target5_cross_correlation

    direct = plan_native_target5_cross_correlation(100, 10)
    assert direct.strategy == "direct"
    assert direct.metric == 9

    full = plan_native_target5_cross_correlation(2000, 1000)
    assert full.strategy == "full_dft"
    assert full.metric == 500
    assert full.fft_size == 4096

    tiled = plan_native_target5_cross_correlation(5000, 1000)
    assert tiled.strategy == "tiled_dft"
    assert tiled.metric == 800
    assert tiled.fft_size == 2048
    assert tiled.block_step == 1049


def test_native_target5_explicit_modes_override_automatic_selection():
    from similarity.fft_correlation import plan_native_target5_cross_correlation

    assert plan_native_target5_cross_correlation(100, 10, mode=1).strategy == "direct"
    assert plan_native_target5_cross_correlation(100, 10, mode=2).strategy == "full_dft"
    assert plan_native_target5_cross_correlation(100, 10, mode=3).strategy == "tiled_dft"


def test_adaptive_dot_products_match_direct_pearson_insertion():
    from similarity.fft_correlation import adaptive_cross_correlation_sums
    from similarity.native_pearson import correlate_pearson_candidates

    rng = np.random.default_rng(8712)
    template = rng.normal(size=512).astype(np.float32)
    signal = rng.normal(size=6000).astype(np.float32)
    signal[2317:2317 + template.size] = template
    dots, plan = adaptive_cross_correlation_sums(signal, template)
    scores = correlate_pearson_candidates(signal, template, dot_products=dots)
    assert plan.strategy in ("full_dft", "tiled_dft")
    assert int(np.argmax(scores)) == 2317
    assert float(scores[2317]) == pytest.approx(1.0, abs=3e-5)
