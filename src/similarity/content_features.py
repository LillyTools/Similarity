"""Joined LoadSound-to-CompareFile feature preparation for Similarity's Content path.

This module starts from decoded PCM supplied by an external decoder. It
recreates the observed sample-format conversion, mono downmix, sample-rate
conversion, activity-start selection, Skeleton/FFTDeflection feature
producers, and final three-component comparison. It does not decode files or
claim vendor FFT/IPP bit parity.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .audio_input_conversion import (
    LOADSOUND_SOURCE_CHANNEL_COUNTS,
    convert_pcm_frames_to_mono_float32,
    downsample_integer_rate_ratio,
    loadsound_activity_start_offset,
    resample_fractional_rate_ratio,
)
from .content_comparison import ContentComparison, compare_content_features
from .fft_deflection import (
    FFT_DEFLECTION_MAX_INPUT_SAMPLES,
    FFTDeflectionFeatures,
    calculate_fft_deflection_from_samples,
)
from .skeleton_features import SkeletonFeatures, calculate_skeleton_features


@dataclass(frozen=True, slots=True)
class ContentFileFeatures:
    """The three arrays consumed by native CompareFile, plus loader diagnostics."""

    global_spectrum: np.ndarray
    skeleton: np.ndarray
    deflection: np.ndarray
    source_sample_count: int
    converted_sample_count: int
    activity_start_offset: int
    processed_sample_count: int
    target_sample_rate: int
    fft_frame_count: int


@dataclass(frozen=True, slots=True)
class ContentFileComparison:
    """A pair of prepared files and their native-style three-component score."""

    first: ContentFileFeatures
    second: ContentFileFeatures
    comparison: ContentComparison

    @property
    def score(self) -> np.float32:
        return self.comparison.score


def _validate_sample_rate(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an integer")
    rate = int(value)
    if rate <= 0:
        raise ValueError(f"{name} must be positive")
    return rate


def prepare_content_features_from_pcm(
    pcm_samples: np.ndarray,
    *,
    sample_format_code: int,
    channel_layout_code: int,
    source_sample_rate: int,
    target_sample_rate: int = 22050,
) -> ContentFileFeatures:
    """Prepare one Content feature set from externally decoded interleaved PCM.

    Processing order follows the LoadSound-to-CompareFile path:

      1. convert source int8/int16/float32 frames to float32 mono;
      2. resample to the requested target rate, using integer group averaging
         for exact integer ratios and the fractional-phase callback otherwise;
      3. apply the recovered LoadSound activity-start selection;
      4. create the 2048-bin global weighted spectrum, 100-value Skeleton,
         and ten-value FFTDeflection descriptors.

    The input is decoder PCM, not a WAV/MP3/FLAC file. The default target rate
    is 22050 samples/s, which is the LoadSound branch feeding the Content
    feature producers in the analyzed executable. This reference is suitable
    for formula/structure testing but not bit-identical decoder or IPP parity.
    """
    source_rate = _validate_sample_rate(source_sample_rate, "source_sample_rate")
    target_rate = _validate_sample_rate(target_sample_rate, "target_sample_rate")

    channels = LOADSOUND_SOURCE_CHANNEL_COUNTS.get(int(channel_layout_code))
    if channels is None:
        # Delegate the authoritative error message and type checks to the
        # converter; this branch only provides source frame-count diagnostics.
        converted = convert_pcm_frames_to_mono_float32(
            pcm_samples,
            sample_format_code=sample_format_code,
            channel_layout_code=channel_layout_code,
        )
        channels = LOADSOUND_SOURCE_CHANNEL_COUNTS[int(channel_layout_code)]
    else:
        converted = convert_pcm_frames_to_mono_float32(
            pcm_samples,
            sample_format_code=sample_format_code,
            channel_layout_code=channel_layout_code,
        )

    raw = np.asarray(pcm_samples)
    if raw.ndim == 1:
        if raw.size % channels:
            raise ValueError("interleaved PCM sample count must be divisible by channel count")
        source_frame_count = int(raw.size // channels)
    else:
        source_frame_count = int(raw.shape[0])

    ratio_integer, remainder = divmod(source_rate, target_rate)
    if remainder == 0:
        mono = downsample_integer_rate_ratio(
            converted,
            source_sample_rate=source_rate,
            target_sample_rate=target_rate,
        )
    else:
        mono = resample_fractional_rate_ratio(
            converted,
            source_sample_rate=source_rate,
            target_sample_rate=target_rate,
        )

    mono = np.ascontiguousarray(mono, dtype=np.float32)
    converted_count = int(mono.size)
    start_offset = loadsound_activity_start_offset(
        mono,
        target_sample_rate=target_rate,
    )
    trimmed = np.ascontiguousarray(mono[start_offset:], dtype=np.float32)

    # Both native Content feature producers require one complete 4096-sample
    # frame and cap their feature source at the same 661500-sample boundary.
    skeleton: SkeletonFeatures = calculate_skeleton_features(trimmed)
    deflection: FFTDeflectionFeatures = calculate_fft_deflection_from_samples(
        trimmed
    )
    processed_count = min(
        int(trimmed.size), FFT_DEFLECTION_MAX_INPUT_SAMPLES
    )

    return ContentFileFeatures(
        global_spectrum=deflection.weighted_average_spectrum,
        skeleton=skeleton.values,
        deflection=deflection.adjacent_segment_correlations,
        source_sample_count=source_frame_count,
        converted_sample_count=converted_count,
        activity_start_offset=int(start_offset),
        processed_sample_count=processed_count,
        target_sample_rate=target_rate,
        fft_frame_count=deflection.frame_count,
    )


def compare_content_file_features(
    first: ContentFileFeatures,
    second: ContentFileFeatures,
) -> ContentComparison:
    """Compare two prepared Content feature sets using native CompareFile math."""
    if first.target_sample_rate != second.target_sample_rate:
        raise ValueError("Content feature sets must use the same target sample rate")
    return compare_content_features(
        first.global_spectrum,
        second.global_spectrum,
        first.skeleton,
        second.skeleton,
        first.deflection,
        second.deflection,
    )


def compare_content_pcm(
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
) -> ContentFileComparison:
    """Run the joined PCM preparation and CompareFile score for a pair of inputs."""
    first = prepare_content_features_from_pcm(
        first_pcm,
        sample_format_code=first_sample_format_code,
        channel_layout_code=first_channel_layout_code,
        source_sample_rate=first_source_sample_rate,
        target_sample_rate=target_sample_rate,
    )
    second = prepare_content_features_from_pcm(
        second_pcm,
        sample_format_code=second_sample_format_code,
        channel_layout_code=second_channel_layout_code,
        source_sample_rate=second_source_sample_rate,
        target_sample_rate=target_sample_rate,
    )
    comparison = compare_content_file_features(first, second)
    return ContentFileComparison(first, second, comparison)
