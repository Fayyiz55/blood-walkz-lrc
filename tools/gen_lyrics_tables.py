#!/usr/bin/env python3
"""Generate packages/lyrics/tables.blood from Python's own codecs.

cp932 and euc-jp decoding must match Python's codecs exactly (not WHATWG
Shift_JIS): `a1c1` is U+301C in Python where WHATWG gives U+FF5E, and Python's
cp932 accepts single bytes 0xA0 and 0xFF as private-use scalars. The tables are
generated from the interpreter that recorded the cases, and the generator
verifies the Blood decode algorithm against Python over every 1- and 2-byte
sequence (plus the euc-jp 0x8F three-byte block).

Run from the repository root:  python tools/gen_lyrics_tables.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packages" / "lyrics" / "tables.blood"
INVALID = 0xFFFFFFFF

CP932_LEADS = list(range(0x81, 0xA0)) + list(range(0xE0, 0xFD))
CP932_TRAILS = 189


def cp932_trail_index(t: int) -> int:
    return t - 0x40 if t < 0x7F else t - 0x41


def build_cp932():
    single = [INVALID] * 256
    for b in range(256):
        try:
            s = bytes([b]).decode("cp932")
        except UnicodeDecodeError:
            continue
        assert len(s) == 1
        single[b] = ord(s)
    pairs = [INVALID] * (len(CP932_LEADS) * CP932_TRAILS)
    for li, lead in enumerate(CP932_LEADS):
        for trail in range(0x40, 0xFD):
            if trail == 0x7F:
                continue
            try:
                s = bytes([lead, trail]).decode("cp932")
            except UnicodeDecodeError:
                continue
            assert len(s) == 1, (hex(lead), hex(trail), s)
            pairs[li * CP932_TRAILS + cp932_trail_index(trail)] = ord(s)
    return single, pairs


def blood_decode_cp932(data: bytes, single, pairs, lead_of):
    out = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if single[b] != INVALID:
            out.append(chr(single[b]))
            i += 1
            continue
        li = lead_of(b)
        if li < 0 or i + 1 >= n:
            return None
        t = data[i + 1]
        if t < 0x40 or t > 0xFC or t == 0x7F:
            return None
        cp = pairs[li * CP932_TRAILS + cp932_trail_index(t)]
        if cp == INVALID:
            return None
        out.append(chr(cp))
        i += 2
    return "".join(out)


def cp932_lead_of(b: int) -> int:
    if 0x81 <= b <= 0x9F:
        return b - 0x81
    if 0xE0 <= b <= 0xFC:
        return 31 + (b - 0xE0)
    return -1


def build_euc():
    pairs = [INVALID] * (94 * 94)
    for b1 in range(0xA1, 0xFF):
        for b2 in range(0xA1, 0xFF):
            try:
                s = bytes([b1, b2]).decode("euc-jp")
            except UnicodeDecodeError:
                continue
            assert len(s) == 1, (hex(b1), hex(b2), s)
            pairs[(b1 - 0xA1) * 94 + (b2 - 0xA1)] = ord(s)
    three = [INVALID] * (94 * 94)
    for b1 in range(0xA1, 0xFF):
        for b2 in range(0xA1, 0xFF):
            try:
                s = bytes([0x8F, b1, b2]).decode("euc-jp")
            except UnicodeDecodeError:
                continue
            assert len(s) == 1, (hex(b1), hex(b2), s)
            three[(b1 - 0xA1) * 94 + (b2 - 0xA1)] = ord(s)
    kana = [INVALID] * 63
    for i, b in enumerate(range(0xA1, 0xE0)):
        try:
            s = bytes([0x8E, b]).decode("euc-jp")
        except UnicodeDecodeError:
            continue
        assert len(s) == 1
        kana[i] = ord(s)
    return pairs, three, kana


def blood_decode_euc(data: bytes, pairs, three, kana):
    out = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if b < 0x80:
            out.append(chr(b))
            i += 1
            continue
        if 0xA1 <= b <= 0xFE:
            if i + 1 >= n:
                return None
            b2 = data[i + 1]
            if not (0xA1 <= b2 <= 0xFE):
                return None
            cp = pairs[(b - 0xA1) * 94 + (b2 - 0xA1)]
            if cp == INVALID:
                return None
            out.append(chr(cp))
            i += 2
            continue
        if b == 0x8E:
            if i + 1 >= n:
                return None
            b2 = data[i + 1]
            if not (0xA1 <= b2 <= 0xDF):
                return None
            cp = kana[b2 - 0xA1]
            if cp == INVALID:
                return None
            out.append(chr(cp))
            i += 2
            continue
        if b == 0x8F:
            if i + 2 >= n:
                return None
            b1 = data[i + 1]
            b2 = data[i + 2]
            if not (0xA1 <= b1 <= 0xFE and 0xA1 <= b2 <= 0xFE):
                return None
            cp = three[(b1 - 0xA1) * 94 + (b2 - 0xA1)]
            if cp == INVALID:
                return None
            out.append(chr(cp))
            i += 3
            continue
        return None
    return "".join(out)


def emit_array(lines, decl, values, per_line=16, hexfmt=False):
    lines.append(decl)
    for i in range(0, len(values), per_line):
        if hexfmt:
            chunk = ", ".join(
                "4294967295" if v == INVALID else f"0x{v:04x}" for v in values[i : i + per_line]
            )
        else:
            chunk = ", ".join(str(v) for v in values[i : i + per_line])
        lines.append("    " + chunk + ",")
    lines.append("]")


def main() -> int:
    single, pairs = build_cp932()

    # Verify cp932 over every 1- and 2-byte sequence.
    for b in range(256):
        try:
            want = bytes([b]).decode("cp932")
        except UnicodeDecodeError:
            want = None
        got = blood_decode_cp932(bytes([b]), single, pairs, cp932_lead_of)
        if got != want:
            raise SystemExit(f"cp932 single mismatch {b:#x}: {got!r} != {want!r}")
    for b1 in range(256):
        for b2 in range(256):
            data = bytes([b1, b2])
            try:
                want = data.decode("cp932")
            except UnicodeDecodeError:
                want = None
            got = blood_decode_cp932(data, single, pairs, cp932_lead_of)
            if got != want:
                raise SystemExit(f"cp932 pair mismatch {data.hex()}: {got!r} != {want!r}")

    epairs, ethree, ekana = build_euc()
    for b in range(256):
        data = bytes([b])
        try:
            want = data.decode("euc-jp")
        except UnicodeDecodeError:
            want = None
        got = blood_decode_euc(data, epairs, ethree, ekana)
        if got != want:
            raise SystemExit(f"euc-jp single mismatch {data.hex()}: {got!r} != {want!r}")
    for b1 in range(256):
        for b2 in range(256):
            data = bytes([b1, b2])
            try:
                want = data.decode("euc-jp")
            except UnicodeDecodeError:
                want = None
            got = blood_decode_euc(data, epairs, ethree, ekana)
            if got != want:
                raise SystemExit(f"euc-jp pair mismatch {data.hex()}: {got!r} != {want!r}")
    for b1 in range(0xA1, 0xFF):
        for b2 in range(0xA1, 0xFF):
            data = bytes([0x8F, b1, b2])
            try:
                want = data.decode("euc-jp")
            except UnicodeDecodeError:
                want = None
            got = blood_decode_euc(data, epairs, ethree, ekana)
            if got != want:
                raise SystemExit(f"euc-jp 3-byte mismatch {data.hex()}: {got!r} != {want!r}")

    lines = [
        "/// Generated by tools/gen_lyrics_tables.py from Python",
        f"/// {sys.version.split()[0]} codecs. Do not edit by hand.",
        "/// 4294967295 is the invalid sentinel.",
        "namespace lyrics",
        "",
    ]
    emit_array(lines, f"priv const CP932_SINGLE: [u32; {len(single)}] = [", single, hexfmt=True)
    lines.append("")
    emit_array(lines, f"priv const CP932_PAIRS: [u32; {len(pairs)}] = [", pairs, hexfmt=True)
    lines.append("")
    emit_array(lines, f"priv const EUC_PAIRS: [u32; {len(epairs)}] = [", epairs, hexfmt=True)
    lines.append("")
    emit_array(lines, f"priv const EUC_THREE: [u32; {len(ethree)}] = [", ethree, hexfmt=True)
    lines.append("")
    emit_array(lines, f"priv const EUC_KANA: [u32; {len(ekana)}] = [", ekana, hexfmt=True)
    lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(
        f"wrote {OUT.relative_to(ROOT)}: cp932 single {len(single)}, pairs {len(pairs)}, "
        f"euc pairs {len(epairs)}, three {len(ethree)}, kana {len(ekana)}; verified against Python"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
