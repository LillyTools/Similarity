# Native Decoder Companion — Decoder.exe

## Artifact identity

The user uploaded a file named `Decoder.exe` on 2026-12-13. It was statically inspected without execution.

| Property | Observed value |
|---|---|
| File name as uploaded | `Decoder.exe` |
| Size | 1,399,536 bytes |
| SHA-256 | `2d5f76912c6246ac64725c113a0df0bb1b55925c8203cf2161089b6996b089e0` |
| PE format | PE32 |
| Machine | Intel 386 (`0x014c`) |
| Subsystem | Windows GUI |
| Sections | 6 |
| Image base | `0x00400000` |
| PE timestamp | 2021-06-14 19:51:16 UTC |
| CLR directory | Empty; native executable |
| Internal image/export name | `Decoder.exe` |
| Product description | `Similarity Interprocess Decoder` |
| Embedded version string | `Similarity Interprocess Decoder version 2.5.0` |
| Company/copyright | GAR Software; Copyright (C) 2007-2020 |
| PDB path | `C:\\Projects\\Similarity\\Decoder.Win\\Release\\Decoder.pdb` |

The resource strings also identify the product as `Similarity Interprocess Decoder`. The PDB path places the build in the same Similarity project family and the dedicated `Decoder.Win` project.

## Evidence that this is a Similarity decoder component

The executable contains native decoder classes and methods, including:

- APE: `CDecoderAPE`
- FLAC: `CDecoderFLAC`
- Musepack: `CDecoderMPC`
- Opus: `CDecoderOpus`
- TTA: `CDecoderTTA`
- Vorbis: `CDecoderVorbis`
- WavPack: `CDecoderWV`
- Windows Audio Compression Manager: `CDecoderACM`
- DirectShow: `CDecoderDShow`
- Media Foundation: `CDecoderMMF`
- QuickTime: `CDecoderQTime`
- Windows Media Foundation/Format paths: `CDecoderWMF`
- ZIP wrapper: `CDecoderZip`

It includes TagLib types for audio metadata and Opus 1.3.1 source-path strings. Its imports include process/stream and mapped-memory APIs such as `GetCommandLineW`, `CommandLineToArgvW`, `GetStdHandle`, `SetStdHandle`, `ReadFile`, `WriteFile`, `CreateFileW`, `CreateEventW`, `GetOverlappedResult`, `MapViewOfFile`, and `UnmapViewOfFile`. These are consistent with an out-of-process decoder/IPC role.

**Conclusion:** this is unquestionably a genuine Similarity Interprocess Decoder component, not an unrelated generic codec executable.

## Compatibility caveat — do not silently equate its filename/version with the parent

The user-provided main executable previously analyzed is:

- `Similarity.exe`
- PE32+ x86-64
- product version strings `2.5.1.2415`
- SHA-256 `dd27b13c2f38a9c33bcf875c9c830f18edebed82c3edb0833122b7322bb95846`

The uploaded decoder is PE32 x86 and embeds decoder version `2.5.0`. A 64-bit parent can launch a 32-bit helper, so the architecture difference is not itself an incompatibility. However, the internal decoder version is older than the parent version string, and the uploaded filename is `Decoder.exe`.

There is a second point that must be reconciled before making an exact runtime-linkage claim: in the analyzed main executable, `CProcessLink::Reinit` (around VA `0x1408bea20`) constructs a named pipe using the `\\\\.\\pipe\\similarity...` template and constructs a companion executable path using the `_log.exe` suffix before calling `CreateProcessW` (around VA `0x1408bf272`). That observed path convention yields a sibling name like `Similarity_log.exe` for the uploaded `Similarity.exe`. It does not literally name `Decoder.exe`.

Possible explanations include a renamed/deployed copy, a second helper stage, or a distinct decoder distribution. The static contents alone do not decide which explanation is correct. **Do not rename the file or claim it is the exact file launched by the parent until the startup/IPC contract is traced or a controlled runtime capture confirms it.**

