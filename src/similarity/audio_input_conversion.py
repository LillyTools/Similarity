"""LoadSound source-PCM conversion reference for Similarity.exe.

The binary's conversion table maps three source sample formats and four
channel layouts to float32 mono. This module independently recreates that
conversion stage. It does not decode audio files or implement the fractional
sample-rate conversion path.
"""
from __future__ import annotations

import numpy as np

LOADSOUND_SOURCE_SAMPLE_BYTES = {
    1: 1,  # signed 8-bit integer
    2: 2,  # signed 16-bit integer
    3: 4,  # float32
}
LOADSOUND_SOURCE_CHANNEL_COUNTS = {
    1: 1,
    2: 2,
    3: 6,  # 5.1 channel layout
    4: 8,  # 7.1 channel layout
}
LOADSOUND_TARGET_SAMPLE_FORMAT_CODE = 3  # float32
LOADSOUND_TARGET_CHANNEL_LAYOUT_CODE = 1  # mono

# Constants are the float32 coefficients observed in the converter routines.
_MONO_SCALE = {
    1: np.float32(1.0 / 128.0),
    2: np.float32(1.0 / 32768.0),
    3: np.float32(1.0),
}
_STEREO_SCALE = {
    1: np.float32(1.0 / 256.0),
    2: np.float32(1.0 / 65536.0),
    3: np.float32(0.5),
}
_SURROUND_51_SCALE = {
    1: (np.float32(0.0015), np.float32(0.000296875)),
    2: (np.float32(5.859375e-6), np.float32(1.15966796875e-6)),
    3: (np.float32(0.192), np.float32(0.038)),
}
_SURROUND_71_SCALE = {
    1: (np.float32(0.0010859375), np.float32(0.00021875)),
    2: (np.float32(4.241943359375e-6), np.float32(8.544921875e-7)),
    3: (np.float32(0.139), np.float32(0.028)),
}


def _validate_code(value: int, *, name: str, allowed: dict[int, object]) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise TypeError(f"{name} must be an integer code")
    code = int(value)
    if code not in allowed:
        choices = ", ".join(str(item) for item in allowed)
        raise ValueError(f"unsupported {name} {code}; expected one of: {choices}")
    return code


def _as_pcm_frame_matrix(
    pcm_samples: np.ndarray,
    *,
    sample_format_code: int,
    channel_count: int,
) -> np.ndarray:
    values = np.asarray(pcm_samples)

    if values.ndim == 1:
        if values.size % channel_count:
            raise ValueError(
                "interleaved PCM sample count must be divisible by channel count"
            )
        values = values.reshape(-1, channel_count)
    elif values.ndim == 2:
        if values.shape[1] != channel_count:
            raise ValueError(
                f"PCM frame matrix must have {channel_count} channels in its "
                f"second dimension"
            )
    else:
        raise ValueError("pcm_samples must be interleaved 1-D data or a 2-D frame matrix")

    if sample_format_code == 1:
        if values.dtype.kind not in "iu":
            raise TypeError("sample format code 1 requires signed 8-bit integer values")
        if values.size and (np.min(values) < -128 or np.max(values) > 127):
            raise ValueError("sample format code 1 values must be in [-128, 127]")
        values = values.astype(np.float32)
    elif sample_format_code == 2:
        if values.dtype.kind not in "iu":
            raise TypeError("sample format code 2 requires signed 16-bit integer values")
        if values.size and (np.min(values) < -32768 or np.max(values) > 32767):
            raise ValueError("sample format code 2 values must be in [-32768, 32767]")
        values = values.astype(np.float32)
    else:
        if values.dtype.kind != "f":
            raise TypeError("sample format code 3 requires floating-point samples")
        values = values.astype(np.float32)

    if not np.isfinite(values).all():
        raise ValueError("PCM samples must be finite")
    return np.ascontiguousarray(values, dtype=np.float32)


