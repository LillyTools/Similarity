# AI Handoff: Similarity.exe — Precise Audio Comparison

> **Read this file first before continuing work on this repository.**
>
> Goal: independently understand and reproduce the **Precise** audio-comparison path of the Windows program Similarity. Do not confuse Precise with the older Content method. Do not claim that the entire algorithm has been recovered: the embedded GPU correlation kernel is understood much better than the native acoustic-fingerprint builder.

## 1. Project objective and guardrails

This repository studies an uploaded Windows executable named `Similarity.exe` and implements independent audio-similarity primitives.

The aim is to understand:

1. how the application prepares an audio file for Precise comparison;
2. what feature/fingerprint data is produced;
3. how two prepared fingerprints are aligned and correlated;
4. how low-level correlation values become the final Precise score;
5. how CPU and OpenCL work are divided.

**Important:** the repository is not the original program's source code. The executable contains GAR Software copyright notices and embedded vendor OpenCL C source. Do not paste the original kernel or decompiled proprietary implementation into this repository. Write independent code from the mathematics and behavior established by analysis.

When describing a finding, label it as one of:

- **[BINARY-OBSERVED]** directly visible in the uploaded executable (PE structure, string, or embedded kernel operation);
- **[OFFICIAL-DOC]** stated in Similarity's public help/API;
- **[INFERENCE]** a reasonable interpretation of observed code, not yet confirmed by host/native call analysis;
- **[UNKNOWN]** not established yet.

Do not turn an inference into a fact just because it sounds plausible.

## 2. What Precise means in the original application

**[OFFICIAL-DOC]** Similarity exposes separate audio comparison methods named Tags, Content, and Precise. They can be enabled independently and have separate thresholds. The general help says the result window includes a pair when at least one enabled comparison method reaches its threshold (OR behavior).

- **Tags** compares metadata such as album, artist, song title, and filename.
- **Content** builds an acoustic fingerprint from audio content.
- **Precise** also builds an acoustic fingerprint, but the vendor describes it as using newer and more accurate fingerprint-building technology than Content.
- Both Content and Precise require an available decoder and a track longer than one minute.
- Precise is a Premium feature.

Public source: https://www.similarityapp.com/help/options-general

**[OFFICIAL-DOC]** OpenCL acceleration is explicitly for the Precise method. The selected OpenCL device works as an additional compute device alongside the CPU. The vendor's benchmark compares the OpenCL device with one CPU core and warns against enabling OpenCL when transfer overhead makes it slower. The OpenCL settings expose a device, work-group size, and benchmark.

Public source: https://www.similarityapp.com/help/options-opencl

### Useful official scripting API for black-box tests

The official scripting API exposes the methods needed to use the original application as a reference oracle:

- `audio.prepare(item, ['precise'])` prepares the Precise method for one file.
- `audio.calculate(file1, file2, 'precise')` calculates the pair score for Precise.
- `settings.audio.precise` exposes the configured Precise threshold.
- Pair/result objects expose a separate `precise` score field.

Example from the documented API shape:

~~~javascript
var score = audio.calculate(
    'C:\\Audio\\reference.flac',
    'C:\\Audio\\reencoded.mp3',
    'precise'
);
log(JSON.stringify(score));
~~~

Public source: https://www.similarityapp.com/scripting

Use the original application only where the user has legitimate access to it. Keep the input files and application build/version fixed in each experiment. The API documentation does not establish the numeric score range by itself; measure it rather than assuming it is always 0–1.

## 3. Uploaded executable: facts established so far

**[BINARY-OBSERVED]**

- File format: Windows PE32+, x86-64 GUI executable.
- PE CLR/.NET runtime directory is empty: this is not a managed .NET assembly.
- PE sections include `IPPCODE` and `IPPDATA`, consistent with bundled Intel IPP material.
- The binary contains the embedded PDB path `C:\\Projects\\Similarity\\Similarity.Win\\Release64\\Similarity.pdb`. That PDB file was not supplied with the executable; the path alone does not provide source or symbols.
- The binary contains `OpenCL.dll`, OpenCL runtime function names, device/context/program/kernel setup strings, and C++-style class/function names.
- The binary contains an embedded OpenCL C source block. It is headed “Similarity OpenCL Kernel” and carries a GAR Software copyright notice.
- The binary's PE timestamp is 2021-11-17. Do not treat that timestamp as a definitive product version.

The executable's embedded function names are useful navigation landmarks, but they do not mean the full native function bodies can be recovered from strings alone.

## 4. Precise-related native names found in the executable

These names were found in the binary's embedded strings/type information. Their existence is **[BINARY-OBSERVED]**; their full native implementation has not yet been reconstructed.

### Main comparer

- `CAudioComparer::PrepareFile`
- `CAudioComparer::InnerPrepareFile`
- `CAudioComparer::CalculateFFTDeflection`
- `CAudioComparer::CalculateSkeleton`
- `CAudioComparer::CalculateCorrelogram`
- `CAudioComparer::CalculatePrecise`
- `CAudioComparer::CompareFile`
- `CAudioComparer::ProcessCL`
- `CAudioComparer::BlockCL`
- `CAudioComparer::Check`
- `CAudioComparer::CheckPrecalculate`
- `CAudioComparer::GetCache`
- `CAudioComparer::PrepareCache`
- `CAudioComparer::SerializeCache`
- `CAudioComparer::DeserializeCache`
- `CAudioComparer::Compress`
- `CAudioComparer::Decompress`

### Shared math / sound preparation

- `CFFT::Init`
- `CFFT::Forward`
- `CFFT::Magnitude`
- `Similarity::LoadSound`
- `Similarity::PrecisePrecalculate`
- `Similarity::PreciseBuild`
- `Similarity::BuildBarks`
- `Similarity::CalculateMeanVar`
- `Similarity::CrossCorrelation`
- `Similarity::CorrelatePearson`

### Indexer and cache

- `CAudioIndexer::PrepareSound`
- `CAudioIndexer::BuildBarks`
- `CAudioIndexer::Precalculate`
- `CAudioIndexer::CrossCorrelation`
- `CAudioIndexer::CalculateMeanVar`
- `CAudioAnalyzer::SerializeCache`
- `CAudioAnalyzer::DeserializeCache`
- `CAudioAnalyzer::GetCache`
- `CAudioAnalyzer::PrepareCache`

**Correction (2026-12-12):** BuildBarks' twelve frequency edges, 2048-bin partition, four-frame rolling sums, four-frame-lag Pearson sequence, and descriptor-to-band mapping are recovered and independently implemented. LoadSound's twelve-row table and callbacks establish float32 mono output, source signed-int8/signed-int16/float32 formats, 1/2/6/8-channel layouts, mono/stereo/5.1/7.1 mixing, integer/fractional rate conversion, and half-second activity-start selection. The PreciseBuild target rate is 22050 samples/s. `CalculateFFTDeflection` is also reconstructed as a separate 4096/4096 non-overlapping FFT path with a global weighted spectrum, eleven temporal segment spectra, and ten adjacent-segment Pearson values. Remaining input gaps are codec-specific decoder selection and exact EOF/chunk-boundary behavior; native FFT/IPP low-bit and end-to-end score parity remain open. See [native-loadsound.md](native-loadsound.md) and [native-precise-callgraph.md](native-precise-callgraph.md).

## 5. The strongest recovered part: embedded OpenCL correlation kernel

The audio correlation portion of the embedded OpenCL source has the following named routines:

- `FFT_DIF2`
- `FFT_DIT2`
- `CrossCorrelate`
- `MathCorrect`
- `Correlate`
- `Results`

The file's embedded GPU code is the best understood part of the Precise path so far.

### 5.1 FFT settings and layout

**[BINARY-OBSERVED]**

- `FFT_LEN = 512`
- `FFT_POWER = 9`, so (512 = 2^9)
- Real and imaginary arrays are held in OpenCL local memory.
- The code uses OpenCL vector `float4` loads/stores to perform groups of four arithmetic values.
- Forward transformation uses radix-2 DIF (decimation in frequency).
- Inverse transformation uses radix-2 DIT (decimation in time).
- The inverse output is scaled by `1 / 512`.

The DIF-forward / DIT-inverse pairing is significant: the forward DIF output is in bit-reversed frequency order, which is compatible with the inverse DIT input ordering. Do not silently replace one transform with another unless the corresponding bit-reversal permutation is handled.

### 5.2 Cross-correlation via convolution

**[BINARY-OBSERVED]**

The filter is reversed before the FFT:

~~~text
filterRe[i] = filter[filterLen - i - 1]
~~~

Convolving a signal with a reversed filter produces the sliding dot products needed for cross-correlation.

For filter length (M):

~~~text
stepLen = 512 - M + 1
~~~

The original routine:

1. copies/reverses the filter into a 512-element local buffer and zero-fills the rest;
2. transforms the filter once for that work-group;
3. loads a signal chunk containing at most `stepLen` values and zero-fills the remaining FFT input;
4. applies the forward FFT to the signal chunk;
5. multiplies the complex spectra;
6. applies the inverse FFT and scales by 1/512;
7. adds the previous block's (M-1)-sample convolution tail to the new block's prefix;
8. saves the new tail in `overBuf`;
9. writes only valid cross-correlation positions.

This is an overlap-add/block-convolution design. The chunk advance is `512 - M + 1`; the tail length is `M - 1`.

For a signal (x), filter (y), and valid start offset (k), the unnormalized correlation is:

~~~text
dot[k] = sum(i=0..M-1) x[k+i] * y[i]
~~~

### 5.3 Pearson-style normalization

The embedded `MathCorrect` routine performs this operation for each valid offset:

~~~text
result[k] =
    (dot[k] / M - dataMean[k] * filterMean)
    * dataVar[k]
    * filterVar
~~~

**[BINARY-OBSERVED]** The exact multiplication and operand arrangement above are visible in the kernel.

**[INFERENCE]** The method name `CorrelatePearson` and the expression strongly indicate Pearson-normalized cross-correlation. For the expression to equal Pearson correlation, `dataVar` and `filterVar` must be inverse-standard-deviation factors or equivalent normalization multipliers. The producing CPU code has not yet been inspected, so do not claim their exact stored representation as proven.

Important: `MathCorrect` itself does not visibly guard against zero variance. Any zero/near-zero variance handling must be checked in the CPU-side preparatory routines or elsewhere in the call path.

### 5.4 Pair direction and variable usable lengths

The `Correlate` kernel receives:

- data and filter buffers;
- `blocks`, `dataLen`, and `filterLen`;
- `useDatas` and `useFilter`;
- data/filter means and normalization arrays;
- the result buffer.

The work-group IDs are split into two halves. In the second half, the kernel swaps the roles of data and filter and swaps the associated mean/normalization arrays.

**[INFERENCE — high confidence]** This strongly suggests that pair matching is performed in both directions, not just one-way template matching. Confirm this from the CPU host dispatch before implementing final aggregation.

The kernel computes:

~~~text
diffLen = dataLen - filterLen + 1
from = (activeLength - filterLen) / 2
~~~

The `from` offset is used to select the relevant mean/normalization region. This appears to center-align a shorter usable sequence with a longer prepared sequence, but the semantic meaning of `useDatas`, `useFilter`, and `blocks` must be traced through the host code before this interpretation becomes final.

If the active length is smaller than the allocated `dataLen`, the kernel clears the unused tail of the output after correlation.

