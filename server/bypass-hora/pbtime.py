#!/usr/bin/env python3
"""
pbtime -- andar no protobuf do Free Fire e trocar varint de tempo.

O FF responde application/octet-stream (protobuf puro), entao regex nao
pega nada: numero ali dentro e varint, nao digito ASCII. Este modulo
percorre o buffer pelo wire type, acha os caminhos pedidos (tipo "1.1"),
passa cada valor por uma funcao de troca e RESSERIALIZA o buffer --
inclusive quando o varint novo ocupa mais ou menos bytes que o velho.

    import pbtime
    novos, cnt = pbtime.rewrite(bruto, ["1.1"], lambda p,i,old: old + 3600)
"""
import datetime as dt

MIN_EPOCH_S = 1_500_000_000
MAX_EPOCH_S = 2_200_000_000
FUSO = -3 * 3600          # Brasília; ajustável por quem chamar


def rd_varint(b, i):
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


def enc_varint(n):
    if n < 0:
        n += 1 << 64
    out = bytearray()
    while True:
        c = n & 0x7F
        n >>= 7
        out.append(c | 0x80 if n else c)
        if not n:
            return bytes(out)


def eh_epoca(x):
    return MIN_EPOCH_S <= x <= MAX_EPOCH_S


def tag_of(field, wt):
    return enc_varint((field << 3) | wt)


# ─────────────────────────── leitura ───────────────────────────
def parse(buf, prefix="", depth=0, maxdepth=12):
    rows = []
    i = 0
    while i < len(buf) and depth <= maxdepth:
        start = i
        try:
            tag, i = rd_varint(buf, i)
        except IndexError:
            break
        field, wt = tag >> 3, tag & 7
        path = f"{prefix}.{field}" if prefix else str(field)
        if tag == 0:
            break
        if wt == 0:
            v, i = rd_varint(buf, i)
            rows.append((path, "varint", v))
        elif wt == 1:
            if i + 8 > len(buf): break
            import struct
            rows.append((path, "fixed64", struct.unpack("<Q", buf[i:i + 8])[0])); i += 8
        elif wt == 5:
            if i + 4 > len(buf): break
            import struct
            rows.append((path, "fixed32", struct.unpack("<I", buf[i:i + 4])[0])); i += 4
        elif wt == 2:
            ln, i = rd_varint(buf, i)
            chunk = buf[i:i + ln]
            if len(chunk) != ln:
                chunk = buf[i:]
            i += ln
            kids = parse(chunk, path, depth + 1, maxdepth) if chunk else []
            txt = None
            try:
                cand = chunk.decode("utf-8")
                if all(32 <= ord(c) < 127 or c in "\n\t" for c in cand):
                    txt = cand
            except Exception:
                txt = None
            tem_epoca = any(k[1] == "varint" and eh_epoca(k[2]) for k in kids)
            if txt is not None and not tem_epoca:
                rows.append((path, "str", txt))
            elif kids:
                rows.append((path, "msg", kids))
            else:
                rows.append((path, "bytes", chunk.hex()))
        else:
            break
    return rows


def flat(rows, out=None):
    out = [] if out is None else out
    for path, kind, val in rows:
        if kind == "msg":
            flat(val, out)
        else:
            out.append((path, kind, val))
    return out


# ─────────────────────────── escrita ───────────────────────────
def rewrite(buf, paths, cb, prefix="", counter=None):
    """cb(caminho, indice_daquela_ocorrencia, valor_velho) -> novo valor|None."""
    paths = {p for p in paths}
    if counter is None:
        counter = {}
    out = bytearray()
    i = 0
    while i < len(buf):
        start = i
        try:
            tag, i = rd_varint(buf, i)
        except IndexError:
            break
        field, wt = tag >> 3, tag & 7
        if tag == 0:
            out += buf[start:]; break
        path = f"{prefix}.{field}" if prefix else str(field)
        if wt == 0:
            v, i = rd_varint(buf, i)
            novo = None
            if path in paths:
                counter[path] = counter.get(path, 0) + 1
                r = cb(path, counter[path], v)
                if r is not None:
                    novo = int(r)
            if novo is None:
                out += buf[start:i]
            else:
                out += buf[start:i - len(enc_varint(v))] + enc_varint(novo)
        elif wt == 2:
            ln, i = rd_varint(buf, i)
            chunk = buf[i:i + ln]
            if len(chunk) != ln:
                chunk = buf[i:]
            i += ln
            if any(p.startswith(path + ".") for p in paths):
                ns, _ = rewrite(chunk, paths, cb, path, counter)
                out += tag_of(field, 2) + enc_varint(len(ns)) + ns
            else:
                out += buf[start:i]
        elif wt in (1, 5):
            step = 8 if wt == 1 else 4
            if i + step > len(buf):
                out += buf[start:]; break
            out += buf[start:i + step]; i += step
        else:
            out += buf[start:]; break
    return bytes(out), counter


def fmt(x, fuso=FUSO):
    d = dt.datetime.fromtimestamp(x, dt.timezone.utc)
    l = dt.datetime.fromtimestamp(x + fuso, dt.timezone.utc)
    return f"{d:%Y-%m-%d %H:%M:%S} UTC / {l:%d/%m/%Y %H:%M:%S} local"


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        raw = open(p, "rb").read()
        print(f"== {p} ({len(raw)} b)")
        for path, kind, val in flat(parse(raw)):
            mark = f"   <- {fmt(val)}" if kind == "varint" and eh_epoca(val) else ""
            print(f"   {path:<10} {kind:<7} {val}{mark}")
