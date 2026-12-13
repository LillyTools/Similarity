# AI Continuation Handoff — Similarity

> **Purpose:** quick-start handoff for the next AI session. This document is the current status/entry point; it does not replace the detailed reverse-engineering record in [AI_HANDOFF_PRECISE.md](https://github.com/LillyTools/Similarity/blob/main/docs/AI_HANDOFF_PRECISE.md).

## Snapshot (2026-12-13)

- Repository: [LillyTools/Similarity](https://github.com/LillyTools/Similarity)
- Default branch: `main`
- Implementation baseline inspected (before the handoff-only commits): [`4de1d78582d0`](https://github.com/LillyTools/Similarity/commit/4de1d78582d20fefb7632949aa7ce353ccc1a04d). The handoff files and README were committed afterward without code changes; always check the live `main` HEAD before resuming.
- Latest verified Actions run for the current code changes: [Python tests — run 49087143122](https://github.com/LillyTools/Similarity/actions/runs/49087143122). Python 3.10: 231 passed; Python 3.12: 231 passed. Always re-check the live HEAD and latest run before resuming.
- User-provided reference executable: `Similarity.exe`, 15,217,392 bytes, SHA-256 `dd27b13c2f38a9c33bcf875c9c830f18edebed82c3edb0833122b7322bb95846`. Its PE version strings identify Similarity 2.5.1.2415.

## Read these first

1. This file — current status and next steps.
2. [README.md](https://github.com/LillyTools/Similarity/blob/main/README.md) — package scope, module map and setup.
3. [AI_HANDOFF_PRECISE.md](https://github.com/LillyTools/Similarity/blob/main/docs/AI_HANDOFF_PRECISE.md) — detailed evidence log, recovered formulas, native offsets and unresolved questions.
4. [native-loadsound.md](https://github.com/LillyTools/Similarity/blob/main/docs/native-loadsound.md) — decoded-PCM conversion and decoder process protocol.
5. [native-tag-comparison.md](https://github.com/LillyTools/Similarity/blob/main/docs/native-tag-comparison.md) — Tags fields, weights and metadata provenance.

Do not repeat the already documented reverse engineering from scratch. Extend the evidence log with new findings and preserve its confidence labels: `[BINARY-OBSERVED]`, `[OFFICIAL-DOC]`, `[INFERENCE]`, and `[UNKNOWN]`.

## What exists now

This repository is an independent Python research implementation, not the original Similarity source code.

- Shared LoadSound-style input preparation from **already decoded PCM**: source-format conversion, mono downmix, integer/fractional resampling and activity-start selection.
- Separate joined reference pipelines for Content and Precise: `content_features.py` and `precise_features.py`.
- Precise feature path: 4096/2048 CFFT reference, twelve BuildBarks byte descriptors, and PrecisePrecalculate's default 300-sample window.
- Comparison stages: the 23-part path and bidirectional 12-slot path are independently implemented.
- Tags uses a separate UTF-16 substring-matching path. Content is a separate three-feature weighted-RMS path. Do not merge or conflate Tags, Content and Precise.
- The Python tests are green on Python 3.10 and 3.12 in the latest observed Actions run.

Important boundaries:

- The public high-level APIs start from decoded PCM. They do **not** open compressed audio files, launch the original decoder helper, or reproduce its codec selection.
- The independently authored OpenCL implementation has not been validated on the user's actual GPU/driver.
- The native IPP/AVX low-bit parity and end-to-end score parity with the original application are not established.
- Do not describe the original Precise algorithm as fully reconstructed.

## New verification of the supplied executable

The Library artifact supplied for this project was inspected as a file, not executed.

- PE32+ Windows GUI executable, x86-64, 11 sections; image base `0x140000000`.
- PE timestamp: 2021-11-17 20:13:43 UTC. Treat this as a PE build timestamp, not a release date.
- CLR/.NET runtime directory is empty; it is a native executable.
- Version resources/strings report FileVersion and ProductVersion `2.5.1.2415`.
- The resource section is approximately 0.46 MiB and contains ordinary resource data. A scan found no valid nested PE executable in that resource section. This supports treating the supplied file as the main client, not as a bundle containing the decoder helper; it is not a proof that no proprietary packed payload exists anywhere.
- The main client starts a companion executable by adding `_log.exe` to its own basename. For this client, the expected companion filename is therefore `Similarity_log.exe`.

The binary hash above is the identity of the exact file inspected in this session. Re-check the hash if a different copy is supplied; addresses and behavior must not be assumed identical across versions.

## Current blocker and next work

The supplied `Decoder.exe` has now been traced to its IPC service, shared-memory negotiation and decoder registry. It is a genuine Similarity Interprocess Decoder; its exact startup shape and commands 2–5/10 match the parent-side protocol. Its actual registry order, extension tokens and `-2` retry behavior are recorded in [native-decoder-companion.md](native-decoder-companion.md).

Commands 2–12 are now mapped at the service-operation level. Commands 6–9 are a separate image-decoder surface; commands 11–12 are TagLib/WMF tag read/write paths. Commands 13–14 have only partial contracts and must not be given invented public names. The APE GetInfo writer also confirms the Tags field mapping (Title/Artist/Album) at the binary level.

Current remaining work is narrower:

1. Verify the 12-byte Open descriptor across remaining codecs (Vorbis, WavPack, ZIP and generic WMF/MMF/QuickTime/DirectShow/ACM). Its schema is now established: sample format code, channel layout code, sample rate Hz. WMF Open writes it directly from media type and LoadSound consumes it from the parent decoder object.
2. Trace parent-side consumers of command 13 and 14 and identify the producer meaning of their 0x18-byte records.
3. Verify image command 9 descriptor consumption on the parent; child-side descriptor layout and shared-memory allocation are now documented.
4. Compare all decoder GetInfo writers against the confirmed APE convention: Title at +0x0c, Artist at +0x20c, Album at +0x40c. Check generic Windows decoders separately. Child-side layout is now width, height, 64-byte-aligned stride, constant 1; pixel data is in shared memory. The last field's semantics and the parent-side pixel interpretation remain unconfirmed.
5. Characterize the precise TagLib/WMF attempt and fallback policy for command 12 across file types.
6. Check codec-specific Open return values and wildcard fallback coverage across the remaining generic decoders.
7. Check the actual deployed `Similarity_log.exe` path/version. The uploaded `Decoder.exe` is internally version 2.5.0; do not rename it or assume exact release compatibility.

Resolved this turn: command 12's mask bits map to Title (0x01), Artist (0x02), Album (0x04), Genre (0x40), Comment (0x20), Year (0x08) and Track (0x10). The first five values are strings; Year and Track are 32-bit integers. See [native-decoder-companion.md](native-decoder-companion.md).

If the companion executable cannot be obtained, do not guess the codec policy. Continue with controlled black-box tests through the official scripting API, comparing one changed factor at a time (codec, gain, leading/trailing silence, offset, channel layout, sample rate and duration). Record the exact application version, input properties and returned Tags/Content/Precise values separately.

For GPU work, obtain real execution evidence from the target device; a source-level syntax check is not runtime validation.

## Working rules

- Keep implementations independent; do not copy vendor source, embedded OpenCL source, or decompiled proprietary code into this repository.
- Cite exact source file links in future notes, not just the repository root.
- Keep observed facts separate from inferences and unknowns.
- Do not claim successful runtime/build/test execution unless the relevant command or CI result actually ran.
- After code changes, run `python -m pip install -e ".[test]"` and `python -m pytest -q`; keep CI on Python 3.10 and 3.12.
- Update this handoff whenever the current blocker, verified commit, test result or required artifact changes.

## First instruction to the next AI

Start by checking the live `main` HEAD and latest Actions run. Read [native-decoder-companion.md](native-decoder-companion.md). Commands 2–12 are already mapped at the service-operation level. Next verify the Open descriptor across remaining codec writers, compare GetInfo text buffers across decoders, and trace command 13/14 consumers. Do not conflate the 12-byte Open source descriptor with the 0x60c GetInfo metadata payload. Check for the exact deployed `Similarity_log.exe` but do not block static progress on it. The APE decoder's GetInfo writer has now confirmed the Tags semantic mapping. See [native-tag-comparison.md](native-tag-comparison.md). The detailed reverse-engineering history is in [AI_HANDOFF_PRECISE.md](https://github.com/LillyTools/Similarity/blob/main/docs/AI_HANDOFF_PRECISE.md).