### 5.5 The two aggregate values produced by Results

The `Results` kernel clamps every correlation value to [0, 1] before aggregation:

~~~text
v = clamp(correlation, 0, 1)
~~~

For each one of the `blocks`:

- it finds the maximum score over all positions and adds that maximum to `sum`;
- it also accumulates each position's clamped score in `locData[position]`.

At the end it writes a `float2`:

~~~text
result.x = sum(per_block_maximum) / blocks
result.y = max_position(sum_over_blocks(score_at_position)) / blocks
~~~

Equivalent mathematical form:

~~~text
A = (1 / B) * sum(b=1..B) max_k clamp(C[b,k], 0, 1)
S = max_k (1 / B) * sum(b=1..B) clamp(C[b,k], 0, 1)
~~~

where (B) is `blocks`, (C[b,k]) is the normalized correlation for block (b) at offset (k).

Interpretation:

- **A**: average of the best correlation found independently in each block. Each block can choose a different best offset.
- **S**: best average correlation when all blocks are evaluated at the same offset.

These are exactly the two values created by the visible GPU reduction. **Do not yet call either one the final Similarity Precise percentage.** The CPU-side `CalculatePrecise` path may combine them, compare both directions, weight features, or apply additional rules.

### 5.6 Important distinction: image Precalculate kernels

The same embedded OpenCL source area later contains two `Precalculate` kernels:

- one reads `image2d_t`;
- one reads packed `uchar4` pixels.

These are image/pixel preprocessing kernels, not proof of the audio fingerprint extraction path. Do not confuse the OpenCL image kernels with the CPU native methods named `Similarity::PrecisePrecalculate` or `Similarity::BuildBarks`.

## 5A. Latest native-disassembly findings (2026-12-10)

Read native-precise-callgraph.md, native-precise-aggregation.md, native-correlatepearson-math.md, native-cross-product-helper.md, native-dft-cross-correlation.md, native-slot-candidate-math.md, native-slot-statistics.md, and native-bark-bands.md before continuing.

Confirmed findings:

- CalculateSkeleton returns exactly 100 fixed-width bucket values, capped at 661,500 input floats. Its recovered formula divides the sum and sum of squares by 2*n before the variance-like subtraction; it is not textbook population standard deviation.
- BuildBarks has twelve frequency-band upper edges: 200, 400, 630, 920, 1270, 1720, 2320, 3150, 4400, 6400, 9500, and 11025 Hz. The twelve Precise descriptors map one-to-one to these bands in ascending order.
- PreciseBuild calls CFFT::Init/Forward with N=4096, advances input by 2048 floats, obtains 2049 magnitudes, drops DC, and then processes twelve descriptors.
- CorrelatePearson calculates N-M+1 Pearson candidates, replaces non-finite results with zero, and clamps to [-1,1].
- The 12-slot path uses M=300 rolling means/inverse standard deviations and creates positive Pearson candidates clamped to [0,1].
- The 23-part and bidirectional 12-slot add/max reducers are implemented in precise_aggregation.py.
- CPU cross-product target 0x14000dae0 has direct AVX-512 (16 adjacent candidates in parallel) and full/tiled DFT strategies. Its spectral product is A*conjugate(B), i.e. frequency-domain cross-correlation.
- Automatic mode 0 uses candidate_count=N-M+1 and metric=floor(min(N,M)*candidate_count/max(N,M)); metric<=383 selects direct AVX-512, otherwise DFT.
- For DFT, max(N,M)<3*min(N,M) selects full mode 2 with T=nextPowerOfTwo(N+M-1). A ratio >=3 selects tiled mode 3 with T=nextPowerOfTwo(2*min(N,M)).
- Transform setup selector 1 writes 1/T to +0x168; selector 2 writes 1/T to +0x170; selector 4 writes 1/sqrt(T) to both; selector 8 bypasses these writes. Both native correlation DFT callsites pass selector 2. The exact backend interpretation of the two plan fields is not fully traced.
- The repository now provides a 512-point block FFT, a full zero-padded DFT, a tiled overlap-save DFT, plan_native_target5_cross_correlation(), adaptive_cross_correlation_sums(), and correlate_pearson_candidates_auto(). The CPU planner follows the observed route policy, but its implementations do not reproduce native buffer layouts or the exact tiled schedule.

Still unresolved:

- Native DFT backend identity and exact interpretation of plan fields.
- Exact native tiled chunk advance, padding, overlap and tail handling.
- Exact upstream candidate transform in the twelve-slot path and the semantic mapping of twelve descriptors.
- Codec-specific decoder selection, exact fractional-resampler EOF/chunk-boundary parity, vendor FFT/IPP numerical parity, and end-to-end Precise score parity. Source PCM conversion, mono downmix coefficients, both rate-conversion callback structures, and LoadSound activity-start selection are recovered.
- Actual OpenCL device execution and performance.

Do not infer that the native FFT backend is a named third-party library. The twelve BuildBarks descriptor slots are confirmed to map to the twelve bands in ascending frequency order.



## 6. Current independent repository implementation

- `src/similarity/audio_correlation.py`: direct CPU Pearson correlation baseline.
- `src/similarity/fft_correlation.py`: independent 512-point block FFT correlation on CPU; SciPy is optional, NumPy is the fallback.
- `src/similarity/opencl_audio.py`: direct-parallel OpenCL correlation baseline.
- `src/similarity/opencl_fft_audio.py`: independent OpenCL 512-point FFT path.
- `src/similarity/precise_aggregation.py`: independently implemented 23-part and bidirectional 12-slot aggregation after candidate arrays are available.
- `src/similarity/precise_window_stats.py`: rolling mean-like and inverse-standard-deviation-like arrays from the recovered 0x1408f06e0 operation sequence. The window length M is an explicit argument.
- `src/similarity/precise_slot_candidates.py`: independently implemented float32 per-slot candidate operation order with neutral center/scale operand names.
- `src/similarity/kernels/fft_correlation.cl`: independent OpenCL C kernels.
- `tests/test_audio_correlation.py` and `tests/test_fft_correlation.py`: deterministic mathematical tests.
- `docs/reverse-engineering-notes.md`: condensed reverse-engineering notes.

The CPU FFT dot products were independently compared with `numpy.correlate` for template lengths 1, 2, 31, 127, 256, 510, and 512; the observed errors were close to floating-point roundoff in that test environment.

### 6.1 FFT ordering bug to watch

The independent OpenCL implementation uses DIT for both forward and inverse transforms. DIT expects bit-reversed input. The forward kernels load input samples in bit-reversed order. After spectral multiplication, the inverse path must also bit-reverse the frequency-domain array before running inverse DIT.

A previous draft omitted this second permutation. The current kernel must contain `bit_reverse_permute_512(...)` on the inverse path. Keep a regression test or equivalent GPU-vs-CPU check so this cannot silently regress.

The original embedded implementation instead uses DIF forward and DIT inverse, so its frequency ordering does not require this extra intermediate permutation.

### 6.2 Current GPU validation boundary

- The corrected FFT helper/kernel structure passed a Clang OpenCL C 1.2 syntax check. The exact committed source still requires compilation by the target device's OpenCL driver, and the GPU path has not been executed on hardware.
- Actual execution on an OpenCL GPU has **not** been verified in the current environment because PyOpenCL/OpenCL device access was unavailable.
- CPU preparation of sliding sums/variances and host-to-device transfers are included in the independent GPU benchmark.
- The current GPU implementation is a correlation primitive, not an end-to-end Precise fingerprint implementation.

Never report GPU runtime, speedup, or numerical error on real hardware until it has been run on the user's OpenCL device.

## 7. Current unresolved items (updated 2026-12-13)

This is the live unresolved list. The detailed findings in sections 5B onward supersede older statements above where they show that an implementation or recovery step has since been completed.

1. **Decoder companion and codec selection.** The main executable's client-side named-pipe and shared-memory protocol is mapped. The companion process is not present in the supplied artifact or repository. Codec-module selection, extension matching, backend priority, failed-open fallback, and the producer meaning of the 12-byte Open response remain unresolved. The expected companion for the supplied `Similarity.exe` is `Similarity_log.exe`. See [native-loadsound.md](native-loadsound.md) and section 5W.
2. **Original-application feature parity.** The reference code now connects decoded PCM through LoadSound conversion to the Content and Precise feature builders. Controlled comparisons against the original app are still needed for the generated feature vectors/bytes and final scores. This is a validation gap, not a reason to rebuild the already implemented reference pipeline.
3. **Native numerical parity.** Independent NumPy/Python implementations do not establish bit-identical results to the vendor's IPP/AVX reductions, FFT and conversion paths. Measure and document differences against controlled oracle output before changing formulas to chase low-bit differences.
4. **Precise layout semantics.** The +0x28 23-part path and +0x20 bidirectional 12-slot path are independently implemented. The exact acoustic interpretation of the +0x28 helper's scalar A/23 candidate values and semantic labels for the twelve +0x20 slots remain incompletely established.
5. **Native host/GPU details.** Confirm the host-side interpretation of `blocks`, `dataLen`, `filterLen`, `useDatas`, and `useFilter` where a future implementation depends on it. The independent OpenCL kernel has not been executed on the user's actual device/driver.
6. **Cache compatibility.** Exact cache serialization schema/versioning and persisted intermediate representations remain open if cache compatibility is within scope.
7. **Tags metadata labels.** The byte-level GetInfo-to-slot copying is mapped. Title/Artist/Album is a high-confidence interpretation supported by helper-name registrations, but the companion response producer has not proven the mapping. Keep the public `TagTextFields` field labels neutral until confirmed.

## 8. Recommended next work order (updated 2026-12-13)

Do not restart CPU feature-builder work that is already independently implemented. Continue in this order:

1. **Obtain the matching companion.** Request/inspect `Similarity_log.exe` from the same 2.5.1.2415 installation as the supplied main executable. Preserve its hash, size and version metadata; include companion codec modules from that directory when available.
2. **Trace the companion producer.** Map extension-to-decoder selection, codec module loading, backend priority, failed-open fallback, the Open response block, and the GetInfo text-buffer producer. Keep each conclusion labelled by evidence confidence.
3. **Use controlled black-box tests.** Through the official scripting API, compare the original application against the existing PCM-to-Content and PCM-to-Precise APIs. Change one factor at a time: codec, gain, silence, offset, channel layout, sample rate and duration. Record application version, decoder details, decoded PCM properties, feature bytes where available, and the separate Tags/Content/Precise scores.
4. **Close feature-level parity gaps.** Validate BuildBarks descriptors, PrecisePrecalculate arrays, CalculateCorrelogram bytes, CalculateFFTDeflection, Skeleton and final comparison results. Add regression fixtures/tests only for observations with reproducible expected values.
5. **Validate GPU separately.** Run the independent OpenCL implementation on actual user hardware and compare it to the CPU reference for identical prepared feature vectors. Include data preparation, transfer, allocation, launch, and readback in timing.
6. **Document cache behavior only if required.** Do not expand scope into cache compatibility without a concrete need or the relevant native call path.

If `Similarity_log.exe` is unavailable, proceed with oracle/API validation and independent numerical tests. Do not invent codec selection rules from the client-side named-pipe protocol.

## 9. Completion criteria for calling Precise “reconstructed”

Do not mark the task complete until all of the following are supported:

