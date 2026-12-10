# Similarity.exe — reverse-engineering notes

## Scope and rights boundary

The inspected executable identifies itself as Similarity 2.5.1.2415 and contains GAR Software copyright notices. The binary includes embedded OpenCL C source text. This repository does not redistribute that vendor source, decompiled native implementation, or a copy of its proprietary code. The implementation under src/ is independently authored to reproduce general mathematical operations established by the analysis.

The binary inspection and public documentation are kept separate below. A function name or kernel fragment does not by itself prove the complete behavior of the surrounding application pipeline.

## Binary facts observed

- Windows PE32+ GUI executable, x86-64.
- No CLR runtime header is present; it is not a .NET assembly.
- Sections include IPPCODE and IPPDATA, consistent with bundled Intel IPP code/data.
- An embedded PDB path refers to Similarity.Win\Release64\Similarity.pdb; the PDB itself was not supplied.
- The executable contains OpenCL.dll and OpenCL runtime entry-point names for device/context setup, program compilation, kernel creation, buffer allocation, kernel dispatch, and result readback.
- Embedded native method/type strings include COpenCL, CAudioComparer, CAudioIndexer, CFFT, and related classes.
- An OpenCL C source block is embedded as readable text. Its comment identifies it as a Similarity OpenCL kernel and contains a GAR Software copyright notice. The source is analyzed but not redistributed here.

## Original application: separate audio methods

The vendor's public help describes three independently switchable audio comparison methods: Tags, Content, and Precise. Each has its own threshold, and the documented result rule is OR-based: meeting at least one enabled method's threshold is sufficient for a pair to appear in the results.

- Tags compares metadata fields such as album, artist, song name, and filename.
- Content analyzes audio mathematically and builds an acoustic fingerprint.
- Precise also builds acoustic fingerprints but uses a newer and more accurate mathematical method than Content.
- Both content-based methods require a supported decoder and audio longer than one minute, according to the general-options help.

The official OpenCL help explicitly states that OpenCL acceleration applies to the Precise comparison method. An OpenCL-capable device works as an additional compute device alongside the CPU. Its benchmark compares the selected device against one CPU core, and the vendor warns not to enable OpenCL when transfer overhead makes it slower.

Public references:
- https://www.similarityapp.com/help/options-general
- https://www.similarityapp.com/help/options-opencl
- https://www.similarityapp.com/faq

## Audio-related native names observed

The executable contains these names:

- CFFT::Init, CFFT::Forward, CFFT::Magnitude
- Similarity::BuildBarks, Similarity::CrossCorrelation, Similarity::CalculateMeanVar, Similarity::CorrelatePearson
- Similarity::PrecisePrecalculate, Similarity::PreciseBuild, Similarity::LoadSound
- CAudioComparer::CalculateFFTDeflection, CalculateSkeleton, InnerPrepareFile, PrepareFile, CompareFile, CalculateCorrelogram, CalculatePrecise, ProcessCL, and BlockCL
- CAudioIndexer::BuildBarks, CrossCorrelation, Precalculate, CalculateMeanVar, and index/search routines
- CAudioAnalyzer::SerializeCache, DeserializeCache, GetCache, and PrepareCache

These strings map the native architecture, but do not expose full implementations. The precise PCM-to-feature transform, Bark-band formula/spacing, skeleton layout, feature weighting, and final file-pair score calculation remain unresolved.

## Embedded OpenCL correlation kernel: confirmed mathematics

The embedded OpenCL source exposes a block FFT cross-correlation routine. The following items are visible directly in the source:

1. FFT length is 512 samples (2^9).
2. The forward transform is a radix-2 decimation-in-frequency (DIF) transform; the inverse is a radix-2 decimation-in-time (DIT) transform.
3. The comparison filter is reversed before transformation.
4. A processing block advances by 512 minus filter_length plus 1 samples.
5. Both filter and data blocks are padded to 512 values; their complex spectra are multiplied, then an inverse transform is performed.
6. The inverse result is scaled by 1/512.
7. A tail/overlap buffer carries the convolution tail between successive data blocks.
8. A correction pass applies Pearson normalization to each sliding alignment.

The normalization can be written as:

score(k) = (dot(x[k:k+n], y) / n - mean_x(k) * mean_y) * inv_std_x(k) * inv_std_y

