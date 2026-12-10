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
| `CAudioComparer::CalculateFFTDeflection` | `0x1408fd980–0x1408fe305` | 2,437 B | Minimum input 4,096; processing capped at 661,500 elements; 12 feature slots involved. |
| `CAudioComparer::CalculateSkeleton` | `0x1408fe310–0x1408fe5fb` | 747 B | Builds a per-bucket standard-deviation sequence. |
| `CAudioComparer::InnerPrepareFile` | `0x1408fe600–0x1408ffd80` | 6,016 B | Calls audio loading and feature preparation stages. |
| `CAudioComparer::PrepareFile` | `0x1408ffe20–0x14090028d` | 1,133 B | Higher-level per-file preparation wrapper. |
| `CAudioComparer::CompareFile` | `0x1409003b0–0x1409014a5` | 4,341 B | Pairwise comparison dispatcher. |
| `CAudioComparer::BlockCL` | `0x140903690–0x1409039fb` | — | OpenCL block operation. |
| `CAudioComparer::ProcessCL` | `0x140903a00–0x14090421e` | — | OpenCL processing coordinator. |
| `CAudioComparer::CalculateCorrelogram` | `0x140905410–0x140905998` | 1,416 B | Prepares and processes correlation-oriented vectors. |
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

The two LoadSound native variants prepare decoder/context options containing numeric values `0x5622` (22,050) and `0x3e80` (16,000), respectively, alongside other small integer options.

**Observed:** these integer constants are passed into the loader/helper setup.

**Interpretation:** they look like sample-rate or resampling configuration values. The helper's contract was not recovered, so this document does not assert that the decoded PCM is definitively 22,050 Hz or 16,000 Hz. Also, do not assume which variant belongs exclusively to Precise until the caller's feature flags are decoded.

## 3. CalculateSkeleton — a concrete formula recovered

Function: `0x1408fe310–0x1408fe5fb`.

**Observed constraints and behavior:**

- Input vector must contain at least `0x1000` = 4,096 float elements.
- Output vector is grown to at least `0x64` = 100 float elements if it is smaller. This is a minimum, not proof that output is always exactly 100.
- The source traversal is capped at `0xa17fc` = 661,500 float elements.
- A bucket width is computed by integer division of 661,500 by the output count (the code also handles a final partial bucket).
- For each bucket, the routine accumulates the sum and the sum of squares, computes the mean and mean-square, subtracts the squared mean, clamps negative round-off to zero, then takes the square root.

The mathematical form is:

```text
mean_j      = sum(x[i] for i in bucket_j) / n_j
mean_sq_j   = sum(x[i] * x[i] for i in bucket_j) / n_j
skeleton[j] = sqrt(max(0, mean_sq_j - mean_j * mean_j))
```

This is the population standard deviation of the samples in each bucket.

**Interpretation:** the output is a coarse temporal activity/amplitude-variation envelope. The internal method name is Skeleton; the disassembly establishes the local standard deviation calculation, but not the author's intended conceptual label beyond that.

**Caution:** 661,500 equals 15 × 44,100 arithmetically, but that alone does not prove a 44.1 kHz sample rate or a 15-second semantic window.

## 4. PreciseBuild and BuildBarks

### PreciseBuild — `0x1408f1810–0x1408f1c82`

**Observed:**

- It rejects/does not proceed with an input shorter than 4,096 float elements.
- It processes input in 4,096-element units through helper calls.
- It calls `BuildBarks` directly at `0x1408f19c5`.
- After BuildBarks succeeds, it iterates 12 descriptors, each 24 bytes apart.
- Each descriptor receives additional scalar/vector processing through helper calls at `0x140001d10`, `0x140001d40`, and `0x140001d70`.
- It uses a temporary descriptor with element-size/descriptor values of 24 bytes.

**Interpretation:** the 12 descriptors are twelve feature-array slots. Their exact semantic labels and whether each corresponds to a particular Bark range are not yet recovered.

### BuildBarks — `0x1408f2740–0x1408f2cfa`

**Observed:**

- It checks for at least `0x4000` = 16,384 float elements.
- It invokes a helper on four 2,048-element portions, with source pointers advanced in 2,048-float increments.
- It has a loop counter of 12 for output slots.
- It allocates/uses temporary vectors and scalar arrays during the processing.

