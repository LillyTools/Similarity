# Similarity — Audio Similarity Research

An independent implementation and reverse-engineering study of audio-similarity mathematics observed in the Windows program Similarity (GAR Software, version 2.5.1.2415).

This repository is not the original application's source code, is not affiliated with GAR Software, and does not redistribute the vendor's embedded OpenCL source or decompiled native implementation. The project independently reimplements general mathematical operations.

## Implemented

- Pearson-normalized sliding cross-correlation on CPU.
- 512-point block-FFT, full DFT and tiled overlap-save DFT cross-correlation references using NumPy, with optional SciPy acceleration.
- An OpenCL GPU backend with separate template-FFT, signal-block correlation, and normalization kernels.
- Tests comparing block-FFT dot products and normalized scores against direct correlation.
- Independent implementations and tests for the recovered 23-part and bidirectional 12-slot Precise aggregation stages.
- Pairwise comparison wrappers that connect the recovered candidate-generation math to the 23-part and 12-slot aggregators for already-prepared feature data.
- Binary analysis notes separating observed facts, public documentation, inferences, and unresolved details.

Important scope boundary: the per-offset Pearson equation and the 23-part / 12-slot aggregations have independent implementations. An adaptive direct/full/tiled CPU cross-product planner is also available. Reference CPU pipelines process decoded sample streams through the recovered symmetric Hann window and NumPy FFTs: the +0x28 path builds 23 bandwise adjacent-frame correlation sequences, normalizes and byte-quantizes them, and computes the 23-part comparison; the +0x20 path builds 12 lag-four, four-frame-summed BuildBarks descriptor sequences, normalizes and byte-quantizes them, and computes the bidirectional 12-slot comparison. A shared LoadSound PCM adapter now converts external decoder PCM (signed int8, signed int16, or float32; 1/2/6/8 channels) to float32 mono, performs the recovered integer/fractional resampling, and applies the activity-start selection. The joined `content_features.py` and `precise_features.py` APIs carry this prepared PCM through the independent Content and Precise feature builders and comparison stages. They do not decode compressed audio files or reproduce the companion decoder process. Native IPP/FFT low-bit parity, decoder selection/EOF chunk behavior, and end-to-end parity against the original app remain open. CalculateFFTDeflection, CalculateSkeleton, and the three-component CompareFile weighted-RMS score are independently implemented. Similarity's Tags, Content, and Precise methods are separate comparison paths.

## Install

Install the project with pip in editable mode. For GPU support, install the opencl extra and ensure that an OpenCL runtime/driver is present. For faster CPU FFT reference runs, install the fast-cpu-fft extra. The test extra installs pytest.

## AI handoff — read this first for Precise work

For the current snapshot, binary fingerprint, blocker, and first actions, read [AI_CONTINUATION_HANDOFF.md](docs/AI_CONTINUATION_HANDOFF.md) first. Then use the detailed reverse-engineering record below.

Also see [native-precise-callgraph.md](docs/native-precise-callgraph.md) for address-specific native function ranges and [native-precise-aggregation.md](docs/native-precise-aggregation.md) for the resolved add/max SIMD operations and score aggregation.

See [AI_HANDOFF_PRECISE.md](docs/AI_HANDOFF_PRECISE.md) before changing the fingerprint or comparison pipeline. It separates executable observations, official product behavior, engineering inferences, unknowns, and the recommended reverse-engineering sequence.

See [prepared-feature-comparison.md](docs/prepared-feature-comparison.md) for the newly integrated pairwise APIs and their input limitations. See [native-loadsound.md](docs/native-loadsound.md) for the recovered LoadSound PCM format table, channel-mixing coefficients, integer/fractional resampling callbacks, and half-second activity-start scan. See [native-decoder-companion.md](docs/native-decoder-companion.md) for the helper IPC protocol, shared-memory handshake, decoder registration order and fallback behavior; GetInfo/Open result field semantics remain under investigation.

## Main modules