where dataVar/filterVar are normalization multipliers. For the expression to be Pearson correlation, those multipliers must represent inverse standard deviations (or mathematically equivalent factors); their exact producer-side calculation is not established from the kernel alone. The visible MathCorrect operation matches the Pearson normalization shape. The kernel itself has no explicit zero-variance branch in MathCorrect, so any near-constant handling must occur upstream or is not handled in that path. The independent implementation returns zero for near-constant windows to avoid unstable scores.

The correlation entry point dispatches groups over paired data/filter arrangements and calls block correlation followed by normalization. Its group IDs are split into two halves; the second half swaps the data/filter roles and corresponding mean/normalization arrays. This strongly suggests two directional comparisons, but the full host dispatch layout must be inspected before treating that interpretation as final. The `from` offset is calculated as half the difference between the active length and filter length, suggesting a centered alignment when the two prepared sequences have different usable lengths. A separate reduction routine clamps intermediate correlations to [0, 1] and returns two exact aggregates: (1) the average, across `blocks`, of each block's maximum score; and (2) the maximum position-wise average score across `blocks`. These are the two components of its `float2` output. How the application combines them into the user-facing Precise percentage is not yet established.

## Image kernels are separate

The binary also includes separate Precalculate OpenCL kernels that read either image2d_t or packed uchar4 pixels, expand pixel channels into a scalar sequence, and calculate sliding means and inverse standard deviations. These are image preprocessing kernels and should not be mistaken for the audio PCM/fingerprint extractor.

Image comparison native names include CImageComparer::CalculateCorrelation, as well as image resize and Gaussian routines. This repository currently prioritizes audio.

## Independent implementation in this repository

The implementation has three routes:

- audio_correlation.py: direct CPU Pearson-normalized cross-correlation; simple correctness baseline.
- fft_correlation.py: NumPy 512-point block FFT correlation, using a reversed template and a 512 minus template_length plus 1 output step. SciPy is used automatically when installed; NumPy is the fallback.
- opencl_fft_audio.py and kernels/fft_correlation.cl: an independently authored OpenCL radix-2 FFT route. One kernel transforms the reversed template, one computes block correlations, and one applies Pearson normalization.

The OpenCL route currently calculates sliding sums and variances on the CPU using prefix sums, then uploads these statistics with the signal. FFT correlation and final score normalization are GPU operations. Its end-to-end benchmark includes CPU preparation and host/device transfers.

The independent OpenCL implementation uses a conventional DIT transform for forward and inverse paths, rather than copying the original kernel's specific DIF-forward/DIT-inverse arrangement. Both compute the same mathematical linear correlation, but hardware-level floating-point results can differ slightly.

## Validation status

- CPU FFT dot products were checked against direct numpy.correlate for template lengths 1, 2, 31, 127, 256, 510, and 512.
- CPU normalized FFT scores were checked against direct Pearson-normalized correlation, including a known inserted match.
- OpenCL kernel source passed Clang OpenCL C 1.2 syntax validation.
- Actual execution on an OpenCL GPU has not yet been performed in this environment. GPU result tolerance and speedup must be measured on the target GPU/driver before the device path is considered validated.

## Unresolved work

- Recover the exact Content fingerprint algorithm, including the full BuildBarks implementation and its feature definitions.
- Recover the Precise fingerprint preparation path behind CalculateFFTDeflection, CalculateSkeleton, PrecisePrecalculate, and PreciseBuild.
- Establish the data layout and meaning of the blocks passed to CAudioComparer::ProcessCL / BlockCL.
- Establish how the two reduction outputs and multiple comparison directions feed the final duplicate percentage.
- Compare CPU and OpenCL output on real audio-derived feature arrays, not only generated numeric vectors.
- Profile direct correlation versus 512-point FFT correlation and determine the crossover point for the target GPU.


## Native Precise aggregation recovered in follow-up disassembly

- `0x140001c80` performs elementwise float-array addition (`dst[i] += src[i]`) through CPU-specific SSE/AVX implementations.
- `0x140001cb0` reduces a float array to its maximum value through CPU-specific scalar/SSE/AVX implementations.
- `0x140001fe0` calculates arithmetic means.

For 23 candidate vectors `C[p,k]`: `A = max_k(sum_p(C[p,k])) / 23`, `B = mean_p(max_k(C[p,k]))`; the caller computes `clamp(((max(A,0)/B)*max(A,0))^2,0,1)` when `B > 1e-6`.

The multiplier at `0x140d7b6b8` is float32 `0x3d321643` = `1/23` (approximately `0.043478261679410934`). An earlier `0.034375` reading was incorrect.

