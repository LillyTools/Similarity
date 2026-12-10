# Similarity — Audio Similarity Research

This repository contains an **independent implementation** of audio-similarity primitives informed by black-box study of the Windows application *Similarity* (GAR Software, version 2.5.1.2415).

It is not the original application's source code, is not affiliated with GAR Software, and does not reproduce its proprietary implementation. The reference executable contains GAR Software copyright notices; original embedded source and decompiled source are therefore not redistributed here.

## Current scope

- A NumPy reference implementation of normalized cross-correlation.
- An optional PyOpenCL GPU implementation of the same mathematical operation.
- A reverse-engineering report that separates observations from inferences and unknowns.

The correlation engine is one confirmed component of the reference application's comparison pipeline. The complete acoustic-fingerprint construction and final duplicate-scoring logic have **not** yet been reconstructed. In particular, the functions named `BuildBarks`, `PrecisePrecalculate`, `PreciseBuild`, `CalculateSkeleton`, and `CalculateCorrelogram` are visible in the executable's embedded diagnostic/type strings, but their full native implementations are not available as source.

## Install

```powershell
py -m pip install -e .
```

For OpenCL support:

```powershell
py -m pip install -e ".[opencl]"
```

You also need an installed OpenCL runtime/driver for the GPU you intend to use.

## CPU example

```python
import numpy as np
from similarity.audio_correlation import normalized_cross_correlation, best_match

reference = np.asarray([0.1, 0.3, 0.8, 0.4, -0.1], dtype=np.float32)
signal = np.concatenate([np.zeros(20, dtype=np.float32), reference, np.zeros(30, dtype=np.float32)])

scores = normalized_cross_correlation(signal, reference)
match = best_match(scores)
print(match.offset, match.score)
```

## OpenCL example

```python
import numpy as np
from similarity.opencl_audio import OpenCLAudioMatcher

signal = np.random.default_rng(1).normal(size=200_000).astype(np.float32)
template = signal[50_000:50_512].copy()

with OpenCLAudioMatcher(prefer_gpu=True) as matcher:
    scores = matcher.compare(signal, template)
    print(matcher.device_name, int(scores.argmax()), float(scores.max()))
    print(matcher.benchmark(signal, template))
```

The OpenCL kernel parallelizes the possible alignment offsets and computes Pearson-normalized cross-correlation. This is a deliberately independent, direct-correlation GPU backend. It is a correctness baseline, not a claim to reproduce the reference program's FFT kernel or exact performance. A future FFT/VkFFT backend can be added after benchmarking on the target workloads.

## Reference analysis

See [docs/reverse-engineering-notes.md](docs/reverse-engineering-notes.md) for the executable observations, confirmed GPU architecture, inferred mathematics, and items that remain unknown.
