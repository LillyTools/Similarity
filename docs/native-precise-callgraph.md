# Native Precise Call Graph — Similarity.exe

This document records findings from x64 native disassembly of the uploaded `Similarity.exe`. It supplements [AI_HANDOFF_PRECISE.md](AI_HANDOFF_PRECISE.md).


> **CORRECTION — 2026-12-10:** Later disassembly resolved `0x140001c80` as elementwise float-array addition and `0x140001cb0` as float maximum reduction. The multiplier at `0x140d7b6b8` is float32 `0x3d321643` = `1/23` (approximately `0.043478261679410934`), not `0.034375`. The later sections in [Native Precise Aggregation Addendum](native-precise-aggregation.md) supersede any conflicting older wording below.

## Corrected SIMD reducers and score math

The helpers 0x140001c80 and 0x140001cb0 are no longer unknown: the former performs elementwise float addition and the latter maximum reduction. The exact 23-part scale is float32 1/23 at 0x140d7b6b8 (bits 0x3d321643, value approximately 0.043478261679410934). This replaces the earlier incorrect 0.034375 interpretation. See native-precise-aggregation.md for the exact data-flow equations.

## Evidence limits

- The file is a Windows PE32+ x64 executable, not a .NET assembly.
- Function boundaries below were mapped using the x64 exception/unwind function table in `.pdata`; named functions were associated through references to embedded C++ method-name strings.
- The analysis used native disassembly and control/data-flow inspection. No original PDB was available, and no full source-level decompilation is claimed.
- Address values are virtual addresses (VA) from this exact executable build. They are not stable identifiers across releases.
- Generic helper names such as `0x1408f06e0` are address labels, not recovered source function names.

Confidence labels:
- **Observed**: exact branch, loop count, threshold, constant, call, or scalar operation visible in the disassembly.
- **Interpretation**: likely semantic meaning supported by the observed structure.
- **Unknown**: not established yet.

## 1. Native function map

| Native method / role | VA range | Size | Notes |
|---|---:|---:|---|
| `Similarity::PrecisePrecalculate` | `0x1408f16a0–0x1408f1801` | 353 B | Iterates 12 descriptors at 24-byte stride. |
| `Similarity::PreciseBuild` | `0x1408f1810–0x1408f1c82` | 1,138 B | Minimum input 4,096 float elements; calls BuildBarks; post-processes 12 descriptors. |
| `Similarity::BuildBarks` | `0x1408f2740–0x1408f2cfa` | 1,466 B | Minimum input 16,384 float elements; four 2,048-element processing slices and 12 output iterations are visible. |
| `CAudioComparer::CalculateFFTDeflection` | `0x1408fd980–0x1408fe305` | 2,437 B | 4096/4096 CFFT frames; 11 temporal spectra, global weighted spectrum, and 10 adjacent Pearson values. |
| `CAudioComparer::CalculateSkeleton` | `0x1408fe310–0x1408fe5fb` | 747 B | Produces 100 fixed-width waveform moment values using the native 1/(2n) scaling formula. |
| `CAudioComparer::InnerPrepareFile` | `0x1408fe600–0x1408ffd80` | 6,016 B | Calls audio loading and feature preparation stages. |
| `CAudioComparer::PrepareFile` | `0x1408ffe20–0x14090028d` | 1,133 B | Higher-level per-file preparation wrapper. |
| `CAudioComparer::CompareFile` | `0x1409003b0–0x1409014a5` | 4,341 B | Pairwise dispatcher; calls `0x1409073d0` for the 0.6/0.2/0.2 global/Skeleton/Deflection score. |
| `CAudioComparer::BlockCL` | `0x140903690–0x1409039fb` | — | OpenCL block operation. |
| `CAudioComparer::ProcessCL` | `0x140903a00–0x14090421e` | — | OpenCL processing coordinator. |
| `CAudioComparer::CalculateCorrelogram` | `0x140905410–0x140905998` | 1,416 B | Runs 2048-point CFFT frames at 1024-float hop, removes DC, and creates 23 bandwise adjacent-frame correlations. |
| comparison helper | `0x1409059a0–0x140905cba` | 794 B | Partitions two input arrays into 23 segments and invokes CorrelatePearson per segment. |
| vector-copy helper | `0x140905fd0–0x140906121` | 337 B | Copies vector data after ensuring destination capacity/size. |
| `CAudioComparer::CalculatePrecise` | `0x140906970–0x1409073c2` | 2,642 B | New-data branch invokes PrecisePrecalculate and the 23-segment compare helper. |
| `Similarity::CorrelatePearson` | `0x1408fa480–0x1408fbadc` | 5,212 B | Native scalar/vector correlation routine used by the compare helper. |

The `.pdata` range mapping gives real function extents, not just estimates from string positions. Still, method labels are tied to embedded name references and should be revalidated if the executable build changes.

## 2. Per-file preparation flow

A relevant path through `CAudioComparer::InnerPrepareFile` contains these direct calls:

1. `0x1408ff12b → 0x1408f1c90`: one `Similarity::LoadSound` variant.
2. `0x1408ff29b → 0x140905410`: `CalculateCorrelogram`.
3. `0x1408ff40c → 0x1408fd980`: `CalculateFFTDeflection`.
4. `0x1408ff424 → 0x1408fe310`: `CalculateSkeleton`.
5. `0x1408ff54c → 0x1408f1810`: `PreciseBuild`, reached conditionally.
6. Another branch at `0x1408ff6a3 → 0x1408f2210`: a second `LoadSound` variant.

**Observed:** the FFTDeflection call is immediately followed by Skeleton in this path. PreciseBuild is conditional; a bit test on an object flags byte controls whether this call is bypassed.

**Unknown:** the meanings of the flag bits have not been resolved. Do not label each branch as Content/Precise based only on the bit mask.

### Two LoadSound parameter sets

The two variants pass `{3, 1, 22050}` and `{3, 1, 16000}` to
`0x1408b4a40`. The helper computes and stores a source/requested-rate ratio,
and `0x1408b4dc0` uses that ratio in its streaming read-size calculations.
The LoadSound routines then use matching 22050/11025 and 16000/8000 sample
windows. This makes 22050 and 16000 high-confidence target processing rates,
rather than unexplained constants. The 22050 output stream is explicitly
passed to `PreciseBuild`.

