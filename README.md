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

Important scope boundary: the per-offset Pearson equation and the 23-part / 12-slot aggregation have independent implementations. An adaptive direct/full/tiled CPU cross-product planner is also available. A reference CPU path now processes already-decoded mono float samples through the recovered symmetric Hann window, a NumPy 2048-point rFFT, the 23-band adjacent-frame Pearson stage, row normalization, byte quantization, and the +0x28 comparison score. This is not the original audio decoder or FFT backend. The +0x20 path has 4096-point Hann framing, magnitude extraction, and confirmed 12-slot-to-band mapping, but the full BuildBarks time-series descriptor generation is still incomplete. File decoding/resampling/channel handling, exact native dot-product parity, and end-to-end parity against the original app remain under investigation. Similarity's Content and Precise methods are distinct; the current implementation covers the analyzed feature-comparison paths only partially.

## Install

Install the project with pip in editable mode. For GPU support, install the opencl extra and ensure that an OpenCL runtime/driver is present. For faster CPU FFT reference runs, install the fast-cpu-fft extra. The test extra installs pytest.

## AI handoff — read this first for Precise work

Also see [native-precise-callgraph.md](docs/native-precise-callgraph.md) for address-specific native function ranges and [native-precise-aggregation.md](docs/native-precise-aggregation.md) for the resolved add/max SIMD operations and score aggregation.

See [AI_HANDOFF_PRECISE.md](docs/AI_HANDOFF_PRECISE.md) before changing the fingerprint or comparison pipeline. It separates executable observations, official product behavior, engineering inferences, unknowns, and the recommended reverse-engineering sequence.

See [prepared-feature-comparison.md](docs/prepared-feature-comparison.md) for the newly integrated pairwise APIs and their input limitations.

## Main modules

- src/similarity/audio_correlation.py — direct CPU Pearson correlation baseline.
- src/similarity/native_pearson.py — recovered Pearson formula plus correlate_pearson_candidates_auto().
- src/similarity/fft_correlation.py — 512-point block FFT, full DFT, tiled overlap-save DFT and target-5-inspired route planner.
- src/similarity/opencl_audio.py — direct-parallel OpenCL baseline.
- src/similarity/opencl_fft_audio.py — 512-point block-FFT OpenCL backend, including raw cross_correlate() output for native Pearson normalization.
- src/similarity/precise_aggregation.py — recovered Precise 23-part / 12-slot reducers.
- src/similarity/precise_slot_candidates.py — centered reference-window positive Pearson candidates for each 12-slot descriptor.
- src/similarity/precise_window_stats.py — rolling mean-like and inverse-standard-deviation-like statistics.
- src/similarity/precise_prepared_comparison.py — prepared-feature 23-part and bidirectional 12-slot comparison wrappers.
- src/similarity/fft_magnitude.py — recovered symmetric Hann window, 50%-overlap CFFT framing, NumPy real-FFT reference, CFFT magnitude reference, and positive-frequency bin extraction for 2048/4096-point transforms.
- src/similarity/correlogram_bands.py — recovered 23-band adjacent-frame Pearson correlation, min/max normalization, byte quantization, and +0x28 comparison preparation from decoded samples or complex 2048-point FFT outputs.
- src/similarity/buildbarks_bands.py — recovered BuildBarks frequency edges, five-slot rolling four-frame spectral sums, twelve lag-four per-band Pearson time series, PreciseBuild byte finalization, and +0x20 comparison adapters.
- src/similarity/kernels/fft_correlation.cl — independent OpenCL C kernels.
- docs/reverse-engineering-notes.md — binary and algorithm analysis.
- docs/native-correlatepearson-math.md — recovered CorrelatePearson formula and evidence.
- docs/native-cross-product-helper.md — CPU-dispatched native dot-product helper analysis.
- docs/native-dft-cross-correlation.md — recovered target-5 DFT cross-correlation route.
- docs/native-slot-candidate-math.md — recovered 12-slot centered Pearson candidate formula.
- docs/native-slot-statistics.md — rolling window means and inverse standard deviations.
- docs/native-bark-bands.md — BuildBarks frequency edges, bin ranges, and per-band calculation.
- docs/prepared-feature-comparison.md — prepared-feature comparison integration details.
- docs/native-correlogram.md — recovered 23-band correlogram, CFFT magnitude handoff, and byte-quantization finalizer.

## GPU validation

The OpenCL implementation runs FFT correlation and score normalization on the selected device. Sliding window sums and variances are currently prepared on the CPU and transferred with the signal. The benchmark includes those transfers and reports numerical error. Actual execution on the target GPU is still required; a Clang syntax check alone does not validate a device/driver combination.

The 512-point block step becomes small when the template approaches 512 samples. FFT is not guaranteed to be faster for every template length. Benchmark the real feature-vector lengths and compare against the direct-correlation backend.

The OpenCL kernel is independently authored and uses a conventional radix-2 decimation-in-time FFT. It is mathematically equivalent to the observed correlation primitive, but is not a line-by-line copy of the application's embedded radix-2 DIF/DIT kernel.
