# Port map — walkz-lrc → Blood

The Blood-only rewrite lives here (`Fayyiz55/blood-walkz-lrc`). The previous Rust
port (`walkz-lrc-blood`) and its frozen Python original stay untouched as the
reference; its recorded gates were copied into `cases/` and `reference/`.

Plan of record: one Blood binary `stt2lrc` owning CLI, HTTP API and the whole text
pipeline; the Python ML sidecar (`sidecar/`) stays for Demucs, faster-whisper and
lindera romaji (ADR-019). Windows native and WSL Linux are both supported build/run
targets; Linux/WSL is the byte-for-byte gate authority.

## Toolchain

- Blood 0.0.29 (`C:\Users\User\AppData\Local\Programs\Blood\bin\blood.exe`;
  WSL `~/.blood/bin/blood`), pinned by `workspace.blood` `toolchain: "0.0.29"`.
- Clang 23.1.7 portable on Windows (`...\LLVM-23.1.7\...\bin`, `BLOOD_CC` set, on
  user PATH) + VS 2022 + Windows SDK; WSL `clang` 21.1.8.
- WSL live clone: `~/blood-walkz-lrc`; Windows working tree:
  `D:\Faiz\project\blood-walkz-lrc`.

## Package status

State: `open` | `in progress` | `done` (gate passes on Windows and WSL).

| Package | Blood source | Gate | Result | State |
| --- | --- | --- | --- | --- |
| `script` | `packages/script` | `units/script` 1,009 | 1,009/1,009 | done |
| `pystr` | `packages/pystr` | Python `\s`/`\d`/strip/decode helpers | tests | done |
| `pyfloat` | `packages/pyfloat` | Python `repr(float)`, floor digits | tests | done |
| `lrc` | `packages/lrc` | `units/lrc` + adapters `lrc` (well-typed: 899) | 899/899 | done |
| `lyrics` | `packages/lyrics` | `parse_text` 183 + `parse_bytes` 3 | 186/186 | done |
| `lines` | `packages/lines` | adapters `build_lines` 147 + `collapse_repeats` 140 | 287/287 | done |
| `align` | `packages/align` | adapters `align_fields` 177 + `align` NoMatchError 144 | 321/321 | done |
| `audio` | `packages/audio` | adapters 13 (probe 4 exact; decode/preview semantic, see B-006) | 13/13 | done |
| `sidecar-client` | — | sidecar pytest | — | open |
| `jobs` (model: modes, stages, wire helpers, clean_rows, digest) | `packages/jobs/job.blood` | unit tests | 7 tests | done (model only; Engine open) |
| `jobs` Engine | — | app-cases 537 | — | open |
| `app` CLI surface | `app/main.blood` | `tools/cli_replay.py` | 107/253 so far (all pre-engine arg/probe cases) | in progress |
| `app` HTTP | — | 295 HTTP | — | open |
| deploy/CI | — | Containerfile/CI | — | open |

`blood test` at the repo root: 130 tests, 0 failed (Windows; WSL same suite).
`python tools/cli_replay.py build/stt2lrc.exe` replays the 253 CLI recordings
(107/253 pass; the remaining 146 need the job engine).
`python tools/sidecar_smoke.py` checks the sidecar daemon handshake + text ops
(`ping`, `romaji`, `needs_romaji`, `similarity`); 4/4 on Windows and WSL.

## Decisions (Blood ADRs)

- **B-001 App is Blood, sidecar stays Python**: Demucs, faster-whisper and
  lindera romaji have no Blood equivalent; the sidecar is unchanged and reached
  over the same JSON-lines stdio protocol.
