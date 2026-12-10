# Native cross-product helper used by CorrelatePearson

## 1. Function and CPU dispatch table

CorrelatePearson calls wrapper 0x140001a40. The wrapper reads the CPU-feature selector at 0x140dcf008 and dispatches through the table at 0x140dcf258.

The six table entries in this exact executable are:

| Dispatch index | Native target |
|---:|---:|
| 0 | 0x140008700 |
| 1 | 0x1400097a0 |
| 2 | 0x14000a7e0 |
| 3 | 0x14000b880 |
| 4 | 0x14000c9e0 |
| 5 | 0x14000dae0 |

These are CPU-selected implementations of the same helper contract. Do not assign CPU-generation names to every index without verifying the feature selector initialization and each target.

## 2. Common contract at the CorrelatePearson call site

The helper receives the two feature buffers, their lengths, and output/scratch parameters. Its result is a candidate-sized cross-product vector with N-M+1 positions, used as dot[k] in the Pearson numerator:

~~~text
numerator[k] = M * dot[k] - sum_x[k] * sum_y
~~~

The native call site passes the longer data vector and shorter template in the arrangement used by the later rolling window calculations. This is the cross-product stage; Pearson normalization is performed by the caller in CorrelatePearson.

## 3. Detailed findings for dispatch index 5: 0x14000dae0

This is the most thoroughly traced target so far. The entry uses AVX-512/EVEX instructions, including ZMM registers and 512-bit masked vector loads/stores.

### 3.1 Direct vectorized candidate path

The target contains a direct candidate generator at 0x140059e00.

Observed instruction features include ZMM vector operations, vfmadd231ps fused multiply-add loops, lane alignment/permutation operations such as valignd and vpermps, masked loads/stores for boundary candidates, and accumulation into a candidate output vector. The loop maintains sixteen candidate lanes while streaming template values, so one vector iteration accumulates sixteen neighboring sliding dot products in parallel.

This is directly evaluated sliding dot products, not a scalar-per-offset loop. The function is called from the branch selected by the target's internal mode/size logic.

### 3.2 Transform-based path

The same target contains another path with a transform descriptor and complex-valued work buffers.

Observed sequence:

1. It calculates a transform exponent from the two input lengths and computes power-of-two sizes using bsr and shlx.
2. It calls 0x140003700, which calculates/configures transform-size and workspace metadata. That helper uses 1 << exponent and derives multiple scratch-buffer sizes.
3. It calls 0x140004720 to configure a transform descriptor. The callee creates/initializes a descriptor-like object using an indirect factory routine.
4. It copies work-buffer segments through 0x140016580 and zero-fills regions through 0x140059dc0.
5. It calls 0x1400596a0 and 0x1400598e0, which invoke different methods through the transform object's function table.
6. It calls 0x14005b280. The arithmetic uses interleaved float pairs, vector shuffles, multiply, fused multiply-add, and fused multiply-subtract. The instruction-level scalar equations are:

~~~text
real = a_re*b_re + a_im*b_im
imag = a_im*b_re - a_re*b_im
~~~

This is `A * conjugate(B)`, not ordinary `A * B`. The packed DC/Nyquist endpoint terms are handled as real scalar products.

7. The output is passed through additional transform-object calls and copied back into the candidate output region.

**Confirmed mathematical interpretation:** two input transforms are executed, their spectra are multiplied as `A * conjugate(B)`, and a third transform call writes the result back. That is the frequency-domain form of cross-correlation. The plan object contains the four-byte signature `DFT` at object offset `+0x38`. The exact transform backend, scaling convention, packed layout, and every output-offset adjustment still require additional work; this does not identify a specific third-party DFT library.

### 3.3 Direct-versus-transform selection

The target reads a mode byte from the low byte of a caller-supplied option field. Both native callsites pass candidate_count=N-M+1 as the extra integer. The automatic metric is:

~~~text
candidate_count = N - M + 1
metric = trunc(min(N,M) * candidate_count / max(N,M))
~~~

