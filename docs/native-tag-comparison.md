# Native Tags comparison — UTF-16 substring similarity

This documents the Tags method in the supplied Similarity.exe build. It is
separate from the global-spectrum / Skeleton / FFTDeflection Content score.

## 1. CompareFile dispatch

The executable contains option identifiers `OPTIONS_TAGS`,
`OPTIONS_CONTENT`, and `OPTIONS_PRECISE`. In `CAudioComparer::CompareFile`:

- flag bit `0x1` calls `0x140906730` for the Tags-method score;
- flag bit `0x2` calls `0x1409073d0` for the separate three-feature score
  documented in [native-content-comparison.md](native-content-comparison.md).

## 2. Four UTF-16 wide-string fields

The Tags helper receives two metadata objects and reads a string collection
at outer offset `+0x10`. It contains four MSVC-style wide-string objects at
`+0x08`, `+0x28`, `+0x48`, and `+0x68`. Each string object is 0x20 bytes:

- data pointer / inline small-string buffer at +0x00;
- length at +0x10;
- capacity at +0x18.

The helper checks capacity against 8 and chooses either inline storage or
the heap pointer. It compares elements using 16-bit word loads, establishing
UTF-16 code units. The four slot names are proven by the 0x20-byte stride,
but their semantic labels (filename/title/artist/album/etc.) have not yet
been mapped from the producer. Keep neutral names for now.

## 3. Scalar string similarity — helper 0x1408f9940

For two UTF-16 sequences A and B with lengths n and m, the native helper
enumerates all contiguous substring occurrences. For each occurrence in A,
it counts one match if that exact substring exists anywhere in B; it then
does the symmetric operation for B. A repeated occurrence in the source
string is counted separately, but repeated matches in the other string do
not increase the count for that source occurrence.

```text
total_A = n*(n+1)/2
total_B = m*(m+1)/2
similarity(A,B) = (matched_A + matched_B) / (total_A + total_B)
```

If either string is empty, the result is zero. This is an order-aware
contiguous-substring overlap score with Dice-style normalization. It is not
edit distance or a position-by-position character comparison. Code units are
compared exactly; no case folding, normalization, or whitespace trimming is
visible in this helper.

The independent implementation is
`native_uint16_sequence_similarity()` in
`src/similarity/sequence_similarity.py`. The
`utf16le_code_units()` adapter encodes Python strings as UTF-16LE uint16
values and preserves lone surrogates with surrogate-pass encoding.

## 4. Four-field Tags aggregation — helper 0x140906730

Define A0/B0, A1/B1, A2/B2, and A3/B3 as the strings at offsets
+0x08, +0x28, +0x48, and +0x68 respectively.

The helper computes:

```text
s33 = sim(A3, B3)
s11 = sim(A1, B1)
x31 = sim(A3, B1)
x13 = sim(A1, B3)
```

It uses the crossed pair only if both crossed scores improve their
corresponding same-field scores:

```text
if x31 > s33 and x13 > s11:
    s33 = x31
    s11 = x13
```

Missing-field fallbacks are then applied:

- A3 empty and B3 present: `s33=max(s33,sim(A0,B3))`;
- B3 empty and A3 present: `s33=max(s33,sim(B0,A3))`;
- A1 empty and B1 present: `s11=max(s11,sim(A0,B1))`;
- B1 empty and A1 present: `s11=max(s11,sim(B0,A1))`.

The remaining same-slot scores are `s00=sim(A0,B0)` and
`s22=sim(A2,B2)`.

A component weight is active when its score is nonzero OR both corresponding
strings are nonempty. The four weights are:

| Component | Weight |
|---|---:|
| A0 vs B0 | 0.15 |
| A1 vs B1 (or mutual cross-pair) | 0.30 |
| A2 vs B2 | 0.15 |
| A3 vs B3 (or mutual cross-pair) | 0.40 |

The native float32 combination is:

```text
score = clamp(
  (0.15*s00 + 0.30*s11 + 0.15*s22 + 0.40*s33) / sum(active_weights),
  0, 1
)
```

A zero active-weight sum yields zero. Constants are float32 0.15 at
`0x140d7b6f0`, 0.30 at `0x140d7b704`, and 0.40 at `0x140d7b720`.

## 5. Independent implementation and limitations

- `src/similarity/sequence_similarity.py`: UTF-16 encoder and scalar
  contiguous-subsequence similarity.
- `src/similarity/tag_comparison.py`: neutral four-field structure,
  mutual field-swap matching, fallback comparisons, and conditional weights.
- `tests/test_sequence_similarity.py` and
  `tests/test_tag_comparison.py`: occurrence counts, Unicode/surrogate
  handling, swaps, fallbacks, active weights, and invalid inputs.

The reference reproduces the observed comparison structure but not native
loop scheduling or exact low-bit floating-point behavior. The four field
names and higher-level rules controlling which values are populated remain
unknown.
