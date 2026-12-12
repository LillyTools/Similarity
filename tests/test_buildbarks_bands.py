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


def test_band_statistics_are_mean_and_sample_std_with_population_inverse_scale():
    import numpy as np
    from similarity.buildbarks_bands import buildbarks_band_statistics
    rng = np.random.default_rng(12)
    values = rng.normal(size=2048).astype(np.float32)
    stats = buildbarks_band_statistics(values)
    for band in BUILD_BARKS_BANDS:
        sample = values[band.start_bin:band.stop_bin].astype(np.float64)
        expected_mean = np.mean(sample)
        expected_sample_std = np.std(sample, ddof=1)
        expected_inverse_population_std = 1.0 / np.std(sample, ddof=0)
        assert stats.means[band.index] == pytest.approx(expected_mean, rel=2e-6, abs=2e-6)
        assert stats.sample_standard_deviations[band.index] == pytest.approx(expected_sample_std, rel=2e-5, abs=2e-5)
        assert stats.scales[band.index] == pytest.approx(expected_inverse_population_std, rel=3e-5, abs=3e-5)


def test_constant_band_preserves_native_small_std_fallback():
    import numpy as np
    from similarity.buildbarks_bands import buildbarks_band_statistics
    values = np.full(2048, 4.0, dtype=np.float32)
    stats = buildbarks_band_statistics(values)
    np.testing.assert_array_equal(stats.means, np.full(12, 4.0, dtype=np.float32))
    np.testing.assert_array_equal(stats.sample_standard_deviations, np.zeros(12, dtype=np.float32))
    np.testing.assert_array_equal(stats.scales, np.zeros(12, dtype=np.float32))


def test_bandwise_pearson_matches_identical_spectrum():
    import numpy as np
    from similarity.buildbarks_bands import buildbarks_band_statistics
    values = np.random.default_rng(52).normal(size=2048).astype(np.float32)
    stats = buildbarks_band_statistics(values)
    scores = correlate_buildbarks_bands(values, values, stats.means, stats.means, stats.scales, stats.scales)
    np.testing.assert_allclose(scores, np.ones(12, dtype=np.float32), rtol=5e-5, atol=5e-5)



def _direct_four_frame_sum(frames, start):
    import numpy as np

    total = np.zeros(2048, dtype=np.float32)
    for index in range(start, start + 4):
        np.add(total, frames[index], out=total)
    return total


def test_buildbarks_requires_eight_magnitude_frames():
    import numpy as np
    from similarity.buildbarks_bands import buildbarks_temporal_features

    with pytest.raises(ValueError):
        buildbarks_temporal_features(np.ones((7, 2048), dtype=np.float32))


def test_buildbarks_outputs_twelve_rows_and_frame_count_minus_seven_columns():
    import numpy as np
    from similarity.buildbarks_bands import buildbarks_temporal_features

    frames = np.random.default_rng(12001).uniform(0.0, 5.0, size=(13, 2048)).astype(np.float32)
    result = buildbarks_temporal_features(frames)

    assert result.shape == (12, 6)
    assert result.dtype == np.float32
    assert np.isfinite(result).all()


def test_buildbarks_four_frame_lag_matches_direct_band_pearson():
    import numpy as np
    from similarity.buildbarks_bands import (
        buildbarks_band_statistics,
        buildbarks_temporal_features,
        correlate_buildbarks_bands,
    )

    frames = np.random.default_rng(12002).uniform(0.0, 10.0, size=(8, 2048)).astype(np.float32)
    reference = _direct_four_frame_sum(frames, 0)
    current = _direct_four_frame_sum(frames, 4)
    ref_stats = buildbarks_band_statistics(reference)
    current_stats = buildbarks_band_statistics(current)
    expected = correlate_buildbarks_bands(
        current,
        reference,
        current_stats.means,
        ref_stats.means,
        current_stats.scales,
        ref_stats.scales,
    )

    actual = buildbarks_temporal_features(frames)
    assert actual.shape == (12, 1)
    np.testing.assert_allclose(actual[:, 0], expected, rtol=4e-5, atol=4e-5)


