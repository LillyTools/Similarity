"""BuildBarks frequency-band edge table recovered from Similarity.exe.

This module describes only the band-to-bin partition observed in the native
BuildBarks routine. It does not recreate PCM decoding, the spectrum builder,
or the per-band statistic / weighting stages.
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
\n\n@dataclass(frozen=True, slots=True)\nclass BuildBarksBandStatistics:\n    means: object\n    sample_standard_deviations: object\n    scales: object\n\n\ndef buildbarks_band_statistics(spectrum_bins, *, standard_deviation_epsilon: float = 1e-6):\n    """Recover per-band mean and adjusted inverse-spread arrays.\n\n    The dispatched helper 0x140001e30's native implementations sum the\n    band values and squared values, then calculate:\n        mean = sum(x) / n\n        sample_variance = max((n*sum(x*x)-sum(x)**2)/(n*(n-1)), 0)\n        sample_std = sqrt(sample_variance)\n\n    BuildBarks then applies sqrt(n/(n-1))/sample_std when sample_std is\n    greater than 1e-6. Algebraically this equals inverse population std.\n    If sample_std <= 1e-6, the native code leaves the sample_std value\n    unchanged in the scale array. This edge behavior is preserved here.\n    """\n    import numpy as np\n    values = _validated_band_vector(spectrum_bins, 'spectrum_bins', BUILD_BARKS_BIN_COUNT)\n    if not np.isfinite(standard_deviation_epsilon) or standard_deviation_epsilon <= 0:\n        raise ValueError('standard_deviation_epsilon must be positive and finite')\n    means = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)\n    sample_stds = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)\n    scales = np.empty(len(BUILD_BARKS_BANDS), dtype=np.float32)\n    eps = np.float32(standard_deviation_epsilon)\n    for band in BUILD_BARKS_BANDS:\n        samples = values[band.start_bin:band.stop_bin].astype(np.float64, copy=False)\n        n = band.bin_count\n        total = float(np.sum(samples, dtype=np.float64))\n        total_sq = float(np.dot(samples, samples))\n        mean = np.float32(total / n)\n        numerator = max(n * total_sq - total * total, 0.0)\n        variance = numerator / (n * (n - 1))\n        sample_std = np.float32(np.sqrt(variance))\n        means[band.index] = mean\n        sample_stds[band.index] = sample_std\n        if sample_std > eps:\n            correction = np.float32(np.sqrt(np.float32(n) / np.float32(n - 1)))\n            scales[band.index] = np.float32(correction / sample_std)\n        else:\n            scales[band.index] = sample_std\n    return BuildBarksBandStatistics(means, sample_stds, scales)\n