## Next reverse-engineering tasks

1. Trace the decoder executable entry point and command-line parsing to establish the arguments and startup handshake it expects.
2. Identify whether it creates/opens the same named-pipe endpoint and uses the same command IDs already documented from the parent.
3. Map the decoder-side producers for Open, Close, GetInfo, GetData, and message type `0x0f` shared-memory negotiation. Pay particular attention to the 12-byte Open reply whose meaning was unknown from the parent client.
4. Recover decoder registration order, extension matching, fallback behavior, and module-loading policy from this binary.
5. Compare the observed protocol against the parent's client-side implementation; document exact agreement or mismatch.
6. Treat the `2.5.0` vs `2.5.1.2415` difference as an unresolved compatibility question until tests/producer-side protocol evidence settle it.
7. Keep a separate record for any `Similarity_log.exe` found in the installation folder. Do not assume it is interchangeable with this `Decoder.exe`.

## Handling and safety

- The executable was inspected statically and was not run.
- Do not commit this proprietary binary to the public research repository.
- Keep only file hashes, metadata, high-level observations, and independently written protocol notes in the repository.
- Do not copy vendor implementation code, decompiled function bodies, or embedded copyrighted decoder sources into the repository. Record concise behavioral observations and implement independent equivalents where appropriate.


## Command line, IPC service and logging handle (2026-12-13)

### Process startup arguments

The executable's `WinMain` path parses the command line with `CommandLineToArgvW`. It requires one numeric argument after the executable name and accepts a second optional numeric argument. A non-numeric/missing first value reaches the message-box path containing:

`This program is not intended to run standalone`

The first numeric value is passed into the service setup at `0x4192b0`. The service loop at `0x407d50` uses the associated handle for the bidirectional protocol stream: it reads 4-byte command IDs and the command handlers read/write request/response fields through that stream.

The optional second numeric value is passed to `0x4195f0`, which stores it in the first dword of the logging singleton at `0x54ac90` under its critical section. The logging path (for example `0x404d50`) formats messages and reaches `0x402d50`; that writer calls `WriteFile` with the singleton's first dword as its handle. This establishes the second argument as the log/output handle rather than a second audio-data handle.

### Command dispatch observed in the service loop

At `0x407d50`, the helper reads a 32-bit command value from the primary stream. Values 2 through 14 are dispatched through the table at `0x40a674`.

| Command | Handler | Observed operation | Parent-side match |
|---:|---:|---|---|
| `0x02` | `0x408308` | Read a path request, close any old active decoder, call decoder selection/open, return status and a 12-byte open-result block on success. | Parent `CAudioDecoder::Open` |
| `0x03` | `0x408735` | Call the active decoder's close virtual method and clear the active decoder pointer. | Parent `CAudioDecoder::Close` |
| `0x04` | `0x408ca9` | Allocate/fill a `0x60c`-byte information payload via the active decoder's GetInfo virtual method. | Parent `CAudioDecoder::GetInfo` |
| `0x05` | `0x408995` | Call the active decoder's GetData virtual method and route returned PCM bytes through the helper's stream callback. | Parent `CAudioDecoder::GetData` |
| `0x0a` | `0x408fd7` | Release the active shared-memory view/handle and clear mapped-length state. | Parent `PurgeMapping` cleanup |
| `0x06`-`0x09`, `0x0b`-`0x0e` | dispatch table entries | Accepted by the dispatch table, but their externally meaningful purpose has not yet been mapped with confidence. | Unknown |

The command IDs 2–5 and mapping cleanup command 10 match the parent client analysis. The helper-side command 4 allocation confirms the parent's exact `0x60c` GetInfo read length. The 12-byte Open-result block is written from the helper after a successful Open; its three fields are still not semantically named.

### Shared-memory request message `0x0f`

