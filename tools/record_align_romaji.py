#!/usr/bin/env python3
"""Record the romaji readings the recorded align cases depend on.

`align._sound` reads Japanese through `to_romaji`, which lives in the Python
sidecar (ADR-019). The Blood align gate injects that through the `Sound`
service; this writes the fixed map of the Japanese strings that appear in the
recorded align cases so the generated Blood tests can supply the same readings
without a live sidecar.

Needs the reference source and fugashi + unidic-lite:
    PYTHONPATH=reference/python/src python tools/record_align_romaji.py
"""

from __future__ import annotations

import json
from pathlib import Path

from stt2lrc.romaji import to_romaji
from stt2lrc.script import has_japanese

ROOT = Path(__file__).resolve().parents[1]
UNITS = ROOT / "reference" / "recording" / "units"
OUT = ROOT / "tools" / "align_romaji.json"


def strings_in(value, out):
    if isinstance(value, str):
        if has_japanese(value):
            out.add(value)
    elif isinstance(value, list):
        for item in value:
            strings_in(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            strings_in(item, out)


def main() -> int:
    strings: set[str] = set()
    for unit, fns in (("align", {"align"}), ("adapters", {"align_fields"})):
        with (UNITS / unit / "cases.jsonl").open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                case = json.loads(line)
                if case["fn"] not in fns:
                    continue
                strings_in(case.get("args"), strings)
                strings_in(case.get("kwargs"), strings)
    mapping = {s: to_romaji(s) for s in sorted(strings)}
    OUT.write_text(json.dumps(mapping, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(mapping)} strings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
