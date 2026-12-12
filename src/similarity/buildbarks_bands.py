"""BuildBarks frequency-band edge table recovered from Similarity.exe.

This module independently implements the recovered frequency-bin partition,
per-band mean/sample-standard-deviation statistics, and centered/scaled band
comparison. It does not recreate PCM decoding or the upstream spectrum builder.
"""
from __future__ import annotations

from dataclasses import dataclass


BUILD_BARKS_UPPER_EDGES_HZ: tuple[int, ...] = (
    200, 400, 630, 920, 1270, 1720,
    2320, 3150, 4400, 6400, 9500, 11025,
)
BUILD_BARKS_BIN_COUNT = 2048
BUILD_BARKS_FREQUENCY_DENOMINATOR_HZ = 11025


@dataclass(frozen=True, slots=True)
class BuildBarksBand:
    """One half-open frequency-bin interval used by BuildBarks."""

    index: int
    lower_edge_hz: int
    upper_edge_hz: int
    start_bin: int
    stop_bin: int

    @property
    def bin_count(self) -> int:
        return self.stop_bin - self.start_bin


def buildbarks_frequency_to_bin(frequency_hz: int) -> int:
    """Map a BuildBarks frequency edge to its observed 2048-bin index.

    The native code multiplies the edge frequency by 2**11 and uses an
    integer reciprocal-multiply sequence for division by 11025. For the
    positive integer edge table this is exactly floor(f * 2048 / 11025).
    """
    if isinstance(frequency_hz, bool) or not isinstance(frequency_hz, int):
        raise TypeError("frequency_hz must be an integer")
    if not 0 <= frequency_hz <= BUILD_BARKS_FREQUENCY_DENOMINATOR_HZ:
        raise ValueError("frequency_hz must be between 0 and 11025 Hz")
    return (frequency_hz * BUILD_BARKS_BIN_COUNT) // BUILD_BARKS_FREQUENCY_DENOMINATOR_HZ


def buildbarks_bands() -> tuple[BuildBarksBand, ...]:
    """Return the 12 ordered BuildBarks half-open bin intervals.

    The first lower edge is 0 Hz / bin 0. Every following upper edge comes
    from the twelve integer constants embedded in Similarity.exe.
    The final edge 11025 Hz maps to bin 2048.
    """
    result: list[BuildBarksBand] = []
    lower_hz = 0
    start_bin = 0
    for index, upper_hz in enumerate(BUILD_BARKS_UPPER_EDGES_HZ):
        stop_bin = buildbarks_frequency_to_bin(upper_hz)
        result.append(BuildBarksBand(index, lower_hz, upper_hz, start_bin, stop_bin))
        lower_hz = upper_hz
        start_bin = stop_bin
    return tuple(result)


BUILD_BARKS_BANDS = buildbarks_bands()


def _validated_band_vector(values, name: str, expected_size: int):
    import numpy as np
    array = np.asarray(values, dtype=np.float32)
    if array.ndim != 1 or array.size != expected_size:
        raise ValueError(f'{name} must contain exactly {expected_size} values')
    if not np.isfinite(array).all():
        raise ValueError(f'{name} must contain only finite values')
    return np.ascontiguousarray(array)


def correlate_buildbarks_bands(
    data_bins,
    template_bins,
    data_band_means,
    template_band_means,
    data_band_scales,
    template_band_scales,
):
    """Calculate one centered/scaled dot-product value for each band.

    For band b:
        value[b] = (dot(data_slice, template_slice) / bin_count
                    - data_mean[b] * template_mean[b])
                   * data_scale[b] * template_scale[b]

    This is the operation order observed in BuildBarks after its per-band
    cross-product helper. It does not build the input spectrum or calculate
    the per-band statistics; those six arrays are supplied by the caller.
    The native callsite appends the twelve scalar outputs without a clamp.
    """
    import numpy as np
    bins = _validated_band_vector(data_bins, 'data_bins', BUILD_BARKS_BIN_COUNT)
    template = _validated_band_vector(template_bins, 'template_bins', BUILD_BARKS_BIN_COUNT)
    count = len(BUILD_BARKS_BANDS)
    mean_a = _validated_band_vector(data_band_means, 'data_band_means', count)
    mean_b = _validated_band_vector(template_band_means, 'template_band_means', count)
    scale_a = _validated_band_vector(data_band_scales, 'data_band_scales', count)
    scale_b = _validated_band_vector(template_band_scales, 'template_band_scales', count)
    result = np.empty(count, dtype=np.float32)
    for band in BUILD_BARKS_BANDS:
        width = np.float32(band.bin_count)
        dot = np.float32(np.dot(bins[band.start_bin:band.stop_bin], template[band.start_bin:band.stop_bin]))
        centered = np.float32(
            np.float32(dot / width) - np.float32(mean_a[band.index] * mean_b[band.index])
        )
        result[band.index] = np.float32(
            np.float32(centered * scale_a[band.index]) * scale_b[band.index]
        )
    return result