The initializer's 12-row conversion table confirms that tuple member
`3` selects float32 output and member `1` selects mono. The target output is
therefore float32 mono, with four bytes per output frame. Source formats are
signed int8, signed int16, and float32; source channel layouts are 1, 2, 6,
and 8 channels. The downmix coefficients and integer/fractional resampling
callbacks are documented in [native-loadsound.md](native-loadsound.md).

## 3. CalculateSkeleton — native fixed-bucket moment formula recovered

Function: `0x1408fe310–0x1408fe5fb`.

**Observed constraints and behavior:**

- Input vector must contain at least `0x1000` = 4,096 float elements.
- The output vector is normalized to exactly `0x64` = 100 float elements: longer vectors are truncated and shorter vectors are extended.
- The source traversal is capped at `0xa17fc` = 661,500 float elements.
- The 100 fixed bucket boundaries use integer division of 661,500 by 100, giving 6,615 samples per complete bucket. The final processed bucket can be partial.
- For each bucket, the function accumulates the raw sum and sum of squares sequentially in float32.
- The final calculation divides both accumulators by **twice** the bucket sample count, not by the sample count alone.

For a bucket containing n values, define:

```text
S = sum(x[i])
Q = sum(x[i] * x[i])
scale = 1 / (2*n)
skeleton[j] = sqrt(max(0, Q*scale - (S*scale)*(S*scale)))
```

This is **not** the textbook population standard deviation. The divide-by-two factor is directly visible: the machine code converts the bucket length to float, doubles it, divides the scalar 1.0 by that value, then scales both the sum and sum-of-squares accumulators before subtracting the squared scaled sum.

The native routine writes each completed bucket value to the corresponding output slot. If the input ends partway through the 661500-sample range, it writes one final partial-bucket value. For a newly created output vector, buckets beyond the processed input remain zero because the resize/extension helper fills the new region with zero. The routine does not explicitly clear an already-populated 100-element output vector, so callers should use a fresh/cleared destination when matching this reference behavior.

Because the LoadSound variant A stream passed through this call is 22050 samples/s, the 661500-sample cap corresponds to 30 seconds for this path.

**Interpretation boundary:** the output is a 100-element time-indexed waveform-moment descriptor. It is consumed by helper `0x1409073d0` in the three-component CompareFile score, where it contributes a 0.2-weighted squared Pearson term. Do not label it as ordinary standard deviation.

## 3B. Tags sequence comparison

The Tags option is separate from the three-component Content score. In
`CAudioComparer::CompareFile`, option flag bit `0x1` calls
`0x140906730`, whereas bit `0x2` calls `0x1409073d0`.

The Tags helper reads four MSVC-style wide-string objects from the metadata
object at offsets `+0x08`, `+0x28`, `+0x48`, and `+0x68`. Their lengths
are at +0x10 inside each object; capacities are at +0x18. The string helper
`0x1408f9940` compares UTF-16 code units by contiguous-subsequence overlap:

```text
similarity(A,B) =
  (matched substring occurrences in A + matched occurrences in B)
  / (n*(n+1)/2 + m*(m+1)/2)
```

A source substring occurrence counts once when any exact copy exists in the
other string. The reverse direction is counted independently. Empty inputs
score zero.

The four-field wrapper tries same-slot matches between +0x28 and +0x68, plus
the two crossed pairings. It adopts the crossed pair only if both crossed
scores exceed their same-slot counterparts. If one of these two fields is
missing on one side, the +0x08 field can be compared against the present
counterpart as a fallback. The +0x08/+0x08 and +0x48/+0x48 scores are also
calculated independently.

The active-weighted score uses weights 0.15 (+0x08), 0.30 (+0x28),
0.15 (+0x48), and 0.40 (+0x68). A weight is active if the score is nonzero
or both corresponding strings are nonempty. The weighted average is clamped
to [0,1]. See [native-tag-comparison.md](native-tag-comparison.md) for the
full operation sequence and [tag_comparison.py](../src/similarity/tag_comparison.py)
for the independent implementation.

The semantics of the four strings are not yet assigned to particular
display tags; keep the slot labels neutral until their producer is traced.

## 3A. CompareFile three-component feature score

Helper: `0x1409073d0`, called from `CAudioComparer::CompareFile` when
comparison flag bit `0x2` is set.

The per-file feature object populated by `InnerPrepareFile` has three
relevant vectors:

| Offset | Producer | Length |
|---:|---|---:|
| `+0x08` | `CalculateSkeleton` | 100 float32 |
| `+0x20` | `CalculateFFTDeflection` | 10 float32 |
| `+0x38` | `CalculateFFTDeflection` | 2048 float32 |

The helper requires both outer objects to have a feature pointer at `+0x18`.
It additionally verifies that both `+0x38` vectors are exactly 2048 float32
values (0x2000 bytes). It then calls scalar Pearson helper
`0x1408fbae0` for each of the three same-offset vectors. For the 100 and
10-value vectors, the length is taken from the first object's descriptor;
the native code assumes the corresponding other-side vector has enough
elements. The independent API validates both lengths explicitly.

The scalar Pearson helper uses:

```text
numerator = n*dot(x,y) - sum(x)*sum(y)
var_x = max(n*sum(x*x) - sum(x)^2, 0)
var_y = max(n*sum(y*y) - sum(y)^2, 0)
r = numerator / (sqrt(var_x)*sqrt(var_y))
```

Its observed degenerate cases are unusual and important: both variance terms
zero returns 1.0; exactly one zero variance returns 0.0. Otherwise invalid
results are sanitized and the coefficient is clamped to [-1,1]. The caller
applies a sign-bit-clearing mask (absolute value) to every component.

With `r_g`, `r_s`, and `r_d` being the absolute correlations for the
global spectrum, Skeleton, and Deflection, the native float32 operations are:

```text
score = min(1, sqrt(
    0.6*r_g*r_g + 0.2*r_s*r_s + 0.2*r_d*r_d
))
```

The weights are float32 0.6000000238418579 at
`0x140d7b72c` and float32 0.20000000298023224 at
`0x140d7b6f8`. This is a weighted root-mean-square of absolute correlations,
not an arithmetic weighted average. The independent implementation is
`compare_content_features()` in
`src/similarity/content_comparison.py`; full evidence and validation
boundaries are in [native-content-comparison.md](native-content-comparison.md).

## 4. PreciseBuild and BuildBarks

### PreciseBuild — `0x1408f1810–0x1408f1c82`

