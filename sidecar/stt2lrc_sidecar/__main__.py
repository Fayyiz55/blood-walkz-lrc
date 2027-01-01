"""The sidecar's entry point: handshake, request loop, heartbeat, idle exit.

Run as `python -m stt2lrc_sidecar`. It speaks JSON Lines on stdout and owns three
GPU operations. Everything else about the app is Rust's.

Two behaviours are load-bearing rather than cosmetic:

* **The heartbeat keeps ticking during a request.** Inference runs on a worker
  thread while the loop below stays in `select` on stdin, so a 17 s transcription
  still produces heartbeats. Rust treats 45 s of silence as a dead child; if the
  heartbeat stopped during work, every long song would look like a crash.
* **A second request while one is in flight is refused, not queued.** `separate`
  writes a fixed `vocals.wav` into its workdir (trap 12), and two concurrent
  separations into the same directory would corrupt each other's stem. Rust
  serialises already; this is the belt to that braces.

The idle exit is 60 s with no request (ADR-065), well above the app's 0.2 s poll,
and it announces itself (`{"event":"bye","reason":"idle"}`) before `os._exit(0)`
so Rust sees a clean EOF rather than a signal. Back-to-back songs inside the
minute stay warm; a song after a pause pays the measured 9-12 s of import and
load, and in exchange the card is free a minute after the last request.
"""

from __future__ import annotations

import os
import select
import sys
import threading
import time

from . import ops, probe
from .cache import models_cached
from .protocol import (
    PROTOCOL,
    Writer,
    configure_libraries,
    install_stdout_guard,
    reply_for,
)

# How long with no request before the process exits. A minute keeps a batch warm
# and still leaves the card cold a minute later (ADR-065).
IDLE_SECONDS = 60.0

# How often to prove the process is alive while it waits, or works.
HEARTBEAT_SECONDS = 15.0

# The operations this process serves. Everything else is a BadRequest.
OPS = {
    "separate": ops.op_separate,
    "detect_language": ops.op_detect_language,
    "transcribe": ops.op_transcribe,
    # Text ops (ADR-019): no GPU, but the same pipe. `romaji` is here because
    # lindera cannot supply `feature.kana`; the others travel with it because
    # they share the analyser.
    "romaji": ops.op_romaji,
    "romaji_split": ops.op_romaji_split,
    "romaji_fill": ops.op_romaji_fill,
    "similarity": ops.op_similarity,
    "needs_romaji": ops.op_needs_romaji,
    "ping": lambda _args: {"pong": True},
}


def _models_cached() -> dict:
    """The cache check, kept as a name for the handshake's callers.

    The check itself lives in `cache.py` so the daemon and the one-shot probe
    cannot disagree about which weights are on disk (ADR-065).
    """
    return models_cached()


def _rss_mb() -> float | None:
    """Resident size, for the heartbeat. Best effort: no /proc means no number."""
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        return None
    return None


def _devices() -> dict:
    """What torch sees, for the ready handshake.

    `device` is the ASR-side answer (`cuda`/`rocm`/`mps`/`cpu`); `gpu`, `vram_gb`
    and `vram_free_gb` are only meaningful for a CUDA card and stay absent
    otherwise, as they always have. `cores` and `ram_gb` are the other half of
    ADR-062's `setup` table. Every probe is defensive: an old torch without
    `torch.backends.mps`, or a wheel without `torch.version.hip`, simply misses
    that rung of the ladder rather than raising in the handshake.

    `vram_free_gb` exists because ADR-063's fit mark cannot be computed from the
    total. A total-VRAM answer says `large-v3` fits every 8 GB card, including one
    that is already holding 7 GB of something else. If torch cannot answer, the key
    stays absent: a zero would read as "the card is full" and mark everything too
    large, which is the one wrong answer a missing probe must not become.
    """
    out = {"device": ops._device(), "cores": os.cpu_count(), "ram_gb": probe.ram_gb()}
    try:
        import torch

        if torch.cuda.is_available():
            out["gpu"] = torch.cuda.get_device_name(0)
            out["vram_gb"] = round(
                torch.cuda.get_device_properties(0).total_memory / (1024**3), 2
            )
            free = ops._vram_free_gb()
            if free is not None:
                out["vram_free_gb"] = round(free, 2)
    except Exception:
        pass
    return out


