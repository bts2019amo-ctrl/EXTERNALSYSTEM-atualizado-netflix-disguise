#!/usr/bin/env python3
"""
Replay: refaz uma chamada do Free Fire sem o celular.

Lê capture/reqs/<endpoint>.req.json (headers + corpo cru gravados pelo
addon_pedidos), manda de novo pro servidor e imprime a resposta com o
pbtime mostrando cada época. Assim eu testo o patch quantas vezes quiser
enquanto ele joga.

    python3 replay.py GetLoginHistory [--patch]
"""
import os, json, ssl, time, urllib.request, sys

BASE = os.path.dirname(os.path.abspath(__file__))
REQS = os.path.join(BASE, "capture", "reqs")
sys.path.insert(0, BASE)
import pbtime

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def load(ep):
    p = os.path.join(REQS, f"{ep}.req.json")
    with open(p) as f:
        return json.load(f)


def call(meta):
    body = bytes.fromhex(meta["body_hex"]) if meta.get("body_hex") else b""
    req = urllib.request.Request(meta["url"], data=body or None, method=meta.get("method", "POST"))
    for k, v in meta["headers"]:
        if k.lower() in ("host", "content-length", "accept-encoding", "connection"):
            continue
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=25, context=CTX) as r:
        return r.status, r.read()


def main():
    ep = sys.argv[1] if len(sys.argv) > 1 else "GetLoginHistory"
    meta = load(ep)
    st, data = call(meta)
    print(f"HTTP {st} · {len(data)} bytes · {meta['url'][:110]}")
    print("hex:", data.hex())
    rows = pbtime.flat(pbtime.parse(data))
    for path, kind, val in rows:
        mark = f"   <- {pbtime.fmt(val)}" if kind == "varint" and pbtime.eh_epoca(val) else ""
        print(f"  {path:<8}{kind:<7}{val}{mark}")


if __name__ == "__main__":
    main()
