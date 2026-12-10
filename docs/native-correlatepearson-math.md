# Native CorrelatePearson — recovered candidate formula

**Status: the per-offset equation is reconstructed from the uploaded Similarity.exe x64 disassembly.**

This report describes the candidate calculation in CAudioComparer::CorrelatePearson. It complements native-precise-callgraph.md and AI_HANDOFF_PRECISE.md.

## 1. Function contract

Native function range: 0x1408fa480–0x1408fbadc. RCX points to the longer data feature vector, EDX is N, R8 points to the shorter template, and R9D is M. The function validates required pointers, requires N >= M, creates N-M+1 candidates, writes the numeric values through an output vector, and returns success/failure through AL.

## 2. Intermediate values

For every valid offset k, x is the M-element window from data and y is the complete template:

~~~text
sum_x[k]  = sum(x[i])
sum_x2[k] = sum(x[i] * x[i])
sum_y     = sum(y[i])
sum_y2    = sum(y[i] * y[i])
dot[k]    = sum(x[i] * y[i])
~~~

Machine-code evidence:

1. 0x140001bc0 squares the longer data vector and the shorter template.
2. 0x140001bf0 performs sum reductions. The routine initializes the first M-sample data-window sum and sum of squares, plus the template sum and sum of squares.
3. The main rolling loop subtracts the outgoing data sample and adds the incoming one, for both raw values and squared values. The loop is unrolled over four adjacent candidate offsets.
4. 0x140001a40 generates the candidate-sized cross-product vector dot[k]. Its six CPU-specific implementation targets are listed in native-cross-product-helper.md. The exact internal algorithm of those targets remains under analysis.
5. The native code multiplies dot[k] by M, multiplies sum_x[k] by sum_y, and subtracts to form the numerator.
6. It forms the scaled centered sum-of-squares terms, clamps them at zero, takes square roots, and multiplies the data-window root by the template root.
7. The dispatched division operation writes numerator divided by denominator.
8. An IEEE-754 classifier replaces NaN and Infinity with zero. A final vector clamp limits the outputs to [-1.0, 1.25].

## 3. Recovered equation

~~~text
numerator[k] = M*dot[k] - sum_x[k]*sum_y
var_x[k] = max(M*sum_x2[k] - sum_x[k]^2, 0)
var_y = max(M*sum_y2 - sum_y^2, 0)
candidate[k] = numerator[k] / (sqrt(var_x[k]) * sqrt(var_y))
~~~

This is algebraically equivalent to the standard Pearson correlation coefficient. The native code uses the scaled expression above instead of explicitly calculating the means and variances divided by M.

## 4. Exceptional values and output range

When the denominator is zero, division produces a non-finite result. The native code classifies that result and replaces it with zero. It then clamps the candidate to -1.0 through 1.25. The upper bound is unusual for Pearson correlation, but it is the literal bound supplied by this executable and must be preserved when targeting parity.

## 5. Independent implementation

src/similarity/native_pearson.py implements this normalization independently. The separate 12-slot path's vector operation order is documented in native-slot-candidate-math.md. Prefix sums calculate the rolling first and second moments. NumPy valid correlation supplies dot products by default. An optional dot_products argument lets the repository's CPU FFT or OpenCL backend provide the cross-product vector. The OpenCL FFT matcher exposes the raw result through OpenCLFFTAudioMatcher.cross_correlate.

The independent code uses float64 intermediates for numerical stability and returns float32. The original executable uses single-precision vector paths in parts of the calculation and an optimized, CPU-dispatched cross-product backend, so bit-for-bit equality is not claimed. The recovered equation and post-processing behavior are the target.

Tests in tests/test_native_pearson.py cover exact alignment, random-data agreement with numpy.corrcoef, negative polarity, constant inputs, equal-length vectors, invalid inputs, non-finite inputs, and integration of 512-point CPU FFT dot products into the native Pearson normalizer.

## 6. Remaining unknowns

- Exact internal implementation of the six dispatched 0x140001a40 cross-product targets.
- Exact candidate-vector transform in the alternate 12-slot helper 0x1408efffd0.
- Semantic identity of the 12 descriptors and 23 partitions.
- The complete PCM-to-feature path through LoadSound, BuildBarks, CalculateFFTDeflection, and PreciseBuild.
- End-to-end score parity against the original application's Precise scripting API.