**Correction to earlier notes:** the functions called at `0x1408ef730`,
`0x1408efc10`, and `0x1408efe50` are the native `CFFT::Init`,
`CFFT::Forward`, and `CFFT::Magnitude` methods, not a cache lookup path.

**Observed:**

- It rejects/does not proceed with an input shorter than 4,096 float elements.
- It initializes a CFFT transform with `N=4096`.
- It processes 4,096-float input frames with a 2,048-float hop.
- Each `CFFT::Forward` call applies the initialized window and executes the
  real-to-complex FFT.
- `CFFT::Magnitude` produces 2,049 magnitudes. PreciseBuild appends the
  range beginning at `magnitude+1`, so the 2,048 non-DC values are retained.
- Once the magnitude stream has been accumulated, it calls `BuildBarks`.
- After BuildBarks succeeds, it iterates twelve descriptors, each 24 bytes
  apart, and invokes per-slot helpers `0x140001d10`, `0x140001d40`, and
  `0x140001d70`.

**Recovered:** the native window is the symmetric Hann function
`w[n]=0.5*(1-cos(2*pi*n/(N-1)))`, generated by a paired double-precision
cosine recurrence and converted to float. LoadSound's PCM format conversion,
channel mixing, rate-conversion callbacks, and activity-start scan are now
independently implemented. **Still unknown:** compressed-file decoder
selection, EOF/chunk-boundary behavior, and bitwise parity with the vendor
FFT/window backend. Do not describe this CFFT frame-generation stage as a
cache lookup.

### BuildBarks — `0x1408f2740–0x1408f2cfa`

**Observed:**

- It requires at least 16384 input float elements.
- It initializes a five-slot working ring (five 2048-float spectra) to zero. Four successive 2048-float magnitude frames are added into the first slot through `0x140001c80`.
- It loads twelve upper frequency edges from `.rdata` and iterates them to create twelve frequency intervals.
- For edge frequency `f`, the code calculates `floor(f*2048/11025)` using integer reciprocal-multiply arithmetic. The final 11025 Hz edge maps to bin 2048.
- The exact frequency and bin tables are documented in [native-bark-bands.md](native-bark-bands.md).
- It maintains rolling four-frame spectrum sums. Each new frame updates the ring by subtracting the outgoing frame with `0x140001dd0` and adding the incoming frame with `0x140001e00`. It compares the current sum with the four-frame aggregate from four frame positions earlier. Each frequency interval is passed to the cross-product helper `0x140001a40`, then centered and scaled with the matching per-band means and inverse-standard-deviation values.
- Helper `0x1408f3130` processes the same twelve ranges and invokes dispatched helper `0x140001e30` on each band slice. When the returned scalar exceeds `1e-6`, it applies `sqrt(n/(n-1))/statistic`.

**Interpretation:** the twelve table values are frequency-band upper edges for BuildBarks. Their boundaries and bin conversion are confirmed. The selected native implementation behind `0x140001e30` computes the mean and sample standard deviation for each band. `0x1408f3130` converts the sample standard deviation to inverse population standard deviation using `sqrt(n/(n-1))/sample_std` when the sample standard deviation exceeds `1e-6`; otherwise it preserves the small value. PreciseBuild's twelve output descriptors map one-to-one to these twelve BuildBarks bands in the same ascending frequency order. BuildBarks appends one output to the current descriptor per band iteration (descriptor pointer advances by 0x18 bytes for each of the twelve bands), and PreciseBuild later iterates those same twelve descriptors in order. Each descriptor is a time series of lag-four, four-frame-window Pearson values for that band, with N-7 samples for N input magnitude frames.

## 5. CalculateFFTDeflection

Function: `0x1408fd980–0x1408fe305`.

The upstream feature producer is now reconstructed.

### Input, frame and output contract

- Input is the float32 mono LoadSound stream passed in from `InnerPrepareFile`.
- It requires at least 4096 input samples.
- It caps processing at `0xA17FC = 661500` samples (30 seconds at the 22050 Hz LoadSound target rate).
- It uses a 4096-point CFFT with a **4096-sample hop**: unlike PreciseBuild, these frames do not overlap.
- Each frame produces 2049 magnitudes; the routine drops DC and retains bins 1..2048.
- Number of frames is `1 + floor((processed_samples - 4096)/4096)`, at most 161.
- It creates eleven time-segment accumulators, each 2048 float32 values, plus one global 2048-bin accumulator.
- A fixed ten-float output vector is initialized to zero.

The caller provides two distinct output vectors: the second output vector receives
the global weighted-average spectrum (2048 floats), and the third output vector
receives the ten adjacent-segment correlations. `CalculateSkeleton` writes to
a separate output vector and is not one of the eleven spectrum accumulators.

### Eleven temporal segment assignment

Let N be the capped number of input samples and t the zero-based FFT frame index.
The frame is assigned to:

```text
segment(t) = floor(t * (11 * 4096) / N)
```

Each magnitude frame is added to both the global spectrum and its selected
segment spectrum. The segment count is incremented once per assigned frame.
This partitions the processed duration into eleven temporal regions; it is not
an eleven-frame sliding window.

### Frequency-bin weighting and adjacent segment comparison

For bin index i=1..2048 and an accumulator containing C frames, the native
normalization is:

```text
weight(i,C) = (2*i) * (1 / (2*C)) = i/C
weighted[i] = accumulated_magnitude[i] * weight(i,C)
```

The implementation preserves the visible float32 operation order: calculate
`1/(2*C)`, multiply it by `2*i`, then multiply by the accumulated magnitude.
The global spectrum uses C=total frame count; each of the eleven segment
spectra uses its own frame count.

If there are at most eleven FFT frames, the ten-value output remains all zero.
For more than eleven frames, the function calls scalar Pearson helper
`0x1408fbae0` ten times:

```text
correlation[j] = clamp(Pearson(segment[j], segment[j+1]), 0, 1)
                 for j = 0..9
```

The Pearson helper calculates the scalar cross-product, means and standard
deviations over all 2048 bins, sanitizes invalid results, and clamps the final
coefficient to [0,1]. Thus these ten values measure spectral-shape similarity
between adjacent temporal segments. They are not the twelve BuildBarks
frequency-band descriptors and are not produced by the +0x20 comparator.

### Independent implementation

The repository now implements the mathematical producer in
`src/similarity/fft_deflection.py`:

- `calculate_fft_deflection_features()` builds the global and eleven
  segment spectra from already-computed magnitude frames.
