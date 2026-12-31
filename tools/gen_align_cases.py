#!/usr/bin/env python3
"""Generate packages/align/cases_tests.blood from the recorded align cases.

Gates:
  adapters align_fields  (177): real values or NoMatchError
  align unit             (199): its ok values are `$repr` type names, so only its
                                NoMatchError cases are kept

Japanese text goes through the recorded `to_romaji` map in tools/align_romaji.json
(recorded from the Python original by tools/record_align_romaji.py) through a
fixed `RecordedSound` layer. Wrong-type trap cases (TypeError / AttributeError)
and `$repr` cases are skipped and counted.

Run from the repository root:  python tools/gen_align_cases.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNITS = ROOT / "reference" / "recording" / "units"
ROMAJI = ROOT / "tools" / "align_romaji.json"
OUT = ROOT / "packages" / "align" / "cases_tests.blood"


def blood_str(s: str) -> str:
    out = ['"']
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "$":
            out.append("$$")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\u{%04x}" % ord(ch))
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def float_literal(s: str) -> str:
    return "(" + s.replace("e+", "e") + ")"


def f_lit(v) -> str:
    if isinstance(v, dict):
        if "$num" in v:
            s = v["$num"]
            if s == "NaN":
                return "std.f64.NAN"
            if s == "Infinity":
                return "std.f64.INFINITY"
            if s == "-Infinity":
                return "std.f64.NEG_INFINITY"
            if s == "-0":
                return "(-0.0)"
            return float_literal(s) if "." in s or "e" in s.lower() else f"({s}.0)"
        if "$float" in v:
            return float_literal(v["$float"])
        raise SystemExit(f"unexpected marker in float slot: {v}")
    if isinstance(v, bool):
        raise SystemExit("bool in float slot")
    if isinstance(v, int):
        return f"({v}.0)"
    if isinstance(v, float):
        return float_literal(repr(v))
    raise SystemExit(f"unexpected float value {v!r}")


def is_nan(v) -> bool:
    return isinstance(v, dict) and v.get("$num") == "NaN"


def words_expr(items) -> str:
    parts = []
    for item in items:
        if item.get("$object") != "Word":
            raise SystemExit(f"non-Word: {item!r}")
        attrs = item["attrs"]
        parts.append(
            f"Word {{ text: {blood_str(attrs['text'])}, start: {f_lit(attrs['start'])}, "
            f"end: {f_lit(attrs['end'])} }}"
        )
    return "[" + ", ".join(parts) + "]"


def lines_expr(items) -> str:
    for x in items:
        if not isinstance(x, str):
            raise SystemExit(f"non-str line: {x!r}")
    return "[" + ", ".join(blood_str(x) for x in items) + "]"


def load(unit):
    out = []
    with (UNITS / unit / "cases.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


SENTINEL = (
    "Alignment { lines: [], anchored: 0u64, interpolated: 0u64, coverage: (-1.0), "
    "asr_chars: 0u64, lyric_chars: 0u64 }"
)


def emitting(lines, index, case, romaji, prefix):
    args = case["args"]
    words = words_expr(args[0])
    lyr = lines_expr(args[1])
    kw = case.get("kwargs", {})
    lead = f_lit(kw.get("lead_in", 0.08))
    dur = f_lit(kw.get("duration_lead", 0.0))
    minc = f_lit(kw.get("min_confidence", 0.35))
    cov = f_lit(kw.get("min_coverage", 0.4))
    lines.append(f"        let {prefix}w{index}: Vec<Word> = {words}")
    lines.append(f"        let {prefix}l{index}: Vec<str> = {lyr}")
    if "ok" in case:
        lines.append(
            f"        let {prefix}r{index}: Alignment = align({prefix}w{index}, {prefix}l{index}, "
            f"{lead}, {dur}, {minc}, {cov}) ?? {SENTINEL}"
        )
        got = f"{prefix}r{index}"
        ok = case["ok"]
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} anchored", {got}.anchored, {ok["anchored"]}u64)'
        )
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} interpolated", {got}.interpolated, {ok["interpolated"]}u64)'
        )
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} asr_chars", {got}.asr_chars, {ok["asr_chars"]}u64)'
        )
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} lyric_chars", {got}.lyric_chars, {ok["lyric_chars"]}u64)'
        )
        if is_nan(ok["coverage"]):
            lines.append(
                f'        std.test.assert_eq("{prefix} #{index} coverage nan", std.f64.is_nan({got}.coverage), true)'
            )
        else:
            lines.append(
                f'        std.test.assert_eq("{prefix} #{index} coverage", {got}.coverage, {f_lit(ok["coverage"])})'
            )
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} lines len", {got}.lines.len(), {len(ok["lines"])}u64)'
        )
        for j, ln in enumerate(ok["lines"]):
            lines.append(
                f'        std.test.assert_eq("{prefix} #{index} #{j} text", {got}.lines[{j}].text, {blood_str(ln["text"])})'
            )
            lines.append(
                f'        std.test.assert_eq("{prefix} #{index} #{j} anchored", {got}.lines[{j}].anchored, {"true" if ln["anchored"] else "false"})'
            )
            for field in ("start", "end", "confidence"):
                if is_nan(ln[field]):
                    lines.append(
                        f'        std.test.assert_eq("{prefix} #{index} #{j} {field} nan", std.f64.is_nan({got}.lines[{j}].{field}), true)'
                    )
                else:
                    lines.append(
                        f'        std.test.assert_eq("{prefix} #{index} #{j} {field}", {got}.lines[{j}].{field}, {f_lit(ln[field])})'
                    )
    else:
        lines.append("        let " + prefix + "e" + str(index) + ": Error = try {")
        lines.append(
            f"            let _ = align({prefix}w{index}, {prefix}l{index}, {lead}, {dur}, {minc}, {cov})?"
        )
        lines.append('            Error { message: "" }')
        lines.append("        } catch { e => e }")
        lines.append(
            f'        std.test.assert_eq("{prefix} #{index} error", {prefix}e{index}.message, {blood_str(case["error"])})'
        )


def main() -> int:
    romaji = json.loads(ROMAJI.read_text(encoding="utf-8"))
    adapters = [c for c in load("adapters") if c["fn"] == "align_fields"]
    unit = [c for c in load("align") if c["fn"] == "align"]

    cases = []
    skipped = 0
    for c in adapters:
        cases.append(("adapters align_fields", c))
    for c in unit:
        if "ok" in c:
            skipped += 1
            continue
        if c.get("error", "").startswith(("TypeError:", "AttributeError:")):
            skipped += 1
            continue
        cases.append(("align", c))

    lines = [
        "namespace align",
        "",
        "// Generated by tools/gen_align_cases.py from the recorded align cases and",
        "// tools/align_romaji.json. Do not edit by hand.",
        "",
        "priv layer RecordedSound: Sound {",
        "    fn romaji(text: str) -> str {",
    ]
    for k, v in sorted(romaji.items()):
        lines.append(f"        if text == {blood_str(k)} {{ return {blood_str(v)} }}")
    lines.append("        text.clone()")
    lines.append("    }")
    lines.append("}")
    lines.append("")

    CHUNK = 12
    for start in range(0, len(cases), CHUNK):
        chunk = cases[start : start + CHUNK]
        first_name = chunk[0][0].replace(" ", "_")
        lines.append(f'test "recorded align {first_name} {start}..{start + len(chunk) - 1}" {{')
        lines.append("    provide { RecordedSound } {")
        for j, (_, c) in enumerate(chunk):
            emitting(lines, start + j, c, romaji, "al")
        lines.append("    }")
        lines.append("}")
        lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(cases)} cases; skipped {skipped} vacuous/trap cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
