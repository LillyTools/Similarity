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
