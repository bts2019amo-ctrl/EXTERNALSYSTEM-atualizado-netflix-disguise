# ══════════════════════════════════════════════════════════════
#  BYPASS HORA · ESPIAO v2  (porta 8881)
#  Escuta tudo que passa, grava em disco, NAO injeta nada.
#  v2: log proprio (mitmproxy ja configura o root logger e o
#      basicConfig era ignorado), hook de TCP, capturar SNI de
#      todo mundo, e modo BH_MITM_ALL=1 pra reconnaissance.
# ══════════════════════════════════════════════════════════════
import os, re, json, time, hashlib, logging

from mitmproxy import http, ctx, tls, tcp

BASE    = os.environ.get("BH_DIR", "/opt/bypass-hora")
CAP     = os.path.join(BASE, "capture")
BODIES  = os.path.join(CAP, "bodies")
INDEX   = os.path.join(CAP, "index.jsonl")
HOSTS   = os.path.join(CAP, "hosts.txt")
LOG_DIR = os.path.join(BASE, "logs")
os.makedirs(BODIES, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

MAX_BODY_SAVE = 262144
MAX_BODIES    = 4000


def _logger(name, fname):
    """Logger com arquivo proprio — propagate=False pra nao brigarem
    com o logging do mitmproxy."""
    lg = logging.getLogger(name)
    lg.setLevel(logging.INFO)
    lg.propagate = False
    if not lg.handlers:
        h = logging.FileHandler(os.path.join(LOG_DIR, fname), encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        lg.addHandler(h)
    return lg


log = _logger("bh.espiao", "espiao.log")
MITM_DOMAINS = [d for d in os.environ.get(
    "BH_MITM_DOMAINS",
    "freefiremobile.com,garenanow.com,garena.com,ggpolarbear.com,freefire,garena,assetindexer"
).split(",") if d]
MITM_ALL = os.environ.get("BH_MITM_ALL", "0") == "1"
IGNORE   = [d for d in os.environ.get(
    "BH_IGNORE_HOSTS", "ppmainecoonghj.com,app-measurement.com,app-analytics-services.com"
).split(",") if d]

RE_EPOCH_S  = re.compile(rb"(?<![\d.])(1[0-9]{9})(?![\d.])")
RE_EPOCH_MS = re.compile(rb"(?<![\d.])(1[0-9]{12})(?![\d.])")
RE_ISO      = re.compile(rb"20[0-9]{2}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}")
RE_HHMMSS   = re.compile(rb"\b([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)\b")
TEXTY_CT    = ("json", "text/", "xml", "csv", "javascript", "yaml", "html")


def _looks_texty(ct: str, body: bytes) -> bool:
    ct = (ct or "").lower()
    if any(t in ct for t in TEXTY_CT):
        return True
    head = body[:512]
    return head.startswith(b"{") or head.startswith(b"[") or b"<" in head[:64]


def _sniff(body: bytes) -> dict:
    return {"epoch_s": len(RE_EPOCH_S.findall(body)),
            "epoch_ms": len(RE_EPOCH_MS.findall(body)),
            "iso": len(RE_ISO.findall(body)),
            "hhmmss": len(RE_HHMMSS.findall(body))}


class Espiao:
    def load(self, loader):
        self.n_flow = self.n_saved = self.n_tcp = 0
        self._seen = set()
        ctx.log.info(f"[ESPIAO] cap={CAP} mitm_all={MITM_ALL} dominios={MITM_DOMAINS}")
        log.info(f"ESPIAO v2 carregado — cap={CAP}")

    # ── mapa dos hosts: registra SNI de todo mundo antes de decidir ──
    def tls_clienthello(self, data: tls.ClientHelloData):
        sni = ""
        try:
            sni = data.client_hello.sni or ""
        except Exception:
            pass
        if not sni:
            return
        if sni not in self._seen:
            self._seen.add(sni)
            try:
                with open(HOSTS, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())}\t{sni}\n")
            except OSError as e:
                log.warning(f"hosts.txt: {e}")
            log.info(f"SNI {sni}")
        if MITM_ALL:
            return
        if any(d in sni for d in IGNORE):
            data.ignore_connection = True            # nao mexe: evita o bug de header HTTP/2
        elif not any(d in sni for d in MITM_DOMAINS):
            data.ignore_connection = True            # resto segue em tunel

    # ── fluxos HTTP/HTTPS interceptados ──
    def response(self, flow: http.HTTPFlow):
        try:
            self._one_response(flow)
        except Exception as e:
            log.warning(f"response falhou: {type(e).__name__}: {e}")

    def _one_response(self, flow):
        self.n_flow += 1
        req, res = flow.request, flow.response
        url = req.pretty_url
        body = (res.content or b"") if res else b""
        ct = res.headers.get("content-type", "") if res else ""
        sniff = _sniff(body) if body else {}
        rich = sum(sniff.values())
        rec = {"t": round(time.time(), 3),
               "ip": (flow.client_conn.peername or ("?",))[0],
               "method": req.method, "status": res.status_code if res else None,
               "ct": ct, "len": len(body), "url": url[:300], "rich": rich, "saved": None}
        try:
            with open(INDEX, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError as e:
            log.warning(f"index.jsonl: {e}")
        if (res and len(body) <= MAX_BODY_SAVE and self.n_saved < MAX_BODIES
                and _looks_texty(ct, body) and "assetindexer" not in url.lower()):
            h = hashlib.sha1((url + str(len(body))).encode()).hexdigest()[:10]
            ext = ".json" if "json" in ct.lower() else (".txt" if _looks_texty(ct, body) else ".bin")
            path = os.path.join(BODIES, f"{int(time.time())}_{h}{ext}")
            with open(path, "wb") as f:
                f.write(body)
            rec["saved"] = path
            self.n_saved += 1
            if rich:
                log.info(f"CORPO COM TEMPO -> {path} rich={sniff} url={url[:150]}")

    # ── protocolo cru do FF (quando nao e HTTP): conta bytes por host ──
    def tcp_messages(self, flow: tcp.TCPFlow):
        try:
            host = "?"
            for f in flow.messages:
                if getattr(f, "client_conn", None):
                    cc = f.client_conn
                    host = (cc.sni or (cc.peername[0] if cc.peername else "?"))
                    break
            up = sum(len(m.content) for m in flow.messages if m.type == "request")
            dn = sum(len(m.content) for m in flow.messages if m.type == "response")
            self.n_tcp += 1
            log.info(f"TCP {host} up={up}b down={dn}b msgs={len(flow.messages)}")
        except Exception as e:
            log.debug(f"tcp_messages: {type(e).__name__}: {e}")

    def error(self, flow):
        log.warning(f"ERRO fluxo {getattr(flow.request,'pretty_url','?')[:140]} "
                    f"reply={getattr(flow,'error',None).reply if getattr(flow,'error',None) else ''}")

    def done(self):
        log.info(f"ESPIAO parado — http={self.n_flow} corpos={self.n_saved} tcp={self.n_tcp}")


# mitmproxy 12 nao registra classe so por existir: precisa desta lista
addons = [Espiao()]


# ══════════════════════════════════════════════════════════════
#  v3: salva TODOS os corpos (inclusive binários) da lista de
#  domínios, com nome derivado da URL, pra conseguir ver o que o
#  FF manda em application/octet-stream (protobuf puro não passa
#  no filtro antigo de "texto").
# ══════════════════════════════════════════════════════════════
MAX_BODY_SAVE = int(os.environ.get("BH_MAX_BODY", "2000000"))
NAO_SALVAR_CT = ("image/", "video/", "audio/", "font/", "application/x-font")
FORCE_EXT = {"json": ".json", "octet-stream": ".bin", "protobuf": ".bin"}


def _slug(url: str) -> str:
    tail = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "root"
    keep = "".join(ch if (ch.isalnum() or ch in "-_.") else "_" for ch in tail)
    return keep[:48] or "root"


class EspiaoV3:
    """Salva corpo de todo host da lista, binário ou não."""

    def load(self, loader):
        ctx.log.info(f"[ESPIAOv3] max={MAX_BODY_SAVE} salva tudo que nao for midia")

    def response(self, flow: http.HTTPFlow):
        try:
            res = flow.response
            if res is None or not res.content:
                return
            url = flow.request.pretty_url
            low = url.lower()
            if "assetindexer" in low or len(res.content) > MAX_BODY_SAVE:
                return
            ct = (res.headers.get("content-type", "") or "").lower()
            if any(t in ct for t in NAO_SALVAR_CT):
                return
            ext = ".bin"
            for k, v in FORCE_EXT.items():
                if k in ct:
                    ext = v
                    break
            if "json" in ct:
                ext = ".json"
            elif "html" in ct:
                ext = ".html"
            h = hashlib.sha1((url + str(len(res.content))).encode()).hexdigest()[:8]
            name = f"{int(time.time())}_{_slug(url)}_{h}{ext}"
            path = os.path.join(BODIES, name)
            with open(path, "wb") as f:
                f.write(res.content)
            log.info(f"SALVO {name} {len(res.content)}b ct={ct} url={url[:170]}")
            ctx.log.info(f"[ESPIAOv3] salvo {name} ({len(res.content)}b)")
        except Exception as e:
            log.warning(f"v3 falhou: {type(e).__name__}: {e}")


addons.append(EspiaoV3())


# ══════════════════════════════════════════════════════════════
#  v4: salva a REQUISICAO (headers + corpo) dos endpoints importantes,
#  pra conseguir replayar depois sem o celular por perto.
# ══════════════════════════════════════════════════════════════
REQ_DIR = os.path.join(CAP, "reqs")
os.makedirs(REQ_DIR, exist_ok=True)
REQ_URLS = [x.strip().lower() for x in
            os.environ.get("BH_REQ_URLS", "GetLoginHistory,GetLoginData,Ping,CheckHackBehavior").split(",") if x.strip()]


class EspiaoReqs:
    def load(self, loader):
        log.info(f"[REQ] gravando pedidos de {REQ_URLS} em {REQ_DIR}")

    def response(self, flow: http.HTTPFlow):
        try:
            url = flow.request.pretty_url
            low = url.lower()
            if not any(k in low for k in REQ_URLS):
                return
            tag = _slug(url)
            name = f"{int(time.time())}_{tag}.req"
            hdr = "".join(f"{k}: {v}\n" for k, v in flow.request.headers.items())
            body = flow.request.raw_content or b""
            with open(os.path.join(REQ_DIR, name), "wb") as f:
                f.write(hdr.encode() + b"\n---BODY---\n" + body)
            log.info(f"[REQ] gravado {name} body={len(body)}b")
        except Exception as e:
            log.warning(f"req falhou: {type(e).__name__}: {e}")


addons.append(EspiaoReqs())
