# AI Continuation Handoff — Similarity

> **Purpose:** quick-start handoff for the next AI session. This document is the current status/entry point; it does not replace the detailed reverse-engineering record in [AI_HANDOFF_PRECISE.md](https://github.com/LillyTools/Similarity/blob/main/docs/AI_HANDOFF_PRECISE.md).

## Snapshot (2026-12-13)

- Repository: [LillyTools/Similarity](https://github.com/LillyTools/Similarity)
- Default branch: `main`
- Implementation baseline inspected (before the handoff-only commits): [`4de1d78582d0`](https://github.com/LillyTools/Similarity/commit/4de1d78582d20fefb7632949aa7ce353ccc1a04d). The handoff files and README were committed afterward without code changes; always check the live `main` HEAD before resuming.
- Latest observed Actions run for that commit: [Python tests — run 48960967047](https://github.com/LillyTools/Similarity/actions/runs/48960967047). Both Python 3.10 and 3.12 jobs completed successfully. The current README test inventory reports 230 passing tests.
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

The user has now supplied `Decoder.exe`, which static inspection identifies as a genuine GAR Similarity Interprocess Decoder. Its internal string says version 2.5.0 and its PDB path is under `Similarity\\Decoder.Win`. This is a major lead, but not yet proven to be the exact child launched by the analyzed 2.5.1.2415 main executable: the main client constructs a sibling `_log.exe` path. See [native-decoder-companion.md](native-decoder-companion.md). Keep the original `Decoder.exe` name and hash; do not rename or assume exact compatibility.

First priority with that companion binary:

1. Record its size, SHA-256, PE architecture and version metadata.
2. Recover extension-to-decoder matching, decoder-module loading, backend priority and failed-open fallback.
3. Trace the producer side of the named-pipe protocol already documented in `native-loadsound.md`.
4. Resolve the 12-byte Open response block only from its actual producer/consumers; do not label it as a codec ID without proof.
5. Identify the semantic names/order of the three opaque GetInfo metadata buffers, if the companion code establishes them.
6. Update the detailed handoff and add focused regression tests for any recovered behavior.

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

Start by checking the live `main` HEAD and latest Actions run. Then check whether `Similarity_log.exe` from the matching 2.5.1.2415 installation is available. If it is not, continue only with black-box/oracle work that does not require inventing decoder behavior. The detailed reverse-engineering history is in [AI_HANDOFF_PRECISE.md](https://github.com/LillyTools/Similarity/blob/main/docs/AI_HANDOFF_PRECISE.md).
