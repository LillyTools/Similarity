# Native LoadSound and PCM Input Path — Similarity.exe

This note records the input-side findings from x64 disassembly of the supplied
Similarity.exe binary. The addresses are specific to this executable build.
The aim is to define the audio-sample stream consumed by the already-recovered
Precise feature builders without claiming a fully recovered codec stack.

## 1. LoadSound entry points and call sites

Two native functions carry the embedded name `Similarity::LoadSound`:

| Variant | Function entry | Caller in `InnerPrepareFile` | Setup tuple |
|---|---:|---:|---|
| A | `0x1408f1c90` | `0x1408ff12b` | `{3, 1, 22050}` |
| B | `0x1408f2210` | `0x1408ff6a3` | `{3, 1, 16000}` |

The tuples are three 32-bit values written to the stack and passed to
`0x1408b4a40`, which initializes a loader/conversion context. The values
22050 and 16000 are therefore not merely constants used by a later FFT loop.

Variant A is called before the corresponding `CalculateCorrelogram`,
`CalculateFFTDeflection`, `CalculateSkeleton`, and conditional
`PreciseBuild` calls. In particular, the output descriptor from variant A
is passed to `PreciseBuild` at `0x1408ff54c`. Variant B is a separate
callsite later in `InnerPrepareFile`; do not identify the two variants with
Content versus Precise solely from their order or rate.

## 2. Effective sample-rate evidence

**[BINARY-OBSERVED]**

- The setup context reads a 32-bit source-format field at offset `+0x10`
  from an object referenced by the loader context.
- It divides that value by the requested third tuple field (22050 or 16000),
  keeps quotient and remainder, and writes the floating-point ratio
  `source_value / requested_value` into context offset `+0x30`.
- The loader's read routine `0x1408b4dc0` uses this ratio while calculating
  source read sizes and repeatedly invoking a function pointer on the context
  to fill the output buffer.
- Variant A's post-load processing treats 22050 as a sample count: it uses
  a 22050-sample interval and a half-interval offset of 11025 samples.
- Variant B uses the corresponding 16000 and 8000 sample counts.
- Both routines calculate vector lengths as byte distance divided by four,
  and the reader operates on four-byte sample elements.

**[INTERPRETATION — high confidence]**

The third tuple value is the requested processing sample rate, and the
context ratio is part of a rate-conversion/resampling path. This interpretation
is supported by the quotient/remainder calculation, the stored source-to-target
ratio, its use in read-size calculations, and the matching sample-count
windows in each LoadSound variant.

The 22050 stream is the input used by the recovered PreciseBuild path. Its
Nyquist frequency is 11025 Hz, which is also the final upper edge in the
12-band BuildBarks table. This is a strong independent consistency check.

Do not silently substitute 44100 Hz or preserve an input file's original
sample rate in a reference implementation of this path. The target stream
feeding PreciseBuild is effectively 22050 samples per second.

## 3. Output sample representation and channel count

**[BINARY-OBSERVED]**

- The LoadSound output is stored in a begin/end vector descriptor.
- The code computes the number of elements as `(end - begin) >> 2`.
- Reader operations request byte counts in multiples of four and update the
  output descriptor using four-byte element counts.
- The downstream CFFT routines consume float samples.

**[INFERENCE]**

The output is a stream of 32-bit floating-point audio samples. The second
setup tuple value is `1`; it plausibly selects a single-channel/mono target
layout, but its precise enum/field meaning has not been proven from the
callee's complete type contract. Treat the sample stream as mono in the
current mathematical adapters because those adapters accept one-dimensional
float samples, but record channel conversion/downmix semantics as unresolved.

The first tuple value `3` may identify a sample-format enum. Do not label it
as a specific API constant without proving the receiving structure and enum.

## 4. Decoder subsystem evidence

**[BINARY-OBSERVED]** The executable contains the following decoder-layer names:

- `CAudioDecoder::Open`, `CAudioDecoder::Close`,
  `CAudioDecoder::GetInfo`, and `CAudioDecoder::GetData`;
- `CDecoderLink::Mapping`, `Reinit`, `ReadCmd`, `PurgeMapping`,
  `LoadDefaults`, and `LoadDecoders`.

