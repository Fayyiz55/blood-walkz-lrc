#!/usr/bin/env python3
"""Smoke-test the Python sidecar daemon over its JSON-lines stdio protocol.

Checks the handshake (`ready`), `ping`, and the text ops the app needs
(`romaji`, `needs_romaji`) with the sidecar venv at `sidecar/.venv`
(or `$STT2LRC_SIDECAR_PYTHON`). Runs on Windows and POSIX.

    python tools/sidecar_smoke.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDECAR = ROOT / "sidecar"


def venv_python() -> Path:
    override = os.environ.get("STT2LRC_SIDECAR_PYTHON")
    if override:
        return Path(override)
    if os.name == "nt":
        return SIDECAR / ".venv" / "Scripts" / "python.exe"
    return SIDECAR / ".venv" / "bin" / "python"


def main() -> int:
    python = venv_python()
    if not python.is_file():
        print(f"no sidecar python at {python} (set STT2LRC_SIDECAR_PYTHON)", file=sys.stderr)
        return 2
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SIDECAR)
    child = subprocess.Popen(
        [str(python), "-m", "stt2lrc_sidecar"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        env=env,
    )

    def read() -> dict:
        line = child.stdout.readline()
        if not line:
            raise SystemExit("sidecar closed its stdout")
        return json.loads(line)

    def call(request_id: int, op: str, args: dict) -> dict:
        child.stdin.write(json.dumps({"id": request_id, "op": op, "args": args}, ensure_ascii=False) + "\n")
        child.stdin.flush()
        while True:
            reply = read()
            if reply.get("id") == request_id:
                return reply

    ready = read()
    assert ready.get("event") == "ready" and ready.get("protocol") == 1, ready
    checks = [
        ("ping", {}, {"pong": True}),
        ("romaji", {"text": "待って"}, {"romaji": "matte"}),
        ("needs_romaji", {"text": "hello"}, {"needs": False}),
        ("similarity", {"original": "待って", "candidate": "matte"}, None),
    ]
    failed = 0
    for index, (op, args, want) in enumerate(checks, start=1):
        reply = call(index, op, args)
        ok = reply.get("ok") is True
        if ok and want is not None:
            ok = reply.get("result") == want
        print(f"{'ok' if ok else 'FAIL'} {op}: {reply.get('result', reply.get('error'))}")
        if not ok:
            failed += 1
    child.stdin.close()
    child.wait(timeout=10)
    print(f"sidecar smoke: {len(checks) - failed}/{len(checks)} passed (python {ready.get('python')})")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
