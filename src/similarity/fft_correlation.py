"""Independent 512-point overlap-save FFT correlation reference implementation.

This module reconstructs the mathematics of blockwise FFT cross-correlation.
It does not contain vendor code and is not a complete acoustic fingerprint
extractor.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

try:  # Optional acceleration for CPU-side reference runs.
    from scipy import fft as _scipy_fft
except ImportError:  # pragma: no cover - exercised on minimal installs
    _scipy_fft = None

from .audio_correlation import _as_audio_vector


def _window_statistics(signal: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Return sliding sums and unnormalised centred sums of squares."""
    x = np.asarray(signal, dtype=np.float64)
    prefix = np.empty(x.size + 1, dtype=np.float64)
    prefix_sq = np.empty(x.size + 1, dtype=np.float64)
    prefix[0] = 0.0
    prefix_sq[0] = 0.0
    np.cumsum(x, dtype=np.float64, out=prefix[1:])
    np.cumsum(x * x, dtype=np.float64, out=prefix_sq[1:])
    starts = np.arange(x.size - window + 1, dtype=np.int64)
    sums = prefix[starts + window] - prefix[starts]
    sums_sq = prefix_sq[starts + window] - prefix_sq[starts]
    variance = sums_sq - sums * sums / window
    np.maximum(variance, 0.0, out=variance)
    return sums, variance


def fft_cross_correlation_sums(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    fft_size: int = 512,
) -> np.ndarray:
    """Compute valid sliding dot products using block FFT convolution.

    The template is reversed before convolution, so output sample i is the
    dot product of signal[i:i+len(template)] and template. Each block processes
    fft_size - len(template) + 1 candidate offsets.
    """
    x = _as_audio_vector(signal, "signal").astype(np.float64, copy=False)
    y = _as_audio_vector(template, "template").astype(np.float64, copy=False)
    if y.size > x.size:
        raise ValueError("template cannot be longer than signal")
    if fft_size < 2 or fft_size & (fft_size - 1):
        raise ValueError("fft_size must be a power of two greater than one")
    if y.size > fft_size:
        raise ValueError("template cannot be longer than fft_size")

    window = int(y.size)
    output_count = x.size - window + 1
    step = fft_size - window + 1
    rfft = _scipy_fft.rfft if _scipy_fft is not None else np.fft.rfft
    irfft = _scipy_fft.irfft if _scipy_fft is not None else np.fft.irfft
    template_spectrum = rfft(y[::-1], n=fft_size)
    dots = np.empty(output_count, dtype=np.float64)
    block_count = (output_count + step - 1) // step
    last_block_start = (block_count - 1) * step
    padded_length = last_block_start + fft_size
    padded = np.pad(x, (0, padded_length - x.size)) if padded_length > x.size else x

    # Batch FFTs to avoid one Python/FFT dispatch per 512-sample block while
    # bounding temporary memory for very large signals.
    windows = np.lib.stride_tricks.sliding_window_view(padded, fft_size)
    batch_blocks = 4096
    first = window - 1
    for block_start in range(0, block_count, batch_blocks):
        block_end = min(block_count, block_start + batch_blocks)
        starts = np.arange(block_start, block_end, dtype=np.int64) * step
        block_windows = windows[starts]
        convolution = irfft(
            rfft(block_windows, n=fft_size, axis=1) * template_spectrum,
            n=fft_size,
            axis=1,
        )
        valid = min((block_end - block_start) * step, output_count - block_start * step)
        dots[block_start * step : block_start * step + valid] = convolution[
            :, first : first + step
        ].reshape(-1)[:valid]

    return dots.astype(np.float32)