The decoder settings strings include these backend names:

- Windows Media Format (WMF)
- Microsoft Media Foundation (MMF)
- DirectShow
- Audio Compression Manager (ACM)
- FLAC
- Monkey Audio
- Musepack
- Ogg Vorbis
- WavPack
- Apple QuickTime Framework
- Apple Core Audio
- Opus
- The True Audio (TTA)

A nearby default extension list includes entries such as `fla/flac`,
`ogg/oga`, `ape`, `wv/wvc`, `mpc/mpp/mp+`, `opus`, and `tta`.

**Evidence boundary:** these strings prove that the executable has a decoder
mapping/configuration layer and that these backend names are part of its
decoder settings. They do not prove which backend is enabled on a given
machine, which decoder is selected for a particular file, or that every
listed backend is built into this executable rather than supplied externally.
The actual `CAudioDecoder::GetData` implementation and selected callback
remain to be traced.

## 5. LoadSound activity scan and trimming

After decoding/resampling, each LoadSound variant runs an amplitude-dependent
scan before returning the sample vector.

Observed operations include:

- taking absolute values of float samples with a sign-bit mask;
- summing absolute sample magnitudes over a fixed interval;
- maintaining rolling sums as the scan advances;
- comparing a scaled difference/level against embedded floating-point
  thresholds;
- retaining a selected sample index and shifting the vector start by copying
  the remaining bytes;
- checking the resulting sample count against caller-supplied bounds and
  potentially requesting more decoded data through the reader.

For variant A, the scan constants include 22050 and 11025 samples. Variant B
uses 16000 and 8000. These are rate-relative intervals, not FFT frame sizes.

**[INTERPRETATION — medium confidence]**

This is an activity/onset-oriented selection or trimming stage, rather than
a simple unconditional fixed-duration crop. The scan is amplitude dependent,
and its rolling comparison appears to locate a useful region before updating
the output vector start.

The exact semantic definition of each threshold, the selected-index policy,
and whether the routine should be described as silence trimming, onset
alignment, or another activity-based crop have not yet been conclusively
recovered. Do not reproduce this stage by guessing a generic silence gate.

## 6. Resolved and unresolved input contract

For the recovered PreciseBuild input path, the current contract can be stated
as follows:

| Property | Current conclusion | Confidence |
|---|---|---|
| Target rate | 22050 samples/s | High-confidence interpretation supported by multiple callsites |
| Sample element | 32-bit float | Observed from four-byte vector elements and downstream FFT input |
| Channel layout | likely one channel | Inference from tuple field `1`; exact mapping not proven |
| Resampling | source/target ratio is calculated and used by reader sizing | Strong evidence of conversion; exact filter/kernel unknown |
| Amplitude scaling | unknown | Not established |
| Activity trim/selection | amplitude-dependent rolling scan | Operations observed; exact policy not established |
| Decoder options | decoder class/mapping names and 13 backend labels are present in the binary; the selected backend for a file is unknown | Names observed; actual decoder implementation/selection not recovered |
| Float-level parity | unknown | Vendor conversion and FFT numerical behavior not reproduced |

The independent sample-stream APIs should continue to accept decoded float
arrays. They must not imply that they decode MP3/FLAC/WAV files or duplicate
Similarity.exe's resampler and trim logic.

## 7. Next investigations

1. Trace the object that supplies the source-format fields read by
   `0x1408b4a40`, including its population and lifetime.
2. Identify the twelve-row conversion table at `0x140dd7ea0` and the
   function-pointer targets selected by `0x1408b4dc0`.
3. Recover the channel conversion path and establish whether the second
   tuple field is a channel count, channel mode, or another enum.
4. Map the amplitude-scan constants and prove the exact trim/index policy.
5. Compare decoded sample arrays with the original application's scripting
   API or another legitimate reference-oracle route before claiming
   end-to-end parity.

## Evidence boundaries

The statements labelled observed describe instructions, data accesses,
constants, or call flow visible in the supplied binary. Interpretations are
explicitly separated from those observations. The work does not include the
vendor's source, PDB, decoder implementation, or a bit-identical native
resampler. The executable's addresses may change in another application build.
