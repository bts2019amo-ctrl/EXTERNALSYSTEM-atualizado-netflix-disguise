# ══════════════════════════════════════════════════════════════
#  BYPASS HORA · ASSET FIX (porta 8881)
#  Não injeta assetindexer. Só rede de segurança:
#  se um asset do jogo voltar 403/404 do CDN, serve o arquivo
#  local equivalente (herdados de /opt/ff-proxy-skin/data/FALLBACK)
#  em vez de deixar o jogo travar na tela de toque.
#  Ligar/desligar: BH_ASSETFIX=0/1
# ══════════════════════════════════════════════════════════════
import os, logging
from mitmproxy import http, ctx

BASE       = os.environ.get("BH_DIR", "/opt/bypass-hora")
FALLBACK   = os.environ.get("BH_FALLBACK_DIR", "/opt/ff-proxy-skin/data/FALLBACK")
ATIVO      = os.environ.get("BH_ASSETFIX", "1") == "1"
CACHE      = {}


def _logger():
    lg = logging.getLogger("bh.assetfix"); lg.setLevel(logging.INFO); lg.propagate = False
    if not lg.handlers:
        h = logging.FileHandler(os.path.join(BASE, "logs", "assetfix.log"), encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        lg.addHandler(h)
    return lg


log = _logger()


def _load_fallback():
    if not os.path.isdir(FALLBACK):
        log.warning(f"FALLBACK não existe: {FALLBACK}")
        return
    for fn in os.listdir(FALLBACK):
        p = os.path.join(FALLBACK, fn)
        if os.path.isfile(p):
            CACHE["fallback_" + fn] = open(p, "rb").read()
    log.info(f"{len(CACHE)} arquivos de fallback carregados de {FALLBACK}")


class AssetFix:
    def load(self, loader):
        _load_fallback()
        ctx.log.info(f"[ASSETFIX] ativo={ATIVO} fallback={FALLBACK} itens={len(CACHE)}")

    def response(self, flow: http.HTTPFlow):
        if not ATIVO or not CACHE:
            return
        res = flow.response
        if res is None or res.status_code not in (403, 404):
            return
        url = flow.request.pretty_url.lower()
        if "avatarassets/" not in url and "gameassetbundles" not in url:
            return
        try:
            part = url.split("/gameassetbundles/")[-1]
            name = part.split(".")[0].replace("/", "_")
            data = CACHE.get("fallback_" + name) or CACHE.get("fallback_" + name + ".gz")
            if not data:
                log.info(f"sem fallback pra {name} ({res.status_code})")
                return
            res = http.Response.make(200, data, {
                "Content-Type": "application/octet-stream",
                "Content-Length": str(len(data)),
                "Accept-Ranges": "bytes",
                "Cache-Control": "public, max-age=86400",
                "X-Cache": "ASSETFIX-FALLBACK"})
            flow.response = res
            log.info(f"FALLBACK {name} ({len(data)}b) <- {url[:150]}")
            ctx.log.info(f"[ASSETFIX] {name} resolvido por fallback")
        except Exception as e:
            log.warning(f"assetfix: {type(e).__name__}: {e}")


# mitmproxy 12 nao registra classe so por existir: precisa desta lista
addons = [AssetFix()]
