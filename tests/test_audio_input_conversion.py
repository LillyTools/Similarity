import numpy as np
import pytest

from similarity.audio_input_conversion import (
    LOADSOUND_SOURCE_CHANNEL_COUNTS,
    LOADSOUND_AUDIO_DECODER_NAMES,
    LOADSOUND_DEFAULT_DECODER_CONFIG,
    prepare_loadsound_pcm_stream,
    convert_pcm_frames_to_mono_float32,
    downsample_integer_rate_ratio,
    resample_fractional_rate_ratio,
    loadsound_activity_start_offset,
)


def test_signed_int8_mono_is_scaled_to_float32():
    samples = np.array([-128, -1, 0, 127], dtype=np.int8)
    actual = convert_pcm_frames_to_mono_float32(
        samples, sample_format_code=1, channel_layout_code=1
    )
    expected = np.array([-1.0, -1.0 / 128.0, 0.0, 127.0 / 128.0], dtype=np.float32)
    assert actual.dtype == np.float32
    np.testing.assert_array_equal(actual, expected)


def test_signed_int16_mono_is_scaled_to_float32():
    samples = np.array([-32768, -1, 0, 32767], dtype=np.int16)
    actual = convert_pcm_frames_to_mono_float32(
        samples, sample_format_code=2, channel_layout_code=1
    )
    expected = np.array([-1.0, -1.0 / 32768.0, 0.0, 32767.0 / 32768.0], dtype=np.float32)
    np.testing.assert_array_equal(actual, expected)


def test_float32_mono_is_preserved():
    samples = np.array([-1.25, 0.0, 0.75], dtype=np.float32)
    actual = convert_pcm_frames_to_mono_float32(
        samples, sample_format_code=3, channel_layout_code=1
    )
    np.testing.assert_array_equal(actual, samples)


@pytest.mark.parametrize(
    ("format_code", "samples", "expected"),
    [
        (1, np.array([[64, -64], [127, 127]], dtype=np.int8), [0.0, 254.0 / 256.0]),
        (2, np.array([[16384, -16384], [32767, 32767]], dtype=np.int16), [0.0, 65534.0 / 65536.0]),
        (3, np.array([[0.25, -0.25], [0.5, 0.25]], dtype=np.float32), [0.0, 0.375]),
    ],
)
def test_stereo_is_averaged_to_mono(format_code, samples, expected):
    actual = convert_pcm_frames_to_mono_float32(
        samples, sample_format_code=format_code, channel_layout_code=2
    )
    np.testing.assert_allclose(actual, np.asarray(expected, dtype=np.float32), rtol=0, atol=1e-7)


@pytest.mark.parametrize(
    ("format_code", "scale", "lfe_scale"),
    [
        (1, np.float32(0.0015), np.float32(0.000296875)),
        (2, np.float32(5.859375e-6), np.float32(1.15966796875e-6)),
        (3, np.float32(0.192), np.float32(0.038)),
    ],
)
def test_51_downmix_uses_special_fourth_channel_weight(format_code, scale, lfe_scale):
    dtype = {1: np.int8, 2: np.int16, 3: np.float32}[format_code]
    values = np.zeros((2, 6), dtype=dtype)
    values[:, [0, 1, 2, 4, 5]] = 1
    values[:, 3] = 1
    actual = convert_pcm_frames_to_mono_float32(
        values, sample_format_code=format_code, channel_layout_code=3
    )
    expected = np.float32(5.0) * scale + lfe_scale
    np.testing.assert_array_equal(actual, np.array([expected, expected], dtype=np.float32))


@pytest.mark.parametrize(
    ("format_code", "scale", "lfe_scale"),
    [
        (1, np.float32(0.0010859375), np.float32(0.00021875)),
        (2, np.float32(4.241943359375e-6), np.float32(8.544921875e-7)),
        (3, np.float32(0.139), np.float32(0.028)),
    ],
)
def test_71_downmix_uses_special_fourth_channel_weight(format_code, scale, lfe_scale):
    dtype = {1: np.int8, 2: np.int16, 3: np.float32}[format_code]
    values = np.zeros((2, 8), dtype=dtype)
    values[:, [0, 1, 2, 4, 5, 6, 7]] = 1
    values[:, 3] = 1
    actual = convert_pcm_frames_to_mono_float32(
        values, sample_format_code=format_code, channel_layout_code=4
    )
    expected = np.float32(7.0) * scale + lfe_scale
    np.testing.assert_array_equal(actual, np.array([expected, expected], dtype=np.float32))


def test_channel_layout_codes_map_to_mono_stereo_51_and_71():
    assert LOADSOUND_SOURCE_CHANNEL_COUNTS == {1: 1, 2: 2, 3: 6, 4: 8}