- the file-to-feature path is documented and implemented, including codec selection or an explicitly stated decoded-PCM boundary;
- the relevant feature array layouts and default window dimensions match observed behavior;
- CPU correlation and the independent OpenCL implementation have parity tests on prepared vectors;
- both Results aggregates and the final file-pair score match the original application over a varied controlled test set;
- codec, gain, silence, offset, channel, sample-rate and duration behavior is characterized;
- GPU execution is tested on an actual supported device if GPU support is claimed;
- all remaining differences and unknowns are listed with evidence/confidence labels.

**Current status:** the repository contains independent reference implementations for the decoded-PCM Content and Precise preparation/comparison paths, plus a separate Tags path. The supplied executable verifies the main client version but does not supply the decoder companion. The highest-value next step is to inspect the matching `Similarity_log.exe` or obtain controlled original-application captures. End-to-end parity and actual GPU execution remain unverified.



## 5B. Corrected candidate bounds and rolling-statistics producer (2026-12-10)

**Correction:** CorrelatePearson passes -1.0 and +1.0 into its final clamp. Its actual candidate range is [-1,1], not [-1,1.25]. The 12-slot candidate helper applies lower bound 0 and upper bound 1.0 from 0x140d7b75c, so its range is [0,1]. The neighboring 0x140d7b760 constant is 1.25 but is not used by either of these clamp callsites.

Additional disassembly of 0x1408f06e0, called by PrecisePrecalculate once per descriptor, shows rolling raw and squared sums, both divided by a common window length M. It then calculates mean-square minus mean-squared, floors at 1e-6, takes square root, and calculates 1.0/std. This produces arrays strongly consistent with rolling window means and inverse standard deviations.

`src/similarity/precise_window_stats.py` independently implements that sequence. The caller has now been traced: the normalization divisor is M=300, read from global `0x140dd8028`.


## 5C. Recovered 12-slot per-offset Pearson candidate stage (2026-12-10)

The 12-slot operand producers are now traced far enough to identify the full per-offset formula:

- M is 300 in this executable, read from global 0x140dd8028.
- For each descriptor, the search-side rolling statistics helper 0x1408f06e0 returns mean_x[k] and inverse_std_x[k] for every valid search window.
- The reference-side window starts at floor((reference_length-M)/2). The scalar mean_y and inverse_std_y are selected from the reference rolling-statistics arrays at that centered index.
- Raw dot[k] values come from 0x140001a40.
- candidate[k] = clamp((dot[k]/M - mean_x[k]*mean_y) * inverse_std_x[k] * inverse_std_y, 0, 1).
- This is Pearson correlation with negative values discarded. This 12-slot clamp [0,1] is distinct from the 23-part CPU CorrelatePearson clamp [-1,1].
- The reverse direction swaps search/reference roles and is evaluated separately. Its candidate count can differ from the forward count; the two candidate vectors are reduced independently to scalar metrics before the bidirectional score formula.
- src/similarity/precise_slot_candidates.py exposes native_slot_pearson_candidates(search_features, reference_features, window_length=300, dot_products=None). The optional dot_products argument accepts raw CPU/OpenCL FFT results.

The twelve descriptor slots are confirmed to map one-to-one to the twelve BuildBarks bands in ascending frequency order. See `docs/native-bark-bands.md`.

## 5D. Confirmed BuildBarks band statistics (2026-12-10)

The selected native implementation behind 0x140001e30 computes each band's arithmetic mean and sample standard deviation:

~~~text
mean = sum(x) / n
sample_std = sqrt(max((n*sum(x*x)-sum(x)^2)/(n*(n-1)), 0))
~~~

The caller 0x1408f3130 transforms sample_std into inverse population standard deviation when sample_std > 1e-6:

~~~text
scale = sqrt(n/(n-1)) / sample_std
~~~

For values at or below 1e-6, it leaves the sample_std value unchanged. The independent `buildbarks_band_statistics()` implementation and tests preserve this edge behavior. The exact IPP symbol remains unidentified, but the statistical output contract is now established.

The temporal BuildBarks producer and PreciseBuild byte finalization are now implemented. LoadSound's source PCM formats, mono/stereo/5.1/7.1 downmix coefficients, float32 mono output, integer/fractional resampling callbacks, and the half-second activity-start scan are recovered. Codec-specific decoder selection, exact EOF/chunk-boundary parity, and vendor FFT/IPP numerical parity remain open.

## 5D. Prepared-feature comparison integration (2026-12-12)

The repository now connects the recovered candidate generators and aggregation
stages through `src/similarity/precise_prepared_comparison.py`.

### 23-part prepared-vector path

`compare_prepared_23_part_features(first, second)` selects the longer input as
data, the shorter as template, divides both lengths by 23 with integer floor
division, and calls the recovered Pearson candidate implementation for each
corresponding contiguous partition. It then invokes
`precise_23_part_score()`. The returned object exposes the candidate matrix,
partition lengths, ignored tail lengths, and whether the input arguments were
reordered.

### Bidirectional 12-slot prepared-feature path

`compare_prepared_12_slot_features(first_slots, second_slots)` accepts either
a 12-row NumPy matrix or twelve ordered one-dimensional feature vectors for
each side. It builds the forward and reverse per-slot positive-Pearson
candidate matrices using the recovered centered reference window and rolling
statistics, then calls `precise_12_slot_bidirectional_score()`. The native
window length defaults to 300.

The APIs are exported from the package root. Tests were added in
`tests/test_precise_prepared_comparison.py`; they cover aligned 23-part
matches, ignored partition tails, longer/shorter argument ordering, identical
12-slot descriptors, both accepted input forms, and invalid inputs.

**Validation boundary:** these APIs consume already-prepared feature data.
They do not decode PCM or implement the upstream spectrum/descriptor builder.
The two native data layouts remain distinct; their relationship is not
identified. The descriptor-to-BuildBarks-band mapping is now confirmed: both loops walk the twelve descriptors in band order.
The added pytest module has not yet been run as part of the full repository
test suite in a project checkout, and no GitHub Actions status was reported
for the integration commits.

The LoadSound conversion table, channel-mixing coefficients, both rate-conversion callbacks, and activity-start scan are analyzed in [native-loadsound.md](native-loadsound.md). The separate `CalculateFFTDeflection` producer is also now implemented; the next work is validation of its outputs and further tracing of decoder-worker selection and EOF/chunk-boundary behavior.


## 5E. CalculateCorrelogram output finalizer and byte representation (2026-12-12)

Direct disassembly of `0x140905cc0`, its dispatch wrappers, and their concrete
IPPCODE targets resolved the previously unknown +0x28 finalization stage.

- The 23 rows are the 23 frequency-band-major adjacent-frame Pearson tracks
  created by `CalculateCorrelogram`.
- For each row, dispatch wrapper `0x140001d10` computes the minimum and
  maximum.
- When `max-min > 1e-6`, wrapper `0x140001d40` applies
  `(x-min) * (1.0/(max-min))`. The scalar constant is exactly 1.0.
- Wrapper `0x140001d70` then converts the entire vector to unsigned bytes.
  The caller supplies fifth argument -8. Helper `0x140a131f0` maps this to
  multiplier 256 (`2^8`). The conversion multiplies by 256, upper-clamps
  to 255, uses `cvtps2dq`, and unsigned-saturating packs to bytes.
- Later helper `0x140905fd0` calls `0x140001ce0` to widen the bytes back to
  float32. The dispatched IPPCODE implementations use unsigned-byte
  zero-extension followed by integer-to-float conversion. Consequently the
  Pearson comparator operates on integer-valued float samples in [0,255].

The independent modules `src/similarity/fft_magnitude.py` and
`src/similarity/correlogram_bands.py` now connect complex 2048-point CFFT
outputs to the +0x28 comparison score through `prepare_correlogram_feature_vector_from_fft()`
and `compare_correlogram_fft_frames()`. The raw complex FFT output is still
supplied by the caller; PCM decoding, native window generation, and the
forward FFT itself are not part of this adapter.

The byte conversion uses `cvtps2dq`, which follows the process MXCSR rounding
mode. The Python reference uses round-to-nearest-even, matching the usual
default mode. A process that changes MXCSR rounding controls can differ at
half-integer quantization boundaries.

Important naming correction: the embedded string `Similarity::CrossCorrelation`
is referenced by `0x1408effd0`, the separate 12-slot candidate routine. Do
not assign that method label to the unnamed scalar Pearson helper at
`0x1408fbae0`, which is called from CalculateCorrelogram.


## 5F. CFFT method identification and magnitude stage (2026-12-12)

**Correction:** the earlier description of `0x1408ef730`,
`0x1408efc10`, and `0x1408efe50` as cache setup/lookup/retrieval was
incorrect. Their embedded diagnostic strings identify these routines as:

- `0x1408ef730`: `CFFT::Init`
- `0x1408efc10`: `CFFT::Forward`
- `0x1408efe50`: `CFFT::Magnitude`

### CFFT::Init

The initializer requires a power-of-two transform length and stores it at
context offset `+0x38`. It allocates a float window array at `+0x40`,
fills it with 1.0, and passes it through a dispatched window-generation
routine. It then creates FFT plan/workspace metadata and the transform
descriptor. The window function is now recovered as the symmetric Hann
window; exact bitwise parity with the native recurrence is not claimed.

### CFFT::Forward

The forward routine verifies the requested size against context `+0x38`.
It multiplies the input samples elementwise by the window at `+0x40`, writes
the result to the real workspace at `+0x58`, then dispatches the forward
real-to-complex transform. This confirms that the input is windowed before
the FFT.

### CFFT::Magnitude

The magnitude routine calculates `N/2+1` output values from the complex FFT
workspace at context `+0x70`. The native IPPCODE target loads interleaved
real and imaginary float values and computes:

```text
magnitude[k] = sqrt(real[k]*real[k] + imag[k]*imag[k])
```

Its optimized path uses reciprocal-square-root refinement for normal values
and a square-root fallback for very small values. The independent
`src/similarity/fft_magnitude.py` implementation reproduces the mathematical
magnitude formula in float32, but is not claimed to be bit-identical.

### Two native call sites

- `CalculateCorrelogram`: `N=2048`, input frame length 2048 floats, hop
  1024 floats, magnitude output 1025 floats. It appends bins 1..1024, dropping
  DC, to build its 1024-bin spectral-magnitude frames.
- `PreciseBuild`: `N=4096`, input frame length 4096 floats, hop 2048
  floats, magnitude output 2049 floats. It appends bins 1..2048, dropping
  DC, before calling BuildBarks.

The 2048-point path is now integrated with the 23-band pipeline through
`prepare_correlogram_feature_vector_from_fft()` and
`compare_correlogram_fft_frames()`. The 4096-point magnitude conversion is connected to the rolling BuildBarks producer, twelve byte-finalized descriptors, and the bidirectional +0x20 comparison path through `compare_buildbarks_sample_streams()`.

The LoadSound input conversion is now recovered: source signed-int8,
signed-int16, or float32 samples in 1/2/6/8-channel layouts are converted to
float32 mono. The PreciseBuild branch requests 22050 samples/s; its converter
uses exact-integer group averaging or the recovered fractional-phase
weighted-average callback. The half-second activity-start scan is also
recovered. Decoder selection and precise EOF/chunk-boundary parity remain
open; see [native-loadsound.md](native-loadsound.md). The native window
coefficient equation is the symmetric Hann window, though exact coefficient
rounding and FFT backend parity are not guaranteed by the independent reference.