def fft_normalized_cross_correlation(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    fft_size: int = 512,
    epsilon: float = 1e-12,
) -> np.ndarray:
    """Return Pearson-normalized correlation scores using block FFTs.

    Scores are in [-1, 1]. Constant/near-constant windows produce zero.
    """
    x = _as_audio_vector(signal, "signal")
    y = _as_audio_vector(template, "template")
    if y.size > x.size:
        raise ValueError("template cannot be longer than signal")
    if epsilon <= 0 or not np.isfinite(epsilon):
        raise ValueError("epsilon must be a positive finite number")

    dots = fft_cross_correlation_sums(x, y, fft_size=fft_size).astype(np.float64)
    sums, variance_x = _window_statistics(x, int(y.size))
    y64 = y.astype(np.float64, copy=False)
    sum_y = float(np.sum(y64, dtype=np.float64))
    sum_y2 = float(np.dot(y64, y64))
    variance_y = max(0.0, sum_y2 - sum_y * sum_y / y.size)
    covariance = dots - sums * (sum_y / y.size)
    denominator_squared = variance_x * variance_y

    scores = np.zeros(dots.size, dtype=np.float64)
    valid = (
        (variance_x > epsilon)
        & (variance_y > epsilon)
        & (denominator_squared > epsilon)
    )
    scores[valid] = covariance[valid] / np.sqrt(denominator_squared[valid])
    np.clip(scores, -1.0, 1.0, out=scores)
    return scores.astype(np.float32)


def fft_cross_correlation_sums_full(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    fft_size: int | None = None,
) -> np.ndarray:
    """Compute all valid sliding dot products using one zero-padded DFT.

    The transform size defaults to the next power of two at least
    len(signal) + len(template) - 1. The spectral product is
    FFT(signal) * conjugate(FFT(template)), which yields linear
    cross-correlation after the inverse transform. Only valid offsets
    0..N-M are returned.

    This is an independent full-transform reference. The native executable
    has its own size planner, transform implementation, packing, and
    chunking rules; this function reproduces the mathematical result, not
    the native buffer layout or bit-level numerical behavior.
"""
    x = _as_audio_vector(signal, "signal").astype(np.float64, copy=False)
    y = _as_audio_vector(template, "template").astype(np.float64, copy=False)
    if y.size > x.size:
        raise ValueError("template cannot be longer than signal")

    minimum_size = int(x.size + y.size - 1)
    if fft_size is None:
        transform_size = 1 << (minimum_size - 1).bit_length()
    else:
        if isinstance(fft_size, bool) or not isinstance(fft_size, (int, np.integer)):
            raise TypeError("fft_size must be an integer or None")
        transform_size = int(fft_size)
        if transform_size < 2 or transform_size & (transform_size - 1):
            raise ValueError("fft_size must be a power of two greater than one")
        if transform_size < minimum_size:
            raise ValueError("fft_size is too small for zero-padded linear correlation")

    rfft = _scipy_fft.rfft if _scipy_fft is not None else np.fft.rfft
    irfft = _scipy_fft.irfft if _scipy_fft is not None else np.fft.irfft
    signal_spectrum = rfft(x, n=transform_size)
    template_spectrum = rfft(y, n=transform_size)
    cross_spectrum = signal_spectrum * np.conjugate(template_spectrum)
    correlation = irfft(cross_spectrum, n=transform_size)
    valid_count = x.size - y.size + 1
    return correlation[:valid_count].astype(np.float32)



