"""Reference implementation of CAudioComparer::CalculateFFTDeflection.

The recovered routine builds a global frequency-weighted mean spectrum,
eleven equal-duration spectrum accumulators, and ten adjacent-segment Pearson
correlations. It uses non-overlapping 4096-point CFFT frames and processes at
most the first 661500 mono float samples.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .fft_magnitude import cfft_magnitude_frames_from_samples

FFT_DEFLECTION_FFT_LENGTH = 4096
FFT_DEFLECTION_HOP_LENGTH = 4096
FFT_DEFLECTION_MAX_INPUT_SAMPLES = 661_500
FFT_DEFLECTION_TIME_SEGMENTS = 11
FFT_DEFLECTION_OUTPUT_COUNT = FFT_DEFLECTION_TIME_SEGMENTS - 1
FFT_DEFLECTION_BUCKET_NUMERATOR = FFT_DEFLECTION_TIME_SEGMENTS * FFT_DEFLECTION_FFT_LENGTH


@dataclass(frozen=True, slots=True)
class FFTDeflectionFeatures:
    """Recovered outputs and diagnostics from CalculateFFTDeflection."""

    weighted_average_spectrum: np.ndarray
    segment_spectra: np.ndarray
    segment_frame_counts: np.ndarray
    adjacent_segment_correlations: np.ndarray
    processed_sample_count: int
    frame_count: int

    @property
    def ready_for_correlation(self) -> bool:
        """The native routine calculates adjacent correlations only above 11 frames."""
        return self.frame_count > FFT_DEFLECTION_TIME_SEGMENTS


def _validate_magnitude_frames(
    magnitude_frames: np.ndarray,
    *,
    processed_sample_count: int,
) -> np.ndarray:
    if isinstance(processed_sample_count, bool) or not isinstance(
        processed_sample_count, (int, np.integer)
    ):
        raise TypeError("processed_sample_count must be an integer")
    sample_count = int(processed_sample_count)
    if sample_count < FFT_DEFLECTION_FFT_LENGTH:
        raise ValueError("processed_sample_count must cover at least one full FFT frame")
    if sample_count > FFT_DEFLECTION_MAX_INPUT_SAMPLES:
        raise ValueError(
            f"processed_sample_count must be <= {FFT_DEFLECTION_MAX_INPUT_SAMPLES}"
        )

    values = np.asarray(magnitude_frames, dtype=np.float32)
    if values.ndim != 2 or values.shape[1] != FFT_DEFLECTION_FFT_LENGTH // 2:
        raise ValueError("magnitude_frames must have shape (frame_count, 2048)")
    if not np.isfinite(values).all():
        raise ValueError("magnitude_frames must contain only finite values")
    if np.any(values < 0.0):
        raise ValueError("magnitude_frames must contain non-negative magnitudes")

    expected_frames = 1 + (
        sample_count - FFT_DEFLECTION_FFT_LENGTH
    ) // FFT_DEFLECTION_HOP_LENGTH
    if values.shape[0] != expected_frames:
        raise ValueError(
            f"expected {expected_frames} non-overlapping FFT frames for "
            f"{sample_count} samples, got {values.shape[0]}"
        )
    return np.ascontiguousarray(values, dtype=np.float32)


def _native_weighted_average(
    summed_spectrum: np.ndarray,
    frame_count: int,
) -> np.ndarray:
    """Apply the native per-bin scale: (2*bin)/(2*frame_count)."""
    if frame_count <= 0:
        return np.zeros(FFT_DEFLECTION_FFT_LENGTH // 2, dtype=np.float32)

    # Native float32 order: reciprocal of 2*count, then (2*bin)*reciprocal.
    inverse_two_count = np.float32(
        np.float32(1.0) / np.float32(np.float32(2.0) * np.float32(frame_count))
    )
    bins = np.arange(1, FFT_DEFLECTION_FFT_LENGTH // 2 + 1, dtype=np.float32)
    doubled_bins = np.multiply(bins, np.float32(2.0), dtype=np.float32)
    weights = np.multiply(doubled_bins, inverse_two_count, dtype=np.float32)
    return np.ascontiguousarray(
        np.multiply(summed_spectrum, weights, dtype=np.float32),
        dtype=np.float32,
    )


def _positive_pearson(left: np.ndarray, right: np.ndarray) -> np.float32:
    """Pearson over all 2048 bins, sanitized and clamped to [0, 1]."""
    x = np.asarray(left, dtype=np.float64)
    y = np.asarray(right, dtype=np.float64)
    x_centered = x - np.mean(x, dtype=np.float64)
    y_centered = y - np.mean(y, dtype=np.float64)
    x_energy = float(np.dot(x_centered, x_centered))
    y_energy = float(np.dot(y_centered, y_centered))
    denominator = np.sqrt(x_energy) * np.sqrt(y_energy)
    if not np.isfinite(denominator) or denominator <= 0.0:
        return np.float32(0.0)

    score = float(np.dot(x_centered, y_centered)) / denominator
    if not np.isfinite(score):
        return np.float32(0.0)
    return np.float32(np.clip(score, 0.0, 1.0))


def calculate_fft_deflection_features(
    magnitude_frames: np.ndarray,
    *,
    processed_sample_count: int,
) -> FFTDeflectionFeatures:
    """Build the global spectrum and ten adjacent temporal-segment scores.

    The native code assigns FFT frame t to temporal segment:
        segment = floor(t * (11 * 4096) / processed_sample_count)

    Each frame's 2048 non-DC magnitudes are added to both the global spectrum
    and its selected segment. The global and segment sums are multiplied by
    bin_index / corresponding_frame_count. If the total frame count is at
    most eleven, the native routine leaves the fixed ten-value output vector
    at zero. Otherwise each adjacent segment pair is compared by a scalar
    Pearson calculation, sanitized and clamped to [0, 1].
    """
    frames = _validate_magnitude_frames(
        magnitude_frames,
        processed_sample_count=processed_sample_count,
    )
    sample_count = int(processed_sample_count)
    frame_count = int(frames.shape[0])
    bin_count = FFT_DEFLECTION_FFT_LENGTH // 2

    global_sum = np.zeros(bin_count, dtype=np.float32)
    segment_sums = np.zeros(
        (FFT_DEFLECTION_TIME_SEGMENTS, bin_count), dtype=np.float32
    )
    segment_counts = np.zeros(FFT_DEFLECTION_TIME_SEGMENTS, dtype=np.int64)

    for frame_index, frame in enumerate(frames):
        segment_index = (
            frame_index * FFT_DEFLECTION_BUCKET_NUMERATOR
        ) // sample_count
        if segment_index < 0 or segment_index >= FFT_DEFLECTION_TIME_SEGMENTS:
            raise RuntimeError(
                f"native time-bucket formula produced invalid segment {segment_index}"
            )

        # 0x140001c80 is called with the magnitude as source (RCX) and each
        # accumulator as destination (RDX); preserve sequential float32 adds.
        global_sum = np.add(global_sum, frame, dtype=np.float32)
        segment_sums[segment_index] = np.add(
            segment_sums[segment_index], frame, dtype=np.float32
        )
        segment_counts[segment_index] += 1

    weighted_global = _native_weighted_average(global_sum, frame_count)
    weighted_segments = np.zeros_like(segment_sums)
    for segment_index, segment_count in enumerate(segment_counts):
        if segment_count:
            weighted_segments[segment_index] = _native_weighted_average(
                segment_sums[segment_index], int(segment_count)
            )

    correlations = np.zeros(FFT_DEFLECTION_OUTPUT_COUNT, dtype=np.float32)
    if frame_count > FFT_DEFLECTION_TIME_SEGMENTS:
        for index in range(FFT_DEFLECTION_OUTPUT_COUNT):
            correlations[index] = _positive_pearson(
                weighted_segments[index],
                weighted_segments[index + 1],
            )

    return FFTDeflectionFeatures(
        weighted_average_spectrum=weighted_global,
        segment_spectra=weighted_segments,
        segment_frame_counts=segment_counts,
        adjacent_segment_correlations=correlations,
        processed_sample_count=sample_count,
        frame_count=frame_count,
    )


def calculate_fft_deflection_from_samples(
    decoded_mono_samples: np.ndarray,
) -> FFTDeflectionFeatures:
    """Run the 4096-point non-overlap CFFT reference and deflection builder.

    Input must already be a float32 mono stream at the LoadSound target rate
    (22050 samples/s for the path that calls this routine). This function
    caps processing at the native 661500-sample bound, applies the recovered
    symmetric Hann window, uses NumPy rFFT as the independent FFT backend,
    and drops DC. Vendor FFT bit parity and low-level rounding are not claimed.
    """
    samples = np.asarray(decoded_mono_samples, dtype=np.float32)
    if samples.ndim != 1:
        raise ValueError("decoded_mono_samples must be one-dimensional")
    if not np.isfinite(samples).all():
        raise ValueError("decoded_mono_samples must contain only finite values")

    processed_count = min(
        int(samples.size), FFT_DEFLECTION_MAX_INPUT_SAMPLES
    )
    if processed_count < FFT_DEFLECTION_FFT_LENGTH:
        raise ValueError(
            "decoded_mono_samples must contain at least 4096 samples"
        )

    processed = np.ascontiguousarray(samples[:processed_count], dtype=np.float32)
    magnitudes = cfft_magnitude_frames_from_samples(
        processed,
        fft_length=FFT_DEFLECTION_FFT_LENGTH,
        hop_length=FFT_DEFLECTION_HOP_LENGTH,
        omit_dc=True,
    )
    return calculate_fft_deflection_features(
        magnitudes,
        processed_sample_count=processed_count,
    )
