# Native 12-slot candidate stage — recovered SIMD operation order

**Status:** the per-slot vector operation sequence is visible in the uploaded Similarity.exe x64 disassembly. The four source operands' semantic identities are not yet resolved.

This note describes the candidate-vector stage called by `0x1408f13c0` once for each of twelve descriptors. It does not claim that the descriptor slots are Bark bands or that the scalar/vector operands are definitely means or inverse standard deviations.

## 1. Function and call path

- Per-slot helper: `0x1408effd0–0x1408f06df`.
- Caller: `0x1408f13c0`, which loops over twelve descriptors and calls the per-slot helper.
- The per-slot helper requires its primary pointers and positive lengths, then calculates `candidate_count = lengthA - lengthB + 1`.
- Before candidate generation, it calls `0x140001a10` with the two lengths, candidate count, an output location, and an additional mode-like integer value `13`. The helper calculates size/workspace metadata and returns status/size information. The meaning of the value `13` is not yet established.
- It then calls `0x140001a40` to create the raw sliding cross-product candidate vector.

## 2. Observed SIMD operation sequence

The per-slot helper applies these operations in this exact order:

1. **Scale raw dot products by reciprocal template length.** `0x140001a70` receives the template length as a float scalar and the candidate vector. The selected implementation calculates a float32 reciprocal and multiplies each candidate by it.
2. **Create a centered vector.** `0x140001aa0` multiplies a supplied vector by a supplied scalar and writes the result to a temporary candidate vector.
3. **Subtract the centered vector.** `0x140001ad0` subtracts the temporary centered vector from the current `dot/M` candidate vector.
4. **Apply a per-candidate scale vector.** `0x140001b00` multiplies the current candidate vector elementwise by another supplied vector.
5. **Apply a scalar scale.** `0x140001b30` multiplies every candidate by a supplied scalar.
6. **Clamp the lower bound.** `0x140001b60` applies `max(candidate, 0.0)`.
7. **Clamp the upper bound.** `0x140001b90` applies `min(candidate, 1.25)`. The literal 1.25 constant is at `0x140d7b75c`.

Both clamp calls operate on the candidate output vector. The helper then returns success/failure through its status byte and leaves the candidate values in the output vector.

## 3. Neutral mathematical representation

Let:

- `dot[k]` be the raw cross-product candidate from `0x140001a40`;
- `M` be the shorter/template length supplied to `0x1408effd0`;
- `center_vector[k]` and `center_scalar` be the two operands used by `0x140001aa0`;
- `scale_vector[k]` and `scale_scalar` be the operands used by `0x140001b00` and `0x140001b30`.

The operation sequence is:

~~~text
v0[k] = dot[k] * float32(1 / M)
v1[k] = center_vector[k] * center_scalar
v2[k] = v0[k] - v1[k]
v3[k] = v2[k] * scale_vector[k]
v4[k] = v3[k] * scale_scalar
candidate[k] = min(max(v4[k], 0), 1.25)
~~~

This has a centered-and-scaled correlation shape, and may represent a Pearson-like normalization. That statistical interpretation is currently an inference only. The executable data flow has not yet established what each center/scale operand represents. Keep the neutral names in the implementation until the upstream producers are recovered.

## 4. Independent implementation

`src/similarity/precise_slot_candidates.py` implements the same float32 operation order as a pure NumPy function. It validates vector lengths and scalar values, uses a float32 reciprocal, and preserves the exact lower/upper clamps.

The function begins after the cross-product candidate vector exists. It does not decode audio, construct the twelve feature descriptors, create the center/scale operands, or claim end-to-end `Precise` parity.

Tests in `tests/test_precise_slot_candidates.py` cover operation order, centering, both clamps, invalid dimensions, invalid template length, and non-finite input validation.

## 5. What remains unresolved

- The producer functions and semantic meanings of `center_vector`, `center_scalar`, `scale_vector`, and `scale_scalar`.
- The precise algorithm selected inside `0x140001a40` for all CPU targets.
- The semantic identities of the twelve descriptors.
- The complete `PrecisePrecalculate` and `PreciseBuild` / `BuildBarks` data layouts.
- End-to-end score parity against the original application's `Precise` API.