The helper-side data-window manager at `0x407ae0` releases an old view/handle when the current mapping is too small. It then writes the 32-bit value `0x0f` and the requested byte count to the primary IPC stream. Its response path reads the parent's reply values and maps the returned section handle with `MapViewOfFile` using access mask `0xF001F`; the resulting view and length are stored in the helper's mapping state.

This matches the parent-side `ReadCmd` branch already documented in [native-loadsound.md](native-loadsound.md): the parent recognizes `0x0f`, creates a file-mapping object, duplicates the mapping handle into the child process, and returns the information required for the child to map the shared data region. Thus `0x0f` is a helper-initiated shared-memory negotiation message, not one of the normal 2–14 service commands.

The data transfer is therefore not a large PCM payload copied byte-by-byte through the pipe. The pipe carries control words/lengths and mapping negotiation; bulk data is read from the shared mapped view. Command 10 later releases that mapping state.

## Decoder registry and exact extension matching (2026-12-13)

`CAudioDecoders::Init` at `0x4031f0` builds 13 decoder records. Each record has a `0xd0)-byte stride. The following order is the actual iteration order used by `CAudioDecoders::Open` (`0x4044b0`), not a guess from string adjacency.

| Order | Internal type code | Decoder class | Extension token list |
|---:|---:|---|---|
| 1 | 5 | `CDecoderFLAC` | `fla flac` |
| 2 | 8 | `CDecoderVorbis` | `ogg oga` |
| 3 | 6 | `CDecoderAPE` | `ape` |
| 4 | 9 | `CDecoderWV` | `wv wvc` |
| 5 | 7 | `CDecoderMPC` | `mpc mpp mp+` |
| 6 | 12 | `CDecoderOpus` | `opus` |
| 7 | 13 | `CDecoderTTA` | `tta` |
| 8 | 14 | `CDecoderZip` | `zip` |
| 9 | 1 | `CDecoderWMF` | `*` |
| 10 | 2 | `CDecoderMMF` | `*` |
| 11 | 10 | `CDecoderQTime` | `*` |
| 12 | 3 | `CDecoderDShow` | `*` |
| 13 | 4 | `CDecoderACM` | `*` |

The Open routine:

1. Extracts the suffix after the final path separator and final dot, then lowercases the extension.
2. Walks the records in the initialization order above. A record is skipped if its enabled byte at record offset `+4` is false.
3. Reads the extension expression at record offset `+5`. The token `*` is treated as an unconditional candidate. Otherwise it splits on ASCII space, tab, comma, and semicolon, then performs exact token-length/content matching. It is not prefix matching.
4. Calls the matching candidate's virtual Open method.
5. On return value `0`, installs that decoder and returns success.
6. On return value `-2` (`0xfffffffe`), destroys the candidate and continues searching later records.
7. On any other nonzero return, destroys the candidate and returns that error immediately; it does not try the later candidates.
8. If no extension candidate matches, it returns `-1`.

Consequently, the wildcard Windows decoders are later fallback candidates after the extension-specific formats and ZIP. A specific decoder can yield to later candidates only when it returns the special retry value `-2`; other failures stop the search. The registration order is observed, but this alone does not prove that every generic decoder can successfully open every format.

## Parent/helper linkage assessment

The startup shape now matches on both sides:

- The parent constructs a child command line containing two decimal numeric handle values and enables handle inheritance.
- The uploaded helper parses one required numeric value plus one optional numeric value; the first drives its bidirectional IPC service and the second is used as its log/output handle.
- Both sides use the same command IDs for Open, Close, GetInfo and GetData; the shared-memory `0x0f` handshake and mapping cleanup also line up.

This is strong evidence that `Decoder.exe` belongs to the same interprocess decoder protocol family expected by the parent. It still does **not** prove that this exact file is the installed executable launched under the parent's constructed `Similarity_log.exe` pathname. The parent advertises version `2.5.1.2415`, whereas the decoder embeds `2.5.0`; the PE32 helper/PE32+ parent architecture split is legal and not by itself a mismatch. Preserve the filename/version caveat until the exact deployed child path or a controlled capture is available.

## Updated next analysis priorities

1. Map the producer fields inside the helper's `0x60c)-byte GetInfo payload to validate the parent-side Title/Artist/Album inference.
2. Identify the meaning of the helper's 12-byte Open result by tracing the per-codec Open methods and their common result fields.
3. Map command handlers 6–9 and 11–14 without assigning names based only on nearby strings.
4. Compare codec-specific Open return behavior and wildcard candidates to establish exact fallback coverage.
5. Locate an installation copy actually named `Similarity_log.exe` (same directory as the analyzed parent) if available, and compare its hash/version with this uploaded `Decoder.exe`.