It compares metric with 0x17f (383):

- mode 0: automatic; metric <=383 selects direct AVX-512, metric >383 selects DFT;
- mode 1: direct SIMD;
- mode 2: full transform;
- mode 3: tiled/chunked transform.

When automatic mode has selected DFT, the target compares max(N,M) with 3*min(N,M):

- max < 3*min: full mode 2, T=nextPowerOfTwo(N+M-1);
- max >= 3*min: tiled mode 3, T=nextPowerOfTwo(2*min(N,M)).

The tiled path transforms the shorter/template input once and reuses it while processing chunks of the longer input. Exact native chunk step, overlap and output-tail rules remain under investigation. The mode numbers are internal call parameters, not confirmed UI setting values.

## 4. What is established across the six targets

- Six implementations are present in the dispatch table.
- The targets share the same cross-product result contract and are selected using runtime CPU feature state.
- They contain CPU-specific vectorized paths and size/alignment handling.
- Target 0x14000dae0 demonstrably contains both a direct AVX-512 candidate path and a high-confidence transform/FFT-style correlation path.
- The exact internal algorithms of all six targets are not yet mapped. Findings from target 5 must not be automatically generalized to every target.

## 5. Integration with the independent implementation

The repository's src/similarity/native_pearson.py accepts the raw dot_products vector. There are now three independent ways to provide it:

1. NumPy direct valid correlation (the default reference);
2. the CPU 512-point block FFT in fft_cross_correlation_sums;
3. the OpenCL 512-point block FFT through OpenCLFFTAudioMatcher.cross_correlate.

The third method returns raw GPU dot products. Pass those values to correlate_pearson_candidates(data, template, dot_products=gpu_dots) to apply the independently reconstructed Pearson normalization and native [-1.0, 1.0] clamp.

The CPU and OpenCL implementations are independent recreations of the mathematics. They are not copies of the vendor's native code and are not claimed to be bit-for-bit identical.

## 6. Remaining questions

- Exact mathematical implementation of all dispatch targets, especially indices 0–4.
- The meaning of the mode byte as a higher-level application option; the candidate-count argument and its metric formula are now resolved.
- Exact transform implementation and scale/normalization conventions in the transform route.
- Exact buffer layout and output-tail semantics for each target.
- End-to-end native parity on controlled prepared feature arrays.

## 7. Shared cross-product helper also used by the 12-slot path

The same wrapper `0x140001a40` is called by the per-slot helper `0x1408effd0`, not only by `CorrelatePearson`. In the 12-slot route, `0x140001a10` first calculates size/workspace metadata using the two input lengths, candidate count, and a mode-like argument of 13. Then `0x140001a40` creates the raw sliding dot-product candidates.

The per-slot caller divides those dot products by M=300, subtracts the rolling search mean multiplied by the centered reference mean, multiplies by the rolling search inverse standard deviation and the centered reference inverse standard deviation, then clamps to [0,1]. This is the positive Pearson coefficient for each search offset. See `native-slot-candidate-math.md` and `native-slot-statistics.md`.


## 7. Bounds clarification

The CorrelatePearson callsite supplies -1.0 and +1.0 to its clamp helper. The 12-slot per-candidate helper separately supplies 0.0 and +1.0. The adjacent float constant 1.25 at 0x140d7b760 is not used by either of those candidate clamps. See native-slot-candidate-math.md and native-correlatepearson-math.md.

## 8. Transform plan scaling fields

The plan setup helper 0x140004720 calculates T=1<<exponent. Its selector writes:

| Selector | Plan field |
|---:|---|
| 1 | 1/T at +0x168 |
| 2 | 1/T at +0x170 |
| 4 | 1/sqrt(T) at both +0x168 and +0x170 |
| 8 | no scale assignment in this helper |

Selector 4 invokes 0x14003aee0, which reaches an IPP square-root routine. Both full and tiled cross-correlation paths pass selector 2, setting +0x170 to 1/T. The backend's exact interpretation of each field is not fully traced.

