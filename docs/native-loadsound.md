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

The source fields consumed by the initializer come from the
**12-byte command-2 Open response stored in the parent `CAudioDecoder`
object**, not from the separate command-4 GetInfo payload:

| Parent decoder-object offset | Open response DWORD | Meaning |
|---:|---:|---|
| `+0x08` | 0 | source sample-format code |
| `+0x0c` | 1 | source channel-layout code |
| `+0x10` | 2 | source sample rate in samples/s |

The proof crosses both executables:

- Decoder command 2 sends the selected codec's 12-byte Open output after the
  4-byte Open status. The parent's `CAudioDecoder::Open` receives those
  twelve bytes and retains them at object offsets `+0x08..+0x13`.
- `InnerPrepareFile` calls `LoadSound` at `0x1408ff12b`, passing the
  decoder object pointer as RCX. `LoadSound` stores that pointer in its
  local context and calls `0x1408b4a40`.
- The initializer loads the decoder pointer from that context, reads the
  QWORD at decoder-object `+0x08` (format and layout DWORDs), and reads the
  DWORD at `+0x10` (source sample rate). It then matches the first two codes
  against the 12-row converter table and divides the source rate by the
  requested target rate.

**Do not conflate this with command 4 `CAudioDecoder::GetInfo`.** In the
same `InnerPrepareFile` path, a separate call at `0x1408feac6` requests a
`0x60c)-byte GetInfo payload into another local buffer before LoadSound is
called. That response contains decoder/file metadata; for APE, its text
slots are Title, Artist and Album. It is not the source-format/layout/rate
descriptor consumed by the converter initializer.

The WMF decoder provides a direct independent mapping of this Open tuple;
see [native-decoder-companion.md](native-decoder-companion.md). The sample
format codes and channel-layout codes listed above are therefore the same
codes used by the LoadSound conversion table, not guessed labels for the
0x60c GetInfo response.

## 2A. Open descriptor versus GetInfo payload (important distinction)

The Open descriptor is a fixed three-DWORD source-audio format tuple. The
GetInfo response is a separate 0x60c-byte metadata record. The former drives
PCM conversion; the latter carries file/tag properties. The two commands,
sizes and consumers are different.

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
`+0x18`. It initializes:

- `ctx+0x20` (phase) to float32(source_rate / target_rate);
- `ctx+0x24` (previous sample) to 0.0;
- `ctx+0x10` (accumulator) and `ctx+0x1c` (complete-sample count) to zero.

The previous-sample initialization is established by the initializer's
64-bit zero store to `ctx+0x20` before it overwrites the phase field.

The fractional callback at `0x1408b73f0` then performs this float32
operation sequence:

1. While `phase > 1`, consume the current converted source sample, add it
   to the accumulator, increment the complete-sample count, store it as the
   previous sample, advance the input pointer, and subtract 1 from phase.
2. When `phase <= 1`, read the current sample without advancing it.
3. Calculate the boundary contribution as
   `(1-phase)*previous + phase*current`.
4. Emit
   `(accumulator + boundary)/(complete_sample_count + 1)`.
5. Add the source/target ratio to phase. If the result is at least 1, subtract
   1, store the current sample as previous, and advance the input pointer.
   Otherwise the same current input sample is reused on the next output.
6. Reset accumulator and complete-sample count for the next output.

This is a fractional-phase weighted-average/interpolation resampler, not
evidence of a sinc or polyphase low-pass filter. For upsampling ratios below
one, the zero-initialized previous sample contributes to the first boundary
output. The reader retains callback state across streaming reads. No explicit
end-of-stream flush call was found in the examined LoadSound path, so any
incomplete final accumulation appears to be discarded; this tail behavior is
a medium-confidence interpretation of the caller flow.

The independent reference `resample_fractional_rate_ratio()` in
`src/similarity/audio_input_conversion.py` reproduces this callback over a
complete in-memory mono stream. It is not a replacement for the stateful file
decoder or its exact chunk boundaries.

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

### Default decoder registry and settings merge

Further disassembly resolves the default registry construction:

- `CDecoderLink::LoadDecoders` is at `0x1408bcc00`; it calls
  `0x1408bc740` to create the default records before merging stored settings.
- The default builder appends twelve 0xd0-byte records through
  `0x1408bbaf0`. The record begins with a one-based decoder ID, an enabled
  flag, and an extension string.
- The one-based ID-to-name switch at `0x1408bd000` decrements the ID before
  dispatching to the name table. This establishes IDs 1..13 for the audio
  backends listed above. IDs 14 and 15 map to GDI Plus and Apple Image I/O,
  which are image decoders and are not audio decoder entries.
- `LoadDecoders` walks the persisted decoder settings and matches them by
  decoder ID. When an entry matches, it replaces the default enabled flag
  and extension string. Therefore the defaults below are starting values,
  not immutable policy.

The twelve native default records are inserted in this order:

| ID | Decoder | Default enabled | Default extensions |
|---:|---|:---:|---|
| 5 | FLAC | Yes | `fla flac` |
| 8 | Ogg Vorbis | Yes | `ogg oga` |
| 6 | Monkey Audio | Yes | `ape` |
| 9 | WavPack | Yes | `wv wvc` |
| 7 | Musepack | Yes | `mpc mpp mp+` |
| 12 | Opus | Yes | `opus` |
| 13 | TTA | Yes | `tta` |
| 1 | WMF | Yes | `*` |
| 2 | Media Foundation | Yes | `*` |
| 10 | Apple QuickTime | Yes | `*` |
| 3 | DirectShow | No | `*` |
| 4 | ACM | Yes | `*` |

ID 11 (Apple Core Audio) appears in the name switch but is not present in this
Windows executable's twelve default audio records. The `*` entries mean the
default extension filter is a wildcard; they do not guarantee that a given
backend can open every file type.

The independent metadata constants
`LOADSOUND_AUDIO_DECODER_NAMES` and
`LOADSOUND_DEFAULT_DECODER_CONFIG` in
`src/similarity/audio_input_conversion.py` record this ID/name table and
these twelve defaults. They do not implement plugin loading or codec decode.

**Still unresolved:** the actual codec module selected for a particular
audio file, any backend-specific fallback ordering after failed opens, and
the behavior when a decoder is unavailable. The `CAudioDecoder::Open`
control flow and `CDecoderLink::Mapping` lookup were located, but the full
selection policy is not yet established.

### Decoder-open process protocol

The client-side protocol is now traced across `Open`, `GetInfo`,
`GetData`, `ReadCmd`, and the process-link I/O helpers.

- `CDecoderLink::Reinit` reaches `CProcessLink::Reinit` at
  `0x1408bea20` when the process link is not initialized.
- That routine builds a unique named-pipe endpoint from the embedded
  template `\\\\.\\pipe\\similarity%S%08x%08x`, creates the pipe,
  obtains the current executable path, and constructs a companion executable
  path by appending `_log.exe` to the application basename. It then calls
  `CreateProcessW` with handle inheritance enabled.
- `CProcessLink::Read` (`0x1408bfa30`) and `Write`
  (`0x1408bff10`) use overlapped `ReadFile`/`WriteFile` operations and
  handle partial transfers. This named pipe carries the protocol control
  messages and ordinary fixed-size payloads.
- `CAudioDecoder::Open` (`0x1408b8af0`) sends a 32-bit command value
  `2` through `CProcessLink::Write`. It then serializes the path using
  helper `0x1408b9af0`: a 16-bit byte length followed by that many path
  bytes. The helper rejects lengths above `0xffff`. `ReadCmd`
  (`0x1408bc220`) reads the response message code; Open expects code `2`,
  reads a 32-bit status, and on status zero reads a 12-byte result block
  into the decoder object's state. The fields in that 12-byte block have
  not yet been assigned proven meanings.
- The 12-byte Open result is stored contiguously at decoder-object
  offsets `+0x08..+0x13` (an 8-byte field followed by a 4-byte field).
  `CAudioDecoder::Close` clears these twelve bytes before sending its close
  request. Their internal meaning is still unknown; the three words must not
  be interpreted as decoder IDs or mapping tokens without further evidence.
- `CAudioDecoder::Close` (`0x1408b86f0`) sends command `3`, expects
  response code `3`, and checks a zero 32-bit status. After a successful
  close response it calls `CDecoderLink::PurgeMapping`
  (`0x1408bc4d0`).
- `CDecoderLink::PurgeMapping` returns immediately when its tracked mapping
  size/capacity field is at most `0x100000` bytes. Above that threshold it
  sends command `10`, expects response `10`, reads a zero status, then
  closes and clears its local mapping handles/state. This is a mapping
  lifecycle operation, not codec selection.
- `CAudioDecoder::GetInfo` (`0x1408b92b0`) sends command `4`, expects
  response code `4`, reads a 32-bit status, and on status zero reads
  `0x60c` bytes into the caller-provided info buffer. The conversion
  initializer consumes source format at info+`0x08`, channel layout at
  info+`0x0c`, and sample rate at info+`0x10`.
- `CAudioDecoder::GetData` (`0x1408b9650`) sends command `5`, expects
  response code `5`, reads a 32-bit status and then a 32-bit byte count.
  It passes that count to `CDecoderLink::Mapping`
  (`0x1408b8620`). Mapping checks the count against its mapped-view size
  at `+0x10`; if it is in range, it returns the mapped base pointer at
  `+0x08`. GetData returns that pointer and the byte count to its caller.
  This is a mapped-data view/length pair, not an ID or codec selection token.
- `ReadCmd` has a special branch for response message type `0x0f`.
  It reads a requested mapping size, creates an unnamed file mapping,
  maps it locally, duplicates the mapping handle into the companion process,
  and sends the mapping handshake back over the pipe. The protocol then
  resumes reading the requested command response. This is the bulk-data
  shared-memory path; it is distinct from the ordinary named-pipe control
  messages above.

### Streaming reader use of GetData

The high-level reader `0x1408b4dc0` stores the GetData outputs in its context:

| Context offset | Meaning in the reader |
|---|---|
| `+0x08` | selected source-to-target conversion callback |
| `+0x28` | source bytes per interleaved frame |
| `+0x30` | source/target sample-rate ratio |
| `+0x34` | end-of-stream flag |
| `+0x38` | current mapped data pointer |
| `+0x40` | current mapped data byte length |
| `+0x44` | bytes already consumed from the current mapped block |

The reader compares `+0x44` with `+0x40`. When the current mapped block
has been consumed, it resets the offset and requests the next GetData block.
A zero byte length marks end of stream. Otherwise it passes
`pointer + consumed_offset`, the remaining byte count, and the requested
float32 output region to the conversion callback. The callback reports both
source bytes consumed and destination bytes produced; the reader advances
`+0x44` and the float-vector end accordingly.

Before conversion, helper `0x1408b5c70` grows/reserves the destination float
vector for the requested output count. This confirms that the companion
process supplies chunks through shared memory, while the main executable
performs the source-format/channel/rate conversion incrementally.

**Conclusion:** the main executable exposes the decoder registry/defaults,
the named-pipe client protocol, the shared-memory transfer handshake, and
the incremental conversion loop. The exact codec backend selected for a
particular file is still not identified from the main executable. Do not
treat the 12-byte Open result block or the GetData byte count as a decoder
backend ID. Extension matching, backend priority, failed-open fallback,
and codec-module loading remain in the companion process and are not
recoverable from this executable alone.

## 6. LoadSound activity scan and start selection

After conversion/rate conversion, each LoadSound variant calculates the
global mean absolute sample level and searches for a rising-activity window.
The two variants use the same algorithm with different half-second windows:

| LoadSound variant | Target rate | Half-window `M` | Look-ahead stop distance |
|---|---:|---:|---:|
| A (PreciseBuild input) | 22050 | 11025 | 22050 |
| B | 16000 | 8000 | 16000 |

### Global level and silence gate

The code computes:

```text
global_mean_abs = sum(abs(samples)) / sample_count
```

If this value is below the double-precision comparison threshold 1e-6, the
scan returns without moving the vector start.

### Rising-activity search

Let `M = target_sample_rate / 2`, `A` be the recent-window absolute sum,
and `P` be the preceding-window absolute sum.

- Initially, `A = sum(abs(samples[0:M]))` and `P = 0`.
- Candidate index `i` begins at `M`; its corresponding recent-window
  start is `k = i-M`.
- At each candidate:
  `rise = (A-P)/M`.
- A candidate replaces the previous best only when both
  `rise > global_mean_abs * 0.3330000043` and
  `rise > best_rise`.
- After evaluating the candidate, the preceding sum is updated by adding
  `abs(samples[k])`; once `i >= 2*M`, it first subtracts
  `abs(samples[k-M])`. Thus the preceding sum is a growing prefix during
  the first half-window and then becomes a rolling M-sample window.
- The recent sum advances one sample by subtracting
  `abs(samples[k])` and adding `abs(samples[k+M])`.
- Once a candidate has been selected, the scan stops when the current
  candidate index is more than `2*M` samples beyond the best candidate.
  This limits the search after a strong rise rather than scanning the entire
  rest of the track.

If a best candidate was found, the vector start is moved to
`best_candidate_index - M`, i.e. the beginning of the selected recent
half-second window. The implementation retains the samples from this offset
to the end.

### Fallback when no rising candidate exists

If no candidate passes the rise threshold, the native code scans the original
signed float sample values (not their absolute values) and selects the first
sample strictly greater than
`global_mean_abs * 0.10000000149`. It then moves the vector start to that
sample. If no positive sample exceeds the threshold, the start remains zero.

The absolute-value operations, rolling-window updates, constants, strict
comparisons, candidate index, one-second stop distance, and vector-start
adjustment are visible in the two LoadSound bodies. The fallback's direct
comparison against the signed sample rather than its absolute value is also
visible and is reproduced as observed, even though it is asymmetric for
negative-polarity waveforms.

The independent reference
`loadsound_activity_start_offset()` in
`src/similarity/audio_input_conversion.py` returns the selected sample offset.
It uses float32 rolling updates, but the initial global mean reduction may
differ in low bits from the native CPU-dispatched sum. This is an independent
mathematical reference, not bit-identical native preprocessing.

## 7. Resolved and unresolved input contract

For the recovered PreciseBuild input path:

| Property | Current conclusion | Confidence |
|---|---|---|
| Target rate | 22050 samples/s | High; setup tuple and ratio logic |
| Output representation | float32 mono | High; target code pair 3/1, four-byte frame size, and converter outputs |
| Supported source sample forms | signed int8, signed int16, float32 | High; table keys and conversion instructions |
| Supported source channels | 1, 2, 6, 8 | High; table rows and callback input strides |
| Channel mix | mono pass-through, stereo mean, 5.1/7.1 weighted mono | High; visible coefficients and channel positions |
| Rate conversion | integer block average or fractional-phase weighted interpolation | High for callback sequence; EOF tail handling medium confidence |
| Decoder backend selected per file | unknown | Main-process protocol and PCM streaming loop are observed; companion selection logic unavailable |
| Activity trim/selection | strongest qualifying half-second rise, with fallback | High for thresholds, rolling windows, stop distance, and offsets |
| Bit-level parity | unknown | Decoder, arithmetic dispatch, and vendor implementation not fully reproduced |

## 8. Shared PCM stream API and feature-pipeline integration

The implementation now exposes `prepare_loadsound_pcm_stream()` in
`src/similarity/audio_input_conversion.py`. It accepts decoded PCM (flat
interleaved samples or a frame/channel matrix) plus source format, channel
layout, and sample rate. It runs the recovered source-to-float32-mono
conversion, selects the integer-ratio or fractional-phase resampler, and
optionally applies the activity-start offset.

It returns a `LoadSoundMonoStream` record containing:

- `samples`: the float32 mono stream after resampling and optional trimming;
- `source_frame_count`: number of decoded input frames;
- `converted_sample_count`: target-rate sample count before activity trim;
- `activity_start_offset`: selected sample offset, or zero when disabled;
- `target_sample_rate`: requested output rate.

Both high-level mathematical pipelines use this same helper:

- `src/similarity/content_features.py`: creates the 2048-bin global weighted
  spectrum, 100-value Skeleton descriptor, and ten-value FFTDeflection
  descriptor, then exposes `compare_content_pcm()`.
- `src/similarity/precise_features.py`: creates 4096/2048 CFFT magnitude
  frames, twelve BuildBarks byte descriptors, and the native-style
  PrecisePrecalculate rolling statistics, then exposes `compare_precise_pcm()`.

These entry points start from PCM already returned by an external decoder.
They do not open MP3/FLAC/WAV files, spawn the companion decoder process, or
claim codec-level or vendor FFT/IPP bit parity.

The default Precise comparison window is 300. Since BuildBarks emits N-7
descriptor values from N CFFT magnitude frames, each descriptor must contain
at least 300 values before PrecisePrecalculate. With 4096-point FFTs and a
2048-sample hop, that requires at least 307 magnitude frames, or 630784
post-trim input samples (approximately 28.6 seconds at 22050 samples/s).
This is the native feature-window requirement, not the separate public
application minimum-track-duration rule.

## 9. Next investigations

1. Inspect the companion executable (application basename plus `_log.exe`)
   to recover extension matching, backend priority, failed-open fallback,
   and codec module loading; that executable has not been supplied.
2. Verify fractional-resampler EOF tail handling and chunk-boundary behavior
   against the original application.
3. Compare the recovered activity-start offset against controlled test files
   and determine whether the signed-value fallback is intentional.
4. Compare decoded float sample arrays and generated Content/Precise features
   against the original application's scripting API before claiming
   end-to-end score parity.
5. Validate remaining `CalculateFFTDeflection`, Skeleton, and BuildBarks
   low-bit differences against controlled oracle results.

## Evidence boundaries

Observed statements describe data accesses, constants, table fields, call
targets, or arithmetic visible in the supplied executable. Interpretations
remain explicitly labelled. The work does not include the vendor's source,
PDB, codec implementations, or a bit-identical copy of the complete loader.
Addresses may change in another application build.