## GetInfo response construction and APE tag identity (2026-12-13)

The helper's command-4 handler at `0x408ca9`:

1. Zero-initializes a `0x60c)-byte local response buffer.
2. Calls the active decoder's GetInfo virtual method at vtable offset
   `+0x10`, passing that buffer.
3. If the method succeeds but leaves the first DWORD zero, calls auxiliary
   metadata routine `0x403df0`.
4. Sends the `0x60c)-byte payload to the parent.

### APE: direct Title/Artist/Album proof

The APE vtable points to `CDecoderAPE::GetInfo` at `0x402870`. That method
requires its internal decoder and metadata objects, zeroes payload bytes
`+0x04..+0x60b`, and writes the leading DWORD value `8`. It then uses the
TagLib key strings in the executable:

- UTF-16 `Title` at `0x52e04c` -> payload `+0x0c`;
- UTF-16 `Artist` at `0x52e058` -> payload `+0x20c`;
- UTF-16 `Album` at `0x52e068` -> payload `+0x40c`.

Each destination is spaced by `0x200) bytes and copied with maximum-length
argument `0x1ff`. The same method writes two additional numeric DWORDs at
`+0x04` and `+0x08`; the first is obtained from internal property
`0x3f9`, while the second is property `0x3fa` multiplied by 1000. Their
semantic names are not established in this note.

### Other decoder GetInfo implementations

The fixed response length is consistent across the helper protocol, but
individual decoders construct their own numeric header:

- FLAC's GetInfo at `0x405830` copies exactly `0x183` DWORDs (0x60c bytes)
  from its object block beginning at `this+0x1c`; its Open routine stores
  `0x0b` at the first DWORD of that block.
- MPC's GetInfo at `0x406640` zeroes the 0x608 bytes after the first DWORD,
  writes marker `7`, and fills the next two DWORDs from object offsets
  `+0x44` and `+0x40`.
- Opus's GetInfo at `0x406ec0` writes marker `14`.
- TTA's GetInfo at `0x412f00` writes marker `15` and fills the next two
  DWORDs from object offsets `+0x18` and `+0x1c`.

This proves that the first DWORD is decoder-specific, but does **not** yet
prove what the marker enumerates. Do not call it a codec ID without
cross-checking the other decoder classes and registration metadata.

**Tags mapping consequence:** combine the APE payload writers above with the
main executable's already-observed GetInfo-to-source copy instructions:

- payload `+0x20c` -> source `+0x28` -> Tags inner `+0x28` = Artist;
- payload `+0x40c` -> source `+0x48` -> Tags inner `+0x48` = Album;
- payload `+0x0c` -> source `+0x68` -> Tags inner `+0x68` = Title.

The main client's Title/Artist/Album field inference is therefore now
binary-observed for the APE producer. Verify other decoder writers against
this slot convention rather than treating the main client's opaque copy
routine as the only evidence.


## Full service dispatch table: image and tagger commands (2026-12-13)

The primary dispatch table at VA `0x40a674` contains 13 DWORD handler pointers for command IDs 2 through 14. The audio commands 2–5 and mapping release command 10 were documented above. The additional confirmed mappings are:

| Command | Handler VA | Confirmed behavior | Evidence / boundary |
|---:|---:|---|---|
| 2 | `0x408308` | Open audio path | Calls `CAudioDecoders::Open` at `0x4044b0`; returns opaque 12-byte result on success. |
| 3 | `0x408735` | Close active audio decoder | Calls active decoder Close virtual at vtable `+0x08`. |
| 4 | `0x408ca9` | Get audio metadata/info | Calls active decoder GetInfo virtual at vtable `+0x10`; returns 0x60c bytes. |
| 5 | `0x408995` | Get next audio-data block | Calls active decoder GetData virtual at vtable `+0x0c` and routes PCM output through the shared-data callback. |
| 6 | `0x408562` | Open image decoder | Calls helper wrapper `0x407340`, whose failure logger uses the string `CImageDecoders::Open` at `0x52e718`. Stores a separate image-decoder object, distinct from the active audio decoder. |
| 7 | `0x408863` | Close image decoder | Invokes the image object's close/destructor path and clears its stored pointer. |
| 8 | `0x408e5c` | Get image information | Calls `0x418f10` on the active image object; its null-object error path names `CImageDecoders::GetInfo` at `0x52e730`. |
| 9 | `0x408b4e` | Get image pixel data | Calls image-data routine `0x4074f0`; it queries GDI+ image dimensions, locks pixel data, and uses the shared-data allocator/callback. A 16-byte descriptor is returned; individual DWORD meanings are not assigned here. |
| 10 | `0x408fd7` | Release shared-memory mapping | Releases mapped view/handle state. |
| 11 | `0x409118` | Read audio-file tags/properties | Calls `0x404d50`; log strings establish TagLib and WMF tagger read paths. The handler transports multiple fields. |
| 12 | `0x409664` | Write audio-file tags/properties | Calls `0x405020`; log strings establish TagLib and WMF tagger write paths. The request uses a bit mask for optional text fields; exact mask mapping remains open. |
| 13 | `0x409b99` | Two-string metadata operation | Reads two strings and calls `0x40f400`, returning its integer result. Exact public semantic name/result contract remains unknown. |
| 14 | `0x409d75` | Single-string metadata predicate | Reads one string and calls `0x40f710` with a one-byte output flag. The helper inspects a tag-related metadata record; exact public meaning remains unknown. |

### Image command separation

Commands 6–9 use a separate image-decoder pointer in the service state. They do not replace the audio-decoder object used by commands 2–5. This is a second service surface multiplexed over the same command stream. Image pixel bytes use the same 0x0f shared-memory negotiation path rather than copying the entire pixel buffer through the pipe.

### Tagger fallback evidence

The helper contains explicit log strings for:
- `getting tags with TagLib tagger...`
- `failed to get tags with TagLib tagger`
- `getting tags with WMF tagger...`
- `failed to get tags with WMF tagger`
- `successfully got tags with WMF tagger`
- `setting tags with TagLib tagger...`
- `failed to set tags with TagLib tagger`
- `setting tags with WMF tagger...`
- `failed to set tags with WMF tagger`
- `successfully set tags with WMF tagger`

Command 11 enters read helper `0x404d50`; command 12 enters write helper `0x405020`. These paths establish the two tagger backends and their attempted operations. The bit-mask-to-semantic-field mapping for command 12 and the exact command 13/14 contracts remain open. Do not invent names for those operations.



## Command 12 SetTags: field mask and input types (2026-12-13)

Handler `0x409664` reads a field mask, then conditionally reads each enabled value. The seven values are forwarded to the SetTags helper in the corresponding parameter order. The TagLib route converts the five text parameters to TagLib strings and calls the five string setters; the final two values are read as 32-bit integers and forwarded to the numeric setters. The WMF route forwards the same seven value positions using property selectors `1, 2, 4, 0x40, 0x20, 8, 0x10`.

The recovered mask is:

| Mask bit | Field | IPC value type | Internal setter position |
|---:|---|---|---|
| `0x01` | Title | string | first text field |
| `0x02` | Artist | string | second text field |
| `0x04` | Album | string | third text field |
| `0x40` | Genre | string | fourth text field |
| `0x20` | Comment | string | fifth text field |
| `0x08` | Year | 32-bit integer | first numeric field |
| `0x10` | Track | 32-bit integer | second numeric field |

The mask bits are tested individually in the command-12 handler. The value readers are not all the same: the first five use the string reader, while Year and Track use the integer reader. The TagLib route then converts those two numeric values through the integer-specific setter slots; the WMF route formats them as decimal strings before passing the corresponding WM attribute selectors. This ordering, the helper's virtual-call positions, and the standard TagLib setter API support the field names shown here. The TagLib API documents Title/Artist/Album/Comment/Genre as string setters and Year/Track as unsigned-integer setters: https://taglib.org/api/classTagLib_1_1Tag.html.

This identifies the **field mask and input types**. It does not establish the exact success/fallback policy between TagLib and WMF for every file type; keep that control-flow question separate from the mask mapping.



## Open response: 12-byte source-audio descriptor (2026-12-13 correction)

The audio Open request has two separate outputs:

1. The decoder manager's registry/type value, written through a separate output pointer.
2. A codec-owned 12-byte source-audio descriptor. `CAudioDecoders::Open`
   passes the descriptor pointer to the selected codec's virtual Open method.

The descriptor's field meanings are now established by the **WMF decoder's
media-type parser** and the **parent LoadSound conversion consumer**:

| DWORD | Descriptor offset in parent object | Meaning | Values |
|---:|---:|---|---|
| 0 | `+0x08` | source sample-format code | 1 = signed int8 PCM; 2 = signed int16 PCM; 3 = IEEE float32 |
| 1 | `+0x0c` | source channel-layout code | 1 = mono; 2 = stereo; 3 = six-channel 5.1; 4 = eight-channel 7.1 |
| 2 | `+0x10` | source sample rate | samples per second (Hz) |

This descriptor is exactly what the parent conversion initializer reads:
`LoadSound` at `0x1408f1c90` stores its incoming `CAudioDecoder*` in the
local context; `0x1408b4a40` then reads the QWORD at decoder object `+0x08`
(two codes) and the DWORD at `+0x10` (sample rate). The parent requests
float32 mono output at either 22050 or 16000 samples/s through a separate
target tuple. The decoder descriptor supplies the **source** format/layout/rate.

### Direct mapping in WMF and DirectShow Open

`CDecoderWMF::Open` at `0x41f890` calls the media-type parser
`0x41f6c0` with its 12-byte Open output pointer. The DirectShow Open
implementation also calls the **same parser** at `0x415fe2`, passing its
12-byte Open output pointer from `[ebp+0x10]`. Thus both generic Windows
decoder routes share the same media-type-to-source-descriptor conversion.

The parser writes:

- DWORD 0: source sample-format code. For `WAVE_FORMAT_PCM` it accepts
  16-bit samples and writes 2. For `WAVE_FORMAT_IEEE_FLOAT` it accepts
  32-bit samples and writes 3. For `WAVE_FORMAT_EXTENSIBLE`, it checks
  the subtype GUID and maps the corresponding supported 16-bit PCM or
  32-bit float representation to 2 or 3.
- DWORD 1: source channel-layout code. Channel counts 1, 2, 6 and 8 map
  to codes 1, 2, 3 and 4 respectively. Other counts are rejected by this
  helper.
- DWORD 2: sample rate copied from the media-type structure's sample-rate
  field.

The parser checks the extensible subtype GUIDs at static addresses
`0x5327d4` and `0x5327c4`, requires the expected extension size, and
validates the bit depth before writing the code. These are the same format
and channel codes used by the parent's 12-row conversion table in
`native-loadsound.md`.

### Cross-codec writer comparison

The already traced codec-specific writers agree with this descriptor layout:

| Codec | Open VA | Observed values / write shape | Cross-check |
|---|---:|---|---|
| APE | `0x4025a0` | DWORD 0 = 2; DWORD 1 = 1 or 2; DWORD 2 from property selector `0x3eb` | Fits signed-int16 PCM, mono/stereo, source rate. |
| FLAC | `0x405480` | Copies QWORD object `+0x10` and DWORD object `+0x18` | Copies the three descriptor DWORDs from its parsed stream-info storage; confirm individual producer fields if changing this path. |
| MPC | `0x406330` | DWORD 0 = 3; DWORD 1 = 1 or 2; DWORD 2 from parser state | Fits float32, mono/stereo, source rate. |
| Opus | `0x406b80` | DWORD 0 = 3; DWORD 1 = 1 or 2; DWORD 2 = `0xbb80` (48000) | Fits float32, mono/stereo, 48 kHz. |
| TTA | `0x412bf0` | DWORD 0 = 2; DWORD 1 = 1 or 2; DWORD 2 from parsed stream metadata | Fits signed-int16 PCM, mono/stereo, source rate. |
| WMF | `0x41f890` / parser `0x41f6c0` | Writes all three fields from the media type | Directly confirms all three field meanings and code maps. |
| DirectShow | `0x415930` / shared parser `0x41f6c0` at `0x415fe2` | Calls the same parser with its Open output pointer | Confirms DirectShow uses the same format/layout/rate descriptor writer. |

The codec manager's registry/type output remains separate; for example APE
registry type 6 writes sample-format code 2, while Opus registry type 12
writes sample-format code 3. Do not confuse either of those with the
source-format code at descriptor DWORD 0.

### Critical distinction from GetInfo

Command 4 `GetInfo` returns a different `0x60c)-byte payload. The APE
writer places Title, Artist and Album at payload offsets `+0x0c`,
`+0x20c), and `+0x40c). The parent consumes that payload as file/tag
metadata. It is not the 12-byte source-audio descriptor used by
`LoadSound`.

