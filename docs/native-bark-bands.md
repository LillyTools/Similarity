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

This confirms that both stages have a twelve-item structure and that `BuildBarks` itself creates twelve frequency bands. It strongly suggests a band-to-slot relationship, but the exact descriptor pointer/data-field mapping should still be checked before claiming a fully proven one-to-one mapping.

`PreciseBuild` assembles its input from cached blocks: it checks for at least 4096 remaining floats, looks up a cached 4096-float window, appends a 2048-float portion beginning four bytes into the cached block, and advances the source by 2048 floats. This establishes 4096-float cache windows with a 2048-float hop and a 2048-float contribution per cache entry. It does not reveal how those cache blocks were originally generated.

## 5. Independent implementation

`src/similarity/buildbarks_bands.py` contains the independently authored frequency-edge table, twelve half-open bin intervals, `buildbarks_band_statistics()` for the recovered mean/sample-standard-deviation stage, and `correlate_buildbarks_bands()` for the per-band centered/scaled dot-product calculation. `tests/test_buildbarks_bands.py` checks the exact edge values, bin boundaries, interval widths, coverage, and representative centered/scaled per-band calculations.

This module intentionally contains no copied vendor source and does not pretend to recreate the upstream spectrum builder or the complete BuildBarks statistic pipeline.