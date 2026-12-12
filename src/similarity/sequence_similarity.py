"""Exact-match similarity for native uint16 contiguous-subsequence lists.

The scalar native helper at 0x1408f9940 compares two uint16 sequences. For
every contiguous substring occurrence in each sequence, it counts one match
when that substring occurs at least once in the other sequence. The result is
the symmetric matched-occurrence count divided by the total number of substring
occurrences in both inputs (a Dice-style normalized score).
"""
from __future__ import annotations

import numpy as np


def _as_uint16_sequence(values: np.ndarray, *, name: str) -> np.ndarray:
    data = np.asarray(values)
    if data.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if data.dtype.kind not in "iu":
        raise TypeError(f"{name} must contain integer values")
    if data.size:
        minimum = int(np.min(data))
        maximum = int(np.max(data))
        if minimum < 0 or maximum > 0xFFFF:
            raise ValueError(f"{name} values must be in the uint16 range")
    return np.ascontiguousarray(data.astype(np.uint16, copy=False))


def _all_contiguous_subsequences(
    values: np.ndarray,
) -> tuple[set[tuple[int, ...]], int]:
    """Return distinct substring values and total occurrence count."""
    length = int(values.size)
    distinct: set[tuple[int, ...]] = set()
    total_occurrences = length * (length + 1) // 2
    for start in range(length):
        current: list[int] = []
        for end in range(start, length):
            current.append(int(values[end]))
            distinct.add(tuple(current))
    return distinct, total_occurrences


def native_uint16_sequence_similarity(
    first: np.ndarray,
    second: np.ndarray,
) -> np.float32:
    """Reference helper 0x1408f9940.

    Let SA and SB be the multisets of all contiguous subsequence occurrences
    from the two input sequences. An occurrence is considered matched when
    its exact uint16 tuple exists at least once in the other sequence:

        matched_A = count(s in occurrences(A) where s in distinct(B))
        matched_B = count(s in occurrences(B) where s in distinct(A))
        score = (matched_A + matched_B) / (|SA| + |SB|)

    Each occurrence is counted once even when the same subsequence occurs at
    several positions in the other sequence. If either input is empty, native
    returns zero. The native code calculates in integer counters and converts
    numerator/denominator to float32 for the final division.

    This is an independent implementation of the recovered nested-loop
    semantics. It is O(n^2 + m^2) in substring generation for bounded feature
    vectors, with tuple hashing replacing the native repeated scans.
    """
    a = _as_uint16_sequence(first, name="first")
    b = _as_uint16_sequence(second, name="second")
    if a.size == 0 or b.size == 0:
        return np.float32(0.0)

    distinct_a, total_a = _all_contiguous_subsequences(a)
    distinct_b, total_b = _all_contiguous_subsequences(b)

    matched_a = 0
    for start in range(a.size):
        current: list[int] = []
        for end in range(start, a.size):
            current.append(int(a[end]))
            if tuple(current) in distinct_b:
                matched_a += 1

    matched_b = 0
    for start in range(b.size):
        current = []
        for end in range(start, b.size):
            current.append(int(b[end]))
            if tuple(current) in distinct_a:
                matched_b += 1

    numerator = matched_a + matched_b
    denominator = total_a + total_b
    if denominator <= 0:
        return np.float32(0.0)
    return np.float32(numerator / denominator)


def utf16le_code_units(value: str) -> np.ndarray:
    """Encode text as the uint16 UTF-16LE code units used by native strings."""
    if not isinstance(value, str):
        raise TypeError("value must be str")
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    return np.frombuffer(encoded, dtype="<u2").astype(np.uint16, copy=True)
