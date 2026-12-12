"""Recovered 23-band adjacent-frame correlation stage of CalculateCorrelogram.

The module starts from already-built 1024-bin spectral frames. It does not
recreate PCM decoding, the native cache payload, the spectrum/frame producer,
or the native CFFT window/FFT plan. It can now also accept complex FFT outputs
through the helpers documented below.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

CORRELOGRAM_BIN_COUNT = 1024
CORRELOGRAM_FREQUENCY_DENOMINATOR_HZ = 11025
CORRELOGRAM_UPPER_EDGES_HZ: tuple[int, ...] = (
    100, 200, 300, 400, 510, 630, 770, 920,
    1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150,
    3700, 4400, 5300, 6400, 7700, 9500, 11025,
)


@dataclass(frozen=True, slots=True)
class CorrelogramBand:
    """One half-open frequency-bin interval used by CalculateCorrelogram."""

    index: int
    lower_edge_hz: int
    upper_edge_hz: int
    start_bin: int
    stop_bin: int

    @property
    def bin_count(self) -> int:
        return self.stop_bin - self.start_bin


def correlogram_frequency_to_bin(frequency_hz: int) -> int:
    """Map a frequency edge using floor(f * 1024 / 11025)."""
    if isinstance(frequency_hz, bool) or not isinstance(frequency_hz, int):
        raise TypeError("frequency_hz must be an integer")
    if not 0 <= frequency_hz <= CORRELOGRAM_FREQUENCY_DENOMINATOR_HZ:
        raise ValueError("frequency_hz must be between 0 and 11025 Hz")
    return (frequency_hz * CORRELOGRAM_BIN_COUNT) // CORRELOGRAM_FREQUENCY_DENOMINATOR_HZ


def correlogram_bands() -> tuple[CorrelogramBand, ...]:
    """Return the 23 ordered intervals embedded in Similarity.exe."""
    result: list[CorrelogramBand] = []
    lower_hz = 0
    start_bin = 0
    for index, upper_hz in enumerate(CORRELOGRAM_UPPER_EDGES_HZ):
        stop_bin = correlogram_frequency_to_bin(upper_hz)
        result.append(CorrelogramBand(index, lower_hz, upper_hz, start_bin, stop_bin))
        lower_hz = upper_hz
        start_bin = stop_bin
    return tuple(result)


CORRELOGRAM_BANDS = correlogram_bands()


def _pearson_same_length(left: np.ndarray, right: np.ndarray) -> np.float32:
    """Formula-level equivalent of the unnamed scalar Pearson helper at 0x1408fbae0."""
    count = int(left.size)
    x = left.astype(np.float64, copy=False)
    y = right.astype(np.float64, copy=False)

    sum_x = float(np.sum(x, dtype=np.float64))
    sum_y = float(np.sum(y, dtype=np.float64))
    sum_x2 = float(np.dot(x, x))
    sum_y2 = float(np.dot(y, y))
    dot = float(np.dot(x, y))

    variance_x = max(count * sum_x2 - sum_x * sum_x, 0.0)
    variance_y = max(count * sum_y2 - sum_y * sum_y, 0.0)
    denominator = np.sqrt(variance_x) * np.sqrt(variance_y)
    if denominator <= 0.0:
        return np.float32(0.0)

    score = (count * dot - sum_x * sum_y) / denominator
    if not np.isfinite(score):
        return np.float32(0.0)
    return np.float32(np.clip(score, -1.0, 1.0))


def correlate_adjacent_spectrum_frames(spectrum_frames: np.ndarray) -> np.ndarray:
    """Build raw band-major correlations between every adjacent frame pair.

    Args:
        spectrum_frames: finite float data shaped (frame_count, 1024). Each row
            is an already-prepared spectrum/feature frame from the upstream
            cache path. At least two rows are required.

    Returns:
        A float32 matrix shaped (23, frame_count - 1). Row b contains the
        Pearson correlation between band b of frame t and band b of frame
        t+1, in increasing time order. Rows follow the native frequency-edge
        table above.

    This reproduces the observed 23-band CrossCorrelation stage before the
    separate 0x140905cc0 post-processing/finalizer. It is not a PCM-to-feature
    builder and must not be described as a complete native Precise file
    representation.
    """
    frames = np.asarray(spectrum_frames, dtype=np.float32)
    if frames.ndim != 2 or frames.shape[1] != CORRELOGRAM_BIN_COUNT:
        raise ValueError("spectrum_frames must have shape (frame_count, 1024)")
    if frames.shape[0] < 2:
        raise ValueError("at least two adjacent spectrum frames are required")
    if not np.isfinite(frames).all():
        raise ValueError("spectrum_frames must contain only finite values")
    frames = np.ascontiguousarray(frames)

    result = np.empty((len(CORRELOGRAM_BANDS), frames.shape[0] - 1), dtype=np.float32)
    for band in CORRELOGRAM_BANDS:
        left = frames[:-1, band.start_bin:band.stop_bin]
        right = frames[1:, band.start_bin:band.stop_bin]
        for frame_index in range(frames.shape[0] - 1):
            result[band.index, frame_index] = _pearson_same_length(
                left[frame_index], right[frame_index]
            )
    return result



CORRELOGRAM_FEATURE_NORMALIZATION_EPSILON = np.float32(1e-6)
CORRELOGRAM_FEATURE_BYTE_SCALE = np.float32(256.0)
CORRELOGRAM_FEATURE_BYTE_MAX = np.float32(255.0)


def finalize_correlogram_feature_rows(raw_feature_rows: np.ndarray) -> np.ndarray:
    """Recreate the observed 0x140905cc0 row-normalize and byte-quantize stage.

    The input is the raw (23, time_count) band-major Pearson matrix returned by
    correlate_adjacent_spectrum_frames(). For each of the 23 rows, the native
    path computes min/max. When max-min exceeds 1e-6 it replaces each value by
    (value-min) * (1/(max-min)); otherwise that row is left unchanged.

    The complete flat vector is then multiplied by 256, upper-saturated at 255,
    rounded/conversion-processed by native CVTPS2DQ according to MXCSR, and
    packed with unsigned-byte saturation. This function models the common
    round-to-nearest-even MXCSR mode with np.rint.

    Returns a uint8 matrix with the same (23, time_count) shape. It is not the
    final floating-point comparison vector: the native comparison preparation
    widens these unsigned bytes back to float32 values.
    """
    raw = np.asarray(raw_feature_rows, dtype=np.float32)
    if raw.ndim != 2 or raw.shape[0] != len(CORRELOGRAM_BANDS):
        raise ValueError("raw_feature_rows must have shape (23, time_count)")
    if raw.shape[1] == 0:
        raise ValueError("raw_feature_rows must contain at least one value per band")
    if not np.isfinite(raw).all():
        raise ValueError("raw_feature_rows must contain only finite values")

    normalized = np.ascontiguousarray(raw).copy()
    epsilon = CORRELOGRAM_FEATURE_NORMALIZATION_EPSILON

    for band_index in range(len(CORRELOGRAM_BANDS)):
        row = normalized[band_index]
        minimum = np.float32(np.min(row))
        maximum = np.float32(np.max(row))
        spread = np.float32(maximum - minimum)
        if spread > epsilon:
            reciprocal_spread = np.float32(np.float32(1.0) / spread)
            np.subtract(row, minimum, out=row)
            np.multiply(row, reciprocal_spread, out=row)

    scaled = np.multiply(normalized, CORRELOGRAM_FEATURE_BYTE_SCALE, dtype=np.float32)
    np.minimum(scaled, CORRELOGRAM_FEATURE_BYTE_MAX, out=scaled)
    np.maximum(scaled, np.float32(0.0), out=scaled)
    rounded = np.rint(scaled)
    return rounded.astype(np.uint8)


def prepare_correlogram_feature_vector(spectrum_frames: np.ndarray) -> np.ndarray:
    """Produce the float32 +0x28 comparison vector from prepared spectrum frames.

    This joins the recovered adjacent-frame Pearson stage, the native
    per-segment min/max normalization, and the native uint8 quantization plus
    byte-to-float widening performed before CalculatePrecise comparison.

    Input frames must already be the 1024-bin positive-frequency magnitudes
    with DC omitted. PCM decoding, CFFT window application, and the preceding
    forward FFT remain outside this function.
    """
    raw_rows = correlate_adjacent_spectrum_frames(spectrum_frames)
    quantized = finalize_correlogram_feature_rows(raw_rows)
    return quantized.reshape(-1).astype(np.float32)


def compare_correlogram_spectrum_frames(
    first_frames: np.ndarray,
    second_frames: np.ndarray,
):
    """Compare two sets of prepared 1024-bin spectrum frames through +0x28.

    Each side is converted into the native-style 23-row quantized feature
    vector, then passed to compare_prepared_23_part_features(). The returned
    result is the recovered 23-part Pearson aggregation. This still begins
    after the upstream PCM/window/FFT stage.
    """
    from .precise_prepared_comparison import compare_prepared_23_part_features

    first = prepare_correlogram_feature_vector(first_frames)
    second = prepare_correlogram_feature_vector(second_frames)
    return compare_prepared_23_part_features(first, second)



def prepare_correlogram_feature_vector_from_fft(fft_output: np.ndarray) -> np.ndarray:
    """Prepare the +0x28 feature vector from complex 2048-point FFT outputs.

    Input is the complex CFFT::Forward output in either NumPy complex layout or
    native interleaved (..., 1025, 2) real/imag layout. CFFT::Magnitude is
    applied, the DC bin is omitted, and the existing 23-band correlation and
    byte finalization stages are run.
    """
    from .fft_magnitude import correlogram_magnitude_frames

    magnitudes = correlogram_magnitude_frames(fft_output)
    return prepare_correlogram_feature_vector(magnitudes)


def compare_correlogram_fft_frames(
    first_fft_output: np.ndarray,
    second_fft_output: np.ndarray,
):
    """Compare two sets of complex 2048-point FFT frames through +0x28.

    This consumes CFFT::Forward outputs; it does not decode PCM, apply the
    native time-domain window, or calculate the forward FFT itself.
    """
    from .precise_prepared_comparison import compare_prepared_23_part_features

    first = prepare_correlogram_feature_vector_from_fft(first_fft_output)
    second = prepare_correlogram_feature_vector_from_fft(second_fft_output)
    return compare_prepared_23_part_features(first, second)



def prepare_correlogram_feature_vector_from_samples(decoded_samples: np.ndarray) -> np.ndarray:
    """Prepare +0x28 features from an already-decoded sample stream.

    The reference applies the recovered 2048-point symmetric Hann window,
    uses a 1024-sample hop, runs NumPy rfft, drops the DC magnitude, then
    executes the existing 23-band Pearson/min-max/uint8 stages.

    The input is assumed to be the mono float32 stream that the native
    CalculateCorrelogram call receives. This function does not decode files,
    resample, downmix channels, normalize amplitude, or remove silence.
    NumPy's FFT is a mathematical reference, not the original vendor backend.
    """
    from .fft_magnitude import correlogram_magnitude_frames_from_samples

    magnitude_frames = correlogram_magnitude_frames_from_samples(decoded_samples)
    return prepare_correlogram_feature_vector(magnitude_frames)


def compare_correlogram_sample_streams(
    first_samples: np.ndarray,
    second_samples: np.ndarray,
):
    """Compare two already-decoded mono sample streams through the +0x28 path.

    This connects decoded samples to the recovered 2048-point window/FFT/
    magnitude reference, the 23-band quantized feature builder, and the
    existing 23-part Pearson comparison. Loader semantics and vendor FFT
    backend parity remain outside this API.
    """
    from .precise_prepared_comparison import compare_prepared_23_part_features

    first = prepare_correlogram_feature_vector_from_samples(first_samples)
    second = prepare_correlogram_feature_vector_from_samples(second_samples)
    return compare_prepared_23_part_features(first, second)
