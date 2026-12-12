# Native 23-band correlogram reconstruction

This note records direct-disassembly findings from the supplied
`Similarity.exe` (PE32+ x64, ImageBase `0x140000000`). It is specific to
this executable build.

## 1. How the comparison data fields are populated

The call flow in `CAudioComparer::InnerPrepareFile` establishes the producer
for both data layouts later selected by `CAudioComparer::CalculatePrecise`:

- The `+0x28` object is created first. Its payload vector (object + 8) is
  passed to `CAudioComparer::CalculateCorrelogram` at
  `0x1408ff29b -> 0x140905410`, with the decoded source vector at
  `r15+0x88`.
- The `+0x20` object is created in the alternate preparation branch. Its
  payload (object + 8) and the same prepared source vector are passed to
  `Similarity::PreciseBuild` at `0x1408ff54c -> 0x1408f1810`.

The corresponding comparison logic is in `CalculatePrecise`:
the `+0x28` branch calls the 23-part Pearson comparison helper, while the
`+0x20` branch prepares twelve descriptors and executes the bidirectional
12-slot candidate/reduction path.

This resolves the earlier uncertainty about which preparation routines feed
the two comparison layouts. It does **not** establish that the two layouts
are interchangeable or that they share the same sample-rate, FFT-window, or feature-version semantics.

## 2. CalculateCorrelogram CFFT frame production

Function: `0x140905410–0x140905998`.

**Correction to earlier notes:** `0x1408ef730`, `0x1408efc10`, and
`0x1408efe50` are not cache setup/lookup/retrieval routines. Their matching
embedded diagnostic strings identify them as `CFFT::Init`, `CFFT::Forward`,
and `CFFT::Magnitude`, respectively.

Observed behavior:

- The decoded input vector must contain at least `0x1800` = 6,144 floats.
- `CFFT::Init` is called with transform length `0x800` = 2,048.
- The loop calls `CFFT::Forward` with 2,048 consecutive input floats.
- After each transform, `CFFT::Magnitude` writes `N/2+1 = 1,025`
  positive-frequency magnitudes, including DC and Nyquist.
- The caller appends the output range `[magnitude+1, magnitude+1025)`,
  retaining exactly 1,024 floats and dropping only DC.
- The input advances by `0x1000` bytes = 1,024 floats. Thus frames overlap
  by 50%: 2,048 samples per frame and a 1,024-sample hop.
- `CFFT::Forward` multiplies each input sample by the window coefficient
  prepared by `CFFT::Init` before executing the real-to-complex FFT.
- `CFFT::Magnitude` calculates `sqrt(real*real + imag*imag)` for each
  positive-frequency complex bin. The native helper uses a fast reciprocal
  square-root refinement for ordinary values and a square-root fallback for
  very small values; the independent implementation preserves the equation,
  not bitwise-identical rounding.

The native window coefficient equation is the symmetric Hann window, recovered from the paired cosine recurrence in CFFT::Init.
The FFT length, overlap, input/output bin counts, DC omission, windowing stage,
and magnitude equation are established.

The 23-band Pearson stage described next runs over adjacent magnitude frames.
## 3. Recovered 23 frequency intervals

After frame data has been accumulated, `CalculateCorrelogram` copies 23
integer frequency edges from the executable's read-only data and converts each
edge with:

```text
bin = floor(frequency_hz * 1024 / 11025)
```

The 23 upper edges are:

```text
100, 200, 300, 400, 510, 630, 770, 920,
1080, 1270, 1480, 1720, 2000, 2320, 2700, 3150,
3700, 4400, 5300, 6400, 7700, 9500, 11025 Hz
```

The resulting half-open bin intervals are:

| Band | Hz interval | Bin interval |
|---:|---:|---:|
| 1 | 0–100 | 0–9 |
| 2 | 100–200 | 9–18 |
| 3 | 200–300 | 18–27 |
| 4 | 300–400 | 27–37 |
| 5 | 400–510 | 37–47 |
| 6 | 510–630 | 47–58 |
| 7 | 630–770 | 58–71 |
| 8 | 770–920 | 71–85 |
| 9 | 920–1080 | 85–100 |
| 10 | 1080–1270 | 100–117 |
| 11 | 1270–1480 | 117–137 |
| 12 | 1480–1720 | 137–159 |
| 13 | 1720–2000 | 159–185 |
| 14 | 2000–2320 | 185–215 |
| 15 | 2320–2700 | 215–250 |
| 16 | 2700–3150 | 250–292 |
| 17 | 3150–3700 | 292–343 |
| 18 | 3700–4400 | 343–408 |
| 19 | 4400–5300 | 408–492 |
| 20 | 5300–6400 | 492–594 |
| 21 | 6400–7700 | 594–715 |
| 22 | 7700–9500 | 715–882 |
| 23 | 9500–11025 | 882–1024 |

These are **not** the twelve BuildBarks bands. BuildBarks has a separate
12-edge table and a 2,048-bin input.