def test_flat_interleaved_input_is_accepted():
    samples = np.array([1, -1, 2, -2], dtype=np.int8)
    actual = convert_pcm_frames_to_mono_float32(
        samples, sample_format_code=1, channel_layout_code=2
    )
    np.testing.assert_array_equal(actual, np.array([0.0, 0.0], dtype=np.float32))


def test_unsupported_format_and_channel_codes_are_rejected():
    with pytest.raises(ValueError):
        convert_pcm_frames_to_mono_float32(
            np.zeros(4, dtype=np.int8), sample_format_code=4, channel_layout_code=1
        )
    with pytest.raises(ValueError):
        convert_pcm_frames_to_mono_float32(
            np.zeros(4, dtype=np.int8), sample_format_code=1, channel_layout_code=5
        )


def test_source_sample_codes_require_exact_native_element_widths():
    with pytest.raises(TypeError):
        convert_pcm_frames_to_mono_float32(
            np.array([1], dtype=np.uint8), sample_format_code=1, channel_layout_code=1
        )
    with pytest.raises(TypeError):
        convert_pcm_frames_to_mono_float32(
            np.array([1], dtype=np.int16), sample_format_code=1, channel_layout_code=1
        )
    with pytest.raises(TypeError):
        convert_pcm_frames_to_mono_float32(
            np.array([0.5], dtype=np.float64), sample_format_code=3, channel_layout_code=1
        )


def test_pcm_shape_and_numeric_type_are_validated():
    with pytest.raises(ValueError):
        convert_pcm_frames_to_mono_float32(
            np.zeros(3, dtype=np.int8), sample_format_code=1, channel_layout_code=2
        )
    with pytest.raises(TypeError):
        convert_pcm_frames_to_mono_float32(
            np.zeros(4, dtype=np.float32), sample_format_code=1, channel_layout_code=1
        )
    with pytest.raises(TypeError):
        convert_pcm_frames_to_mono_float32(
            np.array([128], dtype=np.int16), sample_format_code=1, channel_layout_code=1
        )


def test_integer_ratio_resampler_averages_each_group_and_drops_incomplete_tail():
    samples = np.array([0, 2, 4, 6, 8], dtype=np.float32)
    actual = downsample_integer_rate_ratio(
        samples, source_sample_rate=44100, target_sample_rate=22050
    )
    np.testing.assert_array_equal(actual, np.array([1.0, 5.0], dtype=np.float32))


def test_integer_ratio_three_to_one_resampler():
    samples = np.array([1, 2, 3, 4, 5, 6], dtype=np.float32)
    actual = downsample_integer_rate_ratio(
        samples, source_sample_rate=48000, target_sample_rate=16000
    )
    np.testing.assert_array_equal(actual, np.array([2.0, 5.0], dtype=np.float32))


def test_integer_ratio_resampler_rejects_fractional_or_upsampling_rates():
    with pytest.raises(ValueError):
        downsample_integer_rate_ratio(
            np.ones(8), source_sample_rate=48000, target_sample_rate=22050
        )
    with pytest.raises(ValueError):
        downsample_integer_rate_ratio(
            np.ones(8), source_sample_rate=16000, target_sample_rate=22050
        )


def test_integer_ratio_resampler_requires_mono_finite_input():
    with pytest.raises(ValueError):
        downsample_integer_rate_ratio(
            np.ones((2, 4)), source_sample_rate=44100, target_sample_rate=22050
        )
    with pytest.raises(ValueError):
        downsample_integer_rate_ratio(
            np.array([1.0, np.nan]), source_sample_rate=44100, target_sample_rate=22050
        )



def test_fractional_resampler_uses_phase_weighted_boundary_average():
    samples = np.array([2, 4, 6, 8, 10, 12], dtype=np.float32)
    actual = resample_fractional_rate_ratio(
        samples, source_sample_rate=3, target_sample_rate=2
    )
    expected = np.array([2.5, 6.0, 8.5, 12.0], dtype=np.float32)
    assert actual.dtype == np.float32
    np.testing.assert_array_equal(actual, expected)


def test_fractional_upsampler_uses_zero_initialized_previous_sample():
    samples = np.array([3, 6, 9], dtype=np.float32)
    actual = resample_fractional_rate_ratio(
        samples, source_sample_rate=2, target_sample_rate=3
    )
    expected = np.array([2.0, 4.0, 6.0, 8.0], dtype=np.float32)
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6)


def test_fractional_resampler_rejects_integer_ratios_and_invalid_rates():
    with pytest.raises(ValueError):
        resample_fractional_rate_ratio(
            np.ones(6, dtype=np.float32),
            source_sample_rate=48000,
            target_sample_rate=16000,
        )
    with pytest.raises(ValueError):
        resample_fractional_rate_ratio(
            np.ones(6, dtype=np.float32),
            source_sample_rate=0,
            target_sample_rate=22050,
        )


