# Native BuildBarks — 12 frequency-band edges and FFT-bin partition

**Status:** the twelve integer band-edge values and their use as frequency-to-bin boundaries are directly visible in the uploaded Similarity.exe native x64 disassembly.

## 1. Embedded constants

`BuildBarks` loads three 128-bit constant vectors from `.rdata`:

| Address | Integer values |
|---|---:|
| `0x140d7b950` | 200, 400, 630, 920 |
| `0x140d7b9c0` | 1270, 1720, 2320, 3150 |
| `0x140d7b9f0` | 4400, 6400, 9500, 11025 |

These values are consumed by a loop with exactly twelve iterations. The native function name is `Similarity::BuildBarks`; the code uses each value as the next upper frequency edge.

## 2. Frequency edge to bin formula

For every upper edge `f` in Hz, the routine performs integer arithmetic equivalent to:

~~~text
bin = floor(f * 2048 / 11025)
~~~

The code multiplies the frequency by `2**11` (2048), applies an integer reciprocal-multiply sequence using magic constant `0x2f8df18f`, and updates the previous-edge bin. The exact results are:

| Band | Frequency interval (Hz) | Bin interval `[start, stop)` | Bin count |
|---:|---:|---:|---:|
| 0 | 0–200 | 0–37 | 37 |
| 1 | 200–400 | 37–74 | 37 |
| 2 | 400–630 | 74–117 | 43 |
| 3 | 630–920 | 117–170 | 53 |
| 4 | 920–1270 | 170–235 | 65 |
| 5 | 1270–1720 | 235–319 | 84 |
| 6 | 1720–2320 | 319–430 | 111 |
| 7 | 2320–3150 | 430–585 | 155 |
| 8 | 3150–4400 | 585–817 | 232 |
| 9 | 4400–6400 | 817–1188 | 371 |
| 10 | 6400–9500 | 1188–1764 | 576 |
| 11 | 9500–11025 | 1764–2048 | 284 |

The intervals are contiguous and cover bin indices 0 through 2047. The final 11025 Hz edge maps to bin 2048.

**Sampling-rate interpretation:** 11025 Hz is the Nyquist frequency for 22050 Hz sample rate, and the per-file preparation path contains a LoadSound option value of 22050. This is consistent with the BuildBarks frequency scale. The BuildBarks routine alone does not prove every input reaching it was decoded at that sample rate, so keep this link as a supported interpretation rather than an unconditional guarantee.

## 3. BuildBarks input and processing observations

Function range: `0x1408f2740–0x1408f2cfa`.

- It requires at least `0x4000` = 16384 input float elements.
- It initializes a working vector with zero through `0x1408f3270`.
- A four-iteration loop calls `0x140001c80` with length `0x800` = 2048 float elements. The source pointer advances by `0x2000` bytes = 2048 floats each iteration. This accumulates four successive 2048-float blocks elementwise into the working buffer.
- The routine uses the twelve frequency-edge constants to calculate each band's starting bin and length.
- For each band it calls `0x140001a40` on the corresponding slice, divides the cross-product by that band's bin count, subtracts the product of the two band means, then multiplies by the two per-band scale values. This creates one centered/scaled scalar per band.
- Helper `0x1408f3130` walks the same twelve edge values, calls the dispatched band-statistic helper `0x140001e30` on each band slice, and when the returned statistic exceeds `1e-6`, applies the factor `sqrt(n/(n-1)) / statistic`.

The call to `0x140001e30` passes the band-slice pointer, band length, mean output pointer, standard-deviation output pointer, and an extra integer mode/hint value of 1. The dispatch table at `0x140dcf798` selects CPU-specific implementations. The inspected native implementation accumulates `sum(x)` and `sum(x*x)`, then writes:

```text
mean = sum(x) / n
sample_variance = max((n*sum(x*x) - sum(x)^2) / (n*(n-1)), 0)
sample_std = sqrt(sample_variance)
```

The second output is therefore the sample standard deviation (the `n-1` estimator). Helper `0x1408f3130` then applies `sqrt(n/(n-1)) / sample_std` when `sample_std > 1e-6`. This converts it to inverse population standard deviation:

```text
inverse_population_std = 1 / sqrt(max(mean(x*x) - mean(x)^2, 0))
```

If the sample standard deviation is at or below `1e-6`, the native code leaves that small value unchanged in the scale array. The independent `buildbarks_band_statistics()` implementation preserves this edge behavior. The exact IPP vendor symbol remains unidentified, but its statistical output contract is established from the selected machine-code implementation.

## 4. Relationship to PreciseBuild

`PreciseBuild` (`0x1408f1810–0x1408f1c82`) calls `BuildBarks`, then loops twelve descriptors with a 24-byte descriptor stride and performs further per-slot processing.

The BuildBarks loop advances the output descriptor pointer by 0x18 bytes once per band; PreciseBuild then finalizes those same twelve descriptors in the same order. This confirms the one-to-one ascending slot-to-band mapping for this executable.