- `calculate_fft_deflection_from_samples()` applies the recovered Hann
  window and 4096/4096 CFFT framing, then uses NumPy rFFT as the reference FFT.
- `FFTDeflectionFeatures` returns the 2048-bin global spectrum, eleven
  segment spectra and frame counts, and the ten adjacent Pearson values.

The implementation is independently authored. Vendor FFT/IPP low-bit parity,
decoder-worker behavior, and end-to-end score parity against Similarity.exe
are not claimed.


## 6. CalculatePrecise — two alternate feature-data layouts

Function: `0x140906970–0x1409073c2`.

The entry point first tests whether **both** compared objects contain a non-null pointer at offset `+0x28`. If either pointer is absent, it branches to a separate path that tests offset `+0x20`.

These are two alternate data-layout paths inside the same `CAudioComparer::CalculatePrecise` method. The native code proves the branch conditions and calls described below; it does **not** yet prove that one path is Content and the other is Precise. Earlier versions of this report incorrectly assigned `PrecisePrecalculate` to the `+0x28` branch. That was wrong and is corrected here.

### 6.1 `+0x28` feature-pointer path: 23-part correlation

**Observed:**

1. Both `+0x28` pointers must be non-null.
2. The method copies/prepares each vector through helper `0x140905fd0`.
3. It checks vector lengths and chooses the longer/shorter vector roles before comparison.
4. It calls helper `0x1409059a0` at `0x140906ba8`.
5. The helper divides each input vector length into 23 partitions. Its loop counter is initialized to `0x17` (23) and it calls `Similarity::CorrelatePearson` at `0x1408fa480` once per partition.
6. After the helper returns, `CalculatePrecise` calls `0x140001fe0` with count 23 to reduce a returned 23-element float vector into one scalar.

The producer side is now traced: the +0x28 vector is created by CalculateCorrelogram as 23 frequency-band-major time series. The 23 partitions consumed here correspond to those same 23 band tracks, not to the twelve BuildBarks bands. CalculateCorrelogram's 23 intervals and their adjacent-frame Pearson calculation are documented in [native-correlogram.md](native-correlogram.md).

### 6.2 23-part path: recovered score combination

The wrapper reached through `0x140001fe0` is no longer an unknown arithmetic operation.

**Observed in the disassembly:**

- `0x140001fe0` reads a global CPU-feature selector at `0x140dcf008` and jumps through a function table beginning at `0x140dcf9d8`.
- The selected wrapper calls an ISA-specific reduction routine. One visible wrapper at `0x140019180` calls `0x140060de0`; that helper calls `0x14005be40`, converts the element count to double, divides the accumulated sum by that count, converts back to float, and returns it.
- The selected wrapper writes the result to the caller-provided output pointer and returns a status code.
- Other entries use corresponding wrappers/reduction implementations, selected according to the process' CPU-feature index. Thus this is a CPU/SIMD-dispatched arithmetic-mean operation, not an unknown final scoring routine.

Let:

- `A` = scalar written by helper `0x1409059a0` into the local output slot at `[rbp+0x710]`. Its semantic meaning is not yet identified.
- `B` = arithmetic mean of the 23 floats in the vector returned by `0x1409059a0`, written to `[rbp+0x718]`.

The visible scalar instructions then implement (the guard value is the embedded double constant `1e-6`):

```text
A_pos = max(A, 0)

if B > 1e-6:
    score = ((A_pos / B) * A_pos) ** 2
else:
    score = 0

score = clamp(score, 0, 1)
```

Equivalent form when `B > epsilon`:

```text
score = clamp(A_pos ** 4 / B ** 2, 0, 1)
```

This formula is directly supported by the instruction sequence: clamp A to non-negative, divide by B if B exceeds the small guard constant, multiply by A again, square the product, then clamp the result to [0,1].

**Important unresolved point:** the exact semantic definition of A and the meaning of each of the 23 returned floats still require inspection of helper `0x1409059a0` and `CorrelatePearson` in more detail. The formula is known in terms of these intermediate values; the full acoustic meaning of the inputs is not.

### 6.3 `+0x20` alternate feature-pointer path: PrecisePrecalculate

When either `+0x28` pointer is null, control reaches `0x140906ce7`. It then checks whether both objects have non-null pointers at offset `+0x20`.

**Observed:**

1. This path initializes six temporary vector descriptors in the stack frame (at offsets `0x000`, `0x120`, `0x240`, `0x360`, `0x480`, and `0x5a0` relative to the local frame base). These are temporary containers, not proof of six feature bands.
2. It checks both `+0x20` feature-vector lengths against global size value `0x140dd8028`.
3. It loops 12 times, advancing descriptor pointers by `0x18` (24 bytes), and calls per-slot preparation helper `0x1408f06e0`.
4. It calls `Similarity::PrecisePrecalculate` at `0x1408f16a0` from call site `0x140906eab`.
5. On success it calls helper `0x1408f13c0` twice, once for each direction/order of the prepared feature data.
6. Each `0x1408f13c0` call iterates 12 descriptor slots. It calls per-slot helper `0x1408effd0`, accumulates slot outputs using CPU-dispatched vector routines, and multiplies its accumulated first output by the constant at `0x140d7b6d0`, which is approximately `1/12`.
7. The caller also invokes `0x140001fe0` twice with count 12 on two 12-element vectors.

**Observed behavior of helper `0x1408f13c0`:**

- It loops exactly 12 times, advancing each of its descriptor pointers by 24 bytes per iteration.
- Each iteration calls `0x1408effd0`, passing the current slot's data and associated length/offset parameters.
- The per-slot helper creates/uses sliding intermediate vectors. Its visible loop length is derived from two lengths as `lenA - lenB + 1`; it performs neighborhood/offset arithmetic on the inputs. The exact semantic interpretation of those arrays is still unresolved.
- After processing the 12 slots, `0x1408f13c0` reduces an accumulated vector and multiplies by the constant at `0x140d7b6d0` (approximately `1/12`). It therefore produces a 12-slot average as one of its outputs.

**Resolved operation detail:** each slot candidate vector is added to the common accumulator through `0x140001c80`, and its per-slot maximum is stored through `0x140001cb0`. The final maximum of the accumulated vector is multiplied by float32 `1/12` (bit pattern `0x3daaaaab`). The caller averages the twelve stored per-slot maxima. Thus `S` is the maximum aligned sum divided by 12 and `M` is the mean of the individual slot maxima.
- The caller invokes `0x1408f13c0` twice with the descriptor sets reversed, producing two directional scalar outputs and two 12-element result vectors.

