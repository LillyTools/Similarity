# Native LoadSound and PCM Input Path — Similarity.exe

This note records the input-side findings from x64 disassembly of the supplied
Similarity.exe binary. Addresses are specific to this executable build.
Observed instructions and constants are separated from semantic interpretation.

## 1. LoadSound entry points and call sites

Two native functions carry the embedded name `Similarity::LoadSound`:

| Variant | Function entry | Caller in `InnerPrepareFile` | Setup tuple |
|---|---:|---:|---|
| A | `0x1408f1c90` | `0x1408ff12b` | `{3, 1, 22050}` |
| B | `0x1408f2210` | `0x1408ff6a3` | `{3, 1, 16000}` |

The three 32-bit setup values are passed to `0x1408b4a40`, which initializes
the decoder conversion/reader context. Variant A runs before
`CalculateCorrelogram`, `CalculateFFTDeflection`, `CalculateSkeleton`,
and conditional `PreciseBuild`. The output descriptor from variant A is
passed to `PreciseBuild` at `0x1408ff54c`. Variant B is a separate branch;
do not identify these branches as Content versus Precise solely from their
order.

The three tuple members are now understood from the converter dispatch table:

- first value `3`: target sample format code for float32;
- second value `1`: target channel-layout code for mono;
- third value: target processing sample rate (22050 or 16000).

Thus the stream passed to PreciseBuild is explicitly converted to float32
mono at 22050 samples/s.

## 2. The 12-row source-to-target conversion table

The initializer `0x1408b4a40` scans a 12-row table beginning at
`0x140dd7ea0`. Each row is 0x20 bytes:

| Row field | Meaning established from callsite and callbacks |
|---|---|
| +0x00 | source sample-format code |
| +0x04 | source channel-layout code |
| +0x08 | target sample-format code; all rows use 3 |
| +0x0c | target channel-layout code; all rows use 1 |
| +0x10 | converter callback for an exact integer source/target rate ratio |
| +0x18 | converter callback for a non-integer source/target rate ratio |

The 12 rows cover all combinations of three source sample-format codes and
four source channel-layout codes:

| Source format code | Input representation | Bytes/sample |
|---:|---|---:|
| 1 | signed 8-bit integer | 1 |
| 2 | signed 16-bit integer | 2 |
| 3 | IEEE float32 | 4 |

| Source channel-layout code | Input channels | Layout |
|---:|---:|---|
| 1 | 1 | mono |
| 2 | 2 | stereo |
| 3 | 6 | 5.1 |
| 4 | 8 | 7.1 |

The callback bodies confirm the sample representations directly:
code 1 sign-extends bytes with `movsx ... byte ptr`; code 2 sign-extends
16-bit words with `movsx ... word ptr`; code 3 reads float32 values using
`movss`. The input stride in the callbacks confirms 1, 2, 6, or 8 channel
samples per frame.

The initializer also maps the source sample-format code to a byte width
(1/2/4), maps the source channel-layout code to a channel count
(1/2/6/8), and calculates source bytes per frame. For the fixed target codes
3 and 1, it calculates four output bytes per frame: one float32 sample.

## 3. Channel conversion and amplitude scaling

The callbacks combine each interleaved source frame into one mono float32
sample. The conversion coefficients are visible as float constants in the
binary. They are not a uniform average for surround layouts.

### Mono

- signed int8: multiply by `1/128`;
- signed int16: multiply by `1/32768`;
- float32: pass through unchanged.

### Stereo

The two channels are summed and multiplied by 0.5 after integer normalization:

| Source format | Effective coefficient on channel sum |
|---|---:|
| signed int8 | 1/256 |
| signed int16 | 1/65536 |
| float32 | 0.5 |

### 5.1 (six channels)

Five channel positions use a coefficient of 0.192; the fourth position
(zero-based index 3, byte/word/float offset 3 samples into the frame) uses
0.038. The effective coefficients in the native callbacks are:

| Source format | Five ordinary channels | Fourth channel slot |
|---|---:|---:|
| signed int8 | 0.0015 | 0.000296875 |
| signed int16 | 0.192/32768 | 0.038/32768 |
| float32 | 0.192 | 0.038 |

The five ordinary positions are 0, 1, 2, 4, and 5. The weighted coefficient
sum is 0.998.

### 7.1 (eight channels)

Seven channel positions use a coefficient of 0.139; the fourth position
(zero-based index 3) uses 0.028:

| Source format | Seven ordinary channels | Fourth channel slot |
|---|---:|---:|
| signed int8 | 0.0010859375 | 0.00021875 |
| signed int16 | 0.139/32768 | 0.028/32768 |
| float32 | 0.139 | 0.028 |

The seven ordinary positions are 0, 1, 2, 4, 5, 6, and 7. The weighted
coefficient sum is 0.999. The specially weighted fourth position is
consistent with an LFE channel in the 5.1/7.1 channel order; the code proves
the position and coefficient, while the speaker-label interpretation is
based on the conventional layout.

The independent implementation is
`convert_pcm_frames_to_mono_float32()` in
`src/similarity/audio_input_conversion.py`. It supports all twelve source
format/layout combinations and returns a one-dimensional float32 mono stream.
It is a reference for this conversion stage, not a codec decoder.

## 4. Sample-rate conversion callbacks

The initializer reads the source sample rate from the decoder info object,
takes the requested target rate from the third setup value, and calculates:

```text
ratio, remainder = divmod(source_sample_rate, target_sample_rate)
ratio_float = source_sample_rate / target_sample_rate
```

