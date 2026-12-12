"""Reference magnitude calculation for Similarity's native CFFT::Magnitude.

The native CFFT class writes N/2+1 positive-frequency magnitudes from the
interleaved complex FFT output. This module recreates the mathematical
magnitude operation; it does not recreate the native FFT plan or the window
coefficients applied by CFFT::Forward.
"""
from __future__ import annotations

import numpy as np


def complex_fft_magnitudes(fft_output: np.ndarray) -> np.ndarray:
    """Calculate sqrt(real**2 + imag**2) for every complex FFT bin.

    Accepted input layouts:
      - a NumPy complex array with shape (..., bins);
      - a real array with shape (..., bins, 2), where the final axis is
        [real, imaginary], matching the native interleaved complex layout.

    The result is float32 and preserves all leading dimensions. The native
    implementation uses a fast reciprocal-square-root refinement for common
    values and a square-root path for very small values, so this reference
    matches the mathematical operation but is not guaranteed bit-identical.
    """
    values = np.asarray(fft_output)

    if np.iscomplexobj(values):
        if values.ndim < 1 or values.shape[-1] == 0:
            raise ValueError("fft_output must contain at least one complex bin")
        real = np.asarray(values.real, dtype=np.float32)
        imag = np.asarray(values.imag, dtype=np.float32)
    else:
        if values.ndim < 2 or values.shape[-1] != 2 or values.shape[-2] == 0:
            raise ValueError(
                "real-valued fft_output must have shape (..., bins, 2)"
            )
        interleaved = np.asarray(values, dtype=np.float32)
        real = interleaved[..., 0]
        imag = interleaved[..., 1]

    if not np.isfinite(real).all() or not np.isfinite(imag).all():
        raise ValueError("FFT real and imaginary components must be finite")

    real_squared = np.multiply(real, real, dtype=np.float32)
    imag_squared = np.multiply(imag, imag, dtype=np.float32)
    squared_magnitude = np.add(real_squared, imag_squared, dtype=np.float32)
    magnitude = np.sqrt(squared_magnitude, dtype=np.float32)

    if not np.isfinite(magnitude).all():
        raise FloatingPointError("FFT magnitude overflowed float32")
    return np.ascontiguousarray(magnitude, dtype=np.float32)


def positive_frequency_magnitudes(
    fft_output: np.ndarray,
    *,
    fft_length: int,
    omit_dc: bool = False,
) -> np.ndarray:
    """Convert a real-input FFT output to its N/2+1 positive-bin magnitudes.

    The native CFFT::Magnitude output includes DC at index 0 and the Nyquist
    bin at index N/2. The correlogram caller discards DC by reading from the
    returned pointer + sizeof(float), while the 4096-point PreciseBuild caller
    similarly skips its first magnitude.
    """
    if isinstance(fft_length, bool) or not isinstance(fft_length, (int, np.integer)):
        raise TypeError("fft_length must be an integer")
    if fft_length <= 0 or fft_length % 2:
        raise ValueError("fft_length must be a positive even integer")

    magnitude = complex_fft_magnitudes(fft_output)
    expected_bins = int(fft_length) // 2 + 1
    if magnitude.shape[-1] != expected_bins:
        raise ValueError(
            f"FFT output must contain {expected_bins} complex bins for "
            f"fft_length={fft_length}, got {magnitude.shape[-1]}"
        )
    return magnitude[..., 1:] if omit_dc else magnitude


def correlogram_magnitude_frames(fft_output: np.ndarray) -> np.ndarray:
    """Return the 1024 non-DC magnitude bins from each 2048-point FFT frame."""
    return positive_frequency_magnitudes(
        fft_output,
        fft_length=2048,
        omit_dc=True,
    )


def precise_build_magnitude_frames(fft_output: np.ndarray) -> np.ndarray:
    """Return the 2048 non-DC magnitude bins from each 4096-point FFT frame.

    PreciseBuild calls CFFT::Init/Forward with N=4096, then CFFT::Magnitude.
    It appends the output range beginning one float after the returned pointer,
    retaining bins 1..2048 and dropping DC.
    """
    return positive_frequency_magnitudes(
        fft_output,
        fft_length=4096,
        omit_dc=True,
    )