**Interpretation:** the method name indicates Bark-related construction, and the 12 output slots likely represent multiple frequency/feature channels. The actual Bark filter boundaries, weighting, and transform equation are still unknown. Do not hard-code guessed band edges.

## 5. CalculateFFTDeflection

Function: `0x1408fd980–0x1408fe305`.

**Observed:**

- Requires at least 4,096 float elements.
- Limits the amount processed to at most 661,500 elements.
- Operates over twelve descriptor/feature slots.
- Uses helper routines on the input and output vectors; the native function body contains neighborhood/offset-style vector arithmetic.

**Unknown:**

- The exact FFT frame size/hop used by this routine is not established by this body alone.
- The exact meaning of “Deflection” and the resulting feature array has not yet been proven.
- Do not infer that it performs a single conventional FFT per block merely from the method name.

The next analysis should resolve its helper callees and trace where the 12 resulting arrays are consumed.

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

Do not call the 23 partitions Bark bands or temporal frames yet. Their semantic dimension remains unknown.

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
- It initializes additional scratch vectors through helpers `0x140001b60` and `0x140001b90`; the call sites pass scalar zero and the constant at `0x140d7b75c` (1.25) respectively.
- On success it returns a status byte and leaves numeric data in its output vectors. Several failure branches log internal error codes and return false.

**Interpretation boundary:**

- The candidate count establishes that this slot helper also produces a sliding/offset-indexed result, just like `CorrelatePearson`.
- The 12-slot wrapper `0x1408f13c0` then combines the current slot output into a common candidate accumulator and extracts a per-slot summary.
- The helper's intermediate vector equations and the semantic roles of the passed pointers/scalars are not yet fully reconstructed. Do not rename the dispatched operations as correlation, variance, normalization, or weighting until each target routine is traced.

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

### 6.5 `CorrelatePearson`: sliding candidates, quotient normalization, and value sanitizing

Function: `0x1408fa480–0x1408fbadc`.

The method name contains “Pearson”, but the native function does not simply return one ordinary Pearson coefficient. It builds intermediate arrays for a set of shifted alignments, applies a division stage, sanitizes floating-point values, clamps the range, and returns a success/status byte while its numeric outputs are written through caller-provided buffers.

**Observed input validation and dimensions:**

- The first data pointer (RCX), second data pointer (R8), and an additional required pointer passed on the stack must be non-null.
- The first length (EDX) must be greater than or equal to the second length (R9D).
- Let `N = EDX` and `M = R9D`. The function computes `diffLen = N - M` and `candidateCount = diffLen + 1`.
- It allocates scratch float vectors sized from `N`, `candidateCount`, and `candidateCount + 1`.
- The main arithmetic loop processes four neighboring float positions per inner iteration. It uses shifted source pointers and rolling scalar accumulators to populate temporary vectors.

**Important interpretation boundary:** the loop clearly creates offset-dependent data, but the exact equation for every temporary vector has not yet been fully reduced to a high-level formula. It should currently be described as a sliding/shifted alignment calculation, not as a proven classic Pearson coefficient.

**Observed post-processing stages:**

1. At `0x1408fb814`, the function calls dispatch stub `0x140001f80` with two float-vector pointers and size-related arguments. The dispatch uses the CPU-feature selector at `0x140dcf008` and table at `0x140dcf958`. The selected implementation contains wide-vector floating-point division (`vdivps`) and explicit handling for zero denominators and non-finite division results. The call site passes two candidate-sized float vectors and a count to the dispatched division routine. The selected implementation contains `vdivps` and explicit denominator-zero / non-finite handling. The precise numerator/denominator meaning of those vectors is still unresolved; do not assign a named statistical interpretation to the quotient yet.
2. It then scans the produced vector and calls `0x140a00cc4` for each value. That wrapper passes the float to `0x1409fcdc4`, which classifies the IEEE-754 value: normal/zero values are non-positive return classes, while infinity and NaN return positive classes. When the class is positive, the caller replaces that vector element with a fallback 32-bit value held in a register. The fallback's semantic meaning is not established.
3. At `0x1408fb878`, the function calls dispatch stub `0x140001fb0`, whose CPU-feature table begins at `0x140dcf998`. Its selected SIMD implementation performs a lower/upper bound substitution over the float vector. The call site supplies:
   - lower bound = `-1.0`;
   - lower replacement = `-1.0`;
   - upper bound = `1.25`;
   - upper replacement = `1.25`.
   
   Thus finite vector values outside that interval are replaced by the corresponding endpoint. The upper endpoint is 1.25, not 1.0; do not silently change it to a conventional correlation range.
