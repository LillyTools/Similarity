"""LoadSound source-PCM conversion reference for Similarity.exe.

The binary's conversion table maps three source sample formats and four
channel layouts to float32 mono. This module independently recreates that
conversion stage, integer/fractional sample-rate callbacks, and the
amplitude-based activity-start selector. It does not decode audio files.
"""
from __future__ import annotations

from dataclasses import dataclass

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


# Decoder names are indexed by the one-based IDs passed to the native
# CDecoderLink::Mapping/CAudioDecoder dispatch layer. IDs 14 and 15 are image
# decoders, not audio backends, and are intentionally not included here.
LOADSOUND_AUDIO_DECODER_NAMES = {
    1: "Windows Media Format (WMF)",
    2: "Microsoft Media Foundation (MMF)",
    3: "DirectShow",
    4: "Audio Compression Manager (ACM)",
    5: "FLAC",
    6: "Monkey Audio",
    7: "Musepack",
    8: "Ogg Vorbis",
    9: "WavPack",
    10: "Apple QuickTime Framework",
    11: "Apple Core Audio",
    12: "Opus",
    13: "The True Audio (TTA)",
}

# Each tuple is (decoder_id, enabled_by_default, default_extension_patterns).
# The ordering is the order of the 12 default records inserted by LoadDefaults.
# Extension "*" means the registry does not restrict selection by extension.
LOADSOUND_DEFAULT_DECODER_CONFIG = (
    (5, True, ("fla", "flac")),
    (8, True, ("ogg", "oga")),
    (6, True, ("ape",)),
    (9, True, ("wv", "wvc")),
    (7, True, ("mpc", "mpp", "mp+")),
    (12, True, ("opus",)),
    (13, True, ("tta",)),
    (1, True, ("*",)),
    (2, True, ("*",)),
    (10, True, ("*",)),
    (3, False, ("*",)),
    (4, True, ("*",)),
)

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
        if values.dtype != np.dtype(np.int8):
            raise TypeError("sample format code 1 requires numpy.int8 samples")
        values = values.astype(np.float32)
    elif sample_format_code == 2:
        if values.dtype != np.dtype(np.int16):
            raise TypeError("sample format code 2 requires numpy.int16 samples")
        values = values.astype(np.float32)
    else:
        if values.dtype != np.dtype(np.float32):
            raise TypeError("sample format code 3 requires numpy.float32 samples")
        values = np.ascontiguousarray(values, dtype=np.float32)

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

    This helper intentionally rejects non-integer ratios. Use
    resample_fractional_rate_ratio() for the separate fractional-phase
    callback.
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