The earlier provisional claim that the Open descriptor's three fields
could not yet be named is superseded by this WMF parser + parent-consumer
dataflow. Remaining checks are whether every other codec and every generic
Windows fallback fills all three fields consistently, and how invalid or
unsupported media types interact with the `-2) retry result.

### Remaining Open descriptor work

1. Verify the three fields in the remaining Vorbis, WavPack and ZIP writers.
2. Verify generic MMF, QuickTime, DirectShow and ACM paths. The WMF parser
   shows the common schema, but some generic handlers may reject, defer, or
   leave a field unset.
3. Trace APE property selector `0x3eb`, MPC parser rate source, and TTA
   stream metadata back to their public source fields.
4. Trace the FLAC object's `+0x10) QWORD producer if exact field provenance
   is needed; the parent converter establishes how its three DWORDs are read.



## Generic Windows decoder retry conditions (2026-12-13)

The registry manager treats return `-2` as “discard this candidate and try
the next enabled matching registration”. It is **not** a blanket rule for
every Open failure. The generic decoders' observed retry branches differ:

| Decoder | Retry point | Condition visible in Open |
|---|---:|---|
| DirectShow | `0x415be3` | Open argument flag bit 0 is set and helper `0x416970` returns nonzero for the current media-type candidate. The helper inspects several 12-byte GUID/signature records; the exact product-level reason for yielding remains unspecified. |
| WMF | `0x41faf7` | Open argument flag bit 0 is set and a 12-byte media-type GUID/subtype record matches the static value at `0x52e3b4`. The routine releases the current media-type object before returning `-2`. |
| Media Foundation/MMF | `0x41b4a9` | The helper call `0x41a2f0` returns HRESULT `0x80040002`. Other negative HRESULTs use the ordinary error path rather than this retry code. |