### 6.3.1 Per-slot helper `0x1408effd0`

Helper: `0x1408effd0–0x1408f06df`, called once per descriptor slot by `0x1408f13c0`.

**Observed:**

- It receives a primary data pointer and two positive length parameters. It also requires additional pointer arguments passed on the stack.
- It calculates `candidateCount = lengthA - lengthB + 1` and allocates a scratch float vector sized for those shifted positions.
- Several CPU-feature-dispatched vector helper calls construct and transform the intermediate arrays. The visible calls include `0x140001a10`, `0x140001a40`, `0x140001a70`, `0x140001aa0`, `0x140001ad0`, `0x140001b00`, and `0x140001b30`.
- It initializes additional scratch vectors through helpers `0x140001b60` and `0x140001b90`; the call sites pass scalar zero and the constant at `0x140d7b75c` (1.0) respectively.
- On success it returns a status byte and leaves numeric data in its output vectors. Several failure branches log internal error codes and return false.

**Interpretation boundary:**

- The candidate count establishes that this slot helper also produces a sliding/offset-indexed result, just like `CorrelatePearson`.
- The 12-slot wrapper `0x1408f13c0` then combines the current slot output into a common candidate accumulator and extracts a per-slot summary.
- The helper's SIMD operation sequence and operand mapping are recovered: the vector operands are rolling search-side mean and inverse-standard-deviation arrays from `0x1408f06e0`; the scalar operands are the reference-side mean and inverse standard deviation at centered index `floor((reference_length - 300)/2)`. The resulting candidates are positive Pearson coefficients clamped to `[0,1]`. Descriptor labels remain unknown.

### 6.3.2 Recovered per-slot candidate SIMD sequence

The per-slot function `0x1408effd0` calls the following dispatch wrappers in order after `0x140001a40` has produced the raw cross-product vector:

| Wrapper | Observed operation |
|---|---|
| `0x140001a70` | Multiply candidate vector by float32 reciprocal of template length (`1/M`). |
| `0x140001aa0` | Multiply a supplied vector by a supplied scalar into a temporary vector. |
| `0x140001ad0` | Subtract that temporary vector from the current candidate vector. |
| `0x140001b00` | Elementwise multiply by a second supplied vector. |
| `0x140001b30` | Multiply the candidate vector by a supplied scalar. |
| `0x140001b60` | Apply elementwise maximum with `0.0`. |
| `0x140001b90` | Apply elementwise minimum with `1.0` (`0x140d7b75c`). |

The resulting neutral formula is:

~~~text
v0[k] = dot[k] * float32(1/M)
v1[k] = center_vector[k] * center_scalar
v2[k] = v0[k] - v1[k]
v3[k] = v2[k] * scale_vector[k]
v4[k] = v3[k] * scale_scalar
candidate[k] = min(max(v4[k], 0), 1.0)
~~~

The sequence is centered-and-scaled and has a Pearson-like shape, but the exact statistical meaning of the center/scale operands has not yet been established. The independent implementation is `src/similarity/precise_slot_candidates.py`; details and confidence boundaries are in `native-slot-candidate-math.md`.

Before the SIMD sequence, the helper calls `0x140001a10` with length/count data and an additional integer value `13`. The visible helper calculates workspace/size metadata. The exact meaning of this mode-like value is unknown; do not assign it an FFT type without more evidence.

### 6.3.3 Producer-side rolling statistics: `0x1408f06e0`

`PrecisePrecalculate` calls this helper once for each of the twelve descriptor slots. It produces a rolling center-like vector and a rolling inverse-spread vector:

1. `0x140001bc0` squares the descriptor feature vector.
2. `0x140001bf0` calculates sums of the raw and squared arrays.
3. Rolling loops update both sums using subtract-outgoing/add-incoming operations, unrolled four offsets at a time.
4. `0x140001a70` divides both rolling arrays by the same window length M. In this executable, `CalculatePrecise` obtains M=300 from global `0x140dd8028` and forwards it to `PrecisePrecalculate`.
5. The normalized first-moment vector is squared and subtracted from the normalized second-moment vector.
6. The resulting variance-like vector is floored at `1e-6`.
7. `0x140001c20` takes its square root.
8. `0x140001c50` calculates `1.0 / std_like`; its caller passes the literal 1.0 at `0x140d7b75c`.

Thus the produced pair is strongly consistent with a rolling mean/window-center vector and inverse-standard-deviation vector. The same window length M is used as the normalization divisor. In this executable, `CalculatePrecise` reads M=300 from global `0x140dd8028` and passes it to `PrecisePrecalculate`, which forwards it to `0x1408f06e0`. The two scalar statistics supplied to each per-slot operation are selected from paired prepared-statistics arrays at a center-aligned offset `(other_length - M) / 2`.

The independent reference is `src/similarity/precise_window_stats.py`. It uses `window_length` as the divisor, matching the native call. For this executable's Precise path, `window_length=300`.

### 6.4 Alternate `+0x20` path: recovered score combination

The caller then invokes the arithmetic-mean dispatcher `0x140001fe0` twice with count 12, once for each returned 12-element vector.

Let:

- `S1`, `S2` = the two scalar outputs from the two `0x1408f13c0` calls.
- `M1`, `M2` = the arithmetic means of their corresponding 12-element result vectors.
- `N = max(S1 + S2, 0)`.
- `D = M1 + M2`.

The visible instructions implement:

```text
if D > 1e-6:
    score = 0.5 * N * (N / D)
else:
    score = 0

score = clamp(score, 0, 1)
```

Equivalently, for `D > 1e-6`:

```text
score = clamp(0.5 * max(S1 + S2, 0)^2 / (M1 + M2), 0, 1)
```

This formula is grounded in the scalar instruction sequence: add the two directional scalar outputs; clamp their sum to non-negative; add the two 12-value means; guard the denominator against the embedded `1e-6` double constant; divide, multiply by half the numerator, then clamp to [0,1].

**Unknown:** the acoustic meaning of `S1`, `S2`, `M1`, `M2` and of the per-slot `0x1408effd0` result vectors is not established yet. The numeric score composition is visible, but the feature semantics are not.

Do not label this path Content, nor assume it is the only Precise path. The method name `CalculatePrecise` covers both data layouts.

### 6.5 CorrelatePearson — per-offset Pearson equation recovered

