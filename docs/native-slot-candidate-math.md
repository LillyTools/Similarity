# Native 12-slot candidate stage — recovered positive Pearson normalization

**Status:** the per-slot candidate formula is reconstructed from the native x64 data flow. Each descriptor produces a positive-only Pearson correlation sequence by scanning one centered reference window across the search-side feature stream.

The twelve descriptor identities and their exact mapping to BuildBarks bands remain unresolved. The calculation below describes the arithmetic applied to each descriptor without inventing semantic labels.

## 1. Native call path and centered reference window

- Comparison wrapper: 0x1408f13c0.
- Per-slot candidate function: 0x1408effd0–0x1408f06df.
- Rolling-statistics producer: 0x1408f06e0.
- Raw cross-product helper: 0x140001a40.
- Window length in this executable: M=300, loaded by CalculatePrecise from global 0x140dd8028.

The wrapper selects the reference-side window at centered offset c=floor((reference_length-M)/2). It takes the mean and inverse-standard-deviation scalars from the reference rolling-statistics arrays at that same index. The other feature stream is searched at every valid offset. The reverse direction is calculated separately by swapping the two streams.

Forward and reverse outputs therefore have lengths N_forward-M+1 and N_reverse-M+1 and may differ. The wrapper reduces each direction independently to scalar values before combining them in the final score.

## 2. Rolling statistics

Helper 0x1408f06e0 produces two arrays for every valid M-sample window:

~~~text
mean_x[k] = sum(x[k:k+M]) / M
mean_square_x[k] = sum(x[k:k+M]^2) / M
variance_x[k] = max(mean_square_x[k] - mean_x[k]^2, 1e-6)
inverse_std_x[k] = 1 / sqrt(variance_x[k])
~~~

The reference stream uses the same calculation. Its centered window supplies scalar mean_y and inverse_std_y. The 1e-6 variance floor is applied before square root and reciprocal.

## 3. Per-offset candidate formula

Let x_k be the M-sample search window at offset k and y be the centered M-sample reference window. The raw dot products are supplied by 0x140001a40. The native SIMD sequence is:

~~~text
dot_mean[k] = dot[k] / M
covariance[k] = dot_mean[k] - mean_x[k] * mean_y
candidate[k] = covariance[k] * inverse_std_x[k] * inverse_std_y
candidate[k] = min(max(candidate[k], 0), 1)
~~~

This is the positive part of the standard Pearson correlation coefficient. Negative correlation is discarded and becomes zero. This clamp is distinct from the 23-part CorrelatePearson path, which uses [-1,1]. The nearby 1.25 constant is not used by either of these candidate clamp callsites.

## 4. SIMD operation mapping

| Wrapper | Operation |
|---|---|
| 0x140001a40 | Raw sliding dot products |
| 0x140001a70 | Multiply by float32 reciprocal 1/M |
| 0x140001aa0 | Multiply rolling mean vector by centered reference mean |
| 0x140001ad0 | Subtract centered mean product |
| 0x140001b00 | Multiply by rolling inverse standard deviation |
| 0x140001b30 | Multiply by centered reference inverse standard deviation |
| 0x140001b60 | Lower clamp at 0.0 |
| 0x140001b90 | Upper clamp at 1.0 |

## 5. Independent implementation

- src/similarity/precise_window_stats.py builds rolling mean and inverse-standard-deviation arrays.
- src/similarity/precise_slot_candidates.py contains compose_precise_slot_candidates() for the float32 SIMD operation sequence and native_slot_pearson_candidates() for the complete per-slot Pearson candidate stage.
- native_slot_pearson_candidates(search, reference, window_length=300) selects the centered reference window, calculates or accepts raw dot products, and returns N_search-M+1 positive Pearson candidates.
- The optional dot_products parameter accepts raw results from a CPU or OpenCL FFT cross-correlation backend.
- tests/test_native_slot_pearson.py compares against numpy.corrcoef and checks alignment, clipping, variance-floor behavior, injected dot products, and input validation.

This is a per-descriptor candidate calculator. It does not create the twelve upstream feature descriptors and does not by itself produce the final pair score.

## 6. Remaining unknowns

- Semantic identities of the twelve descriptors and their exact pointer mapping to BuildBarks frequency bands.
- Complete feature/cache generation path before PrecisePrecalculate.
- Exact internal implementation of every CPU target behind 0x140001a40.
- End-to-end score parity against the original application's Precise API.