These are code-path conditions, not statements that one backend is universally
preferred. The global registry order still determines which later candidate
is attempted next. In particular, the `-2` policy is opt-in per decoder
implementation and specific to the encountered media type/HRESULT.

The ACM and ZIP Open bodies have not yet been fully traced for their
12-byte descriptor production or retry behavior. Do not assume they share
the WMF/DirectShow parser solely because they occur later in the registry.

## Image command 9: exact descriptor and shared pixel buffer

The command-9 handler at `0x408b4e` calls image routine `0x4074f0` with a 16-byte descriptor output buffer. The image routine performs the following operations:

1. Requires the image object and its GDI+ image pointer.
2. Calls `GdipGetImageWidth` (`0x4f9210`) and `GdipGetImageHeight` (`0x4f920c`).
3. Computes a destination row stride as `((width * 4 + 0x3f) & ~0x3f)`, i.e. it rounds the width-times-four byte pitch up to a 64-byte boundary.
4. Requests a shared data region of `stride * height` bytes through `0x4076a0` / `0x407ae0`.
5. Writes the descriptor as four consecutive DWORDs:

| Descriptor offset | Written value | Confidence |
|---:|---|---|
| `+0x00` | image width in pixels | Directly copied from GdipGetImageWidth output |
| `+0x04` | image height in pixels | Directly copied from GdipGetImageHeight output |
| `+0x08` | destination row stride in bytes, 64-byte aligned | Directly calculated from width |
| `+0x0c` | constant `1` | Literal store; semantic label unknown |