Native function range: 0x1408fa480–0x1408fbadc. It requires the longer data length N to be at least template length M, writes N-M+1 candidate values through an output vector, and returns status through AL.

For every offset k, x is the M-value data window and y is the complete template:

~~~text
numerator[k] = M*dot[k] - sum_x[k]*sum_y
var_x[k] = max(M*sum_x2[k] - sum_x[k]^2, 0)
var_y = max(M*sum_y2 - sum_y^2, 0)
score[k] = numerator[k] / (sqrt(var_x[k]) * sqrt(var_y))
~~~

This is algebraically the standard Pearson coefficient. The machine code establishes this sequence:

1. 0x140001bc0 squares both data and template.
2. 0x140001bf0 calculates sums. It initializes the M-sample data window's raw and squared sums and the full template's raw and squared sums.
3. The rolling loop updates data-window sums by subtracting the outgoing sample and adding the incoming sample. It handles four adjacent candidates per iteration.
4. 0x140001a40 creates the candidate-sized cross-product vector dot[k].
5. The function scales dot[k] by M and subtracts sum_x[k]*sum_y to form the numerator.
6. It forms the scaled centered sum-of-squares terms, clamps them to zero, and takes square roots.
7. The denominator is divided into the numerator through the dispatched IPP vector division path.
8. NaN/Infinity results are replaced with zero, then outputs are clamped to [-1.0, 1.0].

Zero-variance inputs therefore become zero after native non-finite sanitization. The upper bound 1.0 is the literal bound in this executable and must not be changed to 1.0 in a parity implementation.

The cross-product helper 0x140001a40 is a CPU-feature dispatch wrapper with six targets. See native-cross-product-helper.md for its table and known behavior. The complete internals of those targets are not yet resolved.

An independent readable implementation is in src/similarity/native_pearson.py. It uses float64 prefix sums and NumPy valid correlation by default, and accepts a precomputed dot_products array so FFT/OpenCL backends can supply the cross-product term. This targets formula-level behavior, not bit-identical native float32 results.

See native-correlatepearson-math.md for a fuller evidence breakdown.

### 6.5.1 Native dot-product helper: further target-5 findings

The wrapper 0x140001a40 dispatches to six implementation addresses listed in native-cross-product-helper.md. The sixth table entry (dispatch index 5) targets 0x14000dae0.

In this target, two candidate-generation routes are visible:

- A direct vector route calls 0x140059e00; the callee uses ZMM vector registers, masked memory operations, lane permutations, and fused multiply-add loops to create multiple shifted dot-product candidates.
- A transform route computes power-of-two transform dimensions from the two input lengths, configures transform/workspace metadata via 0x140003700 and 0x140004720, copies and zeroes work buffers, invokes transform-object methods through 0x1400596a0 / 0x1400598e0, and uses 0x14005b280 for interleaved complex multiplication. This is high-confidence evidence of a frequency-domain convolution/correlation route.

An internal metric is compared with 0x17f (383), but a separate mode field also controls the route. It is not a universal threshold on the template length. The parameter meaning and the other five target bodies remain open.
### 6.6 The 23-part wrapper: how A and B are produced

Helper: `0x1409059a0–0x140905cba`.

This is the function called from the `+0x28` branch of `CalculatePrecise`. More of its data flow is now mapped.

**Observed partitioning:**

- It reads two float-vector descriptors and calculates each vector length from `(end - begin) / 4`.
- Each length is divided by 23 using an integer reciprocal-multiply sequence. This is equivalent to integer floor division by 23 for the non-negative vector lengths.
- Let `L1 = floor(length1 / 23)` and `L2 = floor(length2 / 23)`.
- It computes `candidateCount = L1 - L2 + 1`, allocates temporary and accumulation vectors of this length, then performs exactly 23 iterations.
- On iteration `p`, it passes the corresponding `L1`-element and `L2`-element slices to `CorrelatePearson`.
- After each call, it invokes two additional CPU-feature-dispatched vector helpers:
  - `0x140001c80` receives the current per-part candidate vector, the common accumulation vector, and `candidateCount`.
  - `0x140001cb0` receives the current per-part candidate vector, `candidateCount`, and a pointer to the next scalar slot in a 23-element output vector.
- Source pointers advance by their respective per-part lengths on every iteration.

**Observed creation of the two values used by CalculatePrecise:**

1. The 23 values written by the per-iteration `0x140001cb0` calls are returned as a float vector. `CalculatePrecise` calls `0x140001fe0` with count 23 to calculate their arithmetic mean, named `B` in this report.
2. After all 23 iterations, the wrapper calls `0x140001cb0` once more on the common accumulation vector, writing a separate scalar to the caller's output slot `A`.
3. Immediately afterwards, it multiplies `A` by the float constant at `0x140d7b6b8`. The constant's bit pattern is `0x3d321643`, which evaluates to approximately `0.043478261679410934 (float32 1/23)`.

**Resolved SIMD operations and aggregate meanings:**

- `0x140001c80` dispatches to scalar/SSE/AVX implementations of elementwise float-array addition: `destination[i] += source[i]`.
- `0x140001cb0` dispatches to implementations that reduce an array to its maximum value. Their instructions include `maxss`, `maxps`, and `vmaxps`.
- Each of the 23 per-part candidate vectors is added into a shared candidate accumulator. Its maximum is saved in one of 23 per-part summary slots.
- After all partitions, the maximum of the accumulated vector is multiplied by float32 `1/23`. The arithmetic mean of the 23 per-part maxima becomes B.

For candidate vectors `C[p,k]`:

```text
part_peak[p] = max_k C[p,k]
accumulated[k] = sum_p C[p,k]
A = max_k accumulated[k] / 23
B = mean_p part_peak[p]
```

The native caller then computes `score = clamp(((max(A,0)/B)*max(A,0))^2, 0, 1)`, or zero when `B <= 1e-6`. The upstream candidate equation and feature meaning remain unresolved.

## 7. CPU-dispatched arithmetic reduction helper

The generic call at `0x140001fe0` is a dispatch stub:

```text
selector = *(int*)0x140dcf008
target = dispatch_table[selector]   // table at 0x140dcf9d8
jump target
```

The selected wrapper validates source and destination pointers and requires a positive element count. It calls the matching SIMD reduction routine, divides the returned sum by the element count, stores one float to the output pointer, and returns a status code.