@dataclass(frozen=True, slots=True)
class BuildBarksBandStatistics:
    means: object
    sample_standard_deviations: object
    scales: object


def buildbarks_band_statistics(spectrum_bins, *, standard_deviation_epsilon: float = 1e-6):
    """Recover per-band mean and adjusted inverse-spread arrays.

    The dispatched helper 0x140001e30's native implementations sum the
    band values and squared values, then calculate:
        mean = sum(x) / n
        sample_variance = max((n*sum(x*x)-sum(x)**2)/(n*(n-1)), 0)
        sample_std = sqrt(sample_variance)

    BuildBarks then applies sqrt(n/(n-1))/sample_std when sample_std is
    greater than 1e-6. Algebraically this equals inverse population std.
    If sample_std <= 1e-6, the native code leaves the sample_std value
    unchanged in the scale array. This edge behavior is preserved here.
    """
    import numpy as np
    values = _validated_band_vector(spectrum_bins, 'spectrum_bins', BUILD_BARKS_BIN_COUNT)
    if not np.isfinite(standard_deviation_epsilon) or standard_deviation_epsilon <= 0:
        raise ValueError('standard_deviation_epsilon must be positive and finite')
    means = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)
    sample_stds = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)
    scales = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)
    eps = np.float32(standard_deviation_epsilon)
    for band in BUILD_BARKS_BANDS:
        samples = values[band.start_bin:band.stop_bin].astype(np.float64, copy=False)
        n = band.bin_count
        total = float(np.sum(samples, dtype=np.float64))
        total_sq = float(np.dot(samples, samples))
        mean = np.float32(total / n)
        numerator = max(n * total_sq - total * total, 0.0)
        variance = numerator / (n * (n - 1))
        sample_std = np.float32(np.sqrt(variance))
        means[band.index] = mean
        sample_stds[band.index] = sample_std
        if sample_std > eps:
            correction = np.float32(np.sqrt(np.float32(n) / np.float32(n - 1)))
            scales[band.index] = np.float32(correction / sample_std)
        else:
            scales[band.index] = sample_std
    return BuildBarksBandStatistics(means, sample_stds, scales)



BUILDBARKS_INPUT_FRAME_LENGTH = BUILD_BARKS_BIN_COUNT
BUILDBARKS_FRAMES_PER_SUM = 4
BUILDBARKS_RING_BUFFER_SLOTS = 5
BUILDBARKS_MINIMUM_FRAME_COUNT = 8


def _validated_buildbarks_frames(magnitude_frames):
    import numpy as np

    frames = np.asarray(magnitude_frames, dtype=np.float32)
    if frames.ndim != 2 or frames.shape[1] != BUILD_BARKS_BIN_COUNT:
        raise ValueError("magnitude_frames must have shape (frame_count, 2048)")
    if frames.shape[0] < BUILDBARKS_MINIMUM_FRAME_COUNT:
        raise ValueError(
            "BuildBarks requires at least 8 magnitude frames "
            "(16384 flattened float values)"
        )
    if not np.isfinite(frames).all():
        raise ValueError("magnitude_frames must contain only finite values")
    return np.ascontiguousarray(frames)


