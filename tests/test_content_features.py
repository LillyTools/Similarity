import numpy as np
import pytest

from similarity.content_features import (
    compare_content_file_features,
    compare_content_pcm,
    prepare_content_features_from_pcm,
)


def _stereo_pcm(rate: int, frames: int, *, dtype=np.float32):
    t = np.arange(frames, dtype=np.float64) / rate
    left = 0.6 * np.sin(2.0 * np.pi * 440.0 * t) + 0.2 * np.sin(2.0 * np.pi * 880.0 * t)
    right = 0.5 * np.sin(2.0 * np.pi * 440.0 * t + 0.1) + 0.15 * np.sin(2.0 * np.pi * 1320.0 * t)
    values = np.column_stack((left, right))
    if dtype == np.int16:
        return np.rint(values * 30000.0).astype(np.int16)
    return values.astype(dtype)


def test_content_pcm_pipeline_prepares_all_three_native_comparefile_arrays():
    samples = _stereo_pcm(22050, 15_000)
    features = prepare_content_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=2,
        source_sample_rate=22050,
    )

    assert features.global_spectrum.shape == (2048,)
    assert features.skeleton.shape == (100,)
    assert features.deflection.shape == (10,)
    assert features.source_sample_count == 15_000
    assert features.converted_sample_count == 15_000
    assert features.processed_sample_count <= 661_500
    assert features.target_sample_rate == 22050
    assert features.fft_frame_count > 0


def test_content_pcm_pipeline_identical_inputs_score_one():
    samples = _stereo_pcm(22050, 80_000)
    result = compare_content_pcm(
        samples,
        samples.copy(),
        first_sample_format_code=3,
        first_channel_layout_code=2,
        first_source_sample_rate=22050,
        second_sample_format_code=3,
        second_channel_layout_code=2,
        second_source_sample_rate=22050,
    )
    assert result.score == np.float32(1.0)
    assert result.comparison.global_spectrum_correlation == np.float32(1.0)
    assert result.comparison.skeleton_correlation == np.float32(1.0)
    assert result.comparison.deflection_correlation == np.float32(1.0)


def test_content_pcm_pipeline_applies_activity_start_selection_before_features():
    rate = 22050
    silence = np.zeros(15_000, dtype=np.float32)
    active_t = np.arange(60_000, dtype=np.float64) / rate
    active = (0.7 * np.sin(2 * np.pi * 440 * active_t)).astype(np.float32)
    samples = np.concatenate((silence, active))
    features = prepare_content_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=1,
        source_sample_rate=rate,
    )
    assert features.activity_start_offset >= 14_000
    assert features.activity_start_offset < 15_000
    assert features.converted_sample_count == samples.size
    assert features.processed_sample_count >= 60_000 - 1_000


def test_content_pcm_pipeline_integer_ratio_resamples_signed_int16_stereo():
    samples = _stereo_pcm(44100, 120_000, dtype=np.int16)
    features = prepare_content_features_from_pcm(
        samples,
        sample_format_code=2,
        channel_layout_code=2,
        source_sample_rate=44100,
        target_sample_rate=22050,
    )
    assert features.source_sample_count == 120_000
    assert features.converted_sample_count == 60_000
    assert features.target_sample_rate == 22050
    assert features.global_spectrum.shape == (2048,)


def test_content_feature_comparison_rejects_different_target_rates():
    samples = _stereo_pcm(22050, 15_000)
    first = prepare_content_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=2,
        source_sample_rate=22050,
        target_sample_rate=22050,
    )
    second = prepare_content_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=2,
        source_sample_rate=22050,
        target_sample_rate=16000,
    )
    with pytest.raises(ValueError):
        compare_content_file_features(first, second)


def test_content_pcm_pipeline_requires_enough_samples_after_activity_trim():
    samples = np.zeros(4096, dtype=np.float32)
    samples[-10:] = 1.0
    # The fallback scan may move the start but the remaining stream is too short.
    with pytest.raises(ValueError):
        prepare_content_features_from_pcm(
            samples,
            sample_format_code=3,
            channel_layout_code=1,
            source_sample_rate=22050,
        )
