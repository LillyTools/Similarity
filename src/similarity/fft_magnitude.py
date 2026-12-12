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



def native_symmetric_hann_window(fft_length: int) -> np.ndarray:
    """Build the symmetric Hann window recovered from CFFT::Init.

    The native window builder uses theta=2*pi/(N-1), obtains cosine values
    for theta and 2*theta, then uses a paired Chebyshev recurrence to generate
    the symmetric coefficients:

        w[n] = 0.5 * (1 - cos(2*pi*n/(N-1)))

    The native builder special-cases N=3 by explicitly setting both endpoints
    to zero; the middle coefficient remains its initialized value 1.0. The
    CFFT initializer itself accepts power-of-two transform sizes, while this
    lower-level window equation is defined for every integer N >= 3.

    The independent implementation evaluates the cosine expression directly
    in float64 and rounds once to float32. The native path uses a double-
    precision recurrence and then converts pairs to float32, so small
    coefficient differences may accumulate; this is mathematical parity,
    not a bit-identical reproduction of the native recurrence.
    """
    if isinstance(fft_length, bool) or not isinstance(fft_length, (int, np.integer)):
        raise TypeError("fft_length must be an integer")
    if fft_length < 3:
        raise ValueError("fft_length must be at least 3")

    length = int(fft_length)
    positions = np.arange(length, dtype=np.float64)
    phase = (2.0 * np.pi * positions) / float(length - 1)
    window = 0.5 * (1.0 - np.cos(phase))
    window[0] = 0.0
    window[-1] = 0.0
    return np.ascontiguousarray(window.astype(np.float32))


def apply_native_cfft_window(frames: np.ndarray) -> np.ndarray:
    """Multiply one or more complete real input frames by the native Hann window.

    The transform length is taken from the last axis. This reproduces the
    elementwise float multiplication performed by CFFT::Forward before its
    real-to-complex transform. It does not execute the FFT.
    """
    values = np.asarray(frames, dtype=np.float32)
    if values.ndim < 1 or values.shape[-1] < 3:
        raise ValueError("frames must have a final dimension of at least 3 samples")
    if not np.isfinite(values).all():
        raise ValueError("frames must contain only finite samples")

    window = native_symmetric_hann_window(int(values.shape[-1]))
    return np.ascontiguousarray(
        np.multiply(values, window, dtype=np.float32),
        dtype=np.float32,
    )


def frame_audio_for_cfft(
    samples: np.ndarray,
    *,
    fft_length: int,
    hop_length: int | None = None,
) -> np.ndarray:
    """Split a mono sample vector into complete overlapping CFFT input frames.

    Native call sites use a 50% overlap:
      - CalculateCorrelogram: N=2048, hop=1024.
      - PreciseBuild: N=4096, hop=2048.

    Incomplete trailing samples are ignored; the native loops do not zero-pad
    an incomplete final frame. The default hop is fft_length//2.
    """
    if isinstance(fft_length, bool) or not isinstance(fft_length, (int, np.integer)):
        raise TypeError("fft_length must be an integer")
    if fft_length < 4 or (fft_length & (fft_length - 1)) != 0:
        raise ValueError("fft_length must be a power of two of at least 4")

    width = int(fft_length)
    if hop_length is None:
        hop = width // 2
    else:
        if isinstance(hop_length, bool) or not isinstance(hop_length, (int, np.integer)):
            raise TypeError("hop_length must be an integer")
        hop = int(hop_length)
    if hop <= 0:
        raise ValueError("hop_length must be positive")

    data = np.asarray(samples, dtype=np.float32)
    if data.ndim != 1 or data.size == 0:
        raise ValueError("samples must be a non-empty one-dimensional vector")
    if not np.isfinite(data).all():
        raise ValueError("samples must contain only finite values")
    if data.size < width:
        raise ValueError("samples must contain at least one complete FFT frame")

    frame_count = 1 + (data.size - width) // hop
    starts = np.arange(frame_count, dtype=np.int64) * hop
    offsets = np.arange(width, dtype=np.int64)
    indices = starts[:, None] + offsets[None, :]
    return np.ascontiguousarray(data[indices], dtype=np.float32)


def cfft_magnitude_frames_from_samples(
    samples: np.ndarray,
    *,
    fft_length: int,
    hop_length: int | None = None,
    omit_dc: bool = False,
) -> np.ndarray:
    """Reference the native CFFT frame/window/forward-FFT/magnitude sequence.

    This is a CPU reference using NumPy's real FFT. It applies the recovered
    native Hann window, computes rfft, casts the complex spectrum to complex64,
    then applies the independently reconstructed magnitude equation.

    It is not guaranteed to match the vendor FFT backend bit-for-bit. The
    decoded sample stream must already have the correct sample rate, channel
    layout, amplitude scale and silence treatment; those loader semantics
    have not yet been fully established.
    """
    frames = frame_audio_for_cfft(
        samples,
        fft_length=fft_length,
        hop_length=hop_length,
    )
    windowed = apply_native_cfft_window(frames)
    spectrum = np.fft.rfft(windowed, n=int(fft_length), axis=-1)
    spectrum = np.asarray(spectrum, dtype=np.complex64)
    return positive_frequency_magnitudes(
        spectrum,
        fft_length=int(fft_length),
        omit_dc=omit_dc,
    )


def correlogram_magnitude_frames_from_samples(samples: np.ndarray) -> np.ndarray:
    """Run the 2048-point, 1024-hop CFFT reference and omit DC."""
    return cfft_magnitude_frames_from_samples(
        samples,
        fft_length=2048,
        hop_length=1024,
        omit_dc=True,
    )


def precise_build_magnitude_frames_from_samples(samples: np.ndarray) -> np.ndarray:
    """Run the 4096-point, 2048-hop CFFT reference and omit DC."""
    return cfft_magnitude_frames_from_samples(
        samples,
        fft_length=4096,
        hop_length=2048,
        omit_dc=True,
    )