def buildbarks_temporal_features(magnitude_frames):
    """Build all twelve raw BuildBarks temporal descriptor sequences.

    The native routine consumes 2048-bin CFFT magnitude frames and requires
    at least eight frames. It maintains five 2048-float ring-buffer slots.

    Slot 0 starts as the float32 sum of frames 0..3. Slots 1..3 are successive
    four-frame rolling sums. For each later input frame t, the current slot is
    updated as previous_sum - frame[t-4] + frame[t]. The new sum is compared
    against the ring-buffer sum exactly four frame positions earlier.

    For band b and output index k, the mathematical feature is:

        F[b,k] = Pearson(
            sum(magnitude_frames[k+4 : k+8], axis=0)[band_b],
            sum(magnitude_frames[k   : k+4], axis=0)[band_b],
        )

    The native loop produces exactly frame_count - 7 values for each band.
    The returned matrix has shape (12, frame_count - 7), float32 dtype, and
    values are not clamped. PreciseBuild subsequently min/max-normalizes and
    quantizes each descriptor to unsigned bytes.
    """
    import numpy as np

    frames = _validated_buildbarks_frames(magnitude_frames)
    frame_count = int(frames.shape[0])

    rolling = np.zeros(
        (BUILDBARKS_RING_BUFFER_SLOTS, BUILD_BARKS_BIN_COUNT),
        dtype=np.float32,
    )
    slot_statistics: list[BuildBarksBandStatistics | None] = [
        None
    ] * BUILDBARKS_RING_BUFFER_SLOTS

    # Native four-iteration accumulation into ring slot 0.
    for frame_index in range(BUILDBARKS_FRAMES_PER_SUM):
        np.add(rolling[0], frames[frame_index], out=rolling[0])
    slot_statistics[0] = buildbarks_band_statistics(rolling[0])

    # Native warm-up creates sums for windows starting at 1, 2, and 3.
    for incoming_index in range(4, 7):
        target_slot = incoming_index - 3
        previous_slot = target_slot - 1
        np.subtract(
            rolling[previous_slot],
            frames[incoming_index - 4],
            out=rolling[target_slot],
        )
        np.add(
            rolling[target_slot],
            frames[incoming_index],
            out=rolling[target_slot],
        )
        slot_statistics[target_slot] = buildbarks_band_statistics(rolling[target_slot])

    output = np.empty(
        (len(BUILD_BARKS_BANDS), frame_count - 7),
        dtype=np.float32,
    )

    # Advance the five-slot ring. Every emitted item compares windows whose
    # starts differ by exactly four CFFT frame steps.
    for output_index, incoming_index in enumerate(range(7, frame_count)):
        current_slot = (incoming_index - 3) % BUILDBARKS_RING_BUFFER_SLOTS
        previous_rolling_slot = (incoming_index - 4) % BUILDBARKS_RING_BUFFER_SLOTS
        reference_slot = (incoming_index - 7) % BUILDBARKS_RING_BUFFER_SLOTS

        np.subtract(
            rolling[previous_rolling_slot],
            frames[incoming_index - 4],
            out=rolling[current_slot],
        )
        np.add(
            rolling[current_slot],
            frames[incoming_index],
            out=rolling[current_slot],
        )

        current_statistics = buildbarks_band_statistics(rolling[current_slot])
        slot_statistics[current_slot] = current_statistics
        reference_statistics = slot_statistics[reference_slot]
        if reference_statistics is None:
            raise RuntimeError("BuildBarks reference slot statistics were not initialized")

        output[:, output_index] = correlate_buildbarks_bands(
            rolling[current_slot],
            rolling[reference_slot],
            current_statistics.means,
            reference_statistics.means,
            current_statistics.scales,
            reference_statistics.scales,
        )

    return output


def finalize_buildbarks_descriptors(raw_descriptors):
    """Apply PreciseBuild's per-slot min/max normalization and byte packing.

    Each of the twelve descriptor rows is processed independently. If its
    max-minus-min range exceeds 1e-6, values are normalized to [0,1]. The
    values are then multiplied by 256, saturated to [0,255], converted using
    the native cvtps2dq/unsigned-pack path, and stored as uint8. The +0x20
    comparator later widens these bytes back to float32 integer-valued samples.
    """
    import numpy as np

    values = np.asarray(raw_descriptors, dtype=np.float32)
    if values.ndim != 2 or values.shape[0] != len(BUILD_BARKS_BANDS):
        raise ValueError("raw_descriptors must have shape (12, descriptor_length)")
    if values.shape[1] == 0:
        raise ValueError("raw_descriptors must contain at least one value per slot")
    if not np.isfinite(values).all():
        raise ValueError("raw_descriptors must contain only finite values")

    normalized = np.ascontiguousarray(values).copy()
    epsilon = np.float32(1e-6)
    for slot_index in range(len(BUILD_BARKS_BANDS)):
        row = normalized[slot_index]
        minimum = np.float32(np.min(row))
        maximum = np.float32(np.max(row))
        spread = np.float32(maximum - minimum)
        if spread > epsilon:
            np.subtract(row, minimum, out=row)
            reciprocal = np.float32(np.float32(1.0) / spread)
            np.multiply(row, reciprocal, out=row)

    scaled = np.multiply(normalized, np.float32(256.0), dtype=np.float32)
    np.minimum(scaled, np.float32(255.0), out=scaled)
    np.maximum(scaled, np.float32(0.0), out=scaled)
    return np.rint(scaled).astype(np.uint8)


