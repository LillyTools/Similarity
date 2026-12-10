# Similarity.exe — reverse-engineering notes

## Scope and rights boundary

The inspected file identifies itself as **Similarity 2.5.1.2415**, from GAR Software. Its embedded version information includes GAR Software copyright notices, and the embedded OpenCL source carries a GAR Software copyright notice. This repository therefore does not redistribute the original embedded kernel text, decompiled native source, or the vendor's implementation. Code in this repository is independently authored and implements a general mathematical primitive observed during analysis.

The official product pages are used only to corroborate public-facing behavior and terminology:

- [General options: audio methods](https://www.similarityapp.com/help/options-general)
- [OpenCL options](https://www.similarityapp.com/help/options-opencl)
- [FAQ: comparison methods](https://www.similarityapp.com/faq)

## Executable facts observed

- PE32+ Windows GUI executable, x86-64.
- No CLR runtime header is present; it is not a .NET assembly.
- The executable contains an `IPPCODE` section and an `IPPDATA` section, consistent with bundled Intel IPP code/data.
- An embedded PDB path string points to `Similarity.Win\\Release64\\Similarity.pdb`; the PDB itself was not supplied with the executable.
- The binary contains the string `OpenCL.dll` and OpenCL entry-point names such as `clCreateContext`, `clCreateProgramWithSource`, `clBuildProgram`, `clCreateKernel`, `clCreateBuffer`, `clSetKernelArg`, `clEnqueueNDRangeKernel`, and `clEnqueueReadBuffer`.
- The binary contains C++-style method/type strings for `COpenCL`, `CAudioComparer`, `CAudioIndexer`, `CFFT`, and related audio analysis classes. These are embedded strings/type information, not proof that recoverable C++ source or a complete symbol database is present.

## Audio pipeline: observed names and interpretation

The executable contains the following method-name strings:

- `CFFT::Init`, `CFFT::Forward`, `CFFT::Magnitude`
- `Similarity::BuildBarks`, `Similarity::CrossCorrelation`
- `Similarity::PrecisePrecalculate`, `Similarity::PreciseBuild`
- `CAudioComparer::CalculateFFTDeflection`, `CalculateSkeleton`, `PrepareFile`, `CompareFile`, `CalculateCorrelogram`, `CalculatePrecise`, `ProcessCL`, and `BlockCL`
- `CAudioIndexer::BuildBarks`, `CrossCorrelation`, `Precalculate`, and `CalculateMeanVar`
- `CAudioAnalyzer::SerializeCache`, `DeserializeCache`, `PrepareCache`, and related cache routines

These names provide a useful map of the program's architecture, but do not reveal the complete native implementations. In particular, the exact PCM-to-fingerprint transform, fingerprint layout, feature weighting, pairwise aggregation, and score thresholds have not been recovered.

## GPU correlation primitive: mathematical behavior observed

The executable contains an OpenCL kernel source block with these characteristics:

1. A radix-2 FFT length of 512 (`2^9`).
2. Block processing with overlap, using a block step derived from `512 - filter_length + 1`.
3. The filter is reversed before convolution, making the convolution output represent cross-correlation.
4. The inverse transform is scaled by `1 / 512`.
5. A correction pass normalizes each valid sliding window using its mean and inverse standard deviation.
6. The normalization corresponds mathematically to Pearson normalized cross-correlation:

   `score = (dot(x, y) / n - mean(x) * mean(y)) / (std(x) * std(y))`

   for each valid alignment window.

7. A result-reduction kernel clamps intermediate values into `[0, 1]`, then aggregates per-block maxima and the strongest accumulated alignment. The exact semantics of those two returned values in the larger UI pipeline are not fully established.

The independently written `src/similarity/audio_correlation.py` and `src/similarity/kernels/audio_correlation.cl` implement the normalized-correlation mathematics using a different, direct-parallel method. They are a testable baseline, not a line-by-line reconstruction of the vendor's FFT implementation.

## GPU architecture observed

- OpenCL is loaded dynamically through `OpenCL.dll`; the inspected imports/strings do not indicate CUDA or Vulkan as the program's GPU API.
- OpenCL device discovery, program compilation, kernel creation, command queue setup, argument binding, kernel dispatch, and readback are represented in the binary's strings.
- The executable contains OpenCL settings for enabling the device, selecting a device, setting work-group size, and running a benchmark.
- The public OpenCL help says the acceleration targets the **Precise** comparison method, allows an OpenCL-capable device to work alongside the CPU, and compares the selected device against one CPU core. It warns that transfer overhead can make a slower OpenCL result counterproductive.

References:

- https://www.similarityapp.com/help/options-opencl
- https://www.similarityapp.com/help/options-general

## Unknowns and next reverse-engineering targets

- The complete feature-extraction equations behind `BuildBarks`, `CalculateFFTDeflection`, and `CalculateSkeleton`.
- The exact distinction between the legacy `Content` fingerprint and the `Precise` fingerprint.
- The meaning and weighting of all fields produced by `CalculateCorrelogram` and `CalculatePrecise`.
- The exact way GPU correlation results are mapped back to file-pair similarity percentages.
- Which portions of the precise pipeline run on CPU versus OpenCL for each device and workload size.
- The complete image-comparison implementation; the binary contains separate image comparison classes and OpenCL preprocessing kernels, but this repository currently focuses on audio.

## GPU implementation policy in this repository

The current OpenCL implementation is a correctness-first baseline. The benchmark reports CPU and OpenCL end-to-end times and maximum numerical error. GPU acceleration should only be enabled after correctness is checked and the target workload shows a repeatable speedup. A future FFT/VkFFT backend can replace the direct correlation kernel for long feature sequences after profiling establishes the crossover point.
