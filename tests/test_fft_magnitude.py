import numpy as np
import pytest

from similarity.fft_magnitude import (
    complex_fft_magnitudes,
    correlogram_magnitude_frames,
    positive_frequency_magnitudes,
    precise_build_magnitude_frames,
)


def test_complex_bins_use_euclidean_magnitude():
    values = np.array([[3.0 + 4.0j, 5.0 + 12.0j]], dtype=np.complex64)
    actual = complex_fft_magnitudes(values)
    assert actual.dtype == np.float32
    np.testing.assert_array_equal(actual, np.array([[5.0, 13.0]], dtype=np.float32))


def test_interleaved_native_real_imag_layout_is_supported():
    values = np.array([[[3.0, 4.0], [5.0, 12.0]]], dtype=np.float32)
    actual = complex_fft_magnitudes(values)
    np.testing.assert_array_equal(actual, np.array([[5.0, 13.0]], dtype=np.float32))


def test_general_positive_frequency_magnitudes_include_dc_and_nyquist():
    values = np.zeros((2, 5), dtype=np.complex64)
    values[0] = [9.0, 3.0 + 4.0j, 5.0 + 12.0j, 8.0, 7.0]
    actual = positive_frequency_magnitudes(values, fft_length=8)
    np.testing.assert_array_equal(
        actual[0],
        np.array([9.0, 5.0, 13.0, 8.0, 7.0], dtype=np.float32),
    )


def test_2048_point_correlogram_frames_drop_only_dc_bin():
    rng = np.random.default_rng(2048)
    values = (
        rng.normal(size=(4, 1025)) + 1j * rng.normal(size=(4, 1025))
    ).astype(np.complex64)
    actual = correlogram_magnitude_frames(values)
    assert actual.shape == (4, 1024)
    np.testing.assert_array_equal(actual, complex_fft_magnitudes(values)[:, 1:])


def test_4096_point_precise_build_frames_drop_only_dc_bin():
    rng = np.random.default_rng(4096)
    values = (
        rng.normal(size=(3, 2049)) + 1j * rng.normal(size=(3, 2049))
    ).astype(np.complex64)
    actual = precise_build_magnitude_frames(values)
    assert actual.shape == (3, 2048)
    np.testing.assert_array_equal(actual, complex_fft_magnitudes(values)[:, 1:])


def test_fft_bin_count_must_match_transform_length():
    with pytest.raises(ValueError):
        positive_frequency_magnitudes(np.ones(1024, dtype=np.complex64), fft_length=2048)


def test_real_input_requires_interleaved_pairs():
    with pytest.raises(ValueError):
        complex_fft_magnitudes(np.ones((2, 8), dtype=np.float32))


def test_odd_or_invalid_fft_lengths_are_rejected():
    with pytest.raises(ValueError):
        positive_frequency_magnitudes(np.ones(5, dtype=np.complex64), fft_length=9)
    with pytest.raises(ValueError):
        positive_frequency_magnitudes(np.ones(5, dtype=np.complex64), fft_length=0)


def test_non_finite_components_are_rejected():
    values = np.array([1.0 + 2.0j, np.nan + 0.0j], dtype=np.complex64)
    with pytest.raises(ValueError):
        complex_fft_magnitudes(values)



def test_native_symmetric_hann_window_matches_closed_form():
    from similarity.fft_magnitude import native_symmetric_hann_window

    for length in (8, 16, 2048, 4096):
        actual = native_symmetric_hann_window(length)
        positions = np.arange(length, dtype=np.float64)
        expected = 0.5 * (1.0 - np.cos(2.0 * np.pi * positions / (length - 1)))
        expected = expected.astype(np.float32)
        expected[0] = expected[-1] = 0.0
        assert actual.dtype == np.float32
        assert actual.shape == (length,)
        np.testing.assert_allclose(actual, expected, rtol=0.0, atol=0.0)


