"""Joined LoadSound-to-Precise feature preparation for Similarity.exe.

This module starts from decoded PCM supplied by an external decoder. It uses
the shared LoadSound conversion/resampling/activity-start path, then runs the
4096/2048 CFFT, BuildBarks byte descriptors, PrecisePrecalculate rolling
statistics, and recovered bidirectional 12-slot comparator.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .audio_input_conversion import prepare_loadsound_pcm_stream
from .buildbarks_bands import (
    prepare_buildbarks_precalculated_slots,
)
from .fft_magnitude import precise_build_magnitude_frames_from_samples
from .precise_precalculate import (
    PRECISE_PRECALCULATE_DEFAULT_WINDOW,
    PrecisePrecalculatedComparison,
    PrecisePrecalculatedSlots,
    compare_precise_precalculated_slots,
)


@dataclass(frozen=True, slots=True)
class PreciseFileFeatures:
    """One file's prepared +0x20 slots and LoadSound/FFT diagnostics."""

    prepared_slots: PrecisePrecalculatedSlots
    source_sample_count: int
    converted_sample_count: int
    activity_start_offset: int
    processed_sample_count: int
    target_sample_rate: int
    magnitude_frame_count: int
    descriptor_length: int


@dataclass(frozen=True, slots=True)
class PreciseFileComparison:
    """Two prepared file records and the native-style bidirectional comparison."""

    first: PreciseFileFeatures
    second: PreciseFileFeatures
    comparison: PrecisePrecalculatedComparison

    @property
    def score(self) -> float:
        return self.comparison.score


def prepare_precise_features_from_pcm(
    pcm_samples: np.ndarray,
    *,
    sample_format_code: int,
    channel_layout_code: int,
    source_sample_rate: int,
    target_sample_rate: int = 22050,
    window_length: int = PRECISE_PRECALCULATE_DEFAULT_WINDOW,
    apply_activity_scan: bool = True,
) -> PreciseFileFeatures:
    """Prepare one +0x20 Precise feature set from externally decoded PCM.

    The input is decoded interleaved PCM, not a compressed audio file. The
    processing chain is:

      1. LoadSound source-format conversion, mono downmix and rate conversion;
      2. native-style activity-start selection (unless explicitly disabled);
      3. 4096-point Hann-windowed FFT at 2048-sample hop, with DC omitted;
      4. twelve BuildBarks temporal descriptors and PreciseBuild byte packing;
      5. byte-to-float widening and the 300-sample PrecisePrecalculate stats.

    The fixed 300-sample rolling window means each BuildBarks descriptor must
    contain at least 300 values. With the 4096/2048 CFFT framing and N-7
    BuildBarks output length, the default path therefore needs at least
    630784 post-trim samples (about 28.6 seconds at 22050 Hz). The original
    application has a separate public minimum-track-duration gate; this
    mathematical builder enforces only the native feature-window requirement.

    File decoding and bit-identical vendor FFT/IPP arithmetic are outside this
    independent reference.
    """
    stream = prepare_loadsound_pcm_stream(
        pcm_samples,
        sample_format_code=sample_format_code,
        channel_layout_code=channel_layout_code,
        source_sample_rate=source_sample_rate,
        target_sample_rate=target_sample_rate,
        apply_activity_scan=apply_activity_scan,
    )
    samples = stream.samples
    magnitude_frames = precise_build_magnitude_frames_from_samples(samples)
    prepared = prepare_buildbarks_precalculated_slots(
        magnitude_frames,
        window_length=window_length,
    )
    descriptor_length = int(prepared.feature_vectors[0].size)

    return PreciseFileFeatures(
        prepared_slots=prepared,
        source_sample_count=stream.source_frame_count,
        converted_sample_count=stream.converted_sample_count,
        activity_start_offset=stream.activity_start_offset,
        processed_sample_count=int(samples.size),
        target_sample_rate=stream.target_sample_rate,
        magnitude_frame_count=int(magnitude_frames.shape[0]),
        descriptor_length=descriptor_length,
    )


def compare_precise_file_features(
    first: PreciseFileFeatures,
    second: PreciseFileFeatures,
) -> PrecisePrecalculatedComparison:
    """Compare two prepared Precise files through the bidirectional +0x20 path."""
    if first.target_sample_rate != second.target_sample_rate:
        raise ValueError("Precise feature sets must use the same target sample rate")
    if first.prepared_slots.window_length != second.prepared_slots.window_length:
        raise ValueError("Precise feature sets must use the same rolling window length")
    return compare_precise_precalculated_slots(
        first.prepared_slots,
        second.prepared_slots,
    )


def compare_precise_pcm(
    first_pcm: np.ndarray,
    second_pcm: np.ndarray,
    *,
    first_sample_format_code: int,
    first_channel_layout_code: int,
    first_source_sample_rate: int,
    second_sample_format_code: int,
    second_channel_layout_code: int,
    second_source_sample_rate: int,
    target_sample_rate: int = 22050,
    window_length: int = PRECISE_PRECALCULATE_DEFAULT_WINDOW,
    apply_activity_scan: bool = True,
) -> PreciseFileComparison:
    """Run joined PCM preparation and bidirectional Precise comparison."""
    first = prepare_precise_features_from_pcm(
        first_pcm,
        sample_format_code=first_sample_format_code,
        channel_layout_code=first_channel_layout_code,
        source_sample_rate=first_source_sample_rate,
        target_sample_rate=target_sample_rate,
        window_length=window_length,
        apply_activity_scan=apply_activity_scan,
    )
    second = prepare_precise_features_from_pcm(
        second_pcm,
        sample_format_code=second_sample_format_code,
        channel_layout_code=second_channel_layout_code,
        source_sample_rate=second_source_sample_rate,
        target_sample_rate=target_sample_rate,
        window_length=window_length,
        apply_activity_scan=apply_activity_scan,
    )
    comparison = compare_precise_file_features(first, second)
    return PreciseFileComparison(first, second, comparison)
