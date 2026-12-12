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


## 6. Producer-side metadata path — what is and is not mapped

Further disassembly identified a metadata retrieval path, but it does not yet
prove the four comparison-slot labels.

### Decoder property retrieval

The function at `0x1408b9fd0` is called as a property-reading helper by
the metadata-object construction routines around `0x14092a6b0` and
`0x14092a820`.

The caller passes multiple output destinations from a metadata record:

- `+0x08`
- `+0x30`
- `+0x50`
- `+0x70`
- `+0x90`
- `+0xb0`
- `+0xd0`
- plus an additional `+0xd4` output.

The first six destinations have the layout/stride of string objects used by
the reader path. The remaining outputs are adjacent fields whose exact types
are not established solely by the call setup. `CAudioTagger::GetProperties`
reads a property-count/value sequence through the decoder stream helper
`0x1408bff10`; the companion decoder provides the values.

The public scripting API separately exposes decoder-provided audio metadata
such as title, artist, and album, and also exposes filename as a file-item
property. The user-facing Tags documentation describes filename, song title,
album, and artist as comparison information. However, the native
`GetProperties` output order and the mapping from these output locations to
those public names have not been proven by the inspected instructions.

### CompareFile metadata lookup before Tags scoring

In `CAudioComparer::CompareFile` (`0x1409003b0`), the Tags branch first
initializes a local string collection, then calls
`0x1409097b0` with a string key taken from the comparison input. That helper
searches the process-wide string-keyed metadata table and returns a matching
entry pointer or null. When an entry is found, `0x1408f9f00` copies its
0x38-byte metadata object into the local structure. Later, the Tags helper
`0x140906730` receives that local string collection and another four-field
string collection.

The code therefore establishes this broad flow:

```text
decoder property retrieval
    -> metadata objects / string-keyed records
    -> CompareFile string-key lookup
    -> copy selected metadata record
    -> four-field UTF-16 Tags comparison
```

**Important evidence boundary:** the lookup table's key schema and the
producer-side assignments that choose the four comparison strings are not
yet connected to the four offsets. Do not label `+0x08`, `+0x28`,
`+0x48`, or `+0x68` as filename/title/album/artist based on the public
field list alone. The four offsets remain neutral in the implementation.

### Current confidence

| Question | Current status |
|---|---|
| User-facing Tags fields | Filename, title/song name, album, artist — documented behavior |
| Decoder metadata retrieval | Observed through `CAudioTagger::GetProperties` and stream reads |
| Number of string destinations in the inspected caller | At least six 0x20-stride text destinations, plus further outputs |
| CompareFile string-key lookup | Observed at `0x1409097b0` |
| Copy of selected 0x38 metadata structure | Observed at `0x1408f9f00` |
| Exact mapping of four comparison offsets | Not yet recovered |
| Case-folding/normalization before those four strings are populated | Not established by this path |

Next, locate the writes that construct the four-string collection consumed by
`0x140906730`, and identify the key/value source records passed into the
CompareFile lookup. A controlled scripting-API dump of the original app can
help label the values, but a matching value alone is not proof of the native
offset assignment without a producer-side dataflow trace.