## 5G. Native CFFT window function and decoded-sample reference path (2026-12-12)

Further disassembly of CFFT::Init and its dispatched IPPCODE window producer
resolved the window equation.

- CFFT::Init sets theta=2*pi/(N-1) and 2*theta, obtains their cosine values,
  and passes scaled coefficients into IPPCODE helper 0x140a33940.
- The helper uses a paired Chebyshev recurrence to generate
  0.5 - 0.5*cos(k*theta), writes the coefficients symmetrically from both
  ends, and handles N=3 by explicitly setting both endpoints to zero while
  leaving the initialized center value at 1.
- Therefore the native CFFT window is the symmetric Hann window:
  w[n]=0.5*(1-cos(2*pi*n/(N-1))).
- CFFT::Forward multiplies the incoming float samples by these float window
  coefficients before the real-to-complex forward FFT.

The repository now implements this reference in
`src/similarity/fft_magnitude.py`:

- `native_symmetric_hann_window(N)`
- `apply_native_cfft_window(frames)`
- `frame_audio_for_cfft(samples, fft_length, hop_length)`
- `cfft_magnitude_frames_from_samples(...)`
- 2048/1024 convenience: `correlogram_magnitude_frames_from_samples()`
- 4096/2048 convenience: `precise_build_magnitude_frames_from_samples()`

The 23-band path can now start from an already-decoded one-dimensional float
sample stream (the reference adapter assumes one channel) through
`prepare_correlogram_feature_vector_from_samples()` and
`compare_correlogram_sample_streams()`. This reference uses NumPy rfft.
It does not implement audio file decoding, channel conversion, the native
resampler, amplitude scaling, or LoadSound's amplitude-dependent trim policy. It is not bit-identical to the vendor FFT:
the native window coefficients are generated through a double-precision
paired recurrence before float conversion, while the reference evaluates the
cosine equation directly; the FFT backends may also differ numerically.

For the 4096-point path, Hann framing, magnitude extraction, the complete mathematical BuildBarks temporal descriptor producer, per-slot byte finalization, and the +0x20 bidirectional comparison path are implemented. LoadSound's float32-mono target, source sample formats, channel layouts, mixing coefficients, integer/fractional resampler callbacks, and activity-start scan are recovered. Remaining input-side work is codec-specific decoder selection and exact reader EOF/chunk-boundary behavior, plus oracle parity.


## 5H. BuildBarks descriptor-to-band mapping (2026-12-12)

The twelve BuildBarks output descriptors are now confirmed to map one-to-one
to the twelve BuildBarks frequency intervals in ascending order.

Evidence in `Similarity::BuildBarks` (`0x1408f2740`):

- The band loop initializes a counter of 12.
- It iterates the 12 increasing frequency edges and calculates each current
  band width from the previous and next bin boundaries.
- The output descriptor pointer advances by 0x18 bytes once per band
  iteration, and one centered/scaled scalar is appended to that descriptor.
- The 12 descriptors are subsequently finalized by `PreciseBuild` in the
  same order using the min/max and uint8 conversion helpers.

Thus descriptor slot 0 corresponds to 0–200 Hz, slot 1 to 200–400 Hz, and
so on through slot 11 to 9500–11025 Hz. This is an actual pointer/loop-order
mapping for this executable, not an assumption based only on the shared count.

The full mathematical temporal BuildBarks feature construction is now implemented in `buildbarks_temporal_features()`, followed by `finalize_buildbarks_descriptors()` and the +0x20 comparison adapter. The remaining limitations are numeric parity with the native IPP/FFT implementations and upstream audio decoding.


## 5I. Full BuildBarks temporal descriptor producer (2026-12-12)

The ring-buffer and temporal correlation logic in
`Similarity::BuildBarks` (`0x1408f2740–0x1408f2cfa`) has been resolved.

- BuildBarks requires at least `0x4000` = 16,384 floats, which is eight
  2048-bin magnitude frames.
- It initializes a 5 x 2048 float32 ring buffer.
- Slot 0 is the sum of the first four magnitude frames.
- Slots 1, 2, and 3 are created with successive rolling updates:
  `R[s] = R[s-1] - X[s-1] + X[s+3]`.
- For each subsequent incoming frame `X[t]`, the current ring slot is
  updated with `R[current] = R[previous] - X[t-4] + X[t]`. The slot is
  advanced modulo five. The reference slot selected at the same time is
  exactly four frame positions earlier.
- This yields a comparison between `sum(X[k:k+4])` and
  `sum(X[k+4:k+8])` at each time step.
- For each of the twelve BuildBarks bands, the code computes the cross-product
  across that band's bins, divides by the band bin count, subtracts the
  product of the two means, and multiplies by both inverse-population-
  standard-deviation scales. This is Pearson correlation across frequency
  bins for the two four-frame aggregate spectra.
- There is no correlation clamp at this BuildBarks stage. The twelve scalar
  results are appended to the twelve descriptors in ascending band order.
- With N input magnitude frames, each descriptor contains exactly N-7 values.

PreciseBuild then finalizes each descriptor independently: min/max, normalize
when range > 1e-6, multiply by 256, saturate to unsigned byte, and later widen
to float32 integer-valued samples for the +0x20 comparator.

The repository now implements this complete mathematical producer in
`src/similarity/buildbarks_bands.py`:

- `buildbarks_temporal_features()`: float32 five-slot rolling four-frame
  sums plus twelve bandwise lag-four Pearson time series.
- `finalize_buildbarks_descriptors()`: the per-slot min/max and byte stage.
- `prepare_buildbarks_feature_slots()`: build, quantize, and widen twelve
  descriptors.
- `prepare_buildbarks_feature_slots_from_samples()`: 4096-point Hann/FFT/
  magnitude reference followed by BuildBarks and byte finalization.
- `compare_buildbarks_spectrum_frames()` and
  `compare_buildbarks_sample_streams()`: connect the generated descriptor
  arrays to the recovered bidirectional +0x20 comparison stage.

The implementation mirrors float32 ring-buffer add/subtract order. The
native per-band statistic and dot-product kernels use CPU/IPP-dispatched
implementations, so low-bit float parity is not claimed. The independent
NumPy rFFT also remains a reference backend, not a bit-identical copy of the
vendor FFT implementation.


## 5J. Automated validation of the BuildBarks pipeline (2026-12-12)

A GitHub Actions workflow was added at
`.github/workflows/python-tests.yml`. It installs the project with the test
extra and runs the entire pytest suite on Python 3.10 and 3.12 for pushes and
pull requests.

The run triggered by commit
`f4bc4b0f491b8b45c6b47c223fbb7d72f4ab9130` completed successfully:

- Python 3.10: **128 passed**.
- Python 3.12: **128 passed**.

The run is available at:
https://github.com/LillyTools/Similarity/actions/runs/48949525710

The BuildBarks-specific tests now cover the 5-slot rolling four-frame ring,
four-frame lag, exact `N-7` output length, 12-band correlation, min/max and
uint8 finalization, float32 widening, the 4096-point decoded-sample adapter,
and an identical-input comparison through the complete +0x20 sample-stream
reference path.

This verifies Python test-suite behavior on these two interpreter versions.
It does not establish bit-identical parity with the original vendor FFT/IPP
implementation, decoded-file loader behavior, actual OpenCL execution, or
final score parity against Similarity.exe.


## 5K. LoadSound target-rate and PCM input contract (2026-12-12)

The LoadSound variants were traced through their setup, conversion table, and
streaming reader callbacks. See [native-loadsound.md](native-loadsound.md)
for the instruction-level evidence.

- Variant A (`0x1408f1c90`) passes `{3, 1, 22050}` to
  `0x1408b4a40`, is called at `0x1408ff12b`, and supplies the stream later
  passed to `PreciseBuild`.
- Variant B (`0x1408f2210`) passes `{3, 1, 16000}` and is called separately
  at `0x1408ff6a3`.
- The 12-row table maps source signed-int8, signed-int16, and float32 samples
  with 1/2/6/8 channels to target float32 mono.
- The source-channel callbacks implement the observed mono/stereo/5.1/7.1
  normalization and downmix weights.
- Exact integer-rate ratios use group averaging; fractional ratios use a
  phase-tracked weighted average between adjacent converted samples.
- The stream passed to PreciseBuild is float32 mono at 22050 samples/s.

**Still unknown:** the decoder backend selected for each file and exact
reader EOF/chunk-boundary behavior. Fractional resampler phase and
previous-sample initialization, the callback operation sequence, and the
activity-start selection rule have since been recovered in sections 5L and
5M. The independent sample-stream APIs remain array references; they do not
reproduce proprietary file decoding or the full reader's chunk scheduling.


## 5L. LoadSound PCM conversion and resampling callbacks (2026-12-12)

The source-to-target converter table at `0x140dd7ea0` contains twelve
0x20-byte rows, one for each combination of three source sample formats and
four source channel layouts. Each row has a callback for exact integer
sample-rate ratios and another for fractional ratios.

- Source formats: signed int8, signed int16, and float32.
- Source layouts: mono, stereo, 5.1 (six channels), and 7.1 (eight channels).
- Target format/layout codes are `3/1`: float32 mono.
- The PreciseBuild LoadSound branch requests 22050 samples/s.
- Mono and stereo are normalized by 1/128, 1/32768, or unchanged for float32;
  stereo then averages its two channels.
- 5.1 and 7.1 callbacks use the recovered per-channel weights, giving the
  fourth channel slot a lower coefficient than the other channels.
- Exact integer-ratio conversion accumulates a complete group of converted
  mono samples and emits the group mean.
- Fractional-rate conversion initializes phase to the float32
  source/target ratio and initializes previous sample to zero (the context
  qword at +0x20 is cleared before the phase field is assigned).
- While phase > 1, whole samples are accumulated. The boundary is
  `(1-phase)*previous + phase*current`; output divides the sum of complete
  samples and the boundary by `complete_count+1`.
- After output, phase advances by the rate ratio; the input/previous sample
  advances only when phase is at least 1.0.
- No explicit EOF flush was found; exact final tail behavior is still a
  medium-confidence inference.

The independent reference module is
`src/similarity/audio_input_conversion.py`:

- `convert_pcm_frames_to_mono_float32()` covers all twelve source
  format/channel combinations.
- `downsample_integer_rate_ratio()` implements exact-integer group averaging.
- `resample_fractional_rate_ratio()` implements the fractional callback over
  an in-memory mono stream.
- `loadsound_activity_start_offset()` returns the native activity-scan start
  offset for an already-converted mono stream.

The new `tests/test_audio_input_conversion.py` covers PCM scaling, all
channel layouts, integer and fractional resampling, activity-start detection,
fallback behavior, strict input widths, tail handling, decoder registry
metadata, and invalid inputs. The latest verified GitHub Actions run for the
conversion/registry code
https://github.com/LillyTools/Similarity/actions/runs/48953923242 completed
successfully: Python 3.10 **160 passed**, Python 3.12 **160 passed**.



## 5M. LoadSound activity-based start selection (2026-12-12)

The post-conversion scan in both LoadSound variants is recovered and
independently implemented in `loadsound_activity_start_offset()`.

For target rate R, the algorithm uses M=R/2 samples per half-second window.
It calculates global mean absolute amplitude, then advances two rolling
absolute-amplitude windows. The recent window starts at each candidate offset;
the preceding window is initially a growing prefix and later a full rolling
window.