The disassembly shows multiple wrapper implementations (e.g. `0x140019180`, `0x1400191e0`, `0x140019240`, and following entries) that call corresponding ISA-specific helpers. The selector is initialized from CPU feature detection elsewhere in the executable.

**Conclusion:** when this helper is passed 23 or 12 in `CalculatePrecise`, it computes the arithmetic mean of that many float values. It should not be described as an unknown score function.

## 8. Updated call/data-flow overview

```text
InnerPrepareFile
  ├─ LoadSound variant A (requested processing rate 22050; float-sample stream)
  ├─ CalculateCorrelogram
  ├─ CalculateFFTDeflection (global spectrum + ten temporal correlations)
  ├─ CalculateSkeleton
  ├─ [conditional] PreciseBuild
  │     └─ BuildBarks
  │          └─ 12 descriptor-slot post-processing passes
  └─ LoadSound variant B (requested processing rate 16000; separate branch)

CalculatePrecise
  ├─ if both objects contain +0x28 feature pointers:
  │    ├─ copy/prepare both vectors
  │    ├─ helper 0x1409059a0
  │    │    └─ 23 × CorrelatePearson, one per corresponding partition
  │    ├─ CPU-dispatched arithmetic mean of the 23 returned floats
  │    └─ score = clamp((max(A,0)^2 / B)^2, 0, 1), with B guard
  │
  └─ else, if both objects contain +0x20 feature pointers:
       ├─ prepare 12 descriptor slots
       ├─ PrecisePrecalculate
       ├─ helper 0x1408f13c0 twice (two directions)
       │    └─ 12 per-slot operations and 1/12 averaging
       ├─ two additional 12-value means
       └─ score = clamp(0.5 * max(S1+S2,0)^2 / (M1+M2), 0, 1), with denominator guard
```

The LoadSound setup tuple is now understood as
`{target_format=float32, target_channels=mono, target_rate}`. Source PCM
conversion, downmix coefficients, and the integer/fractional resampling
callback structures are documented in [native-loadsound.md](native-loadsound.md).
Codec-specific decoder selection and exact reader EOF/chunk-boundary
behavior remain unresolved. The fractional callback and activity-start scan
are documented in [native-loadsound.md](native-loadsound.md).

## 9. What should the next AI do next?

Prioritize work in this order:

1. Trace helper `0x1409059a0`'s returned scalar A and 23-element vector, then identify the semantic meaning of every returned value.
2. Inspect `Similarity::CorrelatePearson` to determine how its score is derived and what it returns per segment.
3. Trace `0x1408f13c0` and `0x1408effd0` to finish the alternate `+0x20` branch's scalar aggregation.
4. Inspect the companion decoder worker and validate reader EOF/chunk-boundary behavior; the main executable's client protocol and the PCM conversion/resampling/activity math are now recovered.
5. Validate `CalculateFFTDeflection`, `CalculateSkeleton`, and BuildBarks intermediate arrays against controlled original-app runs, focusing on numerical parity.
6. Continue resolving helper A and the acoustic meaning of the 23 partition outputs; the +0x28 producer/consumer array structure is implemented.
7. Validate the ascending 12-slot-to-BuildBarks-band mapping and identify user-facing descriptor labels if they can be recovered from a legitimate reference.
8. Trace cache serialization/reuse and application-level gating separately from the mathematical feature builders.
9. Only claim full parity after decoded sample streams, intermediate feature arrays, and pair scores have been compared against the original application.

## 10. Current conclusion

The latest native disassembly establishes:

- `CalculateSkeleton` returns exactly 100 fixed-width bucket values, capped at 661,500 samples. Its recovered formula is `sqrt(max(0, Q/(2n) - (S/(2n))^2))`, not textbook population standard deviation; these values feed the 0.2-weighted term in the CompareFile three-feature score.
- `PreciseBuild` calls `BuildBarks` and post-processes twelve descriptor slots.
- `CalculatePrecise` supports two alternate feature-data layouts, distinguished by object pointers at offsets `+0x28` and `+0x20`.
- The `+0x28` path uses a 23-part `CorrelatePearson` helper. Each call constructs shifted-alignment vectors, applies a division/sanitizing/clamping pipeline, and writes outputs through buffers; a recovered final formula then combines helper scalar A and mean B.
- The `+0x20` path invokes `PrecisePrecalculate`, uses two 12-slot directional helper passes, and has a recovered scalar formula in terms of S1/S2 and M1/M2. The per-slot candidate operation sequence is now known and maps to rolling means and inverse standard deviations. The twelve descriptor labels remain unknown.
- The generic `0x140001fe0` call is a CPU/SIMD-dispatched arithmetic mean, not an unknown final scorer.

**Status:** the mathematical +0x20 feature builder, byte finalization, PrecisePrecalculate rolling-stat preparation, both directional candidate passes, and final 12-slot score formula have independent implementations. The +0x28 correlogram builder, 23-part comparison, and its scalar score-combination formula are also implemented. Shared decoded-PCM adapters now connect LoadSound conversion/resampling/activity selection to both Content and Precise feature pipelines. Still open: companion codec selection and EOF chunking, the acoustic interpretation of the +0x28 helper's scalar A / 23 outputs, the semantic labels for the twelve slots, native FFT/IPP low-bit parity, cache behavior, GPU hardware validation, and end-to-end score parity against Similarity.exe.


### 6.3.4 Confirmed complete per-slot Pearson equation

For a search stream X and reference stream Y, with M=300 in this executable:

~~~text
c = floor((len(Y)-M)/2)
y = Y[c:c+M]

mean_x[k] = mean(X[k:k+M])
invstd_x[k] = 1 / sqrt(max(mean((X[k:k+M])^2) - mean_x[k]^2, 1e-6))
mean_y = mean(y)
invstd_y = 1 / sqrt(max(mean(y^2) - mean_y^2, 1e-6))

candidate[k] = clamp((dot(X[k:k+M], y)/M - mean_x[k]*mean_y)
                     * invstd_x[k] * invstd_y, 0, 1)
~~~

The operation sequence and data flow establish a Pearson coefficient for every valid search offset, retaining only non-negative values. The reference-side scalar statistics come from the same centered reference window. The reverse direction is run separately with the source roles exchanged, and may therefore produce a different candidate-vector length. Each direction is reduced to scalar slot metrics before the final bidirectional score.

The independent high-level implementation is `native_slot_pearson_candidates()` in `src/similarity/precise_slot_candidates.py`. It accepts optional raw dot products for CPU/GPU FFT integration.