class Server:
    """The request loop: one request at a time, heartbeats throughout."""

    def __init__(self, writer: Writer) -> None:
        self.writer = writer
        # Writers serialise themselves (protocol.Writer.lock), so no lock is kept
        # here. `busy` is a plain bool: the reader sets it before spawning the
        # worker and the worker clears it in a `finally`, and a single-word
        # assignment is atomic under the GIL, so a torn read is not possible.
        self.busy = False
        self.last_activity = time.monotonic()

    def run(self) -> None:
        # A reader thread feeds a queue, and the main loop waits on the queue with
        # a HEARTBEAT_SECONDS timeout. The earlier loop used `select` on fd 0:
        # that works on POSIX pipes and fails on Windows (WinError 10093), so the
        # Windows sidecar could never start its request loop. The reader reads raw
        # fd 0 (not `sys.stdin.readline()`, whose own buffer would hide a second
        # line in the same pipe chunk) and frames UTF-8 lines itself.
        import queue as _queue

        lines: _queue.Queue = _queue.Queue()

        def reader() -> None:
            buffer = b""
            while True:
                try:
                    chunk = os.read(0, 1 << 16)
                except OSError:
                    chunk = b""
                if not chunk:
                    # EOF: the app closed the pipe, so it is going away.
                    lines.put(None)
                    return
                buffer += chunk
                while b"\n" in buffer:
                    raw_line, buffer = buffer.split(b"\n", 1)
                    try:
                        line = raw_line.decode("utf-8").strip()
                    except UnicodeDecodeError:
                        line = ""
                    if line:
                        lines.put(line)

        threading.Thread(target=reader, daemon=True).start()
        while True:
            try:
                item = lines.get(timeout=HEARTBEAT_SECONDS)
            except _queue.Empty:
                self._heartbeat()
                # Only idle when nothing is running. `last_activity` is stamped
                # when a request arrives, so a single inference longer than
                # IDLE_SECONDS would otherwise be killed mid-run -- the exit
                # would look like a crash to Rust, and the work already done
                # would be lost. The heartbeat keeps the app informed either way.
                if not self.busy and time.monotonic() - self.last_activity >= IDLE_SECONDS:
                    self.writer.event("bye", reason="idle")
                    # `os._exit` because torch may hold worker threads that would
                    # otherwise delay or refuse interpreter shutdown.
                    os._exit(0)
                continue
            if item is None:
                return
            self.last_activity = time.monotonic()
            if self.busy:
                self._refuse_busy(item)
                continue
            self.busy = True
            worker = threading.Thread(target=self._serve, args=(item,), daemon=True)
            worker.start()

    def _serve(self, line: str) -> None:
        # No lock around the work, and that is the point: `separate` and
        # `transcribe` run for seconds to minutes on the GPU, while the reader
        # thread must keep emitting heartbeats from the same pipe. Serialising
        # writes (`Writer.lock`) is enough -- the requests themselves are already
        # serialised by the `busy` flag. Holding a lock here would instead stall
        # the heartbeat for the length of a song, which is precisely the silence
        # Rust reads as a dead child.
        #
        # The reply is *built* first, then `busy` is cleared, then it is written.
        # That order matters: a client sends its next request as soon as it reads
        # a reply, so clearing `busy` afterwards would race and refuse a request
        # that arrived at a perfectly idle moment.
        reply = None
        try:
            reply = reply_for(line, OPS)
        finally:
            self.busy = False
            self.last_activity = time.monotonic()
            if reply is not None:
                self.writer.send(reply)

    def _refuse_busy(self, line: str) -> None:
        """Answer a request that arrived mid-work with `Busy`, not a queue slot."""
        import json

        try:
            request_id = json.loads(line).get("id")
        except Exception:
            request_id = None
        self.writer.reply(
            request_id,
            False,
            error={
                "type": "Busy",
                "message": "another request is in flight; serialise before sending",
            },
        )

    def _heartbeat(self) -> None:
        self.writer.event(
            "heartbeat", t=round(time.time(), 3), rss_mb=_rss_mb(), busy=self.busy
        )


def main() -> int:
    # Before anything heavy: stdout stops being ours to write to casually.
    protocol = install_stdout_guard()
    configure_libraries()
    writer = Writer(protocol)

    import platform

    writer.event(
        "ready",
        protocol=PROTOCOL,
        python=platform.python_version(),
        models_cached=_models_cached(),
        **_devices(),
    )

    server = Server(writer)
    try:
        server.run()
    except KeyboardInterrupt:  # pragma: no cover - interactive only
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