- src/similarity/audio_correlation.py — direct CPU Pearson correlation baseline.
- src/similarity/audio_input_conversion.py — recovered LoadSound conversion, mono downmix, integer/fractional resampling, activity selection, default decoder metadata, and the shared prepare_loadsound_pcm_stream() API.
- src/similarity/content_features.py — joined external-PCM-to-Content features and CompareFile score.
- src/similarity/precise_features.py — joined external-PCM-to-BuildBarks/PrecisePrecalculate descriptors and bidirectional Precise score.
- src/similarity/fft_deflection.py — recovered 4096/4096 CFFT temporal spectrum buckets, frequency-bin weighting, and ten adjacent-segment Pearson values.
- src/similarity/skeleton_features.py — recovered 100 fixed-width waveform moment buckets and the native 1/(2n) scalar formula.
- src/similarity/content_comparison.py — native scalar Pearson edge cases and the 0.6/0.2/0.2 spectrum/Skeleton/Deflection weighted-RMS score.
- src/similarity/sequence_similarity.py — UTF-16 contiguous-substring occurrence similarity for native Tags comparisons.
- src/similarity/tag_comparison.py — four-field Tags score with mutual field swapping, missing-field fallback, active weights, and the recovered filename-stem producer.
- src/similarity/native_pearson.py — recovered Pearson formula plus correlate_pearson_candidates_auto().
- src/similarity/fft_correlation.py — 512-point block FFT, full DFT, tiled overlap-save DFT and target-5-inspired route planner.
- src/similarity/opencl_audio.py — direct-parallel OpenCL baseline.
- src/similarity/opencl_fft_audio.py — 512-point block-FFT OpenCL backend, including raw cross_correlate() output for native Pearson normalization.
- src/similarity/precise_aggregation.py — recovered Precise 23-part / 12-slot reducers.
- src/similarity/precise_slot_candidates.py — centered reference-window positive Pearson candidates for each 12-slot descriptor.
- src/similarity/precise_window_stats.py — rolling mean-like and inverse-standard-deviation-like statistics.
- src/similarity/precise_precalculate.py — native-style widening of twelve byte descriptors to float32, rolling-stat preparation, and bidirectional pre-calculated 12-slot comparison.
- src/similarity/precise_prepared_comparison.py — prepared-feature 23-part and bidirectional 12-slot comparison wrappers.
- src/similarity/fft_magnitude.py — recovered symmetric Hann window, 50%-overlap CFFT framing, NumPy real-FFT reference, CFFT magnitude reference, and positive-frequency bin extraction for 2048/4096-point transforms.
- src/similarity/correlogram_bands.py — recovered 23-band adjacent-frame Pearson correlation, min/max normalization, byte quantization, and +0x28 comparison preparation from decoded samples or complex 2048-point FFT outputs.
- src/similarity/buildbarks_bands.py — recovered BuildBarks frequency edges, five-slot rolling four-frame spectral sums, twelve lag-four per-band Pearson time series, PreciseBuild byte finalization, and +0x20 adapters including explicit PrecisePrecalculate from magnitude frames or decoded samples.
- tests/test_fft_deflection.py — CalculateFFTDeflection's temporal segment, weighted spectrum, threshold, and sample-stream regression tests.
- tests/test_skeleton_features.py — CalculateSkeleton's fixed bucket width, partial bucket, scaling formula, and input-boundary tests.
- tests/test_content_comparison.py and tests/test_content_features.py — CompareFile's three Pearson components and joined LoadSound-to-Content PCM pipeline.
- tests/test_precise_features.py — joined LoadSound-to-BuildBarks-to-PrecisePrecalculate PCM pipeline.
- tests/test_sequence_similarity.py and tests/test_tag_comparison.py — UTF-16 substring matching, four-field Tags behavior, filename-stem construction, and edge cases.
- src/similarity/kernels/fft_correlation.cl — independent OpenCL C kernels.
- docs/reverse-engineering-notes.md — binary and algorithm analysis.
- docs/native-correlatepearson-math.md — recovered CorrelatePearson formula and evidence.
- docs/native-cross-product-helper.md — CPU-dispatched native dot-product helper analysis.
- docs/native-dft-cross-correlation.md — recovered target-5 DFT cross-correlation route.
- docs/native-slot-candidate-math.md — recovered 12-slot centered Pearson candidate formula.
- docs/native-slot-statistics.md — rolling window means and inverse standard deviations.
- docs/native-bark-bands.md — BuildBarks frequency edges, bin ranges, and per-band calculation.
- docs/prepared-feature-comparison.md — prepared-feature comparison and explicit PrecisePrecalculate integration details.
- docs/native-correlogram.md — recovered 23-band correlogram, CFFT magnitude handoff, and byte-quantization finalizer.
- docs/native-loadsound.md — LoadSound source-format table, Open-response descriptor flow (separate from GetInfo), channel-mix coefficients, integer/fractional resampling, activity-start scan, and shared PCM stream adapter.
- docs/native-decoder-companion.md — supplied Decoder.exe identity, IPC command map, image API, TagLib/WMF tagger paths, codec registry, SetTags field-mask mapping, Open source-descriptor mapping shared by WMF/DirectShow, backend-specific retry conditions, image shared-buffer descriptor and remaining command 13/14 contracts.
- docs/native-content-comparison.md — native CompareFile three-feature layout, scalar Pearson edge cases, weighted score, and joined PCM reference path.
- docs/native-tag-comparison.md — native Tags string layout, UTF-16 substring similarity, four-field aggregation, and confirmed APE GetInfo Title/Artist/Album buffer order.
- docs/native-precise-callgraph.md — function-by-function Precise call graph, including CalculateFFTDeflection and the mapped PrecisePrecalculate array contract.

## GPU validation

The OpenCL implementation runs FFT correlation and score normalization on the selected device. Sliding window sums and variances are currently prepared on the CPU and transferred with the signal. The benchmark includes those transfers and reports numerical error. Actual execution on the target GPU is still required; a Clang syntax check alone does not validate a device/driver combination.

The 512-point block step becomes small when the template approaches 512 samples. FFT is not guaranteed to be faster for every template length. Benchmark the real feature-vector lengths and compare against the direct-correlation backend.

The OpenCL kernel is independently authored and uses a conventional radix-2 decimation-in-time FFT. It is mathematically equivalent to the observed correlation primitive, but is not a line-by-line copy of the application's embedded radix-2 DIF/DIT kernel.


## Tests

The GitHub Actions workflow at
`.github/workflows/python-tests.yml` runs the complete pytest suite on
Python 3.10 and 3.12 for pushes and pull requests. The latest verified run
https://github.com/LillyTools/Similarity/actions/runs/49087143122
completed with **231 passed** on both versions. Coverage includes LoadSound
PCM conversion/resampling/activity selection, the joined Content and Precise
PCM pipelines, BuildBarks/PrecisePrecalculate, both Precise comparison
branches, Tags matching, CalculateFFTDeflection, CalculateSkeleton, and the
CompareFile three-feature score.