For each candidate i=M+k:

```text
rise = (recent_window_abs_sum - preceding_window_abs_sum) / M
threshold = global_mean_abs * 0.3330000042915344
```

A candidate is retained only if its rise strictly exceeds both the threshold
and the prior best. The scan stops once the current candidate index is more
than 2*M samples past the retained best candidate. If selected, the returned
start offset is best_candidate_index-M.

If no rising candidate is found, the fallback chooses the first original
signed float sample strictly greater than
global_mean_abs*0.10000000149011612. The fallback does not apply abs(); this
asymmetry is directly visible in the native comparison instruction and is
preserved in the independent reference. A global mean absolute level below
1e-6 bypasses the scan.

Variant A uses R=22050 (M=11025, stop distance 22050); variant B uses R=16000
(M=8000, stop distance 16000). Both behaviors and the exact threshold
constants are detailed in [native-loadsound.md](native-loadsound.md).

The implementation has deterministic tests for a rising step, fallback,
negative-polarity fallback behavior, silence, empty input, and input
validation. These tests are included in the 158-pass Python 3.10/3.12 CI run.


## 5N. Decoder registry IDs and LoadDecoders defaults (2026-12-12)

Further disassembly established the one-based audio decoder registry IDs and
the twelve default records created by `CDecoderLink::LoadDecoders`.

The name switch at `0x1408bd000` subtracts one from the supplied ID before
looking up the display name. IDs 1 through 13 correspond to the audio
backends; IDs 14 and 15 are image decoder names (GDI Plus and Apple Image I/O)
and are not entries in the audio decoder list.

The native default registry builder at `0x1408bc740` adds twelve 0xd0-byte
records. Each record carries a decoder ID, an enabled flag, and an extension
string. The observed order is:

- ID 5 FLAC, enabled, extensions `fla flac`
- ID 8 Ogg Vorbis, enabled, `ogg oga`
- ID 6 Monkey Audio, enabled, `ape`
- ID 9 WavPack, enabled, `wv wvc`
- ID 7 Musepack, enabled, `mpc mpp mp+`
- ID 12 Opus, enabled, `opus`
- ID 13 TTA, enabled, `tta`
- ID 1 WMF, enabled, wildcard `*`
- ID 2 Media Foundation, enabled, wildcard `*`
- ID 10 Apple QuickTime, enabled, wildcard `*`
- ID 3 DirectShow, disabled, wildcard `*`
- ID 4 ACM, enabled, wildcard `*`

ID 11 Apple Core Audio is in the display-name switch but is not in this
Windows executable's twelve default audio records. The wildcard means the
default extension filter is unrestricted; it does not guarantee that the
decoder can open every format.

`CDecoderLink::LoadDecoders` calls the default builder, then matches persisted
settings by decoder ID and overwrites the enabled flag and extension list.
Thus these values describe defaults, not the user's active settings.

The independent constants `LOADSOUND_AUDIO_DECODER_NAMES` and
`LOADSOUND_DEFAULT_DECODER_CONFIG` in
`src/similarity/audio_input_conversion.py` preserve this metadata, with
unit tests in `tests/test_audio_input_conversion.py`.

**Still unresolved:** the actual codec module chosen for a given file,
backend fallback order after a failed open, and unavailable-decoder behavior.
The relevant `CAudioDecoder::Open` / `CDecoderLink::Mapping` code has been
located, but the full selection policy is not yet established.


## 5O. Decoder-open companion process boundary (2026-12-12)

The main executable's decoder request/response protocol is now traced through
`Open`, `GetInfo`, `GetData`, `ReadCmd`, and the process-link I/O helpers.

- `CDecoderLink::Reinit` reaches `CProcessLink::Reinit` at
  `0x1408bea20`, which creates a unique named pipe using the
  `\\\\.\\pipe\\similarity%S%08x%08x` template and starts a companion
  executable whose basename is suffixed with `_log.exe`.
- `CProcessLink::Read` and `Write` use overlapped `ReadFile` and
  `WriteFile` operations, handling partial transfers. The named pipe is the
  protocol control channel.
- `CAudioDecoder::Open` (`0x1408b8af0`) sends command 2, then a 16-bit
  path byte length and the path bytes. The response code must be 2; a
  32-bit status follows, and on success 12 bytes are read into the decoder
  object's state. The 12-byte block has not been semantically decoded.
- The 12-byte result block is stored at decoder-object offsets
  +0x08..+0x13 and cleared by Close. Its three 32-bit words have no proven
  decoder-ID interpretation.
- `CAudioDecoder::Close` (`0x1408b86f0`) sends command 3, expects response
  3 and zero status, then calls `CDecoderLink::PurgeMapping`
  (`0x1408bc4d0`).
- PurgeMapping skips the remote purge while the tracked map size is at most
  0x100000 bytes; above that it sends command 10, checks response 10/status
  zero, then closes and clears the local mapping handles. This is mapping
  cleanup, not codec selection.
- `CAudioDecoder::GetInfo` (`0x1408b92b0`) sends command 4, expects
  response 4, reads a 32-bit status, then receives `0x60c` bytes into the
  caller's info buffer on success.
- The conversion initializer reads the decoder-info fields at +0x08 (source
  sample-format code), +0x0c (source channel-layout code), and +0x10
  (source sample rate). The +0x10 field is the sample rate, not the format.
- `CAudioDecoder::GetData` (`0x1408b9650`) sends command 5, expects
  response 5, reads a 32-bit status and then a 32-bit data byte count. It
  passes the byte count to `CDecoderLink::Mapping` (`0x1408b8620`), which
  checks it against the mapped-view size at +0x10 and returns the mapped base
  pointer at +0x08. GetData returns this pointer and byte count; neither is a
  decoder ID.
- `CDecoderLink::ReadCmd` (`0x1408bc220`) handles special response
  message 0x0f by creating a local file mapping, mapping it into the client,
  duplicating its handle into the companion process, and completing a
  shared-memory handshake over the named pipe. This provides a bulk-data
  path separate from the pipe control messages.

The high-level reader at `0x1408b4dc0` stores GetData's mapped pointer,
byte length, and current consumed-byte offset in context fields +0x38,
+0x40, and +0x44 respectively. It requests another block when the offset
reaches the length, marks end-of-stream on a zero-length block, and passes
the remaining mapped bytes to the selected PCM conversion callback. That
callback reports source bytes consumed and destination bytes produced.
Helper `0x1408b5c70` reserves/grows the float output vector before conversion.

**Resolved boundary:** the main executable contains the decoder registry,
default settings, the named-pipe client protocol, the shared-memory transfer
handshake, and the incremental mapped-chunk conversion loop. It does not
reveal the exact codec backend selected for a particular file. The Open
result block is still opaque; the GetData byte count and mapped pointer are
data transport metadata, not decoder backend identifiers. Extension matching, backend priority,
failed-open fallback, and codec-module loading remain in the companion
process; that executable has not been supplied.

See [native-loadsound.md](native-loadsound.md) for the complete decoder
registry and process-call details. The required artifact for the next stage
is the companion `_log.exe` file or a controlled capture of its
command/response behavior.

## 5P. CalculateFFTDeflection temporal spectral feature path (2026-12-12)

The native function `CAudioComparer::CalculateFFTDeflection`
(`0x1408fd980–0x1408fe305`) has been reconstructed from its frame loop,
vector accumulators, bucket assignment, and scalar comparison helper.

- It requires at least 4096 decoded float samples and processes no more than
  661500 samples.
- It uses a 4096-point CFFT with a 4096-sample hop (no overlap), drops DC,
  and retains 2048 magnitude bins per frame. It produces at most 161 frames.
- Every frame contributes to a global 2048-bin sum and one of eleven
  temporal 2048-bin sums.
- Frame t is assigned to `floor(t * (11*4096) / N)`, where N is the
  processed sample count.
- The global spectrum and each populated temporal spectrum are weighted by
  bin index divided by their corresponding frame count. The native float32
  operation order computes `1/(2*C)`, then `2*bin_index` times that scale,
  then multiplies the accumulated bin.
- The second output argument receives the 2048-element global weighted
  spectrum. The third output argument receives a fixed ten-element vector.
- If there are at most eleven frames, that ten-element vector remains zero.
  Otherwise it contains ten Pearson correlations between adjacent temporal
  spectra (segments 0/1 through 9/10), sanitized and clamped to [0,1].
- `CalculateSkeleton` is called separately by the caller and is not part of
  these eleven spectral buckets.

The independent implementation is `src/similarity/fft_deflection.py`:

- `calculate_fft_deflection_features()` accepts recovered 2048-bin
  magnitude frames and the processed sample count.
- `calculate_fft_deflection_from_samples()` starts from decoded float32
  mono samples, caps them at 661500, applies the recovered symmetric Hann
  window, and runs a NumPy 4096-point rFFT with no overlap.
- `FFTDeflectionFeatures` exposes the global spectrum, eleven segment
  spectra/counts, and ten adjacent-segment coefficients.
- `tests/test_fft_deflection.py` covers the temporal assignment, weighted
  spectra, the eleven-frame threshold, adjacent Pearson results, the
  sample-stream adapter, the 30-second cap, and invalid inputs.

The reference follows the visible float32 accumulation and weighting order,
but its scalar Pearson reduction and NumPy FFT are independently implemented.
It is not claimed to be bit-identical to the vendor FFT/IPP backend.

The GitHub Actions run at
https://github.com/LillyTools/Similarity/actions/runs/48955356592 completed
successfully for the implementation commit: Python 3.10 **169 passed** and
Python 3.12 **169 passed**. This verifies the mathematical reference and its
regression tests, not native FFT bit parity or original-app final-score parity.



## 5Q. CalculateSkeleton fixed-bucket waveform descriptor (2026-12-12)

The native function `CAudioComparer::CalculateSkeleton`
(`0x1408fe310–0x1408fe5fb`) is now independently implemented.

- It requires at least 4096 float samples and processes at most 661500.
- It produces exactly 100 output values, using a fixed bucket width of
  `661500 / 100 = 6615` samples.
- Each bucket accumulates `S=sum(x)` and `Q=sum(x*x)` sequentially in
  float32.
- The native code computes `scale=1/(2*n)`, then
  `sqrt(max(0, Q*scale - (S*scale)^2))`.
- This differs from population standard deviation, which would use
  `1/n`. The extra factor two is directly visible in the scalar divide.
- A partial final bucket is calculated with its actual sample count.
  When using a fresh output descriptor, slots beyond the processed input
  remain zero from the vector extension path.
- For the LoadSound A input at 22050 samples/s, the 661500 cap is 30 seconds.

The implementation is `calculate_skeleton_features()` in
`src/similarity/skeleton_features.py`, returning a `SkeletonFeatures`
object with the 100-value vector and input/bucket diagnostics.
Tests in `tests/test_skeleton_features.py` cover the minimum input, partial
bucket, fixed bucket boundaries, the factor-two formula, maximum input cap,
and invalid data.

The GitHub Actions run at
https://github.com/LillyTools/Similarity/actions/runs/48955609600 completed
successfully with Python 3.10 **176 passed** and Python 3.12 **176 passed**.
This validates the independent reference and its tests, not the semantic
meaning or downstream use of the native Skeleton vector.

