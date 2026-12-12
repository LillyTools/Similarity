import numpy as np
import pytest

from similarity.correlogram_bands import (
    CORRELOGRAM_BANDS,
    CORRELOGRAM_UPPER_EDGES_HZ,
    correlate_adjacent_spectrum_frames,
    correlogram_frequency_to_bin,
)


def test_native_23_frequency_edges():
    assert CORRELOGRAM_UPPER_EDGES_HZ == (
        100, 200, 300, 400, 510, 630, 770, 920,
        1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150,
        3700, 4400, 5300, 6400, 7700, 9500, 11025,
    )


def test_native_23_edges_map_to_1024_bins():
    assert [band.stop_bin for band in CORRELOGRAM_BANDS] == [
        9, 18, 27, 37, 47, 58, 71, 85,
        100, 117, 137, 159, 185, 215, 250, 292,
        343, 408, 492, 594, 715, 882, 1024,
    ]
    assert sum(band.bin_count for band in CORRELOGRAM_BANDS) == 1024
    assert CORRELOGRAM_BANDS[0].start_bin == 0
    assert CORRELOGRAM_BANDS[-1].stop_bin == 1024


def test_frequency_edge_conversion_checks_bounds_and_types():
    assert correlogram_frequency_to_bin(11025) == 1024
    with pytest.raises(ValueError):
        correlogram_frequency_to_bin(11026)
    with pytest.raises(TypeError):
        correlogram_frequency_to_bin(100.0)


def test_adjacent_identical_frames_produce_one_in_every_band():
    rng = np.random.default_rng(23001)
    frame = rng.normal(size=1024).astype(np.float32)
    frames = np.stack([frame, frame, frame])
    result = correlate_adjacent_spectrum_frames(frames)
    assert result.shape == (23, 2)
    np.testing.assert_allclose(result, np.ones((23, 2), dtype=np.float32), atol=2e-5)


def test_output_is_band_major_and_matches_direct_pearson():
    rng = np.random.default_rng(23002)
    frames = rng.normal(size=(5, 1024)).astype(np.float32)
    actual = correlate_adjacent_spectrum_frames(frames)
    assert actual.shape == (23, 4)

    for band in CORRELOGRAM_BANDS:
        left = frames[1, band.start_bin:band.stop_bin].astype(np.float64)
        right = frames[2, band.start_bin:band.stop_bin].astype(np.float64)
        expected = np.corrcoef(left, right)[0, 1]
        assert actual[band.index, 1] == pytest.approx(expected, abs=3e-6)


def test_constant_band_windows_are_sanitized_to_zero():
    frames = np.zeros((3, 1024), dtype=np.float32)
    frames[:, :9] = 5.0
    result = correlate_adjacent_spectrum_frames(frames)
    assert result[0, 0] == 0.0
    assert result[0, 1] == 0.0
    assert np.isfinite(result).all()


def test_invalid_shapes_and_non_finite_frames_are_rejected():
    with pytest.raises(ValueError):
        correlate_adjacent_spectrum_frames(np.ones((10, 1023)))
    with pytest.raises(ValueError):
        correlate_adjacent_spectrum_frames(np.ones((1, 1024)))
    values = np.ones((2, 1024), dtype=np.float32)
    values[0, 0] = np.nan
    with pytest.raises(ValueError):
        correlate_adjacent_spectrum_frames(values)



def test_native_row_normalization_and_uint8_scaling():
    from similarity.correlogram_bands import finalize_correlogram_feature_rows

    raw = np.tile(np.array([10.0, 15.0, 20.0], dtype=np.float32), (23, 1))
    actual = finalize_correlogram_feature_rows(raw)
    assert actual.dtype == np.uint8
    assert actual.shape == (23, 3)
    np.testing.assert_array_equal(actual, np.tile([0, 128, 255], (23, 1)))


def test_native_constant_row_skips_minmax_normalization():
    from similarity.correlogram_bands import finalize_correlogram_feature_rows

    raw = np.full((23, 4), 0.25, dtype=np.float32)
    actual = finalize_correlogram_feature_rows(raw)
    np.testing.assert_array_equal(actual, np.full((23, 4), 64, dtype=np.uint8))


