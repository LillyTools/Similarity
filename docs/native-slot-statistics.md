# Native 12-slot rolling statistics — helper 0x1408f06e0

**Status:** the operator sequence is visible in the uploaded Similarity.exe x64 disassembly. The output arrays are strongly consistent with rolling means and inverse standard deviations.

## Call path

`Similarity::PrecisePrecalculate` iterates twelve feature descriptors and calls `0x1408f06e0` for each one. The helper creates rolling output arrays with `N-M+1` entries.

## Observed operator order

1. `0x140001bc0` squares the input feature vector.
2. `0x140001bf0` creates sums of the original vector and squared vector.
3. A rolling loop updates both sums by subtracting the outgoing item and adding the incoming item; four neighboring positions are processed per unrolled iteration.
4. `0x140001a70` divides each rolling array by a shared window length M. The AVX-512 target forms a reciprocal and multiplies the vector.
5. The normalized first-moment vector is squared and subtracted from the normalized second-moment vector.
6. `0x140001b60` applies a lower floor of `1e-6`.
7. `0x140001c20` calculates square root.
8. `0x140001c50` calculates `1.0 / value`, using the literal numerator at `0x140d7b75c`.

## Neutral equation

Let `x[k:k+M]` be an input feature window and `M` the window length:

~~~text
mean_like[k] = sum(x[k:k+M]) / D
mean_square_like[k] = sum(x[k:k+M]^2) / D
variance_like[k] = max(mean_square_like[k] - mean_like[k]^2, 1e-6)
std_like[k] = sqrt(variance_like[k])
inverse_std_like[k] = 1.0 / std_like[k]
~~~

The outputs are strongly consistent with a rolling window mean and rolling inverse standard deviation. The divisor is caller-derived; its full argument provenance is not yet conclusively traced. The independent function therefore requires `normalization_divisor` explicitly and does not silently set it to `M` or `M/2`.

## Independent implementation

`src/similarity/precise_window_stats.py` implements this sequence using prefix sums. Its public function takes `window_length` and uses that same value as the divisor. It returns float32 `window_mean`, `variance`, and `inverse_standard_deviation` arrays. Its tests cover a simple hand-calculated vector, constant input with the variance floor, equal-length input/window, and invalid inputs.

The slot-side center and scale vectors are strongly consistent with the arrays produced here. The two template-side scalar values used by the caller are consistent with corresponding template mean and inverse standard deviation, but their producer chain remains open.

## Remaining work

- Trace the precise caller argument used as divisor `D`.
- Trace the producers of the two scalar arrays supplied to each slot.
- Confirm descriptor meanings and exact relationship of each slot to the feature builder.
- Compare prepared arrays or scores with the original application's Precise API.