**Unknown:** the method name is visible, and the numeric descriptor formula
is now known, but the precise acoustic interpretation and downstream consumer
of these 100 values are not yet established.


## 5R. CompareFile three-feature score (2026-12-12)

The Skeleton descriptor's consumer is now mapped. `InnerPrepareFile` stores
a shared feature object at outer offset `+0x18`, with:

- `+0x08`: 100-value CalculateSkeleton descriptor;
- `+0x20`: 10-value CalculateFFTDeflection adjacent-segment correlations;
- `+0x38`: 2048-value CalculateFFTDeflection global weighted spectrum.

`CAudioComparer::CompareFile` calls helper `0x1409073d0` when flag bit
`0x2` is enabled. The helper requires both feature objects and checks both
global spectra are exactly 2048 float32 values. It then calls scalar Pearson
helper `0x1408fbae0` on the global, Skeleton, and Deflection vectors.

The scalar helper's zero-variance behavior is recovered:
- if both vectors have zero variance, Pearson returns **1.0**;
- if only one has zero variance, Pearson returns **0.0**;
- otherwise it returns the Pearson coefficient after non-finite sanitization
  and clamping to [-1,1].

The caller clears the sign bit (absolute value) on each Pearson result and
combines them as:

```text
score = min(1, sqrt(
    0.6*abs(r_global)^2 +
    0.2*abs(r_skeleton)^2 +
    0.2*abs(r_deflection)^2
))
```

This is a weighted RMS score, not a weighted arithmetic mean. The native
constants are float32 0.6000000238418579 and 0.20000000298023224.

The independent module `src/similarity/content_comparison.py` exposes
`native_scalar_pearson()` and `compare_content_features()`. It uses
float64 reductions for readable/formula-level Pearson behavior and preserves
float32 weighting order for the final score. Tests in
`tests/test_content_comparison.py` cover identical and inverted vectors,
both-constant and one-constant Pearson cases, weighted component effects,
invalid descriptor lengths, and invalid inputs.

The latest code CI run
https://github.com/LillyTools/Similarity/actions/runs/48956252214 passed
Python 3.10 **185 tests** and Python 3.12 **185 tests**. This verifies the
independent implementation and test suite; it does not prove bit-identical
IPP scalar reductions or the original application's end-to-end score.

Full callsite notes are in [native-content-comparison.md](native-content-comparison.md).


## 5S. PrecisePrecalculate byte widening and rolling-stat arrays (2026-12-12)

The `+0x20` comparison caller now has a mapped data-preparation contract.

- Each side contains twelve 24-byte vector descriptors under its feature
  collection at object offset +0x20. The native path checks the first slot's
  element count against M=300 and iterates twelve slots.
- `0x140001ce0` is a CPU-dispatched unsigned-byte-to-float32 converter.
  AVX implementations use zero-extension and integer-to-float conversion.
  Byte value b is widened to float32(b); this conversion does not scale by
  1/255 or otherwise normalize the byte range.
- The caller converts the first side's twelve byte descriptors into twelve
  float32 vectors, then calls `0x1408f06e0` on each vector.
- `PrecisePrecalculate` (`0x1408f16a0`) performs the same work for the
  other side: byte-to-float32 widening followed by per-slot rolling stats.
- The first output of `0x1408f06e0` (R9) is the rolling mean vector.
  Its fifth stack argument receives the inverse-standard-deviation vector.
  Both contain N-M+1 candidates.
- The rolling equations are:
  `mean=sum(Xwindow)/M`;
  `variance=max(sum(Xwindow²)/M-mean²,1e-6)`;
  `inverse_std=1/sqrt(variance)`.
- `0x1408f13c0` receives the first side's float features, means and inverse
  stds, then the second side's corresponding arrays; it is called twice with
  sides swapped.

The independent API is in `src/similarity/precise_precalculate.py`:

- `prepare_precise_precalculate_slots()` validates twelve byte-valued slot
  descriptors, widens them to float32, and builds the twelve rolling-stat
  pairs.
- `compare_precise_precalculated_slots()` consumes two prepared sets and
  constructs the forward/reverse candidate matrices and final 12-slot score.

Tests in `tests/test_precise_precalculate.py` cover unsigned-byte widening,
rolling mean/inverse-standard-deviation arrays, validation, and parity against
the existing prepared-feature comparison API.

The BuildBarks module now exposes an explicit bridge into this native
preparation stage:

- `prepare_buildbarks_precalculated_slots()` generates BuildBarks descriptors,
  including the native byte finalization, then invokes PrecisePrecalculate.
- `compare_buildbarks_precalculated_spectrum_frames()` compares magnitude
  frame arrays through this preparation and the bidirectional slot reducer.
- `compare_buildbarks_precalculated_sample_streams()` starts from already
  decoded mono samples and includes the 4096/2048 CFFT reference stage.

The integration test intentionally compares against the **finalized and
widened byte descriptors** (`prepare_buildbarks_feature_slots()`), not the
raw pre-quantization Pearson time series. PrecisePrecalculate consumes the
per-file byte feature vectors, not BuildBarks' pre-finalization floats.

The latest verified GitHub Actions run
https://github.com/LillyTools/Similarity/actions/runs/48957296499 completed
successfully: Python 3.10 **226 passed**, Python 3.12 **226 passed**. This
verifies the independent reference pipelines and their integration tests,
not bit-identical SIMD/IPP results or original-application end-to-end parity.


## 5S. Tags method — UTF-16 substring similarity (2026-12-12)

The Tags option is a separate CompareFile path from the float32 Content
three-feature metric.

- In `CAudioComparer::CompareFile`, flag bit `0x1` calls
  `0x140906730` for Tags; flag bit `0x2` calls `0x1409073d0` for the
  separate Content spectrum/Skeleton/Deflection score.
- The Tags helper reads four MSVC-style wide-string objects at metadata
  offsets `+0x08`, `+0x28`, `+0x48`, and `+0x68`. Length/capacity are
  the inner +0x10/+0x18 fields; storage is inline for short strings and
  heap-backed at capacity >=8.
- Helper `0x1408f9940` calculates symmetric exact contiguous-substring
  overlap on UTF-16 code units. Each source occurrence is counted once if
  the exact substring exists anywhere in the other string. All substring
  occurrences from both strings form the denominator.
- Wrapper `0x140906730` compares +0x28 and +0x68 fields both same-slot and
  crossed. It selects crossed matching only when both crossed comparisons
  improve. Missing-field fallbacks compare +0x08 against the present
  counterpart. +0x08/+0x08 and +0x48/+0x48 are additional components.
- Active weights are 0.15 (+0x08), 0.30 (+0x28), 0.15 (+0x48), and 0.40
  (+0x68). A component weight is included when its score is nonzero or both
  corresponding strings are present. The active weighted average is clamped
  to [0,1].

The independent implementation is
`src/similarity/sequence_similarity.py` and
`src/similarity/tag_comparison.py`. The four field names are deliberately
kept neutral: the producer-side mapping from these offsets to display tag
names has not yet been recovered.

The exact algorithm notes are in [native-tag-comparison.md](native-tag-comparison.md).


## 5T. Shared LoadSound PCM bridge for Content and Precise (2026-12-12)

A common decoded-PCM input adapter now connects the recovered loader math to
both acoustic feature families.

### Shared LoadSound adapter

`prepare_loadsound_pcm_stream()` in
`src/similarity/audio_input_conversion.py` accepts external decoder PCM plus
the native source sample-format code, channel-layout code, and source rate.
It converts to float32 mono, performs integer-group or fractional-phase
resampling, and optionally applies the recovered activity-start offset. It
returns a `LoadSoundMonoStream` with the trimmed samples and input-count
diagnostics. It does not decode compressed files or launch the companion
worker.

### Joined Content comparison

`prepare_content_features_from_pcm()` in
`src/similarity/content_features.py` runs the shared LoadSound adapter,
then creates the 2048-value global weighted spectrum, 100-value Skeleton
descriptor, and ten-value FFTDeflection descriptor.

`compare_content_pcm()` prepares both sides and invokes the recovered
three-component CompareFile weighted-RMS score. Each side may use a different
source PCM format, channel layout, and source rate; both are converted to the
same requested target rate (22050 by default).

### Joined Precise comparison

`prepare_precise_features_from_pcm()` in
`src/similarity/precise_features.py` runs the same shared LoadSound adapter,
then the 4096/2048 CFFT, twelve BuildBarks byte descriptors, and
PrecisePrecalculate rolling statistics.

The default Precise window length is 300. Since BuildBarks produces N-7
descriptor samples from N magnitude frames, the default path needs at least
307 magnitude frames. For 4096/2048 framing that is 630784 post-trim samples,
approximately 28.6 seconds at 22050 samples/s. This is the native mathematical
window requirement; it is separate from the vendor application's public
minimum-track-duration check.

`compare_precise_pcm()` prepares both PCM inputs and runs the recovered
bidirectional 12-slot comparator. The API also accepts a smaller explicit
window for short mathematical tests, but that should not be mistaken for the
default native M=300 path.

### Validation boundary

The high-level APIs start with decoded PCM. The companion decoder's codec
selection, compressed-file decode behavior, fractional resampler EOF/chunk
boundaries, vendor FFT/IPP low-bit parity, application gating/cache behavior,
and original-app end-to-end scores remain outside these reference pipelines.

The latest CI run listed above includes the shared LoadSound helper, both
joined PCM pipelines, and their integration tests.


## 5U. Tags producer: filename stem and remaining source fields (2026-12-12)

The four-field Tags comparison structure is no longer entirely anonymous.
Native helper `0x1408f9b90` constructs the 0x88-byte object consumed by
`0x140906730`:

- Inner field `+0x08` is generated from the source record's Windows path at
  source `+0x08`. The helper strips the directory through the final
  backslash and removes the final extension when the dot is within the
  basename. Example: `C:\\Music\\Song.live.flac` becomes `Song.live`.
- Inner field `+0x28` is copied unchanged from source record `+0x28`.
- Inner field `+0x48` is copied unchanged from source record `+0x48`.
- Inner field `+0x68` is copied unchanged from source record `+0x68`.

The callers at `0x1408fe728` and `0x1408ff044` pass the source-record
pointer and store the returned shared object into the owner record's
`+0x10` field. The four-string comparison offsets are therefore produced
before Tags comparison; `CompareFile` retrieves the prepared object through
the process-wide string-keyed metadata table.

The implementation is `native_windows_filename_stem()` and
`TagTextFields.from_source_record()` in
`src/similarity/tag_comparison.py`. The helper and factory are exported at
the package root. Tests cover final-extension removal, Windows path stripping,
no-extension names, the native backslash separator behavior, and preservation
of the three other source fields.

**Still unresolved:** semantic names for the source fields at
`+0x28`, `+0x48`, and `+0x68`. Do not guess title, album, or artist order
until the companion GetInfo producer or a controlled original-app test
confirms the semantic order. The main executable does establish the exact
fixed-buffer-to-source-record-to-Tags-slot copy sequence.

The GitHub Actions run
https://github.com/LillyTools/Similarity/actions/runs/48959555752
completed successfully with **230 passed** on Python 3.10 and Python 3.12.
This covers the Tags producer tests as well as the existing sequence and
aggregation tests.


## 5V. Tags GetInfo buffer-to-slot mapping (2026-12-12)

The Tags source-to-slot order is now traced through the
`CAudioDecoder::GetInfo` payload consumed in `InnerPrepareFile`.