`PreciseBuild` calls `CFFT::Init/Forward` with N=4096, advances its source by 2048 floats per transform, obtains N/2+1 magnitudes, drops DC, and appends the remaining 2048 magnitudes before invoking BuildBarks.

## 5. Independent implementation

`src/similarity/buildbarks_bands.py` contains the independently authored frequency-edge table, twelve half-open bin intervals, `buildbarks_band_statistics()` for the recovered mean/sample-standard-deviation stage, and `correlate_buildbarks_bands()` for the per-band centered/scaled dot-product calculation. `tests/test_buildbarks_bands.py` checks the exact edge values, bin boundaries, interval widths, coverage, and representative centered/scaled per-band calculations.

This module contains no copied vendor source. It now implements the BuildBarks temporal descriptor pipeline from already-created 2048-bin magnitude frames, but does not decode audio files or reproduce the vendor FFT/IPP routines bit-for-bit.

## 6. Recovered temporal descriptor construction (2026-12-12)

The complete BuildBarks loop at `0x1408f2740–0x1408f2cfa` shows a
five-slot ring buffer of 2048-float spectra. The ring contains sums of four
consecutive CFFT magnitude frames.

### Rolling four-frame sums

Let `X[t]` be a 2048-bin magnitude frame. The native code initializes:

```text
R[0] = X[0] + X[1] + X[2] + X[3]
```

It then creates the next three rolling sums by subtracting the outgoing
spectrum and adding the incoming spectrum:

```text
R[1] = R[0] - X[0] + X[4]  = sum(X[1..4])
R[2] = R[1] - X[1] + X[5]  = sum(X[2..5])
R[3] = R[2] - X[2] + X[6]  = sum(X[3..6])
```

Once the first eight magnitude frames are available, the ring advances for
each new input frame. The current slot is updated as:

```text
R[(t-3) mod 5] = R[(t-4) mod 5] - X[t-4] + X[t]
```

The other slot selected by the caller is exactly four frame positions
earlier. The ring therefore compares a four-frame aggregate to the aggregate
four frames before it. The 5th ring slot is needed while advancing/wrapping
the four-frame delay.

### Per-band centered/scaled correlation

For each output time step and each of the twelve bands, the helper calculates
a dot product across that band's bin interval. It divides by the band width,
subtracts the product of the two band means, then multiplies by the two
inverse-population-standard-deviation scales:

```text
F[b,k] = (dot(A_b, B_b) / n_b - mean(A_b)*mean(B_b))
         * invstd(A_b) * invstd(B_b)
```

The two mean/scale pairs are generated by the same twelve-band statistic
routine for the two four-frame aggregate spectra. This is the Pearson
correlation equation for the band slice. BuildBarks appends the twelve
unclamped scalar values to the twelve descriptors in increasing frequency
order.

For `N` input magnitude frames, the output descriptor length is exactly
`N - 7`: the first result compares frames 0..3 against frames 4..7, and each
next result advances both four-frame windows by one CFFT hop. The native
minimum input size `0x4000` floats is exactly eight 2048-bin frames, so it
produces one result per band at the shortest accepted input.

### PreciseBuild descriptor finalization

After BuildBarks returns, PreciseBuild walks twelve descriptors at 0x18-byte
stride. For every descriptor row it obtains min/max; when the range exceeds
1e-6 it applies `(x-min)/(max-min)`. It then converts the row to unsigned
bytes using scale 256, upper/lower saturation, and the native
`cvtps2dq`/unsigned-pack path. The +0x20 comparator later widens those
bytes to float32 integer-valued samples.

### Independent implementation

`src/similarity/buildbarks_bands.py` now includes:

- `buildbarks_temporal_features(magnitude_frames)`: five-slot ring buffer,
  rolling four-frame spectral sums, and twelve per-band Pearson time series.
- `finalize_buildbarks_descriptors(raw_descriptors)`: native min/max and
  uint8 finalization.
- `prepare_buildbarks_feature_slots(magnitude_frames)`: builds and widens
  the twelve quantized descriptor arrays.
- `compare_buildbarks_spectrum_frames(first, second)`: complete comparison
  from prepared 4096-point magnitude frames through the +0x20 candidate and
  aggregation path.

The ring-buffer arithmetic is performed in float32 and follows the native
subtract-then-add order. The per-band sums/dot products and FFT backend may
still differ at floating-point rounding level from the original CPU/IPP
implementation.


## 7. Automated tests

The full Python test suite currently passes on Python 3.10 and 3.12 through
GitHub Actions. The BuildBarks-specific suite includes direct-window reference
checks for the rolling ring, byte finalization, sample-stream preparation,
and identical decoded-sample comparison. See
[the successful workflow run](https://github.com/LillyTools/Similarity/actions/runs/48949525710).
