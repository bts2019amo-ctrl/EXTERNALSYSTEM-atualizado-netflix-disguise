#!/usr/bin/env python3
"""Varre TODOS os corpos salvos e lista onde vive tempo no protocolo do FF."""
import os, sys, datetime as dt, hashlib, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decode_pb import walk, uvarint

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "capture", "bodies")


def in_epoch(v):
    return 1_000_000_000 <= v <= 4_000_000_000


def fmt(v):
    d = dt.datetime.fromtimestamp(v, dt.timezone.utc)
    b = dt.datetime.fromtimestamp(v - 3 * 3600, dt.timezone.utc)
    return f"{v} = {d:%d/%m %H:%M:%S} UTC / {b:%H:%M:%S} BRT"


rows = []
hits_by_path = collections.Counter()
samples = {}
for fn in sorted(os.listdir(HERE)):
    p = os.path.join(HERE, fn)
    tag = fn.split("_", 1)[1] if "_" in fn else fn
    data = open(p, "rb").read()
    try:
        rows_all = walk(data)
    except Exception as e:
        print(f"!! {tag}: {e}")
        continue
    stack = [(r, "") for r in rows_all]
    while stack:
        r, prefix = stack.pop()
        path, kind, val, note = r[0], r[1], r[2], r[3]
        if isinstance(note, list):
            stack.extend((x, prefix + path + ".") for x in note)
            continue
        if kind in ("varint", "fixed32", "fixed64"):
            v = int(val)
            if in_epoch(v):
                full = prefix + path
                hits_by_path[full] += 1
                samples.setdefault(full, []).append(fmt(v))

print("===== CAMPOS QUE CONTINUAM NOSSOS =====")
print("(caminho protobuf -> quantas vezes apareceu)")
for path, n in hits_by_path.most_common(40):
    uniq = sorted(set(samples[path]))[-6:]
    print(f"\n{path}  x{n}")
    for s in uniq:
        print(f"     {s}")

# agora os valores proximos do "agora" da captura (hora real do login)
NOW = max(int(f.split("_")[0]) for f in os.listdir(HERE) if f.split("_")[0].isdigit())
print("\n===== MAIS PROXIMO DO RELITOR (t=%s = %s UTC) =====" % (NOW, dt.datetime.fromtimestamp(NOW, dt.timezone.utc).strftime("%H:%M:%S")))
tight = collections.Counter()
tight_ex = {}
for fn in sorted(os.listdir(HERE)):
    p = os.path.join(HERE, fn)
    tag = fn.split("_", 1)[1]
    data = open(p, "rb").read()
    for r in walk(data):
        path, kind, val, note = r[0], r[1], r[2], r[3]
        if kind in ("varint", "fixed32", "fixed64") and abs(int(val) - NOW) < 86400 * 40:
            tight[tag.split("_")[0] + ":" + path] += 1
            tight_ex[tag.split("_")[0] + ":" + path] = int(val)
for k, n in tight.most_common(30):
    print(f"{k:<52} x{n}  ex={fmt(tight_ex[k])}")
