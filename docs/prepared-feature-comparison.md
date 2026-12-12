# Prepared-feature comparison integration

This document describes the comparison layer added above the independently
implemented native-style candidate and aggregation primitives.

## Scope boundary

The low-level comparison APIs consume **already-prepared feature vectors**. In addition, the repository now has separate +0x28 and +0x20 sample-stream adapters that create the corresponding descriptor arrays from already-decoded mono float samples using independent Hann/NumPy FFT references. These adapters do not decode audio files, resample/downmix channels, or claim bit-identical parity with the vendor FFT/IPP implementation.

The executable has two alternate prepared-data layouts in
`CAudioComparer::CalculatePrecise`: a `+0x28` path that partitions vectors
into 23 corresponding segments, and a `+0x20` path that prepares and compares
12 descriptor slots in both directions. The relationship between those two
layouts (e.g. cache generation/version or preparation mode) remains unknown.

## 23-part path

`compare_prepared_23_part_features(first, second)`:

1. Converts inputs to finite contiguous float32 vectors.
2. Chooses the longer vector as data and the shorter as template.
3. Uses integer floor division by 23 for each partition length.
4. Compares the 23 corresponding contiguous partitions using the recovered
   Pearson candidate equation (range [-1, 1]).
5. Passes the resulting 23-by-candidate matrix into the recovered 23-part
   add/max/mean score reduction.

As observed in the native helper, any tail beyond 23 complete equal-sized
partitions is not used. The result reports both partition lengths, ignored
tail lengths, the candidate matrix, and whether the arguments were reordered.

## 12-slot path

`compare_prepared_12_slot_features(first_slots, second_slots)`:

1. Requires twelve ordered descriptors on each side. Each side may be a
   `(12, feature_count)` NumPy array or a sequence of twelve vectors.
2. Builds the M=300 (default) rolling mean/inverse-standard-deviation arrays
   and centered-reference positive Pearson candidate vectors independently
   for each slot and direction.
3. Reduces the forward and reverse 12-row matrices using the recovered
   bidirectional 12-slot score formula.

The window length is configurable for controlled tests, but the native
executable uses M=300. The twelve descriptor slots map one-to-one to the
BuildBarks bands in ascending frequency order. The band mapping is established
by the BuildBarks loop's 0x18-byte output descriptor stride and PreciseBuild's
matching twelve-slot finalizer.

## Validation

The added tests cover aligned 23-part matches, ignored partition tails,
longer/shorter input ordering, identical 12-slot data, sequence and matrix
input forms, and input validation. These tests validate the independent
mathematical implementation; they do not establish end-to-end parity against
the original application.


## BuildBarks-generated slots

The repository now includes a reference producer for the +0x20 path from
already-decoded mono float samples or prepared 4096-point magnitude frames. See
`docs/native-bark-bands.md` and `buildbarks_temporal_features()` in
`src/similarity/buildbarks_bands.py`. It generates twelve per-band temporal
Pearson sequences by comparing rolling four-frame spectrum sums four frames
apart, then applies PreciseBuild's per-slot min/max and uint8 finalization.



## Explicit native PrecisePrecalculate stage

The native `+0x20` caller now has a separate preparation API in
`src/similarity/precise_precalculate.py`.

`prepare_precise_precalculate_slots(slots, window_length=300)` accepts
twelve byte descriptors (or widened integer-valued byte arrays), converts
each unsigned byte to float32 without scaling the 0..255 range, and builds
the rolling mean and inverse-standard-deviation vectors used by the native
candidate loop. The variance floor is 1e-6.

`compare_precise_precalculated_slots(first, second)` consumes two prepared
sets and runs the two directional 12-slot candidate passes before applying
the recovered bidirectional reducer.

For a complete independent +0x20 pipeline from 4096-point magnitude frames,
`buildbarks_bands.py` exposes:

- `prepare_buildbarks_precalculated_slots()` — BuildBarks byte descriptors
  followed by the explicit PrecisePrecalculate stage.
- `compare_buildbarks_precalculated_spectrum_frames()` — compare two
  magnitude-frame arrays through the explicit preparation and comparison
  stages.
- `compare_buildbarks_precalculated_sample_streams()` — the same route
  starting from already-decoded mono float samples.

These functions make the byte-widening and rolling-stat stage visible in
the independent reference instead of hiding it inside the pairwise
comparison wrapper. They still use NumPy FFTs and reference arithmetic, not
the native IPP/AVX numerical implementation.
