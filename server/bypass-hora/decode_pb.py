#!/usr/bin/env python3
"""
Decodificador de protobuf Generico do BYPASS HORA.

Usa quando o Free Fire responde application/octet-stream: le o buffer,
anda pelos campos (tag = campo<<3 | wire_type), decodifica varint,
fixed32/64, length-delimited (string UTF-8 ou mensagem aninhada) e
grita na cara todo numero que parece epoca de tempo.

    python3 decode_pb.py arquivo.bin [--raw]
"""
import sys, os, struct, datetime as dt


def uvarint(b, i):
    val = shift = 0
    while i < len(b):
        c = b[i]; i += 1
        val |= (c & 0x7F) << shift
        if not (c & 0x80):
            return val, i
        shift += 7
        if shift > 63:
            break
    return val, i


def fmt_time(v):
    if 1_000_000_000 <= v <= 3_000_000_000:                       # epoca em segundos
        d = dt.datetime.fromtimestamp(v, dt.timezone.utc)
        b = dt.datetime.fromtimestamp(v - 3 * 3600, dt.timezone.utc)
        return f" <- {d:%Y-%m-%d %H:%M:%S} UTC / {b:%H:%M:%S} BRT"
    if 1_000_000_000_000 <= v <= 3_000_000_000_000:               # epoca em ms
        d = dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc)
        b = dt.datetime.fromtimestamp(v / 1000 - 3 * 3600, dt.timezone.utc)
        return f" <- {d:%Y-%m-%d %H:%M:%S} UTC (ms) / {b:%H:%M:%S} BRT"
    return ""


def looks_text(bs):
    if not bs:
        return False
    return all(32 <= c < 127 or c in (9, 10, 13) for c in bs)


def walk(buf, prefix="", out=None, depth=0, maxdepth=8):
    out = [] if out is None else out
    i = 0
    while i < len(buf) and depth < maxdepth:
        try:
            tag, i = uvarint(buf, i)
        except IndexError:
            break
        if tag == 0:
            break
        field, wt = tag >> 3, tag & 7
        path = f"{prefix}.{field}" if prefix else str(field)
        if wt == 0:                                                # varint
            v, i = uvarint(buf, i)
            note = fmt_time(v)
            kind = "varint"
            val = str(v)
        elif wt == 1:                                               # fixed64
            if i + 8 > len(buf):
                break
            val = struct.unpack("<Q", buf[i:i + 8])[0]; i += 8
            kind, note = "fixed64", fmt_time(val)
        elif wt == 2:                                               # length-delimited
            ln, i = uvarint(buf, i)
            chunk = buf[i:i + ln]; i += ln
            if len(chunk) != ln:
                chunk = buf[i:]
            if looks_text(chunk):
                kind, val, note = "str", chunk.decode("utf-8", "replace"), ""
            else:
                kids = []
                walk(chunk, path, kids, depth + 1, maxdepth)
                ok = all(k[0].startswith(("varint", "fixed", "str")) for k in kids) if kids else False
                if kids and ok:
                    out.append((path, "msg", "", kids))
                    continue
                kind, val, note = "bytes", chunk.hex()[:80], f" ({ln}b)"
        elif wt == 5:                                               # fixed32
            if i + 4 > len(buf):
                break
            val = struct.unpack("<I", buf[i:i + 4])[0]; i += 4
            kind, note = "fixed32", fmt_time(val)
        else:
            break                                                   # grupo / invalido
        out.append((path, kind, val, note))
    return out


def show(rows, indent=0, raw=False):
    for path, kind, val, note in rows:
        if isinstance(note, list):
            print(f"{'  ' * indent}{path}: [mensagem]")
            show(note, indent + 1, raw)
        else:
            extra = f"  {note}" if note else ""
            print(f"{'  ' * indent}{path} {kind:<8} {val}{extra}")


def main():
    args = [a for a in sys.argv[1:] if a != "--raw"]
    if not args:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "capture", "bodies")
        cand = sorted((os.path.join(here, f) for f in os.listdir(here)),
                      key=os.path.getmtime, reverse=True)[:3]
    else:
        cand = args
    for p in cand:
        data = open(p, "rb").read()
        print(f"\n===== {p} ({len(data)} bytes) =====")
        rows = walk(data)
        show(rows)
        # caça direta por epoca em qualquer lugar do buffer
        hits = []
        for v in range(max(len(data) - 1, 0)):
            pass
        print("-- numeros de epoca no buffer --")
        found = [r for r in rows if "UTC" in str(r[3])]
        if not found:
            print("   nenhum valor em faixa de epoca reconhecida")


if __name__ == "__main__":
    main()
