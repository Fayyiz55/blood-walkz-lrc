#!/usr/bin/env python3
"""Replay the recorded CLI cases against a stt2lrc binary.

Cross-platform stand-in for `rust-anything app replay` on the CLI half:
each `<name>.toml` names args, the expected exit code and an optional input
directory (`fs.base`); `<name>.stdout` / `<name>.stderr` hold the expected
streams where `[..]` matches anything, and `<name>.out/` holds files expected
in the sandbox afterwards.

    python tools/cli_replay.py build/stt2lrc.exe
    python tools/cli_replay.py build/stt2lrc -k romaji --max-fail 20
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "cases" / "app-cases"


def matches(recorded: str, actual: str) -> bool:
    # Recordings contain both LF and CRLF files; normalise CRLF only (lone CR is
    # the CLI's progress line and stays significant).
    recorded = recorded.replace("\r\n", "\n")
    actual = actual.replace("\r\n", "\n")
    parts = [re.escape(part) for part in recorded.split("[..]")]
    return re.fullmatch(".*?".join(parts), actual, re.DOTALL) is not None


def read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def clean_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("STT2LRC_") or key == "PORT":
            del env[key]
    return env


def run_case(binary: str, stem: Path) -> list[str]:
    case = tomllib.loads(stem.with_suffix(".toml").read_text(encoding="utf-8"))
    args = case.get("args", [])
    want_code = case.get("status", {}).get("code", 0)
    sandbox = Path(tempfile.mkdtemp(prefix="stt2lrc-cli-"))
    failures: list[str] = []
    try:
        base = case.get("fs", {}).get("base")
        if base:
            src = CASES / base
            if src.is_dir():
                shutil.copytree(src, sandbox, dirs_exist_ok=True)
        try:
            proc = subprocess.run(
                [binary, *args],
                cwd=sandbox,
                env=clean_env(),
                capture_output=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return ["timeout"]
        actual_out = proc.stdout.decode("utf-8", errors="replace")
        actual_err = proc.stderr.decode("utf-8", errors="replace")
        if proc.returncode != want_code:
            failures.append(f"exit {proc.returncode} != {want_code}")
        exp_out = stem.with_suffix(".stdout")
        exp_err = stem.with_suffix(".stderr")
        want_out = read_text(exp_out) if exp_out.exists() else ""
        want_err = read_text(exp_err) if exp_err.exists() else ""
        if not matches(want_out, actual_out):
            failures.append(f"stdout {actual_out[:160]!r} != {want_out[:160]!r}")
        if not matches(want_err, actual_err):
            failures.append(f"stderr {actual_err[:200]!r} != {want_err[:200]!r}")
        out_dir = stem.with_name(stem.name + ".out")
        if out_dir.is_dir():
            for f in sorted(p for p in out_dir.rglob("*") if p.is_file()):
                rel = f.relative_to(out_dir)
                got = sandbox / rel
                if not got.is_file():
                    failures.append(f"missing file {rel}")
                elif got.read_bytes() != f.read_bytes():
                    failures.append(f"file {rel} differs")
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", nargs="?", default=str(ROOT / "build" / "stt2lrc"))
    parser.add_argument("-k", default="")
    parser.add_argument("--max-fail", type=int, default=10)
    opts = parser.parse_args()
    binary = opts.binary
    if not Path(binary).is_file():
        print(f"no binary at {binary}", file=sys.stderr)
        return 2
    tombstones = sorted(CASES.glob("*.toml"))
    names = [p for p in tombstones if p.name not in ("rust-anything.json",)]
    total = 0
    passed = 0
    shown = 0
    failed_names = []
    for toml in names:
        if opts.k not in toml.name:
            continue
        total += 1
        fails = run_case(binary, toml.with_suffix(""))
        if not fails:
            passed += 1
        else:
            failed_names.append(toml.name)
            if shown < opts.max_fail:
                shown += 1
                print(f"FAIL {toml.name}: {'; '.join(fails)[:400]}")
    print(f"cli: {passed}/{total} passed, {total - passed} failed")
    if failed_names and opts.max_fail <= 10:
        print("failed:", " ".join(n[:-5] for n in failed_names[:30]))
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