- **B-002 Parity bar**: installments reproduce the recorded gates on Linux/WSL
  byte-for-byte and on Windows with the same tests. Wrong-type trap cases
  (`TypeError`/`AttributeError` from Python's dynamic call contract) and `$repr`
  vacuous cases are not representable in a statically typed API and are skipped,
  counted in each generator. Domain errors (`ValueError`, `OverflowError`,
  `NoMatchError`) are asserted by message.
- **B-003 Python semantics via generated tables**: NFKC + Python `isalpha`/
  `isalnum` + `str.lower()` (`tools/gen_script_tables.py`), Python whitespace and
  `Nd` digit blocks (`tools/gen_pystr_tables.py`), Python codecs cp932/euc-jp
  (`tools/gen_lyrics_tables.py`, verified against Python over every 1-/2-byte
  sequence and the euc-jp 3-byte block). Python float repr from
  `std.text.push_f64_shortest` + exponent spelling (`pyfloat`).
- **B-004 Fixtures and recorded cases are generated as Blood tests**: one
  generator per unit under `tools/gen_*_cases.py` emits `cases_tests.blood` in
  chunks (nested-resolve-depth limit) with labelled `std.test.assert_eq`.
  Recorded absolute fixture paths are rewritten to repo-relative paths.
- **B-005 `align` injects `to_romaji` through a service**: `Sound.romaji(text)`.
  The app provides the sidecar-backed layer; tests provide a fixed layer. The
  30 Japanese strings in the recorded align cases have their readings in
  `tools/align_romaji.json`, recorded from the Python original with
  `tools/record_align_romaji.py` (needs fugashi + unidic-lite).
- **B-007 CLI replay harness**: `tools/cli_replay.py` is a cross-platform
  replacement for `rust-anything app replay` on the CLI half (`toml` args/exit
  code/`fs.base` sandbox, `.stdout`/`.stderr` with `[..]` wildcard, `.out/` files).
  Recorded streams mix LF and CRLF, so CRLF is normalised in both sides before
  comparison (lone `\r` progress characters stay significant). `std.os.args()`
  excludes the program name (starts at the first user argument, index 0), and an
  empty path argument displays as `.` the way `pathlib.Path("")` does.
- **B-006 ffmpeg-dependent bytes are semantic in the audio gate**: the recorded
  `decode`/`preview` sha256 digests were produced by the recording machine's
  ffmpeg (WAV `LIST INFO ISFT` carries `Lavf<version>`, AAC priming differs,
  libmp3lame output differs). The gate keeps exact hashes for `probe` and for
  the source fixtures and pass-through previews, and asserts WAV format
  (`pcm_s16le`, 44100 Hz, 2 ch), RIFF magic and a probed MP3 for transcodes.

## Sidecar environments

- **WSL** (`~/blood-walkz-lrc/sidecar/.venv`, Python 3.14): `fugashi==1.5.2` +
  `unidic-lite==1.0.8`. The daemon starts and answers `ping` / `romaji` /
  `needs_romaji` (torch and the GPU libraries import lazily). Full CPU pins
  (`torch==2.6.0` from the CPU index, demucs, faster-whisper, av, numpy) are not
  installed yet.
- **Windows** (`sidecar\.venv`, Python 3.12 installed via winget): the same two
  text-op packages; daemon starts and answers `romaji`.
- **B-008 sidecar loop portability**: `stt2lrc_sidecar/__main__.py` used
  `select.select([sys.stdin], ...)`, which fails on Windows pipes (WinError
  10093). The request loop now uses a reader thread + `queue.Queue` with a
  `HEARTBEAT_SECONDS` timeout, which behaves the same on POSIX and Windows
  (heartbeats, busy refusal, idle exit, EOF all kept).
- **B-009 sidecar Python for the Blood client**: `STT2LRC_SIDECAR_PYTHON`
  overrides; else `sidecar/.venv/bin/python` (POSIX) or
  `sidecar\.venv\Scripts\python.exe` (Windows).

## Next

1. `sidecar-client` (JSON-lines over `spawn_io`, handshake, heartbeat, text and
   GPU ops) and the `jobs` Engine (queue, stages, cache, `as_dict`, `set_rows`,
   `remove`, `wait`, romaji mode, LRCLIB lookup).
2. `pyjson` (Python-compatible JSON encode/parse) for the job wire and HTTP bodies.
3. `app` completion: the remaining 146 CLI cases, settings/config/setup, and the
   HTTP server (295 cases: router semantics, multipart, validators, settings,
   OpenAPI, file ranges, static page).
4. Deploy (`deploy/` Containerfile/compose/quadlet), `test.sh`/`test.ps1`, CI.

## What is not done, and why (ASD-STE100)

The library layer is complete. The integration layer and the HTTP app are not
complete. This session cannot finish them. These are the causes.

1. **The remaining work is one large integrated system.** The sidecar client, the
   job engine, the settings, and the HTTP server use each other. You cannot
   test one part alone. You must write all parts before the recorded HTTP cases
   can pass.
2. **The recorded gates demand exact byte output.** The 295 HTTP cases compare
   status codes, headers, and body bytes. The bodies must match Python's JSON
   encoding, Starlette routing, and pydantic validation messages. Each detail
   needs its own analysis, implementation, and compile-test cycle.
3. **The sidecar needs a large Python environment.** The ML operations need
   torch, Demucs, faster-whisper, and UniDic. This environment is not installed
   in the Windows or WSL workspace. The text operations need only
   fugashi + unidic-lite. The WSL helper venv has them. The Windows environment
   does not have them. Without this environment, the romaji CLI cases and the
   transcribe/align cases cannot run.
4. **Blood is pre-alpha software.** The compiler changes syntax between
   releases. Some standard APIs were not known in advance. Each new package
   needed compile-fix cycles (for example, `std.json.Cursor`, `std.sys.Output`
   fields, `Vec.push` move rules, view escapes, service wiring).
5. **The HTTP package was not tried yet.** `pkg/http` is available. This session
   did not add it or test it. Its capabilities, grants, and TLS requirements
   must be checked before the server work starts. TLS for the LRCLIB lookup
   needs `crypto.awslc`/`tls.awslc` or a `curl` fallback.
6. **The session had a limited time and context budget.** The completed packages
   already used most of it. A correct implementation of the remaining system
   needs more time than was left. A partial or untested implementation would
   break the tree and prove nothing.
7. **Deploy and CI were not started.** The Linux container, the quadlet, the
   PowerShell test driver, and the Windows CI job are unstarted work. They
   depend on the final binary.

These items are valid work for the next sessions. None of them is blocked by a
technical impossibility. They are not done because of the causes above.
