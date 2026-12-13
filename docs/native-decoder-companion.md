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