### 6.3.5 PrecisePrecalculate — byte widening and per-side statistics

The caller at `0x140906e20–0x140906eab` establishes the actual arrays
passed into the alternate `+0x20` comparison path. Each object holds twelve
24-byte vector descriptors at its `+0x20` feature collection. The first
descriptor's byte length is checked against the native window length
`M=300`; the caller then iterates all twelve descriptors.

The CPU-dispatched helper `0x140001ce0` is an unsigned-byte-to-float32
conversion. Its AVX implementations (including `0x140013340` and
`0x140013520`) use unsigned byte loads / `vpmovzxbd` and convert the
integers to float32. They do not divide or normalize the values: byte value
`b` becomes float32 value `float(b)`. The other dispatch targets call
corresponding IPP conversion helpers.

The caller prepares the first side explicitly:

1. Reserve one float32 buffer for each of its twelve byte descriptors.
2. Widen each unsigned-byte descriptor to float32 with `0x140001ce0`.
3. Call `0x1408f06e0` per slot to build rolling statistics with M=300.
4. Store the first moment/mean vector in local descriptor group
   `[rbp+0x5a0]` and the inverse-standard-deviation vector in
   `[rbp+0x480]`.

It then calls `PrecisePrecalculate` (`0x1408f16a0`) for the other side.
The five arguments are:

| Argument | Meaning |
|---|---|
| RCX | source side's array of twelve byte-vector descriptors |
| RDX | destination array of twelve float32 feature vectors |
| R8D | rolling window length M (300 in this executable) |
| R9 | output array of twelve rolling-mean vectors |
| stack +0x20 | output array of twelve inverse-standard-deviation vectors |

For each slot, `PrecisePrecalculate` reserves a float32 destination of the
same element count, calls `0x140001ce0` to widen the byte descriptor, then
calls `0x1408f06e0` to prepare the two rolling-stat vectors. In the caller,
the second side's converted feature vectors occupy local group
`[rbp+0x360]`, its means occupy `[rbp+0x240]`, and its inverse-standard-
deviation vectors occupy `[rbp+0x120]`.

### 6.3.6 Exact outputs of rolling-stat helper 0x1408f06e0

The helper receives one float32 descriptor X of length N, window M, and two
output vector descriptors. Both output vectors have N-M+1 elements.

The first output (the R9 argument) is the rolling mean:

```text
mean[k] = sum(X[k:k+M]) / M
```

The second output (the fifth stack argument) is the inverse standard
deviation:

```text
mean_square[k] = sum(X[k:k+M]^2) / M
variance[k] = max(mean_square[k] - mean[k]^2, 1e-6)
inverse_std[k] = 1 / sqrt(variance[k])
```

Evidence for output order is visible in the helper: it writes the first
moment to the R9-provided vector and the second moment to the fifth-argument
vector, scales both by 1/M, squares the mean vector, subtracts it from the
second-moment vector, applies the 1e-6 floor, square root, and reciprocal.
The exact helper call order is also preserved by the independent
`prepare_sliding_feature_statistics()` reference.

### 6.3.7 Caller-side array mapping into the two directions

The first directional call to `0x1408f13c0` receives:

| Argument | Local group |
|---|---|
| RCX | first side float32 descriptors `[rbp]` |
| RDX | first side rolling means `[rbp+0x5a0]` |
| R8 | first side inverse-standard-deviation vectors `[rbp+0x480]` |
| R9 | second side float32 descriptors `[rbp+0x360]` |
| stack +0x20 | second side rolling means `[rbp+0x240]` |
| stack +0x28 | second side inverse-standard-deviation vectors `[rbp+0x120]` |
| stack +0x30 | M=300 |

The second call swaps the two sides. This matches the two directional
candidate matrices represented by the independent
`compare_precise_precalculated_slots()` API.

The new `src/similarity/precise_precalculate.py` module exposes
`prepare_precise_precalculate_slots()`: it validates twelve byte-valued
descriptors, widens them to float32, and creates rolling mean / inverse
standard-deviation vectors. It also exposes
`compare_precise_precalculated_slots()` to build both directional candidate
matrices and apply the recovered 12-slot score reducer.

**Validation boundary:** the byte-to-float conversion, rolling-statistics
math, descriptor array roles, and both directions are now mapped. This does
not identify the semantic names of the twelve descriptors, nor establish
bit-identical output to the application's dispatched IPP/AVX arithmetic.


## 11. Joined decoded-PCM feature pipelines

The repository now exposes a shared LoadSound adapter in
`src/similarity/audio_input_conversion.py`:

- `prepare_loadsound_pcm_stream()` accepts already-decoded interleaved PCM,
  applies source format conversion and channel downmix, selects the recovered
  integer/fractional resampler, and optionally performs activity-start trim.
- It returns `LoadSoundMonoStream` with the output samples, source frame
  count, target-rate count before trim, activity offset, and target rate.

The Content-side bridge is `src/similarity/content_features.py`:

- `prepare_content_features_from_pcm()` creates the 2048-value global
  weighted spectrum, 100-value Skeleton vector, and ten-value Deflection
  vector from the common LoadSound output.
- `compare_content_pcm()` prepares and compares two external PCM inputs using
  the recovered CompareFile weighted-RMS score.

The Precise-side bridge is `src/similarity/precise_features.py`:

- `prepare_precise_features_from_pcm()` creates 4096/2048 CFFT magnitudes,
  the twelve finalized BuildBarks byte descriptors, and the twelve
  PrecisePrecalculate rolling-stat pairs.
- `compare_precise_pcm()` prepares both sides and runs the two-direction
  12-slot comparator and recovered score reducer.

The default Precise window is 300. BuildBarks creates N-7 descriptor values
from N magnitude frames, so the default feature set requires at least 307
magnitude frames. With 4096-point frames at 2048-sample hop, the minimum
post-trim stream length is 630784 samples (about 28.6 seconds at 22050 Hz).
This is the mathematical window limit, not the product's public one-minute
minimum-track gate.

These APIs accept decoded PCM, not compressed audio files. They do not
reproduce the companion decoder process or promise native FFT/IPP low-bit
parity.

The latest verified GitHub Actions run
https://github.com/LillyTools/Similarity/actions/runs/48957296499 completed
with 226 passing tests on Python 3.10 and 3.12. The integration tests cover
both joined pipelines as mathematical references, not original-application
end-to-end parity.