def test_buildbarks_ring_sequence_matches_all_direct_four_frame_windows():
    import numpy as np
    from similarity.buildbarks_bands import (
        buildbarks_band_statistics,
        buildbarks_temporal_features,
        correlate_buildbarks_bands,
    )

    frames = np.random.default_rng(12003).uniform(0.0, 4.0, size=(17, 2048)).astype(np.float32)
    actual = buildbarks_temporal_features(frames)
    expected = np.empty((12, frames.shape[0] - 7), dtype=np.float32)

    for output_index in range(expected.shape[1]):
        reference = _direct_four_frame_sum(frames, output_index)
        current = _direct_four_frame_sum(frames, output_index + 4)
        ref_stats = buildbarks_band_statistics(reference)
        current_stats = buildbarks_band_statistics(current)
        expected[:, output_index] = correlate_buildbarks_bands(
            current,
            reference,
            current_stats.means,
            ref_stats.means,
            current_stats.scales,
            ref_stats.scales,
        )

    np.testing.assert_allclose(actual, expected, rtol=5e-5, atol=5e-5)


def test_buildbarks_constant_descriptors_keep_native_unscaled_byte_behavior():
    import numpy as np
    from similarity.buildbarks_bands import finalize_buildbarks_descriptors

    raw = np.full((12, 5), 0.25, dtype=np.float32)
    actual = finalize_buildbarks_descriptors(raw)
    assert actual.dtype == np.uint8
    np.testing.assert_array_equal(actual, np.full((12, 5), 64, dtype=np.uint8))


def test_buildbarks_descriptor_rows_normalize_and_saturate_to_bytes():
    import numpy as np
    from similarity.buildbarks_bands import finalize_buildbarks_descriptors

    raw = np.tile(np.array([-2.0, 0.0, 1.0, 2.0], dtype=np.float32), (12, 1))
    actual = finalize_buildbarks_descriptors(raw)
    np.testing.assert_array_equal(actual, np.tile([0, 128, 192, 255], (12, 1)))


def test_buildbarks_prepared_slots_are_float32_widened_bytes():
    import numpy as np
    from similarity.buildbarks_bands import (
        buildbarks_temporal_features,
        finalize_buildbarks_descriptors,
        prepare_buildbarks_feature_slots,
    )

    frames = np.random.default_rng(12004).uniform(0.0, 8.0, size=(12, 2048)).astype(np.float32)
    raw = buildbarks_temporal_features(frames)
    quantized = finalize_buildbarks_descriptors(raw)
    slots = prepare_buildbarks_feature_slots(frames)

    assert len(slots) == 12
    for index, slot in enumerate(slots):
        assert slot.dtype == np.float32
        np.testing.assert_array_equal(slot, quantized[index].astype(np.float32))


def test_buildbarks_comparison_uses_twelve_feature_slots():
    import numpy as np
    from similarity.buildbarks_bands import compare_buildbarks_spectrum_frames

    frames = np.random.default_rng(12005).uniform(0.0, 5.0, size=(310, 2048)).astype(np.float32)
    result = compare_buildbarks_spectrum_frames(frames, frames.copy())

    assert result.forward_candidate_scores.shape == (12, 4)
    assert result.reverse_candidate_scores.shape == (12, 4)
    assert result.score == pytest.approx(1.0, abs=4e-5)



def test_buildbarks_sample_stream_adapter_runs_4096_point_pipeline():
    import numpy as np
    from similarity.buildbarks_bands import prepare_buildbarks_feature_slots_from_samples

    # 4096-point window, 2048-sample hop, eight magnitude frames.
    samples = np.random.default_rng(12006).normal(size=4096 + 7 * 2048).astype(np.float32)
    slots = prepare_buildbarks_feature_slots_from_samples(samples)

    assert len(slots) == 12
    for slot in slots:
        assert slot.dtype == np.float32
        assert slot.shape == (1,)
        assert np.isfinite(slot).all()


def test_buildbarks_sample_streams_compare_end_to_end_for_identical_input():
    import numpy as np
    from similarity.buildbarks_bands import compare_buildbarks_sample_streams

    # 307 magnitude frames produce 300 descriptor values. This matches the
    # native M=300 comparison window and yields one candidate per slot.
    sample_count = 4096 + 306 * 2048
    samples = np.random.default_rng(12007).normal(size=sample_count).astype(np.float32)
    result = compare_buildbarks_sample_streams(samples, samples.copy())

    assert result.forward_candidate_scores.shape == (12, 1)
    assert result.reverse_candidate_scores.shape == (12, 1)
    assert result.score == pytest.approx(1.0, abs=5e-5)