## 4. Per-band adjacent-frame correlation

For each of the 23 frequency intervals, the routine starts with a frame
pointer at the current band start and a second pointer 1,024 floats later.
It calls the unnamed helper `0x1408fbae0` with the band width. Do not attach the string `Similarity::CrossCorrelation` to this helper: its observed reference is inside `0x1408effd0`, the separate 12-slot per-offset candidate routine.
The data pointer then advances by 1,024 floats and the loop repeats.

The callee computes full-vector Pearson correlation:

```text
n = band bin count
score = (n*dot(x,y) - sum(x)*sum(y))
        / (sqrt(max(n*sum(x*x)-sum(x)^2, 0))
           * sqrt(max(n*sum(y*y)-sum(y)^2, 0)))
```

Non-finite/zero-variance outcomes are sanitized to zero and the result is
clamped to [-1, 1].

The loop order is frequency-band-major. Before the later finalizer, the
result therefore has the logical shape:

```text
raw_correlations[23, adjacent_frame_pair_count]
```

This directly explains why the `+0x28` comparison path divides its prepared
vector into 23 corresponding partitions: each partition is the time series
for one of these 23 frequency intervals. This mapping is strongly supported
by the producer loop order, equal band iteration count, and consumer's
23-part partition loop.

## 5. Remaining finalizer and CFFT-window work

After creating the raw correlation values, `CalculateCorrelogram` calls
`0x140905cc0`. That helper divides the accumulated vector length by 23,
iterates over each equal-sized segment, calls dispatch helpers
`0x140001d10` and conditionally `0x140001d40`, then calls
`0x140001d70` on the full vector.

The helper's operation is now resolved: it computes per-row min/max, conditionally normalizes each row when its range exceeds 1e-6, then converts the flattened feature stream to saturated unsigned bytes using a scale factor of 256. The resulting bytes are widened to float32 before CalculatePrecise compares the 23 partitions. See the exact operation sequence in section 6.

Still unresolved:

- decoder output format, sample-rate conversion, channel handling, and amplitude preprocessing;
- decoded PCM channel handling, resampling, normalization, and silence policy;
- end-to-end parity with the original app's Precise score.


## 6. Segment normalization and byte quantization

The post-processing helper `0x140905cc0` was inspected together with its
CPU-dispatched helpers and their concrete IPPCODE targets.

For each of the 23 contiguous band rows:

1. `0x140001d10` computes the row minimum and maximum.
2. The caller calculates `range = maximum - minimum`.
3. If `range > 1e-6`, `0x140001d40` applies
   `(value - minimum) * (1.0 / range)` in place. The multiplier constant
   read by the native IPP target is exactly float32 1.0.
4. `0x140001d70` converts the full normalized vector to unsigned bytes.
   The fifth argument is -8; helper `0x140a131f0` turns that into a
   multiplication factor of `2^8 = 256`. The conversion path multiplies by
   256, upper-clamps to 255, uses `cvtps2dq`, and packs with unsigned-byte
   saturation (therefore also clamps below zero).

Thus, for the usual MXCSR round-to-nearest mode:

```text
if max(row) - min(row) > 1e-6:
    row = (row - min(row)) / (max(row) - min(row))
byte = uint8_saturate(round_MXCSR(row * 256), 0, 255)
```

The later `0x140905fd0` preparation path passes the bytes through the
`0x140001ce0` CPU-dispatched conversion wrapper. Its dispatched targets
zero-extend unsigned bytes and convert them to float32, so the 23-part
Pearson comparator receives float values whose contents are the original
integer byte values (0 through 255), not the pre-quantized floating
correlations.

The independent implementation now exposes:

- `finalize_correlogram_feature_rows()`: raw 23-row Pearson tracks to uint8.
- `prepare_correlogram_feature_vector()`: 1024-bin magnitude frames with DC
  omitted to the widened float32 +0x28 comparison vector.
- `compare_correlogram_spectrum_frames()`: both frame sets through the
  recovered +0x28 path and its 23-part score reducer.

These additions reproduce this stage after the CFFT magnitude-frame input.
The independent code now generates the recovered symmetric Hann window.
The preceding PCM decoder/resampler and bitwise parity with the vendor's
recurrence/FFT backend remain unresolved. The implementation models the common MXCSR round-to-nearest-even
setting; other process rounding-control modes can alter byte conversion at
half-integer boundaries.

## 7. Independent implementation

`src/similarity/correlogram_bands.py` provides the recovered 23-edge table,
bin conversion, and a pure reference implementation of the raw adjacent-frame
bandwise Pearson stage. It accepts already-prepared 1,024-bin positive-frequency magnitude frames
with DC omitted, complex CFFT outputs, or already-decoded mono float samples.
The sample adapter applies the recovered symmetric Hann window, extracts
2048-point frames at a 1024-sample hop, and uses NumPy rfft as a reference.
File decoding, downmixing/resampling, amplitude normalization, and exact
vendor FFT numerical parity remain outside the module.