def _add(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    return np.add(left, right, dtype=np.float32)


def _multiply(values: np.ndarray, scale: np.float32) -> np.ndarray:
    return np.multiply(values, scale, dtype=np.float32)


def convert_pcm_frames_to_mono_float32(
    pcm_samples: np.ndarray,
    *,
    sample_format_code: int,
    channel_layout_code: int,
) -> np.ndarray:
    """Convert interleaved decoder samples to the LoadSound float32-mono form.

    Supported source format codes:
      1: signed int8, scaled by 1/128;
      2: signed int16, scaled by 1/32768;
      3: float32, preserved without integer normalization.

    Supported channel layout codes:
      1: mono;
      2: stereo, averaged with 0.5 per channel;
      3: six-channel 5.1, with the fourth channel slot weighted separately;
      4: eight-channel 7.1, with the fourth channel slot weighted separately.

    For 5.1 the five non-special channels use 0.192 and channel slot 3 uses
    0.038. For 7.1 the seven non-special channels use 0.139 and channel slot
    3 uses 0.028. Integer-source coefficients include the corresponding
    1/128 or 1/32768 scale.

    Input may be a flat interleaved vector or a (frames, channels) matrix.
    The result is a one-dimensional float32 mono vector. This is a reference
    for the PCM conversion callback stage, not a file decoder or resampler.
    """
    sample_format = _validate_code(
        sample_format_code,
        name="sample_format_code",
        allowed=LOADSOUND_SOURCE_SAMPLE_BYTES,
    )
    channel_layout = _validate_code(
        channel_layout_code,
        name="channel_layout_code",
        allowed=LOADSOUND_SOURCE_CHANNEL_COUNTS,
    )
    channel_count = LOADSOUND_SOURCE_CHANNEL_COUNTS[channel_layout]
    frames = _as_pcm_frame_matrix(
        pcm_samples,
        sample_format_code=sample_format,
        channel_count=channel_count,
    )

    if channel_layout == 1:
        return np.ascontiguousarray(
            _multiply(frames[:, 0], _MONO_SCALE[sample_format]),
            dtype=np.float32,
        )

    if channel_layout == 2:
        summed = _add(frames[:, 0], frames[:, 1])
        return np.ascontiguousarray(
            _multiply(summed, _STEREO_SCALE[sample_format]),
            dtype=np.float32,
        )

    if channel_layout == 3:
        # Native accumulation order: (ch5 + ch4 + ch2) + (ch1 + ch0).
        first_group = _add(frames[:, 5], frames[:, 4])
        first_group = _add(first_group, frames[:, 2])
        second_group = _add(frames[:, 1], frames[:, 0])
        non_lfe = _add(first_group, second_group)
        non_lfe_scale, lfe_scale = _SURROUND_51_SCALE[sample_format]
    else:
        # Native accumulation order: (ch7 + ch6 + ch5 + ch4) +
        # (ch2 + ch0 + ch1).
        first_pair = _add(frames[:, 7], frames[:, 6])
        second_pair = _add(frames[:, 5], frames[:, 4])
        first_group = _add(first_pair, second_pair)
        second_pair = _add(frames[:, 2], frames[:, 0])
        second_group = _add(second_pair, frames[:, 1])
        non_lfe = _add(first_group, second_group)
        non_lfe_scale, lfe_scale = _SURROUND_71_SCALE[sample_format]

    weighted_channels = _multiply(non_lfe, non_lfe_scale)
    weighted_lfe = _multiply(frames[:, 3], lfe_scale)
    return np.ascontiguousarray(
        _add(weighted_channels, weighted_lfe),
        dtype=np.float32,
    )


def downsample_integer_rate_ratio(
    mono_samples: np.ndarray,
    *,
    source_sample_rate: int,
    target_sample_rate: int,
) -> np.ndarray:
    """Apply the recovered integer-ratio LoadSound averaging path.

    The native converter selected for an exact integer source/target rate
    ratio accumulates that many consecutive mono samples and multiplies by
    the reciprocal ratio. Incomplete trailing groups are not emitted.

    This helper intentionally rejects non-integer ratios. Similarity.exe uses
    a separate fractional-phase callback for those rates; that callback is
    documented in docs/native-loadsound.md but is not yet exposed here.
    """
    for value, name in (
        (source_sample_rate, "source_sample_rate"),
        (target_sample_rate, "target_sample_rate"),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise TypeError(f"{name} must be an integer")
        if int(value) <= 0:
            raise ValueError(f"{name} must be positive")

    source_rate = int(source_sample_rate)
    target_rate = int(target_sample_rate)
    ratio, remainder = divmod(source_rate, target_rate)
    if remainder:
        raise ValueError(
            "integer-ratio resampling requires source_sample_rate to be "
            "divisible by target_sample_rate"
        )
    if ratio < 1:
        raise ValueError("integer-ratio downsampling requires source rate >= target rate")

    samples = np.asarray(mono_samples, dtype=np.float32)
    if samples.ndim != 1:
        raise ValueError("mono_samples must be a one-dimensional vector")
    if not np.isfinite(samples).all():
        raise ValueError("mono_samples must contain only finite values")

    output_count = samples.size // ratio
    usable = samples[: output_count * ratio].reshape(output_count, ratio)
    totals = np.zeros(output_count, dtype=np.float32)
    for column in range(ratio):
        totals = _add(totals, usable[:, column])
    return np.ascontiguousarray(
        _multiply(totals, np.float32(1.0 / ratio)),
        dtype=np.float32,
    )
