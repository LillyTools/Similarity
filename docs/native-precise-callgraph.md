# Native Precise Call Graph — Similarity.exe

This document records findings from x64 native disassembly of the uploaded `Similarity.exe`. It supplements [AI_HANDOFF_PRECISE.md](AI_HANDOFF_PRECISE.md).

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

## 6. CalculatePrecise — new comparison path identified

Function: `0x140906970–0x1409073c2`.

A particularly useful branch is selected when both compared audio objects have a non-null pointer at object offset `+0x28`.

**Observed flow in that branch:**

1. The function initializes multiple temporary vector descriptors. The descriptors are 24 bytes each, consistent with a three-pointer vector-like layout.
2. It copies/normalizes access to the two file feature arrays using the vector-copy helper at `0x140905fd0`.
3. It checks both feature-array lengths against a global required-size value at `0x140dd8028`.
4. It loops exactly 12 times, advancing descriptor pointers by `0x18` = 24 bytes. Each iteration calls helper routines to prepare the corresponding feature slot.
5. It then calls `Similarity::PrecisePrecalculate` at `0x1408f16a0`.
6. If that succeeds, it calls helper `0x1409059a0`, which partitions the prepared arrays into 23 parts and calls `Similarity::CorrelatePearson` once for each part.

**Strong interpretation:** the object `+0x28` branch is the newer Precise representation path, because it directly invokes the routine named PrecisePrecalculate from the method named CalculatePrecise. This is much stronger evidence than assigning a meaning to a flag bit in per-file preparation.

### The 23-way partition

Helper: `0x1409059a0–0x140905cba`.

**Observed:**

- It derives the element count of each input vector.
- The input lengths are divided by 23 using a compiler-generated reciprocal-multiply integer-division sequence.
- A loop counter is initialized to `0x17` = 23.
- Each loop iteration advances the two source pointers by their respective per-part lengths and calls `CorrelatePearson` at `0x1408fa480`.
- The helper stores/collects the per-part outputs in temporary vectors.

**Interpretation:** the prepared comparison representation is split into 23 corresponding segments/subsequences, compared independently, then collected for a later aggregation stage.

**Unknown:** the 23 segments must not be called 23 Bark bands without further evidence. They may be temporal slices, feature groups, or another fixed partition of the prepared arrays.

### CorrelatePearson

Function: `0x1408fa480–0x1408fbadc`.

**Observed:**

- It receives two data pointers plus lengths/offset parameters.
- It allocates temporary float arrays.
- Its body computes sliding/offset-indexed differences and running sum updates across four adjacent positions per inner iteration.
- It calls a runtime-dispatched helper near the end of the routine, and performs validity/error handling.

**Interpretation:** this is the native Pearson-oriented correlation primitive used for each of the 23 prepared segments. It is distinct from the OpenCL FFT kernel, which is the GPU-accelerated block correlation stage. The exact scalar return semantics and final score interpretation are not yet proven.

## 7. CalculatePrecise final score is not fully solved

After the 23-part helper returns, `CalculatePrecise` invokes an indirect runtime dispatch helper at `0x140001fe0`. This address does not contain one fixed arithmetic implementation; it selects a function through a global CPU-feature dispatch table.

The visible surrounding code selects/clamps intermediate scalar values and performs conditional division, multiplication, and clamping. Without resolving the runtime-selected target and tracking the exact meaning of the two scalar inputs, it would be unsafe to state a definitive final formula.

There is also a fallback branch when the `+0x28` feature pointer is absent but `+0x20` pointers exist. It initializes a separate six-descriptor scratch set and calls another helper in both directions. **Do not automatically label this branch Content** until its caller flags or result semantics establish that.

## 8. Updated call/data-flow overview

```text
InnerPrepareFile
  ├─ LoadSound variant A
  ├─ CalculateCorrelogram
  ├─ CalculateFFTDeflection
  ├─ CalculateSkeleton
  ├─ [conditional] PreciseBuild
  │     └─ BuildBarks
  │          └─ 12 feature-slot post-processing passes
  └─ another LoadSound variant B on a separate branch

CalculatePrecise
  ├─ if both objects have +0x28 feature pointers:
  │    ├─ copy/prepare both per-file feature arrays
  │    ├─ prepare 12 descriptor slots
  │    ├─ PrecisePrecalculate (12 slots)
  │    ├─ helper 0x1409059a0
  │    │    └─ 23 × CorrelatePearson
  │    └─ runtime-dispatched scalar aggregation (not yet resolved)
  └─ else if both objects have +0x20 pointers:
       └─ separate six-descriptor fallback path (semantics not yet assigned)
```

This is a high-level map of observed branches. It is not a claim that every call occurs for every audio file or every comparison configuration.

## 9. What should the next AI do next?

Prioritize work in this order:

1. Resolve the runtime-dispatch target used by `0x140001fe0` for the current CPU and identify what it does to the two scalar aggregates.
2. Trace the 23-part `CorrelatePearson` inputs and outputs to determine whether the 23 partitions represent time, feature channels, or a fixed-size descriptor.
3. Analyze helper callees used by `CalculateFFTDeflection`, particularly `0x1408f06e0`, `0x1408f2f40`, `0x1408f3130`, and helpers used in the 12-slot loop.
4. Recover exact Bark filter boundaries and coefficients used by BuildBarks.
5. Confirm the decoder options passed through the two LoadSound variants; do not assume the numeric 22,050 and 16,000 arguments definitively indicate output sample rates until the callee is understood.
6. Map the cache layout associated with the +0x28 Precise feature pointer.
7. Only then implement complete independent Precise fingerprint creation and final score calculation.

## 10. Current conclusion

The new native disassembly establishes substantially more than a name list:

- Skeleton is a bucketed local-standard-deviation representation, with a source cap of 661,500 samples and output length at least 100.
- PreciseBuild calls BuildBarks and performs twelve descriptor-slot post-processing passes.
- The object `+0x28` path in CalculatePrecise explicitly prepares twelve slots, calls PrecisePrecalculate, then runs a 23-part comparison helper.
- That helper calls CorrelatePearson 23 times, once per corresponding partition.
- The final scalar formula and the exact meaning of the 12 and 23 dimensions remain unresolved.

**Status:** the Precise native preparation and comparison call graph is now partially mapped. This is still not a complete reconstruction of the fingerprint or final score.
