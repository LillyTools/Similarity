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
UTF-16 code units. The four slot offsets are proven by the 0x20-byte stride.
Producer `0x1408f9b90` establishes that slot +0x08 is the filename stem
without the final extension. The fixed GetInfo-buffer copy sequence also
establishes how the other three slots receive their source strings; their
semantic labels remain a separate question.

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
loop scheduling or exact low-bit floating-point behavior. Slot +0x08 is the
filename stem. The source-to-slot copy order for +0x28, +0x48, and +0x68 is
also recovered. The exact semantic names of those three decoded strings are
not proven from the supplied main executable.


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

**Producer function `0x1408f9b90` resolves one of the four slots.** It
allocates/initializes a 0x88-byte object and builds its four 0x20-byte
wide-string fields:

- Inner `+0x08`: derived from the source record's path string at source
  `+0x08`. The function scans backwards for the final Windows backslash
  (byte `0x5c`), then scans for the final dot (byte `0x2e`) only when it
  lies within the basename. It stores the basename without the final
  extension. For example, `C:\Music\Song.live.flac` becomes
  `Song.live`.
- Inner `+0x28`: copied unchanged from source record `+0x28`.
- Inner `+0x48`: copied unchanged from source record `+0x48`.
- Inner `+0x68`: copied unchanged from source record `+0x68`.

The native helper's callers at `0x1408fe728` and `0x1408ff044` pass
`[r14+0x08]` as the source record and store the returned shared object into
the owning metadata record's `+0x10) field. The resulting shared object is
what the Tags comparison function later reads. Therefore the first field is
now proven to be a filename stem, while the remaining three retain neutral
labels until their source-record fields are traced to a property assignment.

The independent implementation now provides
`native_windows_filename_stem()` and
`TagTextFields.from_source_record()` in
`src/similarity/tag_comparison.py`. It reproduces the observed final
backslash/final-dot slicing and copies the other three source strings without
renaming them.

**Semantic mapping is now confirmed:** the supplied decoder's
`CDecoderAPE::GetInfo` writer at `0x402870` uses the UTF-16 TagLib keys
`Title`, `Artist`, and `Album` and writes them to the three fixed payload
slots. Combined with the parent's observed GetInfo-to-source copy sequence,
this establishes Tags inner `+0x28=artist`, `+0x48=album`, and
`+0x68=title`. The Python API retains offset-named dataclass fields for
compatibility and adds semantic read-only aliases `artist`, `album`, and
`title`.

### Current confidence

| Question | Current status |
|---|---|
| User-facing Tags fields | Filename, title/song name, album, artist — documented behavior |
| Decoder metadata retrieval | Observed through `CAudioTagger::GetProperties` and stream reads |
| Number of string destinations in the inspected caller | At least six 0x20-stride text destinations, plus further outputs |
| CompareFile string-key lookup | Observed at `0x1409097b0` |
| Copy of selected 0x38 metadata structure | Observed at `0x1408f9f00` |
| Slot +0x08 | Filename stem without final extension | Producer function 0x1408f9b90 |
| Slots +0x28/+0x48/+0x68 | GetInfo +0x20c/+0x40c/+0x0c respectively | Binary-observed copy order and APE writer confirms Artist/Album/Title |
| Case-folding/normalization before those four strings are populated | Not established by this path |

The APE decoder's writer now confirms the semantic order directly. A remaining
cross-codec validation task is to compare the other decoder GetInfo writers
against the same three-slot contract, especially generic Windows decoders.


### Fixed-size GetInfo payload and exact source-to-slot order

The other three source strings are now traced to the fixed-size
`CAudioDecoder::GetInfo` response consumed by `InnerPrepareFile`.

The client-side `CAudioDecoder::GetInfo` implementation at
`0x1408b92b0` sends the GetInfo request through the decoder command
channel, checks the returned response type, reads the response status, and
then asks the stream reader `0x1408bfa30` to copy exactly `0x60c` bytes
into the caller-provided buffer. The main client does not parse the three
text buffers; the companion constructs the payload. This turn's decoder-side
trace reached the APE writer and confirmed the three strings' identities.

The main executable requests a `0x60c`-byte payload at callsite
`0x1408feac6`. It reads three text buffers, each with a 0x200-byte stride:

