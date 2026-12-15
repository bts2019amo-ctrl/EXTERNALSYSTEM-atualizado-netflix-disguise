#!/usr/bin/env python3
"""
Guarda o REQUISIÇÃO (headers + corpo cru) dos endpoints do Free Fire.

Motivo: com o corpo da resposta em mão eu consigo decodificar o protobuf,
mas pra repetir a chamada sozinho (curl/python direto pro servidor, sem o
celular) preciso do par requisição+resposta originais -- header de auth,
corpo binário do POST, tudo. Aí cada par vai pra capture/reqs/<endpoint>.req.bin
com o índice apontando pro corpo salvo.

Desliga com BH_REQS=0.
"""
import os, json, time, hashlib

BASE = os.environ.get("BH_DIR", "/opt/bypass-hora")
CAP = os.path.join(BASE, "capture")
REQS = os.path.join(CAP, "reqs")
os.makedirs(REQS, exist_ok=True)

HOST_ALVO = os.environ.get("BH_REQ_HOST", "client.us.freefiremobile.com")
MAX_REQ = int(os.environ.get("BH_MAX_REQ", "60000"))
LOG = os.path.join(BASE, "logs", "pedidos.log")


def _logger():
    import logging
    lg = logging.getLogger("bh.pedidos")
    if lg.handlers:
        return lg
    lg.setLevel(logging.INFO)
    h = logging.FileHandler(LOG)
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    lg.addHandler(h)
    lg.propagate = False
    return lg


log = _logger()
from mitmproxy import ctx, http

_n = {"salvo": 0}


class Pedidos:
    def response(self, flow: http.HTTPFlow):
        try:
            url = flow.request.pretty_url
            if HOST_ALVO not in url:
                return
            ep = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "root"
            keep = set(k.lower() for k in flow.request.headers.keys())
            meta = {
                "url": url,
                "method": flow.request.method,
                "headers": [[k, v] for k, v in flow.request.headers.items()],
                "body_len": len(flow.request.raw_content or b""),
                "resp_status": flow.response.status_code if flow.response else None,
                "resp_len": len(flow.response.content) if (flow.response and flow.response.content) else 0,
                "t": time.time(),
            }
            raw = (flow.request.raw_content or b"")
            if len(raw) > MAX_REQ:
                meta["body"] = None
            else:
                meta["body_hex"] = raw.hex()
            with open(os.path.join(REQS, f"{ep}.req.json"), "w") as f:
                json.dump(meta, f, indent=1)
            _n["salvo"] += 1
            if _n["salvo"] % 15 == 1:
                log.info(f"reqs salvos={_n['salvo']} último={ep}")
            ctx.log.info(f"[REQ] {ep} req={meta['body_len']}b resp={meta['resp_len']}b")
        except Exception as e:
            log.warning(f"falhou: {type(e).__name__}: {e}")


addons = [Pedidos()]