def test_fractional_resampler_requires_mono_finite_samples():
    with pytest.raises(ValueError):
        resample_fractional_rate_ratio(
            np.ones((2, 3), dtype=np.float32),
            source_sample_rate=48000,
            target_sample_rate=22050,
        )
    with pytest.raises(ValueError):
        resample_fractional_rate_ratio(
            np.array([1.0, np.nan], dtype=np.float32),
            source_sample_rate=48000,
            target_sample_rate=22050,
        )



def test_loadsound_activity_scan_selects_loudness_rise_start():
    samples = np.array([0, 0, 0, 0] + [10] * 12, dtype=np.float32)
    assert loadsound_activity_start_offset(
        samples, target_sample_rate=8
    ) == 4


def test_loadsound_activity_scan_fallback_uses_first_positive_sample():
    samples = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    assert loadsound_activity_start_offset(
        samples, target_sample_rate=8
    ) == 1


def test_loadsound_activity_scan_fallback_does_not_take_absolute_value():
    samples = np.array([-1.0, -2.0, -3.0], dtype=np.float32)
    assert loadsound_activity_start_offset(
        samples, target_sample_rate=8
    ) == 0


def test_loadsound_activity_scan_ignores_silence_and_empty_input():
    assert loadsound_activity_start_offset(
        np.zeros(32, dtype=np.float32), target_sample_rate=8
    ) == 0
    assert loadsound_activity_start_offset(
        np.array([], dtype=np.float32), target_sample_rate=8
    ) == 0


def test_loadsound_activity_scan_validates_rate_and_input():
    with pytest.raises(ValueError):
        loadsound_activity_start_offset(
            np.ones(8, dtype=np.float32), target_sample_rate=0
        )
    with pytest.raises(ValueError):
        loadsound_activity_start_offset(
            np.ones((2, 4), dtype=np.float32), target_sample_rate=8
        )
    with pytest.raises(ValueError):
        loadsound_activity_start_offset(
            np.array([1.0, np.nan], dtype=np.float32), target_sample_rate=8
        )



def test_decoder_registry_ids_and_names_are_one_based_and_audio_only():
    assert LOADSOUND_AUDIO_DECODER_NAMES == {
        1: "Windows Media Format (WMF)",
        2: "Microsoft Media Foundation (MMF)",
        3: "DirectShow",
        4: "Audio Compression Manager (ACM)",
        5: "FLAC",
        6: "Monkey Audio",
        7: "Musepack",
        8: "Ogg Vorbis",
        9: "WavPack",
        10: "Apple QuickTime Framework",
        11: "Apple Core Audio",
        12: "Opus",
        13: "The True Audio (TTA)",
    }
    assert 14 not in LOADSOUND_AUDIO_DECODER_NAMES
    assert 15 not in LOADSOUND_AUDIO_DECODER_NAMES


def test_default_decoder_registry_matches_native_load_defaults_order():
    assert LOADSOUND_DEFAULT_DECODER_CONFIG == (
        (5, True, ("fla", "flac")),
        (8, True, ("ogg", "oga")),
        (6, True, ("ape",)),
        (9, True, ("wv", "wvc")),
        (7, True, ("mpc", "mpp", "mp+")),
        (12, True, ("opus",)),
        (13, True, ("tta",)),
        (1, True, ("*",)),
        (2, True, ("*",)),
        (10, True, ("*",)),
        (3, False, ("*",)),
        (4, True, ("*",)),
    )



def test_prepare_loadsound_pcm_stream_returns_trimmed_float32_mono_stream():
    rate = 22050
    samples = np.concatenate((
        np.zeros(15_000, dtype=np.float32),
        np.sin(2 * np.pi * 440 * np.arange(60_000, dtype=np.float32) / rate),
    ))
    result = prepare_loadsound_pcm_stream(
        samples,
        sample_format_code=3,
        channel_layout_code=1,
        source_sample_rate=rate,
    )
    assert result.samples.dtype == np.float32
    assert result.samples.ndim == 1
    assert result.source_frame_count == samples.size
    assert result.converted_sample_count == samples.size
    assert result.activity_start_offset == 15_000
    assert result.samples.size == 60_000
    assert result.target_sample_rate == rate


def test_prepare_loadsound_pcm_stream_can_skip_activity_trim():
    samples = np.arange(16, dtype=np.int8)
    result = prepare_loadsound_pcm_stream(
        samples,
        sample_format_code=1,
        channel_layout_code=1,
        source_sample_rate=22050,
        target_sample_rate=22050,
        apply_activity_scan=False,
    )
    assert result.activity_start_offset == 0
    assert result.samples.size == samples.size