The routine prepares a GDI+ `BitmapData` structure with the width, height, computed stride, pixel-format constant `0x21808`, the shared-memory pointer as `Scan0`, and a zero reserved field. It calls `GdipBitmapLockBits` with lock flags `5` (read plus user-supplied buffer), then calls `GdipBitmapUnlockBits` after the operation. The 16-byte descriptor is sent back to the parent separately from the actual pixel bytes. Thus the pipe carries metadata while the image data itself occupies the shared mapping.

The pixel-format value and the fourth descriptor DWORD are recorded as raw values here. Do not infer that the last DWORD is alpha/channel count or label it without tracing the parent-side consumer. Also keep the GDI+ pixel-format constant distinct from the returned descriptor's fourth DWORD.

## Command 13 and 14: partial input/output contracts

The handler contracts and helper control flow are now better bounded, but their external product/API names remain unproven.

### Command 13 (`0x409b99` -> `0x40f400`)

- Reads two string values from the IPC stream.
- Converts/normalizes them into internal string objects and constructs a 0x18-byte temporary record using `0x4a9e99`.
- Calls the record builder/check path `0x40cf90` with one string and `0x40eaf0` with the other.
- A further string-state check at `0x44f1c0` participates in the success path.
- Returns integer `0` on the successful path and `-1` on the failure path.

The helpers inspect/construct internal property-like records, but the exact semantic meaning of the two input strings and the return value is not established. Do not call this a tag comparison, format check, filename match, or other named operation without tracing its callers/consumers.

### Command 14 (`0x409d75` -> `0x40f710`)

- Reads one string and an output-byte pointer.
- Zeroes the output byte before evaluating the input.
- Builds/checks a 0x18-byte record using `0x40cf90`.
- On the successful record path, sets the output byte to `1` if any one of three tested pairs of record DWORDs are both nonzero; otherwise it writes `0`.
- Returns `0) through that successful path and `-1` on the invalid/early-failure path.

The three tested field pairs are at stack-local offsets `(-0x74,-0x60)`, `(-0x5c,-0x48)`, and `(-0x44,-0x30)` relative to the helper's frame. Their semantic identities are not yet mapped. Treat this as a low-level record predicate, not as a named "has tags"/"supports file" check.

### Remaining work

Find the parent-side callers and consumer of command 13/14 results. Trace the strings and property-record fields back to their producers. Until those are known, keep command 13 as a two-string integer-result operation and command 14 as a one-string boolean-output operation.