4. The function frees its temporary vectors and returns success/failure through AL. It does not return the final file-pair similarity scalar directly.

**What this establishes:** `CorrelatePearson` is a multi-stage shifted-alignment and normalization primitive used by the 23-part branch. Its name and the surrounding pipeline suggest a Pearson-oriented operation, but the exact feature normalization, per-offset score equation, fallback value, and final scalar aggregation still need deeper data-flow tracing.

**Next call sites to inspect:**

- `0x140001f80` dispatch → vector division / safe zero and non-finite handling.
- `0x140001fb0` dispatch → bounded substitution; implementation targets include `0x140aacb40`, `0x140ab37f0`, `0x140aba690`, `0x140ac1080`, `0x140ac7ae0`, and `0x140acecc0`.
- `0x140a00cc4` → IEEE-754 classification wrapper.
- Earlier in the function, the helper calls at `0x140001ad0`, `0x140001b60`, `0x140001bc0`, `0x140001bf0`, `0x140001c20`, and `0x140001fb0` should be mapped to their underlying vector operations before implementing the exact score.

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
  ├─ LoadSound variant A (helper receives numeric option 22050)
  ├─ CalculateCorrelogram
  ├─ CalculateFFTDeflection
  ├─ CalculateSkeleton
  ├─ [conditional] PreciseBuild
  │     └─ BuildBarks
  │          └─ 12 descriptor-slot post-processing passes
  └─ LoadSound variant B (helper receives numeric option 16000) on a separate branch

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

The two LoadSound options shown above are literal numeric arguments observed at the call sites; they may be sample-rate or resampling configuration values, but their exact meaning remains unproven.

## 9. What should the next AI do next?

Prioritize work in this order:

1. Trace helper `0x1409059a0`'s returned scalar A and 23-element vector, then identify the semantic meaning of every returned value.
2. Inspect `Similarity::CorrelatePearson` to determine how its score is derived and what it returns per segment.
3. Trace `0x1408f13c0` and `0x1408effd0` to finish the alternate `+0x20` branch's scalar aggregation.
4. Identify whether the `+0x28` and `+0x20` representations map to different format/cache versions, algorithm generations, or preparation modes. Do not label them without evidence.
5. Analyze helper callees used by `CalculateFFTDeflection`, particularly `0x1408f06e0`, `0x1408f2f40`, `0x1408f3130`, and helpers used in the 12-slot loop.
6. Recover exact Bark filter boundaries and coefficients used by `BuildBarks`.
7. Confirm the decoder options passed through the two LoadSound variants; do not assume the numeric 22,050 and 16,000 arguments definitively indicate output sample rates until the callee is understood.
8. Map the cache layout associated with the `+0x28` and `+0x20` feature pointers.
9. Only then implement complete independent Precise fingerprint creation and final score calculation.

## 10. Current conclusion

The latest native disassembly establishes:

- `CalculateSkeleton` computes per-bucket population standard deviation, using no more than 661,500 source float elements and ensuring at least 100 output elements.
- `PreciseBuild` calls `BuildBarks` and post-processes twelve descriptor slots.
- `CalculatePrecise` supports two alternate feature-data layouts, distinguished by object pointers at offsets `+0x28` and `+0x20`.
- The `+0x28` path uses a 23-part `CorrelatePearson` helper. Each call constructs shifted-alignment vectors, applies a division/sanitizing/clamping pipeline, and writes outputs through buffers; a recovered final formula then combines helper scalar A and mean B.
- The `+0x20` path invokes `PrecisePrecalculate`, uses two 12-slot directional helper passes, and has a recovered scalar formula in terms of S1/S2 and M1/M2; the feature semantics of those intermediate values remain unknown.
- The generic `0x140001fe0` call is a CPU/SIMD-dispatched arithmetic mean, not an unknown final scorer.

**Status:** the native call graph and part of the final arithmetic are recovered. The exact feature semantics, the scalar A / 23 returned segment meanings, the mathematical operations inside `0x140001c80` / `0x140001cb0`, and the per-offset equation inside `CorrelatePearson` remain open. This is not yet a complete end-to-end Precise implementation.
