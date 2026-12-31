# blood-walkz-lrc

Blood rewrite of `walkz-lrc` (stt2lrc): one audio file in, one `.lrc` out — Japanese
lines with their romaji on the same timestamp, English lines written once and never
romanised.

Status: Wave 0 (bootstrap and de-risk). Nothing is ported yet.

## Layout

- `blood/` — the Blood workspace (app binary + pipeline packages)
- `sidecar/` — unchanged Python ML sidecar (Demucs, faster-whisper, lindera romaji)
- `web/index.html` — unchanged web UI asset
- `cases/` — recorded gates copied from the reference repo: 253 CLI, 295 HTTP,
  4,883 unit cases and their fixtures
- `reference/` — the frozen Python original, unit-recording tooling and design docs
- `deploy/` — Linux deployment units (container, compose, quadlet/systemd)

## Build

Needs Blood 0.0.29 and Clang 16+ (Windows: `clang.exe` + `lld-link.exe`, VS Build
Tools; Linux: `clang`).
