#!/usr/bin/env python3
"""Varre capture/bodies e indexa onde aparecem datas/horas.

uso: python3 scan_tempo.py [--top 30] [--host freefiremobile.com]
Saída: arquivos ranqueados por densidade de tempo + chaves candidatas.
"""
import os, re, sys, json, collections

BASE = os.environ.get("BH_DIR", "/opt/bypass-hora")
CAP = os.path.join(BASE, "capture")
BODIES = os.path.join(CAP, "bodies")
INDEX = os.path.join(CAP, "index.jsonl")

RE_EPOCH = re.compile(rb"(?<![\d.])(1[0-9]{9}|1[0-9]{12})(?![\d.])")
RE_ISO   = re.compile(rb"20\d{2}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?")
RE_HMS   = re.compile(rb"\b([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)\b")
RE_KV    = re.compile(rb'"([A-Za-z_][\w.]{0,40})"\s*:\s*(?:"?)(\d{9,13}|20\d{2}-\d{2}-\d{2}[^"]{0,12})')


def main():
    args = sys.argv[1:]
    top = 30
    if "--top" in args:
        top = int(args[args.index("--top") + 1])
    rows = []
    chave = collections.Counter()
    if not os.path.isdir(BODIES):
        print("sem capture/bodies ainda — o espião ainda não gravou nada"); return
    for fn in os.listdir(BODIES):
        p = os.path.join(BODIES, fn)
        try:
            body = open(p, "rb").read()
        except OSError:
            continue
        n_e = len(RE_EPOCH.findall(body)); n_i = len(RE_ISO.findall(body)); n_h = len(RE_HMS.findall(body))
        score = n_e * 2 + n_i * 3 + n_h
        for m in RE_KV.finditer(body):
            chave[m.group(1).decode()] += 1
        if score:
            rows.append((score, n_e, n_i, n_h, len(body), fn))
    rows.sort(reverse=True)
    print(f"{'score':>6} {'epoch':>6} {'iso':>4} {'h:m:s':>6} {'bytes':>8}  arquivo")
    for r in rows[:top]:
        print(f"{r[0]:>6} {r[1]:>6} {r[2]:>4} {r[3]:>6} {r[4]:>8}  {r[5]}")
    print("\ntop chaves com valor de tempo:")
    for k, c in chave.most_common(top):
        print(f"  {c:>5}  {k}")
    if os.path.exists(INDEX):
        hosts = collections.Counter()
        rich = collections.Counter()
        for line in open(INDEX):
            try:
                r = json.loads(line)
            except Exception:
                continue
            u = r.get("url", "")
            host = u.split("/")[2] if "//" in u else "?"
            hosts[host] += 1
            if r.get("rich"):
                rich[host] += 1
        print("\nfluxos por host (total / com hora):")
        for h, c in hosts.most_common(top):
            print(f"  {c:>6} {rich.get(h,0):>5}  {h}")


if __name__ == "__main__":
    main()
