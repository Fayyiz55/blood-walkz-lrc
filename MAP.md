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
`python tools/cli_replay.py build/stt2lrc.exe` replays the 253 CLI recordings; the
remaining 146 need the job engine and the Python sidecar (romaji).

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

## WSL helper venv

`~/.venv-fugashi` (python3.14 + fugashi + unidic-lite) exists in WSL to record
romaji-dependent data; it is not part of the project build.

## Next

1. `audio` (ffprobe/ffmpeg; `tools/gen_audio_cases.py`).
2. `sidecar-client` and `jobs` engine (job wire shape, stages, cache digest,
   LRCLIB lookup, sidecar protocol).
3. `app`: CLI/`setup`/`config` (253 cases) and HTTP app (295 cases: router,
   multipart, validators, settings, OpenAPI, file ranges, static page).
4. Deploy (`deploy/` Containerfile/compose/quadlet), `test.sh`/`test.ps1`, CI.
