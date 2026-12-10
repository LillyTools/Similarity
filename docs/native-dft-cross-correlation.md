# Native DFT cross-correlation path — target 0x14000dae0

## Scope and confidence

This report describes dispatch index 5 of the native cross-product wrapper 0x140001a40 in the inspected Similarity.exe build. Findings are specific to this x64 executable; they must not be generalized to dispatch targets 0–4 without separate analysis.

## 1. Two algorithms inside one CPU implementation

Target 0x14000dae0 includes a direct AVX-512 candidate generator and a transform-based cross-correlation path.

### Direct path

The direct routine is 0x140059e00. It holds sixteen neighboring candidate offsets in ZMM lanes and accumulates their dot products using broadcast template values and fused multiply-add instructions. `valignd` shifts the overlapping data lanes by one sample, while `vpermps` restores candidate ordering. Masked loads/stores handle boundaries and tails.

Mathematically, for one template y of length M and data x:

~~~text
dot[k] = sum(i=0..M-1) x[k+i] * y[i]
~~~

The native routine calculates multiple adjacent dot[k] values simultaneously. This is the direct-SIMD alternative to the transform route.

### Transform path

The transform route has these visible stages:

1. Calculate the full linear-correlation extent N+M-1.
2. Compute a power-of-two transform exponent and workspace sizes. The size planner at 0x140003700 validates the exponent and derives transform and scratch-buffer dimensions.
3. Configure a transform descriptor through 0x140004720. The object factory path reaches 0x14008a3a0, which writes the ASCII signature `DFT` at object offset +0x38.
4. Copy source data into aligned working buffers and zero-fill the unused regions.
5. Invoke transform wrapper 0x1400596a0 for the first input and again for the second input.
6. Multiply the two transformed spectra using 0x14005b100 in the full transform path or 0x14005b280 in the tiled transform path.
7. Invoke transform wrapper 0x1400598e0 on the spectral product.
8. Copy the relevant transformed output region to the cross-product result buffer.

The wrapper names are not symbols recovered from the PDB. Calling the first two transform invocations forward transforms and the third an inverse transform is a strong mathematical interpretation from the call order and spectral multiplication, but the exact virtual method names remain unavailable.

## 2. Complex cross-spectrum multiply

The interleaved real/imaginary calculations in 0x14005b100 and 0x14005b280 implement:

~~~text
real = a_re*b_re + a_im*b_im
imag = a_im*b_re - a_re*b_im
~~~

This is multiplication by the conjugate of the second spectrum:

~~~text
A * conjugate(B)
~~~

DC and Nyquist packed endpoints are handled as real scalar products. The interior bins use interleaved complex pairs with SIMD arithmetic.

This sign pattern is the frequency-domain cross-correlation product. It is not the ordinary convolution product `A*B`.

## 3. Internal mode and size-selection behavior

The target reads the low byte of an option field as an internal mode. The observed branch structure is:

| Mode byte | Observed route |
|---:|---|
| 0 | Automatic: direct path when the derived metric is <=383; transform path when it is >383 |
| 1 | Direct AVX-512 candidate path |
| 2 | Transform path |
| 3 | Separate tiled/chunked transform path |

The mode values are internal call parameters, not confirmed UI options.

For mode 0, the metric is calculated using the smaller input length, the larger input length, and an extra caller-supplied integer:

~~~text
metric = trunc(min(N,M) * extra_parameter / max(N,M))
~~~

The branch compares this result with 0x17f (383). The extra parameter's semantic meaning is not yet recovered, so this must not be simplified to a generic threshold on template length.

The planner uses N+M-1 as the full linear-correlation size. It also compares the input-length ratio and can choose a tiled mode, where a shorter transform is reused over chunks of the longer input. Exact tile offsets, padding, and output-tail rules are still under investigation.

## 4. Independent full-transform reference added to this repository

`src/similarity/fft_correlation.py` now provides `fft_cross_correlation_sums_full()`. It chooses a power-of-two size at least N+M-1, calculates:

~~~text
R = IFFT(FFT(signal) * conjugate(FFT(template)))
~~~

and returns the first N-M+1 valid offsets. This is an independent mathematical implementation of the recovered full-transform correlation primitive. It does not copy the original transform backend, workspace layout, or mode-selection logic.

The result can be supplied to `correlate_pearson_candidates(data, template, dot_products=...)` so the Pearson normalization stage is shared across direct, block-FFT, and full-transform dot-product producers.

## 5. CPU and GPU comparison

- Native target 0x14000dae0 has a dynamic-size CPU DFT path plus a direct AVX-512 path.
- The separately embedded OpenCL kernel uses a fixed 512-point FFT with overlap-add/block processing.
- The repository's OpenCLFFTAudioMatcher uses an independently implemented 512-point GPU FFT block path.
- The repository's new full-transform CPU function uses one zero-padded transform with a power-of-two size >=N+M-1.

These backends compute the same raw sliding cross-products in principle but do not share the native buffer strategy or exact floating-point order. Actual GPU execution and end-to-end parity against the original application remain unverified.

## 6. Remaining unknowns

- Exact internal FFT implementation and its normalization/scaling details.
- Exact DFT buffer padding and correlation output offset for every mode.
- Exact chunk overlap/advance parameters and edge handling in mode 3.
- Higher-level semantic label of the mode byte in the application.
- Whether the other five CPU dispatch targets use the same DFT route.
- Numerical parity of the native DFT output versus NumPy/SciPy and the independent OpenCL backend.

Do not claim that the target uses a named third-party FFT library unless its backend identity is recovered.
