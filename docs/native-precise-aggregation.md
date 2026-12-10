# Native Precise Aggregation Addendum

**Correction and superseding note — 2026-12-10**

This report resolves earlier unknowns in native-precise-callgraph.md. It supersedes any earlier statement that the helpers at 0x140001c80 and 0x140001cb0 had unknown mathematical operations, and corrects the 1/23 constant interpretation.

## 1. SIMD-dispatched helper operations

The PE .data section contains function-pointer tables selected by the CPU-feature index at 0x140dcf008.

### 0x140001c80 — elementwise float addition

The dispatch stub uses the table at 0x140dcf558. Its targets include 0x140012700, 0x1400128a0, 0x140012a40, 0x140012c40, 0x140012e00, and 0x140012fa0.

The implementations contain scalar addss and packed addps / vaddps instructions, with alignment and vector-width variants. Their common operation is:

    destination[i] = destination[i] + source[i]

### 0x140001cb0 — maximum reduction

The dispatch stub uses the table at 0x140dcf598. Its wrapper targets include 0x140013100 -> 0x140a96a00, 0x140013140 -> 0x140a96ea0, 0x140013180 -> 0x140a97340, 0x1400131c0 -> 0x140a97840, 0x140013200 -> 0x14005c8c0, and 0x140013240 -> 0x14005cae0.

The implementations use scalar maxss and packed maxps / vmaxps to reduce the input vector to one maximum float written to the output pointer.

### 0x140001fe0 — arithmetic mean

This separate dispatch stub uses the table at 0x140dcf9d8. Its selected wrappers call SIMD sum reducers and divide by the requested element count. When called with 23 or 12, it calculates the arithmetic mean of that many floats.

## 2. Corrected 23-part aggregation

The helper 0x1409059a0 divides the two prepared input vector lengths by 23 and performs 23 comparisons. Let C[p,k] be candidate offset k written by the p-th CorrelatePearson call, where p ranges from 0 to 22.

For every partition, the wrapper:
1. Adds the candidate vector into one common vector with 0x140001c80.
2. Calculates that partition's maximum with 0x140001cb0 and stores the scalar in a 23-element vector.

After all 23 partitions, it takes the maximum of the common accumulated vector with 0x140001cb0 and multiplies it by the float32 constant at 0x140d7b6b8.

The constant's exact bit pattern is 0x3d321643, whose float32 value is 0.043478261679410934, i.e. float32 1/23. The earlier 0x3d0ccccc / 0.034375 reading was incorrect.

Therefore:

    part_peak[p] = max_k C[p,k]
    accumulated[k] = sum_p C[p,k]

    A = max_k accumulated[k] / 23
    B = mean_p part_peak[p]

    score = 0                              if B <= 1e-6
    score = clamp(((max(A,0)/B)*max(A,0))^2, 0, 1) otherwise

This reconstructs the aggregation after the 23 candidate vectors exist. It does not establish the exact candidate-generation formula inside CorrelatePearson, nor the acoustic interpretation of the 23 partitions.

## 3. Corrected bidirectional 12-slot aggregation

The function 0x1408f13c0 loops across 12 descriptors. Each iteration calls 0x1408effd0 to create a candidate vector, adds it to the shared candidate accumulator with 0x140001c80, and stores the candidate vector's maximum using 0x140001cb0.

After all 12 slots, it takes the maximum of the common accumulated vector and multiplies by the float32 constant at 0x140d7b6d0. The bit pattern is 0x3daaaaab, value 0.0833333358168602, i.e. float32 1/12.

For one direction d:

    slot_peak[d,s] = max_k C[d,s,k]
    accumulated[d,k] = sum_s C[d,s,k]
    S[d] = max_k accumulated[d,k] / 12
    M[d] = mean_s slot_peak[d,s]

The caller runs this in both directions, producing S1, M1, S2, and M2, then computes:

    D = M1 + M2
    N = max(S1 + S2, 0)
    score = 0                              if D <= 1e-6
    score = clamp(0.5 * N^2 / D, 0, 1)     otherwise

This resolves the numeric aggregation. The per-slot candidate sequence is now identified as a Pearson-style windowed normalization using rolling mean and inverse-standard-deviation vectors. The semantic labels of the twelve feature descriptors remain open.

## 4. Recovered 12-slot per-candidate operation sequence

The `0x1408effd0` function called once for each of the twelve descriptors applies the following operations after `0x140001a40` generates raw sliding dot products:

