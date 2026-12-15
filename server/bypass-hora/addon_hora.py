# ══════════════════════════════════════════════════════════════
#  BYPASS HORA · PATCHER  (porta 8881)
#  Reescreve os campos de tempo nas respostas do Free Fire.
#  Desligado por padrao: config.json -> {"enabled": false}
#  Dois modos:
#    "delta"  desloca todo epoch/ISO pelo intervalo entre o agora
#             real e a hora digitada (histórico inteiro fica coerente)
#    "exato"  escreve a hora digitada nos campos candidatos
# ══════════════════════════════════════════════════════════════
import os, re, json, time, datetime, logging, calendar
from mitmproxy import http, ctx

BASE  = os.environ.get("BH_DIR", "/opt/bypass-hora")
CONF  = os.path.join(BASE, "config.json")
LOG_DIR = os.path.join(BASE, "logs")
CLIENTES = os.path.join(BASE, "clientes.json")
os.makedirs(LOG_DIR, exist_ok=True)
def _logger():
    lg = logging.getLogger("bh.hora"); lg.setLevel(logging.INFO); lg.propagate = False
    if not lg.handlers:
        h = logging.FileHandler(os.path.join(LOG_DIR, "hora.log"), encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        lg.addHandler(h)
    return lg


log = _logger()


def hora_da_pessoa(flow, conf):
    """Casa a IP/identifierForVendor do fluxo com clientes.json e devolve
    uma copia da config com a HORA DAQUELA PESSOA. Cai no config global
    quando ninguém casou."""
    ip = _ip_do_fluxo(flow)
    try:
        with open(CLIENTES, encoding="utf-8") as f:
            dados = json.load(f)
    except Exception:
        return conf
    lista = dados.get("clientes") if isinstance(dados, dict) else None
    if not isinstance(lista, dict) or not lista:
        return conf
    achou = None
    for chave, ent in lista.items():
        if not isinstance(ent, dict):
            continue
        if ip and str(ent.get("ip") or "") == str(ip):
            achou = ent; break
    if achou is None and isinstance(dados, dict):
        ult = str(dados.get("ultimo_ip") or "")
        if ult and ult == str(ip):
            for chave, ent in lista.items():
                if isinstance(ent, dict) and str(ent.get("ip") or "") == str(ip):
                    achou = ent; break
    if not achou:
        return conf
    novo = dict(conf)
    if achou.get("hora"):
        novo["hora"] = achou["hora"]
    if achou.get("modo"):
        novo["modo"] = achou["modo"]
    novo["_pessoa"] = ip or "?"
    return novo

RE_KEY  = re.compile(r"(time|date|stamp|hour|min|sec|epoch|^ts$|login|created|updated|"
                     r"expire|start|end|online|seen)", re.I)
RE_EPOCH = re.compile(r"(?<![\d.])(1[0-9]{9})(?![\d.])")
RE_EPOCH_MS = re.compile(r"(?<![\d.])(1[0-9]{12})(?![\d.])")
RE_ISO = re.compile(r"(20\d{2}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)")

DEFAULT = {"enabled": False, "modo": "delta", "hora": "00:00:00",
           "data": None, "aplicar_em": [], "so_json": True}


def _ip_do_fluxo(flow):
    try:
        return flow.client_conn.peername[0]
    except Exception:
        try:
            return flow.client_conn.address[0]
        except Exception:
            return None

class HoraPatcher:
    def load(self, loader):
        ctx.log.info("[HORA] patcher carregado (desligado até config.json habilitar)")
        self._conf, self._mtime = {}, 0.0

    def _read_conf(self):
        try:
            mt = os.path.getmtime(CONF)
        except OSError:
            return DEFAULT
        if mt != self._mtime:
            self._mtime = mt
            try:
                with open(CONF) as f:
                    self._conf = {**DEFAULT, **json.load(f)}
                log.info(f"config recarregada: enabled={self._conf['enabled']} "
                         f"modo={self._conf['modo']} hora={self._conf['hora']}")
            except Exception as e:
                log.warning(f"config ilegível ({e}); usando padrão")
                self._conf = dict(DEFAULT)
        return self._conf

    # ---------- helpers de tempo ----------
    @staticmethod
    def _fuso(conf):
        try:
            return int(float(conf.get("fuso_hora")))
        except (TypeError, ValueError):
            return -3

    @staticmethod
    def _data_conf(texto):
        """Aceita 07/12/2026 (painel), 2026-12-07 e variantes. None = hoje."""
        texto = (texto or "").strip()
        if not texto:
            return None
        for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
            try:
                d = datetime.datetime.strptime(texto, formato)
                return d.year, d.month, d.day
            except ValueError:
                continue
        log.warning(f"data ilegivel no config ({texto!r}); usando hoje")
        return None

    def _target_epoch(self, conf):
        """Hora escolhida no FUSO DO CELULAR -> epoch UTC."""
        hms = (conf.get("hora") or "00:00:00").split(":")
        try:
            hh = int(hms[0] or 0); mm = int(hms[1]) if len(hms) > 1 else 0
            ss = int(hms[2]) if len(hms) > 2 else 0
        except ValueError:
            hh = mm = ss = 0
        fuso = self._fuso(conf)
        dia = self._data_conf(conf.get("data"))
        if dia is None:
            local = datetime.datetime.utcfromtimestamp(time.time() + fuso * 3600)
            dia = (local.year, local.month, local.day)
        y, mo, dd = dia
        # calendar.timegm trata os campos como UTC; subtrair o fuso converte
        # a hora de parede do celular para o instante real em UTC.
        return int(calendar.timegm((y, mo, dd, hh, mm, ss)) - fuso * 3600)

    def _rewrite_json(self, node, delta_s, conf, target):
        """Percorre o JSON; retorna nó novo com tempos ajustados."""
        hits = 0
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if isinstance(v, (dict, list)):
                    out[k] = self._rewrite_json(v, delta_s, conf, target); continue
                nv = self._scalar(k, v, delta_s, conf, target)
                if nv is not v:
                    hits += 1
                out[k] = nv
            return out
        if isinstance(node, list):
            return [self._rewrite_json(v, delta_s, conf, target) for v in node]
        return node

    def _scalar(self, key, val, delta_s, conf, target):
        wanted = conf.get("aplicar_em") or []
        key_ok = (not wanted) or any(w.lower() in str(key).lower() for w in wanted)
        if not key_ok:
            return val
        if isinstance(val, bool) or val is None:
            return val
        if isinstance(val, int):
            exato = (conf.get("modo") == "exato")
            if exato:
                return target if abs(val) > 1_000_000_000 else val
            if abs(val) >= 1_000_000_000_000:                 # epoch ms
                return val + delta_s * 1000
            if abs(val) >= 1_000_000_000:                     # epoch s
                return val + delta_s
            return val
        if isinstance(val, str):
            if RE_ISO.fullmatch(val.strip()) or re.search(RE_ISO, val):
                newh = time.strftime("%H:%M:%S", time.gmtime(target)) if conf.get("modo") == "exato" else None
                return RE_ISO.sub(lambda m: f"{m.group(1)}T{newh}" if newh
                                  else f"{m.group(1)}T{m.group(2)}", val)
            if re.search(r"\d{2}:\d{2}:\d{2}", val) and conf.get("modo") == "exato":
                return re.sub(r"\d{2}:\d{2}:\d{2}", conf["hora"], val)
            if val.isdigit() and len(val) in (10, 13):
                return str(self._scalar(key, int(val), delta_s, conf, target))
        return val

    # ---------- hook ----------
    def response(self, flow: http.HTTPFlow):
        conf = self._read_conf()
        if not conf.get("enabled"):
            return
        if not conf.get("enabled"):
            return
        res = flow.response
        if res is None or not res.content:
            return
        ct = (res.headers.get("content-type") or "").lower()
        if conf.get("so_json", True) and "json" not in ct and "text" not in ct:
            return

        now = int(time.time())
        target = self._target_epoch(conf)
        delta_s = target - now
        try:
            txt = res.get_text(strict=False)
            obj = json.loads(txt)
        except Exception:
            # fallback textual: troca epochs soltos no corpo
            def _sub(m):
                return str(int(m.group(1)) + (delta_s if conf.get("modo") == "delta" else 0))
            new = RE_EPOCH.sub(_sub, txt)
            if new != txt:
                res.text = new
                log.info(f"[texto] aplicado delta={delta_s}s em {flow.request.pretty_url[:120]}")
            return

        novo = self._rewrite_json(obj, delta_s, conf, target)
        if novo != obj:
            res.text = json.dumps(novo, ensure_ascii=False)
            log.info(f"[json] delta={delta_s}s alvo={target} url={flow.request.pretty_url[:120]}")


# mitmproxy 12 nao registra classe so por existir: precisa desta lista
addons = [HoraPatcher()]


# ══════════════════════════════════════════════════════════════
#  PATCHER BINÁRIO (protobuf)
#  Os endpoints do FF respondem application/octet-stream, então o
#  patcher de JSON acima nunca os alcança. Este anda pelo buffer com
#  pbtime.rewrite e troca varints em caminhos explícitos ("1.1" =
#  campo 1 repetido > campo 1 da mensagem interna).
#
#  config.json:
#    "alvos": [{"url": "GetLoginHistory", "paths": ["1.1"], "onde": "todos"}]
#    "fuso_hora": -3       偏移 de Brasília usado pra transformar
#                           H:M:S em instante absoluto
# ══════════════════════════════════════════════════════════════
try:
    import sys as _sys
    _me = os.path.dirname(os.path.abspath(__file__))
    if _me not in _sys.path:
        _sys.path.insert(0, _me)
    import pbtime
except Exception as _e:                      # protobuf indisponível: seguede só o JSON
    pbtime = None
    log.warning(f"[HORA] pbtime não carregou ({_e}); patcher binário fica fora")

BIN_DEFAULT = {"enabled": False, "modo": "delta", "hora": "00:00:00", "data": None,
               "fuso_hora": -3, "alvos": [], "onde_padrao": "todos"}


class PatchHoraBin:
    def __init__(self):
        self._conf, self._mtime = dict(BIN_DEFAULT), 0.0
        self.n = 0

    def load(self, loader):
        ctx.log.info("[HORA] patcher binário pronto (pbtime=" +
                     ("ok" if pbtime else "SEM") + ")")

    # ---------- config ----------
    def _read(self):
        try:
            mt = os.path.getmtime(CONF)
        except OSError:
            return dict(BIN_DEFAULT)
        if mt != self._mtime:
            self._mtime = mt
            try:
                with open(CONF) as f:
                    raw = json.load(f)
                self._conf = {**BIN_DEFAULT, **raw}
                log.info(f"[BIN] recarregado enabled={self._conf['enabled']} "
                         f"modo={self._conf['modo']} hora={self._conf['hora']} "
                         f"fuso={self._conf['fuso_hora']} alvos={[a.get('url') for a in self._conf['alvos']]}")
            except Exception as e:
                log.warning(f"[BIN] config ilegível ({e})")
                self._conf = dict(BIN_DEFAULT)
        return self._conf

    def _target_epoch(self, conf):
        """H:M:S (+ data opcional) interpretados NO FUSO DO CLIENTE -> instante UTC."""
        fuso = float(conf.get("fuso_hora", -3)) * 3600
        hms = str(conf.get("hora") or "00:00:00").split(":")
        hh = int(hms[0] or 0)
        mm = int(hms[1]) if len(hms) > 1 else 0
        ss = int(hms[2]) if len(hms) > 2 else 0
        d = conf.get("data")
        if d:
            parts = [int(x) for x in re.split(r"[-/]", d.strip())]
            if len(parts) == 3 and parts[0] > 31:      # AAAA-MM-DD
                y, mo, dd = parts
            else:                                      # DD/MM/AAAA
                dd, mo, y = parts
        else:
            hoje = datetime.datetime.fromtimestamp(time.time() + fuso, datetime.timezone.utc)
            y, mo, dd = hoje.year, hoje.month, hoje.day
        naive = datetime.datetime(y, mo, dd, hh, mm, ss, tzinfo=datetime.timezone.utc)
        return int(naive.timestamp() - fuso)

    # ---------- hook ----------
    def response(self, flow: http.HTTPFlow):
        if pbtime is None:
            return
        conf = hora_da_pessoa(flow, self._read())
        if not conf.get("enabled"):
            return
        alvos = conf.get("alvos") or []
        if not alvos:
            return
        url = flow.request.pretty_url
        res = flow.response
        if res is None or not res.content:
            return
        raw = res.content
        target = self._target_epoch(conf)
        exato = str(conf.get("modo", "delta")).lower() == "exato"
        for alvo in alvos:
            chave = alvo.get("url") or ""
            paths = alvo.get("paths") or []
            if not chave or chave not in url or not paths:
                continue
            onde = alvo.get("onde") or conf.get("onde_padrao") or "todos"
            if isinstance(onde, str):
                onde = {"todos": None, "primeiro": {1}, "ultimo": {"ultima"}}.get(onde.lower(), None)
            olds = [v for p, k, v in pbtime.flat(pbtime.parse(raw)) if k == "varint" and p in set(paths)]
            if not olds:
                log.info(f"[BIN] {chave}: nenhum valor em {paths} neste corpo ({len(raw)}b)")
                continue
            ancora = str(alvo.get("ancora") or conf.get("ancora") or "maxima").lower()
            if ancora == "primeira":
                base = olds[0]
            elif ancora == "minima":
                base = min(olds)
            else:
                base = max(olds)          # o login mais recente = o topo da lista
            delta = 0 if exato else (target - base)
            counter = {}

            def cb(path, idx, old, _d=delta, _t=target, _e=exato, _w=onde):
                if _w is not None and idx not in _w:
                    return None
                if _e:
                    return _t if pbtime.eh_epoca(old) else old
                return old + _d

            novos, cnt = pbtime.rewrite(raw, paths, cb)
            if novos != raw:
                res.content = novos
                raw = novos
                self.n += 1
                mudados = [(p, i, o) for p, i, o in [] ]
                log.info(f"[BIN] {chave} patch #{self.n}: target={pbtime.fmt(target)} "
                         f"{'EXATO' if exato else f'DELTA {delta:+d}s'} "
                         f"base={pbtime.fmt(base)} ancora={ancora} pessoa={conf.get('_pessoa', '-')} "
                         f"ocurrencias={cnt}")
                for p, k, v in pbtime.flat(pbtime.parse(novos)):
                    if k == "varint" and p in set(paths):
                        log.info(f"[BIN]   {p} -> {v}  {pbtime.fmt(v)}")
            else:
                log.info(f"[BIN] {chave}: sem mudança (ocorrências={cnt})")


if pbtime is not None:
    addons.append(PatchHoraBin())