The floating-point ratio is stored in the context and used by the streaming
reader. Which of the two callbacks in a table row is selected depends on the
integer remainder.

### Exact integer ratio

When `remainder == 0`, the initializer selects the callback at row offset
`+0x10`, stores the integer ratio as the sample-group length, and stores its
reciprocal as the output scale.

The callback converts/downmixes each source frame, accumulates `ratio`
consecutive mono samples, then emits:

```text
output = sum(group_of_ratio_converted_samples) / ratio
```

The sum and counter are reset for the next output sample. This is an
integer-ratio box-average/decimation path, not a point-sample selector. An
independent reference for this exact-ratio path is
`downsample_integer_rate_ratio()` in
`src/similarity/audio_input_conversion.py`.

### Non-integer ratio

When `remainder != 0`, the initializer selects the callback at row offset
`+0x18`. The callbacks maintain a fractional phase, a previous converted
sample, an accumulator, and a count of fully consumed source samples.

The observed operation sequence is:

1. While the phase exceeds 1, consume a complete converted source sample,
   add it to the accumulator, increment the complete-sample count, and
   subtract 1 from the phase.
2. At the fractional boundary, combine the previous and current converted
   samples using weights `1-phase` and `phase`.
3. Add that boundary value to the accumulated complete samples and divide by
   the number of contributions (`complete_count + 1)) to emit a float32
   output sample.
4. Add the source/target ratio to the phase and carry the remaining phase
   into the next output interval.

This is a streaming, fractional-phase weighted-average/interpolation
resampler. The visible code does not show a sinc or polyphase filter. The
exact first/last-sample priming and end-of-stream flush policy still need
separate confirmation, so the independent Python API currently exposes only
the exact-integer-ratio reference.

## 5. Decoder subsystem evidence

**[BINARY-OBSERVED]** The executable contains these decoder-layer names:

- `CAudioDecoder::Open`, `CAudioDecoder::Close`,
  `CAudioDecoder::GetInfo`, and `CAudioDecoder::GetData`;
- `CDecoderLink::Mapping`, `Reinit`, `ReadCmd`, `PurgeMapping`,
  `LoadDefaults`, and `LoadDecoders`.

The decoder settings strings include WMF, Microsoft Media Foundation, DirectShow,
ACM, FLAC, Monkey Audio, Musepack, Ogg Vorbis, WavPack, Apple QuickTime,
Apple Core Audio, Opus, and TTA. Default extension strings include entries
such as `fla/flac`, `ogg/oga`, `ape`, `wv/wvc`, `mpc/mpp/mp+`,
`opus`, and `tta`.

These strings prove that a decoder mapping/configuration layer and these
backend labels exist in the executable. They do not prove which backend is
enabled or selected for a particular file, nor whether every listed backend
is built in or supplied externally. The actual decoder-selection policy and
codec-specific data path remain open.

## 6. LoadSound activity scan and trimming

After sample conversion/rate conversion, each LoadSound variant runs an
amplitude-dependent scan before returning the sample vector.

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

For variant A, scan constants include 22050 and 11025 samples. Variant B uses
16000 and 8000. These are rate-relative intervals, not FFT frame sizes.

**[INTERPRETATION — medium confidence]** This is an activity/onset-oriented
selection or trimming stage rather than a simple unconditional fixed-duration
crop. The exact threshold meanings, selected-index policy, and end handling
are not yet proven. Do not replace it with a guessed generic silence gate.

## 7. Resolved and unresolved input contract

For the recovered PreciseBuild input path:

| Property | Current conclusion | Confidence |
|---|---|---|
| Target rate | 22050 samples/s | High; setup tuple and ratio logic |
| Output representation | float32 mono | High; target code pair 3/1, four-byte frame size, and converter outputs |
| Supported source sample forms | signed int8, signed int16, float32 | High; table keys and conversion instructions |
| Supported source channels | 1, 2, 6, 8 | High; table rows and callback input strides |
| Channel mix | mono pass-through, stereo mean, 5.1/7.1 weighted mono | High; visible coefficients and channel positions |
| Rate conversion | integer block average or fractional-phase weighted interpolation | High for operation sequence; edge priming/flush unresolved |
| Decoder backend selected per file | unknown | Backend names observed; selection not recovered |
| Activity trim/selection | amplitude-dependent rolling scan | Operations observed; exact policy not established |
| Bit-level parity | unknown | Decoder, arithmetic dispatch, and vendor implementation not fully reproduced |

The independent APIs still accept already-decoded sample arrays. They do not
claim to decode MP3/FLAC/WAV files or reproduce each codec's decoder behavior.

## 8. Next investigations

1. Trace the decoder info object that supplies the source format/rate fields
   and establish the backend-specific values written into it.
2. Identify the selected decoder callback and determine whether all backend
   labels correspond to built-in decoders or external components.
3. Resolve the non-integer resampler's initial previous-sample value and
   end-of-stream flush/tail policy.
4. Map the amplitude-scan constants and prove the exact trim/index policy.
5. Compare decoded float sample arrays against the original application's
   scripting API or another legitimate reference-oracle route before
   claiming end-to-end parity.
6. Continue the separate `CalculateFFTDeflection` path.

## Evidence boundaries

Observed statements describe data accesses, constants, table fields, call
targets, or arithmetic visible in the supplied executable. Interpretations
remain explicitly labelled. The work does not include the vendor's source,
PDB, codec implementations, or a bit-identical copy of the complete loader.
Addresses may change in another application build.
