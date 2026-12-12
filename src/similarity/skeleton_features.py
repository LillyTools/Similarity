"""Reference implementation of CAudioComparer::CalculateSkeleton.

The native routine uses 100 fixed-width buckets over a 661500-sample maximum.
Its actual scalar formula includes a factor of two in both moment divisors;
it is therefore not the textbook population standard deviation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SKELETON_MINIMUM_INPUT_SAMPLES = 4096
SKELETON_MAX_INPUT_SAMPLES = 661_500
SKELETON_OUTPUT_COUNT = 100
SKELETON_BUCKET_SIZE = SKELETON_MAX_INPUT_SAMPLES // SKELETON_OUTPUT_COUNT


@dataclass(frozen=True, slots=True)
class SkeletonFeatures:
    """Fixed-length waveform moment descriptor and its input diagnostics."""

    values: np.ndarray
    processed_sample_count: int
    populated_bucket_count: int
    bucket_size: int = SKELETON_BUCKET_SIZE


def _native_bucket_value(samples: np.ndarray) -> np.float32:
    """Reproduce the scalar float32 accumulation and final moment formula."""
    sum_values = np.float32(0.0)
    sum_squares = np.float32(0.0)

    for value in samples:
        sample = np.float32(value)
        sum_values = np.float32(sum_values + sample)
        square = np.float32(sample * sample)
        sum_squares = np.float32(sum_squares + square)

    count = int(samples.size)
    if count == 0:
        return np.float32(0.0)

    # Native disassembly computes 1/(2*count), not 1/count.
    denominator = np.float32(np.float32(2.0) * np.float32(count))
    inverse_denominator = np.float32(np.float32(1.0) / denominator)
    scaled_sum = np.float32(sum_values * inverse_denominator)
    scaled_sum_squares = np.float32(sum_squares * inverse_denominator)
    variance_like = np.float32(
        scaled_sum_squares - np.float32(scaled_sum * scaled_sum)
    )
    if variance_like <= np.float32(0.0):
        return np.float32(0.0)
    return np.float32(np.sqrt(variance_like))


def calculate_skeleton_features(
    decoded_mono_samples: np.ndarray,
) -> SkeletonFeatures:
    """Build the native 100-value fixed-width waveform descriptor.

    Native behavior:
    - Require at least 4096 float samples.
    - Process only the first 661500 samples.
    - Always produce exactly 100 output values.
    - Each complete bucket covers 6615 samples (661500 / 100).
    - An incomplete final bucket is emitted using its actual sample count.
    - Remaining buckets are zero when the input is shorter than the full
      661500-sample range.

    For a bucket with n samples, sequential float32 sums are formed:
        S = sum(x)
        Q = sum(x*x)

    The native scalar result is:
        scale = 1/(2*n)
        value = sqrt(max(0, Q*scale - (S*scale)**2))

    This differs from population standard deviation, which divides both
    moments by n. Do not replace the native factor 2*n with n.
    """
    samples = np.asarray(decoded_mono_samples, dtype=np.float32)
    if samples.ndim != 1:
        raise ValueError("decoded_mono_samples must be one-dimensional")
    if not np.isfinite(samples).all():
        raise ValueError("decoded_mono_samples must contain only finite values")
    if samples.size < SKELETON_MINIMUM_INPUT_SAMPLES:
        raise ValueError(
            f"decoded_mono_samples must contain at least "
            f"{SKELETON_MINIMUM_INPUT_SAMPLES} samples"
        )

    processed_count = min(int(samples.size), SKELETON_MAX_INPUT_SAMPLES)
    processed = np.ascontiguousarray(samples[:processed_count], dtype=np.float32)
    result = np.zeros(SKELETON_OUTPUT_COUNT, dtype=np.float32)

    populated = 0
    for bucket_index in range(SKELETON_OUTPUT_COUNT):
        start = bucket_index * SKELETON_BUCKET_SIZE
        if start >= processed_count:
            break
        end = min(start + SKELETON_BUCKET_SIZE, processed_count)
        result[bucket_index] = _native_bucket_value(processed[start:end])
        populated += 1

    return SkeletonFeatures(
        values=result,
        processed_sample_count=processed_count,
        populated_bucket_count=populated,
    )