def resample_fractional_rate_ratio(
    mono_samples: np.ndarray,
    *,
    source_sample_rate: int,
    target_sample_rate: int,
) -> np.ndarray:
    """Reference the LoadSound fractional-phase sample-rate callback.

    The native initializer sets phase to float32(source_rate / target_rate)
    and clears the previous-sample field to 0.0. The callback then:
      - accumulates whole source samples while phase > 1;
      - interpolates a boundary sample as
        (1-phase)*previous + phase*current;
      - emits (accumulator + boundary)/(whole_sample_count + 1);
      - adds the rate ratio to phase, advancing the input pointer and previous
        sample only when the resulting phase is >= 1.

    Arithmetic is deliberately float32 and follows the native operation order.
    The callback does not visibly flush a partial accumulator at EOF, so any
    final incomplete accumulation is omitted. This is an offline reference
    over one complete input buffer, not a stateful streaming decoder.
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
    _, remainder = divmod(source_rate, target_rate)
    if remainder == 0:
        raise ValueError(
            "fractional-rate resampling requires a non-integer rate ratio"
        )

    samples = np.asarray(mono_samples, dtype=np.float32)
    if samples.ndim != 1:
        raise ValueError("mono_samples must be a one-dimensional vector")
    if not np.isfinite(samples).all():
        raise ValueError("mono_samples must contain only finite values")

    ratio = np.float32(source_rate / target_rate)
    one = np.float32(1.0)
    phase = ratio
    previous = np.float32(0.0)  # The initializer clears the qword at ctx+0x20.
    accumulator = np.float32(0.0)
    complete_count = 0
    input_index = 0
    output: list[np.float32] = []

    while input_index < samples.size:
        while phase > one and input_index < samples.size:
            current = samples[input_index]
            accumulator = np.float32(accumulator + current)
            complete_count += 1
            previous = current
            input_index += 1
            phase = np.float32(phase - one)

        if input_index >= samples.size:
            break

        current = samples[input_index]
        previous_weight = np.float32(one - phase)
        boundary_previous = np.float32(previous_weight * previous)
        boundary_current = np.float32(phase * current)
        boundary = np.float32(boundary_previous + boundary_current)
        total = np.float32(accumulator + boundary)
        divisor = np.float32(complete_count + 1)
        output.append(np.float32(total / divisor))

        phase = np.float32(phase + ratio)
        if phase >= one:
            phase = np.float32(phase - one)
            previous = current
            input_index += 1

        accumulator = np.float32(0.0)
        complete_count = 0

    return np.asarray(output, dtype=np.float32)



LOADSOUND_RISE_THRESHOLD_RATIO = np.float32(0.3330000042915344)
LOADSOUND_FALLBACK_LEVEL_RATIO = np.float32(0.10000000149011612)
LOADSOUND_MINIMUM_MEAN_ABSOLUTE_LEVEL = np.float32(1e-6)


def loadsound_activity_start_offset(
    mono_samples: np.ndarray,
    *,
    target_sample_rate: int,
) -> int:
    """Return the sample offset selected by the native LoadSound activity scan.

    The native routine uses a half-second window (target_sample_rate // 2).
    It compares the absolute-mean level of the recent half-second window with
    the preceding half-second window, keeping the greatest positive rise that
    exceeds 0.333 * the stream's global mean absolute level.

    For the first half-second, the preceding window is a growing prefix that
    starts at zero. Once a candidate is selected, the scan stops when the
    current candidate index is more than one second beyond the best index.
    The returned offset is the start of the selected recent window.

    If no rise candidate is selected, the native fallback scans the original
    float stream (not its absolute value) for the first sample strictly greater
    than 0.1 * global_mean_absolute_level. If the global mean absolute level
    is below 1e-6, or no positive sample reaches that fallback threshold, zero
    is returned.

    The result is an offset only; the caller can apply it with samples[offset:].
    Float32 rolling arithmetic follows the native scalar update order. The
    initial global mean uses a NumPy reduction and may differ in low bits from
    the native CPU-dispatched reduction.
    """
    if isinstance(target_sample_rate, bool) or not isinstance(
        target_sample_rate, (int, np.integer)
    ):
        raise TypeError("target_sample_rate must be an integer")
    target_rate = int(target_sample_rate)
    if target_rate <= 0 or target_rate % 2:
        raise ValueError("target_sample_rate must be a positive even integer")

    samples = np.asarray(mono_samples, dtype=np.float32)
    if samples.ndim != 1:
        raise ValueError("mono_samples must be a one-dimensional vector")
    if not np.isfinite(samples).all():
        raise ValueError("mono_samples must contain only finite values")
    if samples.size == 0:
        return 0

    absolute = np.abs(samples).astype(np.float32, copy=False)
    total_absolute = np.sum(absolute, dtype=np.float32)
    global_mean_absolute = np.float32(total_absolute / np.float32(samples.size))
    if global_mean_absolute < LOADSOUND_MINIMUM_MEAN_ABSOLUTE_LEVEL:
        return 0

    window = target_rate // 2
    reciprocal_window = np.float32(1.0 / window)
    rise_threshold = np.float32(
        global_mean_absolute * LOADSOUND_RISE_THRESHOLD_RATIO
    )

    best_rise = np.float32(0.0)
    best_end_index = 0
    recent_sum = np.sum(absolute[:window], dtype=np.float32) if samples.size >= window else np.float32(0.0)
    preceding_sum = np.float32(0.0)

    # Native candidate index starts at one full half-second and advances until
    # the last complete recent window has been considered.
    for prefix_length in range(max(samples.size - window, 0)):
        candidate_end = window + prefix_length
        rise = np.float32(
            np.float32(recent_sum - preceding_sum) * reciprocal_window
        )

        if rise > rise_threshold and rise > best_rise:
            best_rise = rise
            best_end_index = candidate_end

        if (
            best_end_index != 0
            and candidate_end - best_end_index > 2 * window
        ):
            break

        # The preceding sum is initially a growing prefix. After two windows
        # have elapsed it becomes a rolling full window.
        if candidate_end >= 2 * window:
            preceding_sum = np.float32(
                preceding_sum - absolute[prefix_length - window]
            )
        preceding_sum = np.float32(
            preceding_sum + absolute[prefix_length]
        )

        # Slide the recent window by one sample: remove its first value and
        # include the sample at its new right edge.
        recent_sum = np.float32(recent_sum - absolute[prefix_length])
        recent_sum = np.float32(
            recent_sum + absolute[prefix_length + window]
        )

    if best_end_index != 0:
        return best_end_index - window

    fallback_threshold = np.float32(
        global_mean_absolute * LOADSOUND_FALLBACK_LEVEL_RATIO
    )
    for index, sample in enumerate(samples):
        if sample > fallback_threshold:
            return index
    return 0


@dataclass(frozen=True, slots=True)
class LoadSoundMonoStream:
    """Decoded PCM after native-style mono conversion, resampling and trimming."""

    samples: np.ndarray
    source_frame_count: int
    converted_sample_count: int
    activity_start_offset: int
    target_sample_rate: int


def prepare_loadsound_pcm_stream(
    pcm_samples: np.ndarray,
    *,
    sample_format_code: int,
    channel_layout_code: int,
    source_sample_rate: int,
    target_sample_rate: int = 22050,
    apply_activity_scan: bool = True,
) -> LoadSoundMonoStream:
    """Run the recovered LoadSound PCM-to-mono preparation stages.

    This accepts decoded PCM samples, not a compressed audio file. It:
      1. converts the native source PCM format and channel layout to float32 mono;
      2. applies the exact integer-ratio or fractional-phase resampling callback;
      3. optionally selects the activity-based start offset and trims the stream.

    The returned samples represent the stream passed to later feature builders.
    Set apply_activity_scan=False only when the caller already has a LoadSound-
    trimmed stream or needs to inspect the pre-trim resampler output.
    """
    for value, name in (
        (source_sample_rate, "source_sample_rate"),
        (target_sample_rate, "target_sample_rate"),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
            raise TypeError(f"{name} must be an integer")
        if int(value) <= 0:
            raise ValueError(f"{name} must be positive")
    if not isinstance(apply_activity_scan, (bool, np.bool_)):
        raise TypeError("apply_activity_scan must be a boolean")

    source_rate = int(source_sample_rate)
    target_rate = int(target_sample_rate)
    channel_layout = _validate_code(
        channel_layout_code,
        name="channel_layout_code",
        allowed=LOADSOUND_SOURCE_CHANNEL_COUNTS,
    )
    converted = convert_pcm_frames_to_mono_float32(
        pcm_samples,
        sample_format_code=sample_format_code,
        channel_layout_code=channel_layout,
    )

    source_array = np.asarray(pcm_samples)
    channel_count = LOADSOUND_SOURCE_CHANNEL_COUNTS[channel_layout]
    if source_array.ndim == 1:
        # convert_pcm_frames_to_mono_float32 has already checked divisibility.
        source_frame_count = int(source_array.size // channel_count)
    else:
        # The converter has already validated the (frames, channels) layout.
        source_frame_count = int(source_array.shape[0])

    _, remainder = divmod(source_rate, target_rate)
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
    start_offset = (
        loadsound_activity_start_offset(
            mono,
            target_sample_rate=target_rate,
        )
        if apply_activity_scan
        else 0
    )
    trimmed = np.ascontiguousarray(mono[start_offset:], dtype=np.float32)

    return LoadSoundMonoStream(
        samples=trimmed,
        source_frame_count=source_frame_count,
        converted_sample_count=converted_count,
        activity_start_offset=int(start_offset),
        target_sample_rate=target_rate,
    )