def test_native_near_constant_row_uses_one_micro_epsilon_guard():
    from similarity.correlogram_bands import finalize_correlogram_feature_rows

    raw = np.full((23, 2), 0.25, dtype=np.float32)
    raw[:, 1] += np.float32(0.5e-6)
    actual = finalize_correlogram_feature_rows(raw)
    np.testing.assert_array_equal(actual, np.full((23, 2), 64, dtype=np.uint8))


def test_native_byte_conversion_clamps_negative_and_overflow_values():
    from similarity.correlogram_bands import finalize_correlogram_feature_rows

    raw = np.tile(np.array([-2.0, 0.0, 0.5, 2.0], dtype=np.float32), (23, 1))
    actual = finalize_correlogram_feature_rows(raw)
    np.testing.assert_array_equal(actual, np.tile([0, 128, 160, 255], (23, 1)))


def test_prepare_vector_widens_native_bytes_to_float32_in_band_major_order():
    from similarity.correlogram_bands import (
        finalize_correlogram_feature_rows,
        prepare_correlogram_feature_vector,
    )

    rng = np.random.default_rng(23003)
    frames = rng.normal(size=(6, 1024)).astype(np.float32)
    raw = correlate_adjacent_spectrum_frames(frames)
    quantized = finalize_correlogram_feature_rows(raw)
    prepared = prepare_correlogram_feature_vector(frames)

    assert prepared.dtype == np.float32
    assert prepared.shape == (23 * 5,)
    np.testing.assert_array_equal(prepared, quantized.reshape(-1).astype(np.float32))


def test_compare_correlogram_spectrum_frames_returns_recovered_23_part_result():
    from similarity.correlogram_bands import compare_correlogram_spectrum_frames

    rng = np.random.default_rng(23004)
    frames = rng.normal(size=(8, 1024)).astype(np.float32)
    result = compare_correlogram_spectrum_frames(frames, frames.copy())

    assert result.candidate_scores.shape == (23, 1)
    assert result.score == pytest.approx(1.0, abs=2e-6)



def test_correlogram_pipeline_accepts_complex_fft_frames():
    from similarity.correlogram_bands import (
        prepare_correlogram_feature_vector,
        prepare_correlogram_feature_vector_from_fft,
    )

    rng = np.random.default_rng(23005)
    complex_frames = (
        rng.normal(size=(7, 1025)) + 1j * rng.normal(size=(7, 1025))
    ).astype(np.complex64)
    magnitudes = np.sqrt(
        complex_frames.real * complex_frames.real
        + complex_frames.imag * complex_frames.imag
    ).astype(np.float32)
    expected = prepare_correlogram_feature_vector(magnitudes[:, 1:])
    actual = prepare_correlogram_feature_vector_from_fft(complex_frames)
    np.testing.assert_array_equal(actual, expected)


def test_compare_complex_fft_frames_identical_input_scores_one():
    from similarity.correlogram_bands import compare_correlogram_fft_frames

    rng = np.random.default_rng(23006)
    frames = (
        rng.normal(size=(8, 1025)) + 1j * rng.normal(size=(8, 1025))
    ).astype(np.complex64)
    result = compare_correlogram_fft_frames(frames, frames.copy())
    assert result.candidate_scores.shape == (23, 1)
    assert result.score == pytest.approx(1.0, abs=2e-6)



def test_decoded_sample_stream_runs_through_2048_hann_fft_to_feature_vector():
    from similarity.correlogram_bands import prepare_correlogram_feature_vector_from_samples
    from similarity.fft_magnitude import correlogram_magnitude_frames_from_samples

    rng = np.random.default_rng(23007)
    samples = rng.normal(size=8192).astype(np.float32)
    mags = correlogram_magnitude_frames_from_samples(samples)
    features = prepare_correlogram_feature_vector_from_samples(samples)

    assert mags.shape == (7, 1024)
    assert features.shape == (23 * 6,)
    assert features.dtype == np.float32
    assert np.isfinite(features).all()


def test_identical_decoded_sample_streams_have_same_23_part_candidates():
    from similarity.correlogram_bands import compare_correlogram_sample_streams

    samples = np.random.default_rng(23008).normal(size=12288).astype(np.float32)
    result = compare_correlogram_sample_streams(samples, samples.copy())

    assert result.candidate_scores.shape[0] == 23
    assert result.candidate_scores.shape[1] == 1
    assert np.isfinite(result.candidate_scores).all()