The main executable requests a `0x60c`-byte payload at `0x1408feac6`.
Client-side `CAudioDecoder::GetInfo` at `0x1408b92b0` validates the
response type/status and bulk-copies exactly `0x60c` bytes through
`0x1408bfa30`. It does not parse or label the three text buffers. Their
semantic names must therefore come from the companion response producer,
not from the main executable's GetInfo client.

Its three 0x200-byte text buffers are copied as follows:

- GetInfo `+0x20c` -> source record `+0x28` -> Tags inner `+0x28`;
- GetInfo `+0x40c` -> source record `+0x48` -> Tags inner `+0x48`;
- GetInfo `+0x0c` -> source record `+0x68` -> Tags inner `+0x68`.

The separate filename producer `0x1408f9b90` derives Tags inner
`+0x08) from the source record's Windows path, stripping the directory
and final extension. It copies source offsets +0x28/+0x48/+0x68 unchanged
into the corresponding three Tags string slots.

Thus the fixed buffer offsets and source-to-slot order are
**binary-observed**. The most consistent semantic interpretation is that
GetInfo strings are Title, Artist, Album, giving the likely Tags mapping:

- `+0x08`: filename stem, weight 0.15;
- `+0x28`: artist, weight 0.30;
- `+0x48`: album, weight 0.15;
- `+0x68`: title, weight 0.40.

This remains a **high-confidence inference**, not a proven companion ABI:
the helper process that creates the GetInfo block was not supplied, and the
main executable treats the three 0x200-byte buffers as opaque strings.
Corroborating main-executable metadata exists: `helperTitles`,
`helperArtists`, and `helperAlbums` are registered in that order, and a
separate key table contains `TAG_TITLE`, `TAG_ARTIST`, and `TAG_ALBUM`
in the same order. Those helper records are not directly linked to the
opaque GetInfo response fields, so keep `TagTextFields` neutral until the
companion trace or a controlled original-app response confirms the mapping.

Full offsets, helper-name evidence, and caveats are in
[native-tag-comparison.md](native-tag-comparison.md).

The GitHub Actions run
https://github.com/LillyTools/Similarity/actions/runs/48960642875
completed successfully with **230 passed** on Python 3.10 and Python 3.12.


The tag-helper corroboration is specifically visible in
`0x140984d40` (default helper-name registration) and
`0x1409817b0` (TAG_* key registration). These support, but do not prove,
the GetInfo semantic order.


## 5W. Re-verification of the supplied main executable (2026-12-13)

The user-provided Library artifact `Similarity.exe` was re-inspected without executing it. This confirms the identity of the main-client artifact used for the current analysis:

- File size: 15,217,392 bytes.
- SHA-256: `dd27b13c2f38a9c33bcf875c9c830f18edebed82c3edb0833122b7322bb95846`.
- PE32+ x86-64 Windows GUI executable; 11 sections; image base `0x140000000`.
- PE timestamp: 2021-11-17 20:13:43 UTC (a linker/build timestamp, not a confirmed release date).
- CLR runtime directory: empty.
- FileVersion and ProductVersion strings: `2.5.1.2415`.
- The resource directory is approximately 0.46 MiB. A scan found several incidental `MZ` byte pairs in resource data, but none had a valid PE header. No nested decoder-helper executable was identified in the resource section.

The main process-link code already documented above appends `_log.exe` to the application basename when creating the companion process. For the supplied `Similarity.exe`, the expected adjacent helper is therefore `Similarity_log.exe`.

**Conclusion:** this upload corroborates the main client version and is not the missing companion artifact. The decoder backend mapping, fallback policy and producer meaning of the 12-byte Open response remain unresolved. Do not infer them from the main executable's client-side protocol alone. Obtain `Similarity_log.exe` from the same 2.5.1.2415 installation, or use controlled original-application scripting/API captures.

The latest observed Actions run for the current snapshot commit `4de1d78582d20fefb7632949aa7ce353ccc1a04d` is [run 48960967047](https://github.com/LillyTools/Similarity/actions/runs/48960967047). Both Python 3.10 and 3.12 jobs completed successfully.

A concise restart checklist is maintained in [AI_CONTINUATION_HANDOFF.md](AI_CONTINUATION_HANDOFF.md).


## 5X. Supplied Decoder.exe identified as Similarity Interprocess Decoder (2026-12-13)

The user supplied `Decoder.exe`, statically inspected without execution. Its SHA-256 is `2d5f76912c6246ac64725c113a0df0bb1b55925c8203cf2161089b6996b089e0`, size 1,399,536 bytes, PE32/i386, native (no CLR directory), six sections, PE timestamp 2021-06-14 19:51:16 UTC.

Its resource and string data identify it as **Similarity Interprocess Decoder**, with embedded version string `Similarity Interprocess Decoder version 2.5.0`, GAR Software copyright, and PDB path `C:\\Projects\\Similarity\\Decoder.Win\\Release\\Decoder.pdb`. Its classes include APE, FLAC, MPC, Opus, TTA, Vorbis, WavPack, ACM, DirectShow, MMF, QuickTime, WMF and ZIP decoder implementations. TagLib and Opus 1.3.1 source-path strings are present. Imports for command-line parsing, standard handles, ReadFile/WriteFile, file I/O, overlapped events and mapped views are consistent with an out-of-process decoder.

**Conclusion:** this is unquestionably a genuine Similarity Interprocess Decoder component.

**Important unresolved linkage:** the separately supplied main `Similarity.exe` has product version strings `2.5.1.2415` and is PE32+ x86-64. A 32-bit helper is legal under a 64-bit parent, so the architecture difference is not itself a problem. However, the decoder's embedded version is 2.5.0, and its internal name is `Decoder.exe`. The parent's `CProcessLink::Reinit` constructs a pipe name from `\\\\.\\pipe\\similarity...` and a child executable path using suffix `_log.exe` before `CreateProcessW` (VA around `0x1408bf272`); for the parent file this implies a sibling name like `Similarity_log.exe`. The uploaded file's exact relationship to that launched path is not proven. It may be a renamed/deployed helper or a separate stage, but do not assume either.

See [native-decoder-companion.md](native-decoder-companion.md) for full observed metadata and a focused next-task checklist. Do not rename or run the file to test assumptions. Do not add the proprietary binary to the public repository.



## 5Y. Decoder.exe IPC, shared-memory negotiation and codec registry (2026-12-13)

The supplied `Decoder.exe` has now been traced beyond static identity strings. This section supersedes the earlier broad statement that only the decoder-side class names and parent-side protocol were known.

### Startup and arguments

- `WinMain` uses `CommandLineToArgvW` and parses one required decimal numeric argument plus one optional decimal numeric argument.
- The standalone path displays `This program is not intended to run standalone`.
- The first argument is passed into the decoder service setup. The service loop at `0x407d50` reads four-byte command IDs from the associated IPC stream.
- The optional second argument is stored by `0x4195f0` in the first dword of the logging singleton (`0x54ac90`). Logging code formats messages and calls the common writer whose `WriteFile` handle comes from that stored value. It is the log/output handle, not an audio data pointer.

### Parent/helper command agreement

The helper dispatch table at `0x40a674` handles command IDs 2–14. The high-confidence mapped pairs are:

| Command | Helper behavior | Parent-side API |
|---:|---|---|
| 2 | Open path and return status plus 12-byte opaque Open result | `CAudioDecoder::Open` |
| 3 | Close active decoder | `CAudioDecoder::Close` |
| 4 | Produce a `0x60c)-byte GetInfo payload | `CAudioDecoder::GetInfo` |
| 5 | Produce the next decoded-data block through the stream callback | `CAudioDecoder::GetData` |
| 10 | Release mapped view/handle state | Parent `PurgeMapping` |

Commands 6–9 and 11–14 are in the dispatch table but remain unnamed. Preserve that boundary.

The helper's command-5 path calls the active decoder's GetData virtual method and routes output through its stream callback. If a larger data region is required, helper routine `0x407ae0` writes request code `0x0f` and a requested byte count, then consumes the parent reply, maps the returned section using `MapViewOfFile` (access mask `0xF001F`), and caches the mapped view/length. This matches the parent-side map creation/handle-duplication branch previously recovered. Command 10 clears the helper's mapping state. The pipe is therefore the control/negotiation channel; bulk data is shared through the mapped section.

### Actual decoder selection order

`CAudioDecoders::Init` at `0x4031f0` creates 13 records, each `0xd0) bytes. `CAudioDecoders::Open` at `0x4044b0` walks them in order and applies exact extension matching:

1. FLAC (`fla flac`), type 5
2. Vorbis (`ogg oga`), type 8
3. APE (`ape`), type 6
4. WavPack (`wv wvc`), type 9
5. Musepack (`mpc mpp mp+`), type 7
6. Opus (`opus`), type 12
7. TTA (`tta`), type 13
8. ZIP (`zip`), type 14
9. WMF (`*`), type 1
10. MMF (`*`), type 2
11. QuickTime (`*`), type 10
12. DirectShow (`*`), type 3
13. ACM (`*`), type 4

The extension is extracted from the filename and lowercased. Non-wildcard expressions are tokenized on space, tab, comma and semicolon and matched exactly. `*` is unconditional. Disabled records are skipped. A decoder return of zero selects it; `-2` destroys that candidate and continues to the next record; any other nonzero result stops and propagates the error. No matching extension returns `-1`.

The order means the generic Windows decoders are later candidates; an extension-specific decoder can fall through to them only when it returns `-2`. It is not correct to say every decode error automatically triggers fallback.

### Updated remaining work

The helper is no longer an opaque missing component. Next, inspect the actual producers of the 12-byte Open result and the `0x60c) GetInfo payload, then map command IDs 6–9 and 11–14 and codec-specific fallback outcomes. The exact deployed filename/version link remains a separate verification item: parent version `2.5.1.2415` creates a sibling `_log.exe` path, while the supplied file identifies internally as `Decoder.exe` / version `2.5.0`.

See [native-decoder-companion.md](native-decoder-companion.md) for exact artifact fingerprint and the complete registry/protocol notes.


## 5Z. GetInfo APE writer confirms Tags semantic names (2026-12-13)

The companion decoder resolves an important open item from section 5V.
The APE vtable points to `CDecoderAPE::GetInfo` at VA `0x402870`. It
writes a `0x60c)-byte response with leading DWORD marker `8`, two numeric
DWORDs, and three 0x200-byte text slots:

- TagLib UTF-16 key `Title` -> response `+0x0c`;
- TagLib UTF-16 key `Artist` -> response `+0x20c`;
- TagLib UTF-16 key `Album` -> response `+0x40c`.

The keys are referenced at `0x52e04c`, `0x52e058`, and
`0x52e068`. The method passes a max-length value of `0x1ff` to each
string-copy operation. It obtains numeric response field `+0x04) from
internal property `0x3f9`, and field `+0x08) from internal property
`0x3fa) multiplied by 1000; do not assign human-readable meanings to those
two fields yet.

Combining this writer with the parent copy sequence gives a **confirmed APE
Tags slot mapping**:

| Inner Tags slot | Semantic name | Weight | Source |
|---|---|---:|---|
| `+0x08` | Filename stem | 0.15 | Parent Windows-path producer |
| `+0x28` | Artist | 0.30 | GetInfo `+0x20c` |
| `+0x48` | Album | 0.15 | GetInfo `+0x40c` |
| `+0x68` | Title | 0.40 | GetInfo `+0x0c` |