The alternate bidirectional 12-slot path computes `S1/S2` as the max of each direction's elementwise accumulated candidate vector divided by 12, and `M1/M2` as the mean of the twelve per-slot maxima. Its final score is `clamp(0.5 * max(S1+S2,0)^2 / (M1+M2),0,1)` when the denominator exceeds `1e-6`.

These recovered reducers are implemented independently in `src/similarity/precise_aggregation.py`. Upstream candidate generation and full audio feature extraction remain unresolved.


## Recovered CorrelatePearson per-offset equation

Follow-up x64 disassembly established that each valid offset uses the scaled Pearson calculation: numerator = M*dot - sumX*sumY; varX = max(M*sumX2-sumX^2,0); varY = max(M*sumY2-sumY^2,0); candidate = numerator/(sqrt(varX)*sqrt(varY)). The native path replaces non-finite results with zero and clamps to [-1.0,1.0].

The dot-product candidate vector comes from dispatched helper 0x140001a40. Its exact internal implementation remains open. An independent implementation is provided by src/similarity/native_pearson.py and accepts an optional precomputed dot_products vector so the FFT/OpenCL cross-product stage can be reused.

## Native cross-product helper 0x140001a40

CorrelatePearson calls dispatch wrapper 0x140001a40. It selects one of six CPU-specific targets using the feature selector at 0x140dcf008 and table 0x140dcf258: 0x140008700, 0x1400097a0, 0x14000a7e0, 0x14000b880, 0x14000c9e0, and 0x14000dae0. The resulting candidate-sized vector is used as dot[k] in the Pearson numerator.

The implementations contain scalar/SSE/AVX-style code and size/alignment-specific branches. A visible branch uses a 383-element threshold and prepares extra scratch/plan-like state for some workloads. The specific helper behind that state has not yet been resolved, so it is not yet safe to call this helper an FFT or any single named algorithm. See docs/native-cross-product-helper.md.

## Precise candidate-bound and rolling-statistics correction

Follow-up disassembly corrected the candidate limits: CorrelatePearson is clamped to [-1.0,1.0], using -1.0 at 0x140d7b80c and +1.0 at 0x140d7b75c. The 12-slot per-candidate path is clamped to [0.0,1.0], also using 0x140d7b75c. The adjacent 1.25 constant at 0x140d7b760 is not used by those candidate clamp callsites.

Helper 0x1408f06e0 produces rolling first and second moments, divides both by a fixed window length M, forms mean-square minus mean-squared, floors the result at 1e-6, takes square root, then computes 1.0/std. The outputs are strongly consistent with rolling mean and inverse-standard-deviation vectors. The same window length M is used as the normalization divisor; in the current executable, M=300 is supplied from global 0x140dd8028. An independent reference is provided in src/similarity/precise_window_stats.py.

## Complete 12-slot per-offset Pearson equation

For M=300, the 12-slot wrapper selects a centered M-sample window from the reference stream at floor((reference_length-M)/2). It uses the reference mean/inverse-standard-deviation at that index and rolling search-side means/inverse-standard-deviations for every search position. The per-slot result is clamp((dot/M - mean_search*mean_reference)*inverse_std_search*inverse_std_reference,0,1). This is positive-only Pearson correlation. The reverse direction is computed separately and may have a different candidate count.

The independent implementation is native_slot_pearson_candidates() in src/similarity/precise_slot_candidates.py. It supports injected raw dot_products so CPU/OpenCL FFT output can be reused. The twelve descriptor identities and exact mapping to BuildBarks bands are still unknown.

## BuildBarks per-band statistic contract confirmed

Native helper 0x140001e30 has a CPU-feature dispatch table at 0x140dcf798. The inspected selected implementation calculates the mean `sum(x)/n` and sample standard deviation `sqrt(max((n*sum(x*x)-sum(x)^2)/(n*(n-1)),0))`, writing the two values through the output pointers.

The caller 0x1408f3130 checks sample_std > 1e-6 and then calculates `sqrt(n/(n-1))/sample_std`. This equals inverse population standard deviation. If sample_std <= 1e-6, the code leaves the small sample_std value unchanged in the scale array.

The independent function `buildbarks_band_statistics()` in src/similarity/buildbarks_bands.py implements the same mean/sample-standard-deviation calculation and conversion, including the small-value fallback. The exact IPP symbol name is not identified; the output contract is supported by the inspected native implementation.