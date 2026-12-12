import numpy as np
import pytest

from similarity.precise_features import prepare_precise_features_from_pcm


def test_precise_pcm_pipeline_prepares_twelve_300_sample_descriptors():
    rng = np.random.default_rng(22950)
    samples = rng.normal(0.0, 0.3, size=640_000).astype(np.float32)
    features = prepare_precise_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=1,
        source_sample_rate=22050,
        apply_activity_scan=False,
    )

    assert features.source_sample_count == 640_000
    assert features.converted_sample_count == 640_000
    assert features.activity_start_offset == 0
    assert features.processed_sample_count == 640_000
    assert features.target_sample_rate == 22050
    assert features.magnitude_frame_count == 311
    assert features.descriptor_length == 304
    assert features.prepared_slots.slot_count == 12
    assert features.prepared_slots.window_length == 300
    assert all(row.size == 304 for row in features.prepared_slots.feature_vectors)
    assert all(row.window_mean.size == 5 for row in features.prepared_slots.statistics)


def test_precise_pcm_pipeline_rejects_too_short_descriptors_for_300_sample_window():
    samples = np.ones(100_000, dtype=np.float32)
    with pytest.raises(ValueError, match="window_length"):
        prepare_precise_features_from_pcm(
            samples,
            sample_format_code=3,
            channel_layout_code=1,
            source_sample_rate=22050,
            apply_activity_scan=False,
        )


def test_precise_pcm_pipeline_respects_explicit_shorter_precalculate_window():
    rng = np.random.default_rng(3301)
    samples = rng.normal(0.0, 0.2, size=60_000).astype(np.float32)
    features = prepare_precise_features_from_pcm(
        samples,
        sample_format_code=3,
        channel_layout_code=1,
        source_sample_rate=22050,
        window_length=10,
        apply_activity_scan=False,
    )
    assert features.prepared_slots.window_length == 10
    assert features.descriptor_length == 21