The independent `TagTextFields` API retains its offset-named fields for
compatibility and now adds read-only `artist`, `album`, and `title`
aliases. Tests assert the alias-to-slot mapping.

Other decoder producers should still be compared against this convention,
especially generic Windows decoders. The 0x60c payload's leading DWORD is
known to differ across traced codecs (FLAC 0x0b, MPC 7, Opus 14, TTA 15;
APE 8). Call it a decoder-specific marker only; its precise meaning is
unresolved.


## 5AA. Remaining IPC commands mapped to image and tagger surfaces (2026-12-13)

The helper's dispatch table at `0x40a674` contains 13 DWORD handler pointers corresponding to command IDs 2–14. The remaining commands are now traced:

- **6 (`0x408562`) image open:** invokes wrapper `0x407340`; its failure logger identifies `CImageDecoders::Open`. The image object is stored separately from the active audio decoder.
- **7 (`0x408863`) image close:** invokes the image object's close/destructor path and clears its pointer.
- **8 (`0x408e5c`) image GetInfo:** calls `0x418f10`; its null-object error path logs `CImageDecoders::GetInfo`.
- **9 (`0x408b4e`) image GetData:** calls `0x4074f0`, queries GDI+ image dimensions, locks pixel data, and allocates a shared-data block. A 16-byte descriptor is returned; its four DWORD meanings have not been independently named.
- **11 (`0x409118`) GetTags:** calls `0x404d50`. Explicit TagLib and WMF tagger read log strings exist; the handler transports multiple fields.
- **12 (`0x409664`) SetTags:** accepts a bit mask, conditionally reads optional string fields, and calls `0x405020`. Explicit TagLib and WMF tagger write log strings exist. Exact bit-mask-to-field assignment remains open.
- **13 (`0x409b99`):** reads two strings, calls `0x40f400`, and returns its integer result. Its exact external semantic name/result meaning remains unknown.
- **14 (`0x409d75`):** reads one string, calls `0x40f710`, and transports a one-byte output flag. The helper tests fields in a tag-related metadata structure; its exact external semantic name remains unknown.

Command 10 (`0x408fd7`) is the mapping-release operation. Audio commands 2–5 and child-initiated shared-memory request 0x0f were documented earlier.

**Important separation:** commands 6–9 operate on a separate image-decoder object, not the audio decoder object used by 2–5. Image pixels use the common shared-memory transport. Commands 11–12 are tag read/write routes that can use TagLib and WMF taggers. Do not infer the meanings of commands 13–14 from their internal helper shapes alone.

The exact deployed executable name/version caveat remains: parent `Similarity.exe` 2.5.1.2415 constructs a sibling `_log.exe` path, while the supplied helper identifies internally as `Decoder.exe` / Similarity Interprocess Decoder 2.5.0.

See [native-decoder-companion.md](native-decoder-companion.md) for the full command table and evidence.



## 5AB. SetTags command 12 field-mask mapping (2026-12-13)

The command-12 handler at `0x409664` reads a bit mask and conditionally reads seven values. It uses five string reads for the textual fields and two integer reads for Year and Track. It forwards those values to `0x405020` in this order:

| Mask bit | Field | Input type |
|---:|---|---|
| `0x01` | Title | string |
| `0x02` | Artist | string |
| `0x04` | Album | string |
| `0x40` | Genre | string |
| `0x20` | Comment | string |
| `0x08` | Year | 32-bit integer |
| `0x10` | Track | 32-bit integer |

The TagLib helper `0x40b6d0` applies the first five values through string-setter virtual calls and the final two through numeric setter slots. The WMF helper `0x420e50` receives the same parameter order and uses selectors `1, 2, 4, 0x40, 0x20, 8, 0x10`, formatting Year and Track as decimal strings for that backend. This is consistent with the standard TagLib::Tag API: Title, Artist, Album, Comment and Genre have string setters; Year and Track have unsigned-integer setters (see https://taglib.org/api/classTagLib_1_1Tag.html).

**Resolved:** command 12's mask bit-to-field mapping and input types.

**Still open:** the precise TagLib/WMF attempt and fallback policy across codec/file types. Do not confuse the field bitmask with backend-selection behavior.



## 5AC. Codec-owned Open response payload (2026-12-13)

The 12-byte Open payload's producer is now traced. The manager method `CAudioDecoders::Open` at `0x4044b0` passes the payload pointer as an argument to the selected codec's virtual Open method. It also writes the registry/type value through a separate output pointer. Thus the 12-byte payload is not the manager's registry ID.

The helper command-2 handler zeroes the 12-byte local buffer before opening. It writes a 4-byte status response to the parent, and only when that status is zero sends the 12-byte buffer as a second response. The main executable reads the 12 bytes into its `CAudioDecoder` object at offset `+0x08).

Observed codec writers:

- APE `0x4025a0`: output `(2, derived 1-or-2, property-query result for selector 0x3eb)`; preceding decisions use selectors `0x3ec` and `0x3ee`.
- FLAC `0x405480`: copies the 64-bit decoder-object field at `+0x10) and the 32-bit field at `+0x18). Its separate GetInfo marker `0x0b) is stored at object `+0x1c), not in this 12-byte payload.
- MPC `0x406330`: output `(3, derived 1-or-2, parser-produced DWORD)`.
- Opus `0x406b80`: output `(3, derived 1-or-2, 48000)`; the third value is the literal `0xbb80`.
- TTA `0x412bf0`: output `(2, derived 1-or-2, parser-derived DWORD)`.

All are three DWORD slots (FLAC writes the first two as a QWORD). The first DWORD does not equal the manager's registry type code (APE 6 writes 2; MPC 7 and Opus 12 write 3). The visible parent Open routine stores the 12 bytes opaquely at object +0x08; do not assign generic names to the fields until all relevant producers and parent consumers have been traced.

See [native-decoder-companion.md](native-decoder-companion.md) for addresses, per-codec details and the remaining Open-payload checklist.



## 5AD. Image-data descriptor and partial metadata command contracts (2026-12-13)

### Command 9: image pixel data

The image data routine `0x4074f0` obtains width and height from GDI+ and computes destination stride `((width * 4 + 63) & ~63)`. It allocates `stride * height` bytes from the common shared-memory allocator. Its 16-byte descriptor contains:

- `+0x00`: width in pixels;
- `+0x04`: height in pixels;
- `+0x08`: destination stride in bytes, rounded to 64-byte alignment;
- `+0x0c`: literal DWORD `1` (semantic meaning unknown).

It initializes GDI+ `BitmapData` with that width/height/stride, pixel-format value `0x21808), and the shared mapping pointer in Scan0, then calls `GdipBitmapLockBits` with flags `5` and subsequently unlocks the bitmap. The descriptor is a separate 16-byte response; pixel content travels through the mapped section. Do not assign a semantic name to the fourth descriptor DWORD until the parent-side consumer is traced.

### Command 13: two-string integer-result operation

Handler `0x409b99` reads two strings and calls `0x40f400`. That helper builds a 0x18-byte temporary record, calls `0x40cf90` with one string, `0x40eaf0` with the other, then applies a string-state condition. It returns `0` on success and `-1` on its failure path. The record's product-level meaning and the command's public name are not yet identified.

### Command 14: one-string predicate with output byte

Handler `0x409d75` reads one string and an output-byte pointer, zero-initializes the output, and calls `0x40f710`. That helper builds/checks the same 0x18-byte record type. On a successful record path it writes one when any of three tested pairs of DWORDs are both nonzero, or zero otherwise. It returns `0` on the successful path and `-1` on the early-failure path. The paired record fields have no proven semantic names. Do not claim this is a tag-presence or support predicate yet.

The next investigation is the parent-side callers and consumers of these command results, then the producer mapping of the 0x18-byte record fields.



## 5AE. Corrected LoadSound descriptor provenance: Open response, not GetInfo (2026-12-13)

A previous paragraph in `native-loadsound.md` incorrectly described the
three converter input fields as part of the command-4 GetInfo response. The
actual call/data flow is now verified from the parent disassembly:

- Command 2 `CAudioDecoder::Open` stores the codec's 12-byte output at
  decoder-object offsets `+0x08..+0x13`.
- In `InnerPrepareFile`, the independent command-4 GetInfo request occurs
  at `0x1408feac6` and writes a separate `0x60c)-byte local metadata
  buffer.
- The same preparation routine then calls LoadSound at `0x1408ff12b),
  passing the decoder object pointer as RCX.
- LoadSound `0x1408f1c90` preserves that pointer in its local context and
  calls converter initializer `0x1408b4a40`.
- The initializer loads the decoder pointer from the context, reads the
  QWORD at decoder-object `+0x08` (source sample-format and channel-layout
  DWORDs), and the DWORD at `+0x10` (source sample rate).

Thus the conversion tuple is:

| Open descriptor DWORD | Decoder object offset | Meaning |
|---:|---:|---|
| 0 | `+0x08` | source sample format |
| 1 | `+0x0c` | source channel layout |
| 2 | `+0x10` | source sample rate in Hz |

The WMF decoder independently proves the mapping. `CDecoderWMF::Open`
at `0x41f890` invokes media-type parser `0x41f6c0), which writes sample
format (PCM16=2, float32=3; extensible PCM/float subtypes validated),
channel layout (1/2/6/8 channels -> codes 1/2/3/4), and source rate. These
codes exactly match the parent's LoadSound conversion table.

The command-4 0x60c payload is instead a separate file/tag metadata record.
For APE, it contains Title, Artist and Album text slots and is not read by
the LoadSound converter. See the corrected [native-loadsound.md](native-loadsound.md)
and [native-decoder-companion.md](native-decoder-companion.md).



## 5AF. DirectShow shares the WMF source-format descriptor parser (2026-12-13)

DirectShow Open at `0x415930` reaches a media-type branch where it passes
its output pointer (third Open argument, `[ebp+0x10]`) to the same helper
`0x41f6c0` at callsite `0x415fe2`. This is the function already mapped
from WMF Open at `0x41f890`. The helper writes sample format, channel
layout and sample rate as the three DWORDs described in
[native-loadsound.md](native-loadsound.md).

This independently confirms that the 12-byte tuple is a reusable decoded
source-format descriptor consumed by the parent's LoadSound conversion
initializer, not an APE/FLAC-only private convention.

### Specific generic-backend retry branches

The global manager advances to the next matching registration only when a
decoder returns `-2`. The following backend-specific branches were observed:

- DirectShow `0x415be3`: when Open flag bit 0 is set and helper
  `0x416970` reports a matching media-type condition, the candidate is
  destroyed and `-2` is returned. The helper compares a set of 12-byte
  GUID/signature records; its higher-level rationale is not named.
- WMF `0x41faf7`: when flag bit 0 is set and a 12-byte media-type value
  matches the static signature at `0x52e3b4`, the active media-type object
  is released and `-2` is returned.
- MMF `0x41b4a9`: a particular `0x41a2f0` call returns HRESULT
  `0x80040002`; only that HRESULT branch returns `-2`. Other failed
  HRESULTs take the ordinary error path.

These observations refine, but do not change, the manager contract:
`-2` means "candidate declined; continue search". It is not a universal
fallback-on-any-error rule. ACM and ZIP Open still need a complete audit of
their output descriptor and retry behavior.