| GetInfo payload offset | Source record destination | Tags comparison slot |
|---:|---:|---:|
| `+0x0c` | `+0x68` | inner `+0x68` |
| `+0x20c` | `+0x28` | inner `+0x28` |
| `+0x40c` | `+0x48` | inner `+0x48` |

The copy instructions in `InnerPrepareFile` establish this non-sequential
assignment:

- GetInfo `+0x20c` is copied to the source record's `+0x28`;
- GetInfo `+0x40c` is copied to the source record's `+0x48`;
- GetInfo `+0x0c` is copied to the source record's `+0x68`.

The filename-stem producer then copies these three source fields unchanged
to the matching inner comparison offsets. Thus the **source-to-slot memory
mapping is binary-observed**, even though the values' semantic identities
are not encoded in the main executable's copy instructions.

**Semantic labels — binary-observed from `CDecoderAPE::GetInfo` at
`0x402870`:** the three GetInfo strings are Title, Artist, Album in that
order. Combined with the parent copy sequence, the Tags slots are:

| Tags slot | Candidate meaning | Weight |
|---|---|---:|
| `+0x08` | Filename stem | 0.15 |
| `+0x28` | Artist (GetInfo string 2) | 0.30 |
| `+0x48` | Album (GetInfo string 3) | 0.15 |
| `+0x68` | Title (GetInfo string 1) | 0.40 |

The APE writer directly queries TagLib with the UTF-16 keys `Title`,
`Artist`, and `Album`, then writes the resulting text into GetInfo
`+0x0c`, `+0x20c`, and `+0x40c), respectively. This validates the
semantic mapping used by the main client's Tags slots. The other decoder
classes should still be checked for adherence to this shared contract.

The same GetInfo response size is requested at additional call sites
`0x1408f7c35`, `0x140910695`, and `0x1409201a5`; the examined
main-executable paths do not relabel those text buffers.

### Corroborating title/artist/album helper metadata

The executable also contains an independent tag-helper configuration path:

- Default helper names are stored as `helperTitles`, `helperArtists`,
  `helperAlbums`, followed by helperComments/helperYears/helperTracks.
  Their string addresses are `0x140d78320`, `0x140d78330`, and
  `0x140d78340` for the first three.
- Constructor/setup code at `0x140984d40` places these first three helper
  names into successive records, in Title, Artist, Album order.
- The separate key table contains `TAG_TITLE`, `TAG_ARTIST`, and
  `TAG_ALBUM` at `0x140d78380`, `0x140d78390`, and `0x140d783a0`.
  Helper code at `0x1409817b0` registers/looks up those keys in that same
  order.

This helper-name ordering is consistent with the now-confirmed APE
GetInfo writer mapping above. The direct proof is the APE writer's calls
using the UTF-16 keys at `0x52e04c`, `0x52e058`, and `0x52e068`
and its destinations at output offsets `+0x0c`, `+0x20c`, and
`+0x40c`.


### Decoder-side confirmation (2026-12-13)

The supplied companion's APE vtable points to `CDecoderAPE::GetInfo` at
`0x402870`. It zeroes the 0x608-byte payload after the leading DWORD, writes
`8` into the first DWORD, and populates three 0x200-byte text slots:

| Decoder GetInfo key | Destination offset | Parent source record | Tags slot |
|---|---:|---:|---:|
| UTF-16 `Title` | `+0x0c` | `+0x68` | inner `+0x68` |
| UTF-16 `Artist` | `+0x20c` | `+0x28` | inner `+0x28` |
| UTF-16 `Album` | `+0x40c` | `+0x48` | inner `+0x48` |

The routine uses a maximum length argument of `0x1ff` when copying each
TagLib string. The first DWORD value `8` and the next two numeric fields are
recorded as raw payload fields; their meanings are not inferred here.

The decoder-side helper handler at `0x408ca9` zero-initializes a
`0x60c)-byte buffer, calls the active decoder's GetInfo virtual at vtable
offset `+0x10`, and sends the completed buffer to the parent. Other traced
implementations confirm that the leading DWORD is populated by each decoder
(e.g. FLAC stores `0x0b`, MPC writes `7`, Opus writes `14`, and TTA
writes `15`), but the semantics of this per-decoder marker and the other
numeric header fields remain unknown.