def test_native_hann_special_case_three_samples():
    from similarity.fft_magnitude import native_symmetric_hann_window

    np.testing.assert_array_equal(
        native_symmetric_hann_window(3),
        np.array([0.0, 1.0, 0.0], dtype=np.float32),
    )


def test_native_hann_rejects_invalid_lengths():
    from similarity.fft_magnitude import native_symmetric_hann_window

    with pytest.raises(ValueError):
        native_symmetric_hann_window(2)
    with pytest.raises(TypeError):
        native_symmetric_hann_window(16.0)


def test_apply_native_cfft_window_multiplies_float32_frames():
    from similarity.fft_magnitude import apply_native_cfft_window, native_symmetric_hann_window

    frames = np.ones((3, 32), dtype=np.float32)
    actual = apply_native_cfft_window(frames)
    expected = np.broadcast_to(native_symmetric_hann_window(32), frames.shape)
    assert actual.dtype == np.float32
    np.testing.assert_array_equal(actual, expected)


def test_frame_audio_for_cfft_uses_half_overlap_and_drops_incomplete_tail():
    from similarity.fft_magnitude import frame_audio_for_cfft

    samples = np.arange(11, dtype=np.float32)
    actual = frame_audio_for_cfft(samples, fft_length=4, hop_length=2)
    expected = np.array(
        [
            [0, 1, 2, 3],
            [2, 3, 4, 5],
            [4, 5, 6, 7],
            [6, 7, 8, 9],
        ],
        dtype=np.float32,
    )
    np.testing.assert_array_equal(actual, expected)


def test_frame_audio_for_cfft_rejects_short_or_multichannel_input():
    from similarity.fft_magnitude import frame_audio_for_cfft

    with pytest.raises(ValueError):
        frame_audio_for_cfft(np.ones(7), fft_length=8)
    with pytest.raises(ValueError):
        frame_audio_for_cfft(np.ones((2, 16)), fft_length=8)


def test_cfft_magnitude_frames_from_samples_uses_expected_positive_bin_count():
    from similarity.fft_magnitude import cfft_magnitude_frames_from_samples

    samples = np.random.default_rng(8141).normal(size=8192).astype(np.float32)
    actual = cfft_magnitude_frames_from_samples(
        samples,
        fft_length=2048,
        hop_length=1024,
        omit_dc=True,
    )
    assert actual.shape == (7, 1024)
    assert actual.dtype == np.float32
    assert np.isfinite(actual).all()


def test_precise_build_magnitude_frames_from_samples_uses_4096_point_transform():
    from similarity.fft_magnitude import precise_build_magnitude_frames_from_samples

    samples = np.random.default_rng(8142).normal(size=12288).astype(np.float32)
    actual = precise_build_magnitude_frames_from_samples(samples)
    assert actual.shape == (5, 2048)
    assert actual.dtype == np.float32
    assert np.isfinite(actual).all()


def test_cfft_sample_frame_output_does_not_silently_pad_tail():
    from similarity.fft_magnitude import cfft_magnitude_frames_from_samples

    # One complete frame plus an incomplete tail must yield exactly one frame.
    samples = np.zeros(2048 + 1024 - 1, dtype=np.float32)
    actual = cfft_magnitude_frames_from_samples(
        samples,
        fft_length=2048,
        hop_length=1024,
        omit_dc=True,
    )
    assert actual.shape == (1, 1024)

    # A signal shorter than one complete frame is rejected rather than padded.
    with pytest.raises(ValueError):
        cfft_magnitude_frames_from_samples(
            np.zeros(2047, dtype=np.float32),
            fft_length=2048,
            hop_length=1024,
        )



def test_frame_audio_for_cfft_requires_power_of_two_length():
    from similarity.fft_magnitude import frame_audio_for_cfft

    with pytest.raises(ValueError):
        frame_audio_for_cfft(np.ones(30), fft_length=6)
    with pytest.raises(ValueError):
        frame_audio_for_cfft(np.ones(30), fft_length=2)