def fft_cross_correlation_sums_tiled(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    fft_size: int | None = None,
) -> np.ndarray:
    """Compute valid sliding dot products with independent overlap-save DFT.

    The default transform size is next_power_of_two(2 * template_length).
    Each block advances by T-M+1 candidates. This reproduces the mathematical
    tiled correlation contract, not the vendor's exact chunk offsets/buffers.
    """
    x = _as_audio_vector(signal, "signal").astype(np.float64, copy=False)
    y = _as_audio_vector(template, "template").astype(np.float64, copy=False)
    if y.size > x.size:
        raise ValueError("template cannot be longer than signal")

    minimum_size = 2 * int(y.size)
    if fft_size is None:
        transform_size = 1 << (minimum_size - 1).bit_length()
    else:
        if isinstance(fft_size, bool) or not isinstance(fft_size, (int, np.integer)):
            raise TypeError("fft_size must be an integer or None")
        transform_size = int(fft_size)
        if transform_size < 2 or transform_size & (transform_size - 1):
            raise ValueError("fft_size must be a power of two greater than one")
        if transform_size < y.size:
            raise ValueError("fft_size must be at least the template length")

    step = transform_size - y.size + 1
    if step <= 0:
        raise ValueError("fft_size does not leave any valid output positions")

    rfft = _scipy_fft.rfft if _scipy_fft is not None else np.fft.rfft
    irfft = _scipy_fft.irfft if _scipy_fft is not None else np.fft.irfft
    reversed_template_spectrum = rfft(y[::-1], n=transform_size)
    output_count = x.size - y.size + 1
    output = np.empty(output_count, dtype=np.float32)

    for output_start in range(0, output_count, step):
        block = np.zeros(transform_size, dtype=np.float64)
        copied = min(transform_size, x.size - output_start)
        block[:copied] = x[output_start : output_start + copied]
        convolution = irfft(
            rfft(block, n=transform_size) * reversed_template_spectrum,
            n=transform_size,
        )
        valid = min(step, output_count - output_start)
        first_valid = y.size - 1
        output[output_start : output_start + valid] = convolution[
            first_valid : first_valid + valid
        ].astype(np.float32)
    return output


@dataclass(frozen=True, slots=True)
class NativeCrossCorrelationPlan:
    """Independent plan mirroring target #5 route selection."""

    requested_mode: int
    selected_mode: int
    strategy: str
    signal_length: int
    template_length: int
    candidate_count: int
    metric: int
    fft_size: int | None
    block_step: int | None


def plan_native_target5_cross_correlation(
    signal_length: int,
    template_length: int,
    *,
    mode: int = 0,
) -> NativeCrossCorrelationPlan:
    """Plan direct/full/tiled route using the observed target #5 policy.

    Internal mode values: 0=automatic, 1=direct, 2=full DFT, 3=tiled DFT.
    Automatic metric = floor(min(N,M) * (N-M+1) / max(N,M)).
    """
    for value, name in (
        (signal_length, "signal_length"),
        (template_length, "template_length"),
        (mode, "mode"),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise TypeError(f"{name} must be an integer")

    n, m, requested = int(signal_length), int(template_length), int(mode)
    if n <= 0 or m <= 0:
        raise ValueError("input lengths must be positive")
    if m > n:
        raise ValueError("signal_length must be at least template_length")
    if requested not in (0, 1, 2, 3):
        raise ValueError("mode must be 0, 1, 2, or 3")

    candidate_count = n - m + 1
    metric = (min(n, m) * candidate_count) // max(n, m)
    if requested == 0:
        if metric <= 383:
            selected = 1
        elif max(n, m) >= 3 * min(n, m):
            selected = 3
        else:
            selected = 2
    else:
        selected = requested

    if selected == 1:
        return NativeCrossCorrelationPlan(
            requested, selected, "direct", n, m, candidate_count, metric, None, None
        )
    if selected == 2:
        size = 1 << (n + m - 2).bit_length()
        return NativeCrossCorrelationPlan(
            requested, selected, "full_dft", n, m, candidate_count, metric, size, None
        )

    size = 1 << (2 * min(n, m) - 1).bit_length()
    return NativeCrossCorrelationPlan(
        requested, selected, "tiled_dft", n, m, candidate_count, metric, size, size - m + 1
    )


def adaptive_cross_correlation_sums(
    signal: np.ndarray,
    template: np.ndarray,
    *,
    mode: int = 0,
) -> tuple[np.ndarray, NativeCrossCorrelationPlan]:
    """Return raw sliding dot products and the selected independent plan."""
    x = _as_audio_vector(signal, "signal")
    y = _as_audio_vector(template, "template")
    plan = plan_native_target5_cross_correlation(x.size, y.size, mode=mode)

    if plan.strategy == "direct":
        dots = np.correlate(x.astype(np.float64), y.astype(np.float64), mode="valid")
        return dots.astype(np.float32), plan
    if plan.strategy == "full_dft":
        return fft_cross_correlation_sums_full(x, y, fft_size=plan.fft_size), plan
    return fft_cross_correlation_sums_tiled(x, y, fft_size=plan.fft_size), plan
