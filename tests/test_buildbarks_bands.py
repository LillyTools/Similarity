import pytest

from similarity.buildbarks_bands import (
    BUILD_BARKS_BANDS,
    BUILD_BARKS_UPPER_EDGES_HZ,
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
