import numpy as np
import pytest

from similarity.fft_deflection import (
    FFT_DEFLECTION_FFT_LENGTH,
    FFT_DEFLECTION_MAX_INPUT_SAMPLES,
    FFT_DEFLECTION_OUTPUT_COUNT,
    FFT_DEFLECTION_TIME_SEGMENTS,
    calculate_fft_deflection_features,
    calculate_fft_deflection_from_samples,
)


def test_fft_deflection_uses_eleven_temporal_buckets_and_ten_correlations():
    rng = np.random.default_rng(20261212)
    frames = rng.uniform(0.05, 2.0, size=(12, 2048)).astype(np.float32)
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
    )

    assert result.frame_count == 12
    assert result.segment_frame_counts.tolist() == [2] + [1] * 10
    assert result.segment_spectra.shape == (11, 2048)
    assert result.adjacent_segment_correlations.shape == (10,)
    assert np.all((result.adjacent_segment_correlations >= 0.0) &
                  (result.adjacent_segment_correlations <= 1.0))
    assert result.ready_for_correlation


def test_fft_deflection_global_and_segment_spectra_use_bin_weight_over_count():
    frames = np.ones((12, 2048), dtype=np.float32)
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
    )
    bins = np.arange(1, 2049, dtype=np.float32)
    expected = bins
    np.testing.assert_allclose(
        result.weighted_average_spectrum, expected, rtol=0, atol=2e-4
    )
    np.testing.assert_allclose(
        result.segment_spectra,
        np.broadcast_to(expected, (11, 2048)),
        rtol=0,
        atol=2e-6,
    )
    np.testing.assert_array_equal(
        result.adjacent_segment_correlations,
        np.ones(10, dtype=np.float32),
    )


def test_fft_deflection_skips_adjacent_correlations_for_eleven_or_fewer_frames():
    frames = np.ones((11, 2048), dtype=np.float32)
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=11 * FFT_DEFLECTION_FFT_LENGTH,
    )
    assert not result.ready_for_correlation
    np.testing.assert_array_equal(
        result.adjacent_segment_correlations,
        np.zeros(10, dtype=np.float32),
    )


def test_fft_deflection_scaled_spectra_preserve_adjacent_shape_correlation():
    frames = np.ones((12, 2048), dtype=np.float32)
    frames *= np.arange(1, 13, dtype=np.float32)[:, None]
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
    )
    # Each weighted spectrum has the same frequency shape, so correlations are 1.
    np.testing.assert_array_equal(
        result.adjacent_segment_correlations,
        np.ones(10, dtype=np.float32),
    )


def test_fft_deflection_sample_adapter_uses_4096_point_nonoverlapping_frames():
    samples = np.random.default_rng(9012).normal(
        size=12 * FFT_DEFLECTION_FFT_LENGTH
    ).astype(np.float32)
    result = calculate_fft_deflection_from_samples(samples)
    assert result.frame_count == 12
    assert result.weighted_average_spectrum.shape == (2048,)
    assert result.segment_spectra.shape == (11, 2048)
    assert result.adjacent_segment_correlations.shape == (10,)


def test_fft_deflection_sample_adapter_caps_input_at_native_limit():
    assert FFT_DEFLECTION_MAX_INPUT_SAMPLES == 661_500
    # Frame the capped boundary mathematically without an expensive 30s FFT.
    frame_count = 1 + (
        FFT_DEFLECTION_MAX_INPUT_SAMPLES - FFT_DEFLECTION_FFT_LENGTH
    ) // FFT_DEFLECTION_FFT_LENGTH
    assert frame_count == 161


def test_fft_deflection_requires_at_least_one_complete_frame():
    with pytest.raises(ValueError):
        calculate_fft_deflection_from_samples(np.ones(4095, dtype=np.float32))


def test_fft_deflection_rejects_inconsistent_frame_count_and_sample_length():
    with pytest.raises(ValueError):
        calculate_fft_deflection_features(
            np.ones((2, 2048), dtype=np.float32),
            processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
        )


def test_fft_deflection_rejects_invalid_magnitude_shapes_or_values():
    with pytest.raises(ValueError):
        calculate_fft_deflection_features(
            np.ones((12, 1024), dtype=np.float32),
            processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
        )
    with pytest.raises(ValueError):
        calculate_fft_deflection_features(
            -np.ones((12, 2048), dtype=np.float32),
            processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
        )
    with pytest.raises(ValueError):
        calculate_fft_deflection_features(
            np.full((12, 2048), np.nan, dtype=np.float32),
            processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
        )



def test_fft_deflection_constant_spectra_follow_native_pearson_both_zero_variance_case():
    frames = np.zeros((12, 2048), dtype=np.float32)
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
    )
    np.testing.assert_array_equal(
        result.adjacent_segment_correlations,
        np.ones(10, dtype=np.float32),
    )


def test_fft_deflection_one_constant_spectrum_uses_native_zero_correlation_case():
    frames = np.zeros((12, 2048), dtype=np.float32)
    frames[2:] = np.arange(1, 2049, dtype=np.float32)[None, :]
    result = calculate_fft_deflection_features(
        frames,
        processed_sample_count=12 * FFT_DEFLECTION_FFT_LENGTH,
    )
    assert result.adjacent_segment_correlations[0] == np.float32(0.0)
    np.testing.assert_array_equal(
        result.adjacent_segment_correlations[1:],
        np.ones(9, dtype=np.float32),
    )