def prepare_buildbarks_feature_slots(magnitude_frames):
    """Return twelve widened float32 descriptor arrays ready for +0x20."""
    import numpy as np

    raw = buildbarks_temporal_features(magnitude_frames)
    quantized = finalize_buildbarks_descriptors(raw)
    widened = quantized.astype(np.float32)
    return tuple(np.ascontiguousarray(widened[index]) for index in range(12))


def prepare_buildbarks_feature_slots_from_samples(decoded_samples):
    """Prepare +0x20 descriptor slots from already-decoded mono float samples.

    The 4096-point/2048-hop Hann-windowed NumPy FFT reference is followed by
    CFFT magnitude extraction, BuildBarks rolling four-frame band correlation,
    and PreciseBuild's per-descriptor byte finalization.

    File decoding, channel downmix, sample-rate conversion, level normalization,
    and vendor FFT bitwise parity remain outside this reference function.
    """
    from .fft_magnitude import precise_build_magnitude_frames_from_samples

    magnitude_frames = precise_build_magnitude_frames_from_samples(decoded_samples)
    return prepare_buildbarks_feature_slots(magnitude_frames)


def compare_buildbarks_spectrum_frames(first_magnitude_frames, second_magnitude_frames):
    """Compare two 4096-point magnitude-frame streams through the +0x20 path."""
    from .precise_prepared_comparison import compare_prepared_12_slot_features

    first_slots = prepare_buildbarks_feature_slots(first_magnitude_frames)
    second_slots = prepare_buildbarks_feature_slots(second_magnitude_frames)
    return compare_prepared_12_slot_features(first_slots, second_slots)


def compare_buildbarks_sample_streams(first_samples, second_samples):
    """Compare two already-decoded mono sample streams through PreciseBuild."""
    from .fft_magnitude import precise_build_magnitude_frames_from_samples

    first_frames = precise_build_magnitude_frames_from_samples(first_samples)
    second_frames = precise_build_magnitude_frames_from_samples(second_samples)
    return compare_buildbarks_spectrum_frames(first_frames, second_frames)



def prepare_buildbarks_precalculated_slots(
    magnitude_frames,
    *,
    window_length=300,
):
    """Build +0x20 byte descriptors and execute PrecisePrecalculate on them."""
    from .precise_precalculate import prepare_precise_precalculate_slots

    byte_slots = prepare_buildbarks_feature_slots(magnitude_frames)
    return prepare_precise_precalculate_slots(
        byte_slots,
        window_length=window_length,
    )


def compare_buildbarks_precalculated_spectrum_frames(
    first_magnitude_frames,
    second_magnitude_frames,
    *,
    window_length=300,
):
    """Compare two spectrum-frame streams through the explicit native prep step."""
    from .precise_precalculate import compare_precise_precalculated_slots

    first = prepare_buildbarks_precalculated_slots(
        first_magnitude_frames,
        window_length=window_length,
    )
    second = prepare_buildbarks_precalculated_slots(
        second_magnitude_frames,
        window_length=window_length,
    )
    return compare_precise_precalculated_slots(first, second)


def compare_buildbarks_precalculated_sample_streams(
    first_samples,
    second_samples,
    *,
    window_length=300,
):
    """Compare decoded mono streams through BuildBarks and PrecisePrecalculate."""
    from .fft_magnitude import precise_build_magnitude_frames_from_samples

    first_frames = precise_build_magnitude_frames_from_samples(first_samples)
    second_frames = precise_build_magnitude_frames_from_samples(second_samples)
    return compare_buildbarks_precalculated_spectrum_frames(
        first_frames,
        second_frames,
        window_length=window_length,
    )