1. Multiply the dot-product candidate vector by a float32 reciprocal of the shorter/template length `1/M` (`0x140001a70`).
2. Multiply a supplied vector by a supplied scalar (`0x140001aa0`) and subtract that temporary vector from the current candidates (`0x140001ad0`).
3. Multiply the current candidates elementwise by a second supplied vector (`0x140001b00`).
4. Multiply the result by another supplied scalar (`0x140001b30`).
5. Apply lower clamp 0 (`0x140001b60`) and upper clamp 1.0 (`0x140001b90`).

Neutral operand form:

~~~text
v0[k] = dot[k] * float32(1/M)
v1[k] = center_vector[k] * center_scalar
v2[k] = v0[k] - v1[k]
v3[k] = v2[k] * scale_vector[k]
v4[k] = v3[k] * scale_scalar
candidate[k] = min(max(v4[k], 0), 1.0)
~~~

The operation order is observed from the call sequence and the dispatched targets. The semantic identities of the four center/scale operands are not yet recovered. It is reasonable to describe the operation shape as centered-and-scaled, but it is not yet proven that the inputs are exactly means and inverse standard deviations. The 12 slots must not be labelled as Bark bands without additional evidence.

The workspace-sizing helper `0x140001a10` is called before the cross-product stage with an additional integer value 13. It calculates size/workspace metadata; the precise meaning of the mode-like value 13 is still unknown.

Independent implementation: `src/similarity/precise_slot_candidates.py`. It reproduces the observed float32 operation order with neutral parameter names. Tests: `tests/test_precise_slot_candidates.py`.

## 5. Independent aggregation implementations

The repository's `src/similarity/precise_aggregation.py` implements the two recovered post-candidate aggregation branches. `src/similarity/precise_slot_candidates.py` implements the preceding 12-slot candidate-vector operation order. Neither module decodes audio or constructs the original feature descriptors.
## 6. Independent implementation

The repository module src/similarity/precise_aggregation.py implements these two post-candidate aggregation stages. It accepts float32 matrices shaped (23, candidate_count) or (12, candidate_count) for each direction. It does not decode audio, create Bark features, reconstruct CorrelatePearson, or claim end-to-end equivalence with Similarity.

The deterministic tests cover consistent and misaligned offsets across 23 partitions, non-positive values, consistent and misaligned bidirectional 12-slot alignment, invalid shapes, and non-finite inputs.

## 7. Remaining unknowns

1. Exact per-offset candidate construction in CorrelatePearson.
2. Mathematical meanings of its division operands and the non-finite fallback value.
3. The semantic identities and producer functions for center_vector, center_scalar, scale_vector, and scale_scalar in the 12-slot candidate stage.
4. Semantic names and acoustic meaning of the 12 descriptors and 23 partitions.
5. Complete PCM-to-feature path through LoadSound, BuildBarks, CalculateFFTDeflection, and PreciseBuild.
6. Parity with real scores from the original application's Precise API.

Do not claim that full Precise has been reconstructed until these upstream stages and real-file comparisons are complete.


## 9. Rolling statistics supplied to the 12-slot candidate stage

`0x1408f06e0`, called by `PrecisePrecalculate` for each of twelve descriptors, builds rolling first- and second-moment arrays. It divides both by a caller-derived normalization divisor, subtracts mean-squared from mean-square, floors the variance-like value at `1e-6`, computes its square root, and then its reciprocal using numerator `1.0`.

The two vector operands in the per-slot candidate formula are strongly consistent with a rolling mean and inverse-standard-deviation vector. The template-side scalar operands are consistent with their corresponding mean and inverse-standard-deviation values, but their producer mapping still needs confirmation.

The 12-slot candidate output is clamped to `[0,1]`, using the constant at `0x140d7b75c` (1.0). The adjacent constant at `0x140d7b760` is 1.0 and is not the clamp argument at this callsite. The CorrelatePearson candidate output is separately clamped to `[-1,1]`.

## 10. Fixed 300-value window used by the current Precise path

The caller at `0x140906eab` passes the global value at `0x140dd8028` to `PrecisePrecalculate`. The stored value is integer 300. `PrecisePrecalculate` forwards that value as the window length M to `0x1408f06e0`; the same M is used as the divisor for the rolling first and second moments. Consequently, this executable's 12-slot Precise statistics use 300-sample windows and produce `N-300+1` candidate positions when the input contains N feature values.

The two scalar statistics used in each `0x1408efffd0` call are selected from paired prepared-statistics arrays at a centered index derived from the other sequence length and M. They are consistent with the mean and inverse standard deviation for the aligned template-side window.