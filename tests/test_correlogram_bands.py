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
