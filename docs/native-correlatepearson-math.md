# Native CorrelatePearson — recovered candidate formula

**Status: the per-offset equation is reconstructed from the uploaded Similarity.exe x64 disassembly.**

This document describes the candidate calculation in CAudioComparer::CorrelatePearson. It complements the native Precise call-graph and AI handoff documents.

## 1. Contract

The native function range is 0x1408fa480–0x1408fbadc. RCX points to the longer data feature vector, EDX is N, R8 points to the shorter template, and R9D is M. It requires the relevant pointers and N >= M. It creates N-M+1 candidates, writes the values through an output vector, and returns success/failure through AL.

## 2. Recovered intermediates

For each valid offset k:

~~~text
x_i = data[k+i], i=0..M-1
y_i = template[i], i=0..M-1
sum_x[k]  = sum(x_i)
sum_x2[k] = sum(x_i*x_i)
sum_y     = sum(y_i)
sum_y2    = sum(y_i*y_i)
dot[k]    = sum(x_i*y_i)
~~~

The machine-code sequence establishes the following:

1. 0x140001bc0 squares the data vector and template.
2. 0x140001bf0 performs sum reduction. The routine initializes the first M-sample window sums and the template sums.
3. The unrolled rolling loop subtracts the outgoing sample and adds the incoming sample for both raw values and squared values. It processes four candidate offsets per iteration.
4. 0x140001a40 creates the candidate-sized cross-product vector dot[k]. Its exact internal algorithm is not yet fully reconstructed, but its output is used as the dot-product term in the following scalar/vector equation.
5. 0x140001b30 scales the dot-product vector by M. The window sum is scaled by sum_y and subtracted.
6. The squared-window sum is scaled by M and the squared raw-window sum is subtracted.
7. 0x140001b60 clamps the variance expressions at zero; 0x140001c20 applies square root.
8. The template denominator component is held in an extra sentinel slot. 0x140001b30 multiplies each window root by the template root.
9. 0x140001f80 divides the numerator by the denominator. Its selected IPP path writes source-2 divided by source-1; the call site passes numerator as source-2.
10. The IEEE-754 classifier replaces NaN/Infinity with zero.
11. 0x140001fb0 clamps output values to [-1.0, 1.25].

## 3. Exact scaled equation

~~~text
numerator[k] = M*dot[k] - sum_x[k]*sum_y

var_x[k] = max(M*sum_x2[k] - sum_x[k]^2, 0)
var_y    = max(M*sum_y2 - sum_y^2, 0)

candidate[k] = numerator[k] / (sqrt(var_x[k]) * sqrt(var_y))
~~~

This is algebraically the usual Pearson correlation coefficient. The native routine uses the scaled form, so the factors of M cancel from the conventional means and standard deviations.

## 4. Exceptional values and output range

When a denominator is zero, division produces a non-finite result. The native routine explicitly classifies the IEEE-754 result and replaces it with zero. It then clamps to -1.0 through 1.25. The upper limit is unusual for a Pearson coefficient but is the literal bound used by this executable and must not be changed to 1.0 in a parity implementation.

## 5. Independent code

src/similarity/native_pearson.py implements this normalization independently. Prefix sums calculate rolling first and second moments. NumPy valid correlation supplies the dot products by default. An optional dot_products argument accepts a precomputed vector from the repository FFT/OpenCL backend.

The reference uses float64 intermediate calculations and returns float32. Native optimized paths use float32 SIMD arithmetic in parts of the pipeline, so the equation and output post-processing are targeted, not bit-for-bit binary parity.

## 6. Remaining unknowns

- The exact implementation selected by 0x140001a40 to produce dot[k].
- The per-slot candidate transform in 0x1408efffd0.
- The semantic meaning and shape of the 12 feature descriptors and 23 partitions.
- The complete PCM-to-feature path in LoadSound, BuildBarks, CalculateFFTDeflection, and PreciseBuild.
- End-to-end score parity against the original Precise API on controlled audio pairs.
