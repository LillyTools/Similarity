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
