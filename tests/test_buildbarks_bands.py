import pytest

from similarity.buildbarks_bands import (
    BUILD_BARKS_BANDS,
    BUILD_BARKS_UPPER_EDGES_HZ,
    correlate_buildbarks_bands,
    buildbarks_frequency_to_bin,
)


def test_native_frequency_edge_table():
    assert BUILD_BARKS_UPPER_EDGES_HZ == (
        200, 400, 630, 920, 1270, 1720,
        2320, 3150, 4400, 6400, 9500, 11025,
    )


def test_native_edge_to_bin_positions():
    assert [band.stop_bin for band in BUILD_BARKS_BANDS] == [
        37, 74, 117, 170, 235, 319,
        430, 585, 817, 1188, 1764, 2048,
    ]


def test_twelve_bands_cover_the_complete_2048_bin_range():
    assert len(BUILD_BARKS_BANDS) == 12
    assert BUILD_BARKS_BANDS[0].start_bin == 0
    assert BUILD_BARKS_BANDS[-1].stop_bin == 2048
    assert sum(band.bin_count for band in BUILD_BARKS_BANDS) == 2048
    for left, right in zip(BUILD_BARKS_BANDS, BUILD_BARKS_BANDS[1:]):
        assert left.stop_bin == right.start_bin


def test_native_band_bin_widths():
    assert [band.bin_count for band in BUILD_BARKS_BANDS] == [
        37, 37, 43, 53, 65, 84,
        111, 155, 232, 371, 576, 284,
    ]


def test_frequency_edge_bounds_are_checked():
    assert buildbarks_frequency_to_bin(11025) == 2048
    with pytest.raises(ValueError):
        buildbarks_frequency_to_bin(11026)
    with pytest.raises(TypeError):
        buildbarks_frequency_to_bin(200.0)


def test_per_band_centered_scaled_dot_product():
    import numpy as np
    values = np.ones(2048, dtype=np.float32)
    means = np.zeros(12, dtype=np.float32)
    scales = np.ones(12, dtype=np.float32)
    result = correlate_buildbarks_bands(values, values, means, means, scales, scales)
    np.testing.assert_allclose(result, np.ones(12, dtype=np.float32), atol=1e-6)


def test_per_band_centering_removes_constant_component():
    import numpy as np
    data = np.full(2048, 3.0, dtype=np.float32)
    template = np.full(2048, 2.0, dtype=np.float32)
    mean_a = np.full(12, 3.0, dtype=np.float32)
    mean_b = np.full(12, 2.0, dtype=np.float32)
    scales = np.ones(12, dtype=np.float32)
    result = correlate_buildbarks_bands(data, template, mean_a, mean_b, scales, scales)
    np.testing.assert_allclose(result, np.zeros(12, dtype=np.float32), atol=1e-6)


def test_per_band_statistics_require_twelve_values():
    import numpy as np
    with pytest.raises(ValueError):
        correlate_buildbarks_bands(np.ones(2048), np.ones(2048), np.zeros(11), np.zeros(12), np.ones(12), np.ones(12))
\n\ndef test_band_statistics_are_mean_and_sample_std_with_population_inverse_scale():\n    import numpy as np\n    from similarity.buildbarks_bands import buildbarks_band_statistics\n    rng = np.random.default_rng(12)\n    values = rng.normal(size=2048).astype(np.float32)\n    stats = buildbarks_band_statistics(values)\n    for band in BUILD_BARKS_BANDS:\n        sample = values[band.start_bin:band.stop_bin].astype(np.float64)\n        expected_mean = np.mean(sample)\n        expected_sample_std = np.std(sample, ddof=1)\n        expected_inverse_population_std = 1.0 / np.std(sample, ddof=0)\n        assert stats.means[band.index] == pytest.approx(expected_mean, rel=2e-6, abs=2e-6)\n        assert stats.sample_standard_deviations[band.index] == pytest.approx(expected_sample_std, rel=2e-5, abs=2e-5)\n        assert stats.scales[band.index] == pytest.approx(expected_inverse_population_std, rel=3e-5, abs=3e-5)\n\n\ndef test_constant_band_preserves_native_small_std_fallback():\n    import numpy as np\n    from similarity.buildbarks_bands import buildbarks_band_statistics\n    values = np.full(2048, 4.0, dtype=np.float32)\n    stats = buildbarks_band_statistics(values)\n    np.testing.assert_array_equal(stats.means, np.full(12, 4.0, dtype=np.float32))\n    np.testing.assert_array_equal(stats.sample_standard_deviations, np.zeros(12, dtype=np.float32))\n    np.testing.assert_array_equal(stats.scales, np.zeros(12, dtype=np.float32))\n\n\ndef test_bandwise_pearson_matches_identical_spectrum():\n    import numpy as np\n    from similarity.buildbarks_bands import buildbarks_band_statistics\n    values = np.random.default_rng(52).normal(size=2048).astype(np.float32)\n    stats = buildbarks_band_statistics(values)\n    scores = correlate_buildbarks_bands(values, values, stats.means, stats.means, stats.scales, stats.scales)\n    np.testing.assert_allclose(scores, np.ones(12, dtype=np.float32), rtol=5e-5, atol=5e-5)\n