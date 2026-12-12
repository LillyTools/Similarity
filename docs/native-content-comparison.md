# Native CompareFile three-feature score

This note documents native helper `0x1409073d0`, called by
`CAudioComparer::CompareFile`. It combines the three arrays produced by
`CalculateFFTDeflection` and `CalculateSkeleton`. The score math is visible
in the supplied Similarity.exe build; the feature-generation inputs and
vendor CPU arithmetic remain independently validated only at the formula
level.

## 1. Per-file feature object layout

`InnerPrepareFile` creates a shared feature object and stores its pointer at
the outer object offset `+0x18`. It then fills these vector descriptors:

| Feature-object offset | Producer | Length | Meaning |
|---:|---|---:|---|
| `+0x08` | `CalculateSkeleton` | 100 float32 | 100 fixed waveform-moment buckets |
| `+0x20` | `CalculateFFTDeflection` | 10 float32 | adjacent temporal-segment spectrum correlations |
| `+0x38` | `CalculateFFTDeflection` | 2048 float32 | global weighted-average spectrum |

The calls in `InnerPrepareFile` pass the same decoded mono float stream to
both producer functions. This ties the Skeleton vector and both FFTDeflection
vectors to the same LoadSound input.

## 2. CompareFile dispatch and validation

`CAudioComparer::CompareFile` calls `0x1409073d0` when comparison flag bit
`0x2` is set.

The helper:

1. Requires both outer feature objects' `+0x18` pointers to be non-null.
2. Checks that both global-spectrum vectors at feature offset `+0x38` are
   exactly `0x2000` bytes = 2048 float32 values.
3. Computes scalar Pearson correlation for the global spectra.
4. Computes scalar Pearson correlation for the two `+0x08` Skeleton arrays;
   the sample count is taken from the first object's vector length.
5. Computes scalar Pearson correlation for the two `+0x20` Deflection arrays;
   again, the count is taken from the first object's vector length.
6. Applies a sign-bit mask to each Pearson result. This is absolute value,
   so negative correlation contributes by magnitude.
7. Combines the three absolute correlations using fixed weights.

If either feature object is null or either global spectrum is not exactly
2048 float32 values, the helper returns the global zero constant. The native
helper does not independently validate that the Skeleton and Deflection
lengths on the second object match the first; the expected producer lengths
are 100 and 10. The independent API validates both sides explicitly to avoid
out-of-bounds reads.

## 3. Scalar Pearson helper and degenerate inputs

The helper calls `0x1408fbae0` with the two source pointers and sample count
n. The normal path is algebraically:

```text
numerator = n * dot(x, y) - sum(x) * sum(y)
var_x = max(n * sum(x*x) - sum(x)^2, 0)
var_y = max(n * sum(y*y) - sum(y)^2, 0)
r = numerator / (sqrt(var_x) * sqrt(var_y))
```

The scalar helper handles zero-variance inputs explicitly:

- both variance terms zero: return 1.0;
- only one variance term zero: return 0.0;
- otherwise compute the Pearson coefficient, sanitize invalid division, and
  clamp to [-1, 1].

This both-constant case differs from common library defaults (often NaN or 0)
and must be kept for parity. The caller then takes the absolute value of all
three coefficients.

## 4. Native final score

Let:

- `r_g` be the absolute Pearson correlation of the 2048-value global spectra;
- `r_s` be the absolute Pearson correlation of the 100-value Skeleton arrays;
- `r_d` be the absolute Pearson correlation of the 10-value Deflection arrays.

The constants in this binary are float32:

- `0x140d7b72c`: 0.6000000238418579
- `0x140d7b6f8`: 0.20000000298023224

The scalar instructions compute:

```text
score = min(1, sqrt(
    0.6 * r_g * r_g
  + 0.2 * r_s * r_s
  + 0.2 * r_d * r_d
))
```

The accumulation is float32 and ordered global term, then Skeleton term,
then Deflection term. The square root is followed by a minimum with 1.0.

The formula is a weighted RMS of the three component correlations. It is not
a simple weighted arithmetic mean. As each component is absolute-valued,
perfect anti-correlation scores the same as perfect positive correlation.

## 5. Independent implementation

The repository implements this stage in
`src/similarity/content_comparison.py`:

- `native_scalar_pearson()` implements the scalar correlation formula,
  including the both-constant => 1.0 and one-constant => 0.0 cases.
- `compare_content_features()` accepts the two sides' global, Skeleton,
  and Deflection arrays and returns `ContentComparison` with the score and
  three component correlations.
- `tests/test_content_comparison.py` checks the feature lengths, identical
  and inverted features, degenerate Pearson cases, component weights, and
  invalid inputs.

The reference uses float64 reductions for the scalar Pearson calculation and
float32 for the native score combination. It does not promise bit-identical
results to the binary's CPU-dispatched IPP paths. It also does not yet include
the separate cache lookup/reuse and app-level gating semantics beyond the
observed flag bit at this callsite.


## 6. Joined decoded-PCM reference pipeline

The repository now connects the LoadSound PCM preparation stage to the three
feature vectors consumed by this comparator.

`prepare_loadsound_pcm_stream()` in
`src/similarity/audio_input_conversion.py` converts externally decoded PCM to
float32 mono, resamples to the requested target rate, and applies the
activity-start selection. Its output is shared by the Content and Precise
reference pipelines.

`prepare_content_features_from_pcm()` in
`src/similarity/content_features.py` then creates:

- `global_spectrum`: the 2048-value weighted global spectrum from
  CalculateFFTDeflection;
- `skeleton`: the 100-value waveform-moment descriptor from CalculateSkeleton;
- `deflection`: the ten adjacent temporal-segment Pearson values from
  CalculateFFTDeflection.

`compare_content_pcm()` prepares both PCM inputs and feeds those three
vectors to `compare_content_features()`. It accepts different source PCM
formats, channel layouts, and source rates on the two sides, provided they
are both converted to the same target rate.

This is now a joined LoadSound-to-CompareFile mathematical reference. It does
not decode compressed audio files or reproduce the companion decoder process,
vendor FFT/IPP low bits, cache lookup/reuse, or application-level minimum
track-duration gating.

The regression tests in `tests/test_content_features.py` cover the output
array contract, identical-input score, exact activity-start trimming,
integer-ratio resampling, target-rate consistency, and insufficient post-trim
input. Together with the upstream feature and comparison tests, they verify
the independent PCM pipeline on Python 3.10 and 3.12.
