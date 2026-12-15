#!/usr/bin/env python3
# ══════════════════════════════════════════════════════════════
#  BYPASS HORA · PAINEL (roda dentro do próprio proxy na 8881)
#  As rotas começam com /bh, então não brigam com o tráfego do jogo.
#  Testado: gravar flow.response num hook "request" curto-circuita o
#  encaminhamento -- o resto sai normal pela mesma porta.
#
#    GET  /bh            painel (status + formulário de hora)
#    POST /bh/salvar     grava config.json (hora, modo, âncora, liga/desliga)
#    GET  /bh/cert       baixa o certificado CA (.crt)
#    GET  /bh/perfil     baixa .mobileconfig com proxy pronto (?ssid=NomeDoWifi)
#    GET  /bh/status     JSON p/ JavaScript
# ══════════════════════════════════════════════════════════════
import os, re, json, base64, hashlib, datetime, logging, urllib.parse, time
from html import escape
import time
from mitmproxy import http, ctx

BASE    = os.environ.get("BH_DIR", "/opt/bypass-hora")
CONF    = os.path.join(BASE, "config.json")
CLI     = os.path.join(BASE, "clientes.json")
CERT    = os.environ.get("BH_CERT", "/root/.mitmproxy/mitmproxy-ca-cert.pem")
LOGH    = os.path.join(BASE, "logs", "hora.log")
PORTA   = int(os.environ.get("BH_PORT", "8881"))
PREFIXO = "/bh"

lg = logging.getLogger("bh.painel"); lg.setLevel(logging.INFO); lg.propagate = False
if not lg.handlers:
    h = logging.FileHandler(os.path.join(BASE, "logs", "painel.log"), encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")); lg.addHandler(h)

PADRAO = {"enabled": False, "modo": "delta", "hora": "12:34:56", "data": None,
          "fuso_hora": -3, "alvos": [{"url": "GetLoginHistory", "paths": ["1.1"],
                                      "onde": "todos", "ancora": "maxima"}]}


def conf_ler():
    try:
        with open(CONF) as f:
            return {**PADRAO, **json.load(f)}
    except Exception:
        return dict(PADRAO)


def conf_gravar(**novos):
    c = conf_ler()
    c.update(novos)
    tmp = CONF + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONF)                     # troca atômica: o patcher pega pelo mtime
    return c


def logs_ultimos(n=12):
    try:
        with open(LOGH, encoding="utf-8", errors="replace") as f:
            linhas = [l.rstrip() for l in f if l.strip()]
        return linhas[-n:]
    except Exception:
        return []


def cert_b64():
    try:
        with open(CERT, "rb") as f:
            der = base64.b64encode(
                __import__("subprocess").run(["openssl", "x509", "-inform", "PEM", "-outform", "DER",
                                              "-in", CERT], capture_output=True).stdout).decode()
        return der.strip()
    except Exception:
        return ""


CSS = """
:root{--bg:#0d1117;--card:#161b22;--bd:#30363d;--tx:#e6edf3;--mu:#8b949e;--hi:#ff6a2b;--ok:#3fb950}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:18px}
h1{font-size:22px;margin:0 0 4px;letter-spacing:.5px}
small{color:var(--mu)}.wrap{max-width:760px;margin:0 auto}
.card{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:16px;margin:14px 0}
.card h2{margin:0 0 10px;font-size:15px;text-transform:uppercase;letter-spacing:1px;color:var(--mu)}
label{display:block;font-size:13px;color:var(--mu);margin:10px 0 4px}
input,select{width:100%;padding:12px;border-radius:10px;border:1px solid var(--bd);
background:#0b0f14;color:var(--tx);font-size:17px}
.row{display:flex;gap:10px}.row>*{flex:1}
button{width:100%;margin-top:14px;padding:15px;border:0;border-radius:12px;background:var(--hi);
color:#fff;font-size:18px;font-weight:700;-webkit-appearance:none}
button.alt{background:#21262d;border:1px solid var(--bd);font-weight:600}
a.btn{display:block;text-align:center;margin-top:10px;padding:14px;border-radius:12px;
border:1px solid var(--bd);background:#21262d;color:var(--tx);text-decoration:none;font-weight:600}
.grande{font-size:42px;font-weight:800;font-variant-numeric:tabular-nums;letter-spacing:1px}
.ok{color:var(--ok)}.mu{color:var(--mu)}pre{white-space:pre-wrap;font-size:11.5px;color:var(--mu);
background:#0b0f14;border:1px solid var(--bd);border-radius:10px;padding:10px;max-height:230px;overflow:auto}
.tag{display:inline-block;padding:3px 9px;border-radius:999px;border:1px solid var(--bd);
font-size:12px;margin-right:6px}
"""

PAGINA = """<!doctype html><html lang=pt-br><meta name=viewport content="width=device-width,initial-scale=1">
<title>BYPASS HORA</title><style>%(css)s</style><div class=wrap>
<h1>BYPASS HORA</h1><small>proxy na porta %(porta)s · %(host)s</small>
<div class=card><h2>Situação</h2>
 <div class=grande>%(hora)s</div>
 <div style="margin-top:8px">
  <span class=tag>%(estado)s</span><span class=tag>modo %(modo)s</span>
  <span class=tag>fuso UTC%(fuso)s</span></div>
 <p style="margin:12px 0 0"><a class=a href="%(pref)s">atualizar</a></p>
</div>

<form class=card method=post action="%(pref)s/salvar">
 <h2>Hora</h2>
 <div class=row>
  <div><label>hora (0-23)</label><input name=hh value="%(hh)s" inputmode=numeric pattern="\\d*"></div>
  <div><label>minuto (0-59)</label><input name=mm value="%(mm)s" inputmode=numeric pattern="\\d*"></div>
  <div><label>segundo (0-59)</label><input name=ss value="%(ss)s" inputmode=numeric pattern="\\d*"></div>
 </div>
 <label>Data (vazio = hoje)</label><input name=data value="%(data)s" placeholder="07/12/2026">
 <label>Fuso do celular (horas de Brasília = -3)</label><input name=fuso value="%(fuso)s" inputmode=numeric>
 <label>Como aplicar</label>
 <select name=modo>
  <option value=delta%(d_sel)s>delta — desloca tudo, lista continua coerente</option>
  <option value=exato%(e_sel)s>exato — grava esta hora em todas as entradas</option>
 </select>
 <label>Âncora do cálculo</label>
 <select name=ancora>
  <option value=maxima%(am_sel)s>maior horário (login mais recente)</option>
  <option value=primeira%(ap_sel)s>primeira entrada do arquivo</option>
  <option value=minima%(an_sel)s>menor horário</option>
 </select>
 <label>State</label>
 <select name=enabled><option value=1%(on_sel)s>ligado</option><option value=0%(off_sel)s>desligado</option></select>
 <button type=submit>APLICAR NO JOGO</button>
 <p class=mu style="margin:10px 0 0;font-size:12px">Depois de aplicar, abre o histórico de login no Free
  Fire. Não precisa reiniciar o proxy: o patcher relê este arquivo pelo mtime.</p>
</form>

<div class=card><h2>Celular</h2>
 <a class=btn href="%(pref)s/cert">1 · Baixar certificado</a>
 <p class=mu style="font-size:12.5px">Abre o arquivo → instalar perfil. Se o FF continuar reclamando:
  Ajustes → Geral → Sobre → Configurações de Certificado de Confiança → ligar o completo.</p>
 <label>Nome da sua rede Wi-Fi (pra gerar o perfil com proxy pronto)</label>
 <input id=ssid placeholder="ex.: Martins_5G">
 <a class=btn href="#" onclick="dl()">2 · Baixar perfil Wi-Fi (proxy automático)</a>
 <p class=mu style="font-size:12.5px">Instala o perfil e a rede passa a usar %(host)s:%(porta)s sozinha.
  Botão de VPN de verdade (aquela coisinha que liga sem entrar no Ajustes) só existe com app —
  <code>NEPacketTunnelProvider</code> dentro da IPA; isso é a versão web, um toque só.</p>
</div>

<div class=card><h2>Últimos registros</h2><pre>%(logs)s</pre></div>
</div>
<script>
function dl(){var s=document.getElementById('ssid').value.trim();
 location.href='%(pref)s/perfil?ssid='+encodeURIComponent(s);}
</script></html>"""


def mobileconfig(ssid, host):
    raiz = hashlib.sha1((ssid + host + str(PORTA)).encode()).hexdigest().upper()
    uid_wifi = "-".join([raiz[0:8], raiz[8:12], raiz[12:16], raiz[16:20], raiz[20:32]])
    uu = lambda n: "-".join([raiz[0:8], raiz[8:12], raiz[12:16], raiz[16:20], (raiz[20:32] + n)])[:36]
    ss = f"\n  <key>SSID</key><string>{escape(ssid)}</string>" if ssid else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
 <key>PayloadContent</key><array><dict>
  <key>PayloadType</key><string>com.apple.wifi.managed</string>
  <key>PayloadVersion</key><integer>1</integer>
  <key>PayloadIdentifier</key><string>sh.drael.bypasshora.wifi</string>
  <key>PayloadUUID</key><string>{uu('1')}</string>
  <key>PayloadDisplayName</key><string>BYPASS HORA</string>
  <key>AutoJoin</key><true/>
  <key>HideSSID</key><false/>{ss}
  <key>ProxyType</key><string>Manual</string>
  <key>ProxyServer</key><string>{escape(host)}</string>
  <key>ProxyPort</key><integer>{PORTA}</integer>
 </dict></array>
 <key>PayloadDisplayName</key><string>BYPASS HORA</string>
 <key>PayloadDescription</key><string>Proxy {escape(host)}:{PORTA} para o Free Fire</string>
 <key>PayloadIdentifier</key><string>sh.drael.bypasshora</string>
 <key>PayloadOrganization</key><string>drael.sh</string>
 <key>PayloadRemovalDisallowed</key><false/>
 <key>PayloadType</key><string>Configuration</string>
 <key>PayloadUUID</key><string>{uid_wifi}</string>
 <key>PayloadVersion</key><integer>1</integer>
</dict></plist>
""".encode()


def _ip_do_fluxo(flow):
    try:
        return flow.client_conn.peername[0]
    except Exception:
        try:
            return flow.client_conn.address[0]
        except Exception:
            return None

class Painel:
    def load(self, loader):
        ctx.log.info(f"[PAINEL] rotas em {PREFIXO}/* na porta {PORTA}")

    def _mark(self, sel, atual, valor):
        return " selected" if str(atual) == str(valor) else ""

    def request(self, flow: http.HTTPFlow):
        req = flow.request
        path = req.path.split("?")[0]
        qs = urllib.parse.parse_qs(req.query or "")
        pref = PREFIXO
        if path in ("/", ""):
            flow.response = http.Response.make(302, b"", {"Location": pref})
            return
        if not path.startswith(pref):
            return

        # ---------- JSON de status ----------
        if path.endswith("/status"):
            c = conf_ler()
            corpo = json.dumps({"hora": c.get("hora"), "modo": c.get("modo"),
                                "enabled": bool(c.get("enabled")), "fuso_hora": c.get("fuso_hora"),
                                "alvos": c.get("alvos"), "logs": logs_ultimos(20)},
                               ensure_ascii=False).encode()
            flow.response = http.Response.make(200, corpo, {"Content-Type": "application/json"})
            return

        # ---------- hora por aparelho (vem da IPA) ----------
        if path.endswith("/hora"):
            corpo = {}
            if req.raw_content:
                try:
                    corpo = json.loads(req.get_text() or "{}")
                except Exception:
                    corpo = {}
            try:
                corpo.update(dict(urllib.parse.parse_qsl(req.get_text() or "")))
            except Exception:
                pass
            chave = str(corpo.get("chave") or corpo.get("deviceKey") or "").strip()
            bruto = str(corpo.get("hora") or "").strip()
            m = re.match(r"^(\d{1,2})\D+(\d{1,2})?(?:\D+(\d{1,2}))?$", bruto) if bruto else None
            if m:
                hora = "%02d:%02d:%02d" % (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))
            elif re.match(r"^\d{1,2}:\d{1,2}(:\d{1,2})?$", bruto):
                p = bruto.split(":"); hora = "%s:%02d:%02d" % (p[0], int(p[1]), int(p[2]) if len(p) > 2 else 0)
            else:
                hora = conf_ler().get("hora") or "12:34:56"
            ip = _ip_do_fluxo(flow) or req.headers.get("X-Forwarded-For")
            ip = str(ip).split(",")[0].strip() if ip else None
            if not chave:
                chave = "ip:" + (ip or "desconhecido")
            ent = cli_gravar(chave, ip=ip, hora=hora, modo=corpo.get("modo"),
                             versao=corpo.get("versao"), origem=corpo.get("origem") or "ipa")
            lg.info(f"hora gravada chave={chave} ip={ip} hora={ent['hora']} modo={ent['modo']}")
            flow.response = http.Response.make(200, json.dumps(
                {"ok": True, "chave": chave, "hora": ent["hora"],
                 "modo": ent["modo"], "ip": ip}, ensure_ascii=False).encode(),
                {"Content-Type": "application/json"})
            return

        # ---------- quem ja escolheu hora ----------
        if path.endswith("/clientes"):
            flow.response = http.Response.make(200, json.dumps(cli_ler(), ensure_ascii=False).encode(),
                                               {"Content-Type": "application/json"})
            return

        # ---------- certificado ----------
        if path.endswith("/cert"):
            try:
                with open(CERT, "rb") as f:
                    blob = f.read()
            except OSError as e:
                flow.response = http.Response.make(404, f"sem certificado: {e}".encode(),
                                                   {"Content-Type": "text/plain"})
                return
            flow.response = http.Response.make(200, blob, {
                "Content-Type": "application/x-x509-ca-cert",
                "Content-Disposition": 'attachment; filename="bypasshora.crt"'})
            return

        # ---------- perfil Wi-Fi ----------
        if path.endswith("/perfil"):
            ssid = (qs.get("ssid", [""])[0] or "").strip()
            host = req.host or "187.127.45.32"
            flow.response = http.Response.make(200, mobileconfig(ssid, host), {
                "Content-Type": "application/x-apple-descriptionxml",
                "Content-Disposition": 'attachment; filename="bypasshora.mobileconfig"'})
            return

        # ---------- gravar config ----------
        if path.endswith("/salvar"):
            try:
                form = dict(urllib.parse.parse_qsl(req.get_text() if req.method == "POST" else ""))
            except Exception:
                form = {}
            if req.method == "POST" and req.raw_content:
                try:
                    form = dict(urllib.parse.parse_qsl(req.get_text()))
                except Exception:
                    pass
            hh = (form.get("hh") or "12").strip() or "12"
            mm = (form.get("mm") or "34").strip() or "0"
            ss = (form.get("ss") or "56").strip() or "0"
            hora = "%02d:%02d:%02d" % (int(hh), int(mm), int(ss))
            data = (form.get("data") or "").strip()
            # O formulario manda dd/mm/aaaa; o config guarda ISO (aaaa-mm-dd).
            for entrada, saida in (("%d/%m/%Y", "%Y-%m-%d"), ("%d/%m/%y", "%Y-%m-%d"),
                                   ("%d-%m-%Y", "%Y-%m-%d"), ("%d.%m.%Y", "%Y-%m-%d")):
                try:
                    data = datetime.datetime.strptime(data, entrada).strftime(saida)
                    break
                except ValueError:
                    continue
            try:
                fuso = int(float(form.get("fuso") or -3))
            except ValueError:
                fuso = -3
            modo = form.get("modo") if form.get("modo") in ("delta", "exato") else "delta"
            ancora = form.get("ancora") if form.get("ancora") in ("maxima", "primeira", "minima") else "maxima"
            ligado = (form.get("enabled") or "1") != "0"
            alvos = conf_ler().get("alvos") or PADRAO["alvos"]
            for a in alvos:
                a["ancora"] = ancora
            conf_gravar(enabled=bool(ligado), modo=modo, hora=hora,
                        data=data or None, fuso_hora=fuso, alvos=alvos)
            lg.info(f"painel salvou: enabled={ligado} hora={hora} modo={modo} ancora={ancora} "
                    f"data={data or 'hoje'} fuso={fuso}")
            flow.response = http.Response.make(
                302, b"", {"Location": f"{pref}?msg=salvo"})
            return

        # ---------- página ----------
        c = conf_ler()
        hora = c.get("hora") or "00:00:00"
        hh, mm, ss = (hora.split(":") + ["0", "0", "0"])[:3]
        alvos = c.get("alvos") or []
        ancora = (alvos[0].get("ancora") if alvos else "maxima") or "maxima"
        sel = self._mark
        corpo = PAGINA % {
            "css": CSS, "porta": PORTA, "host": escape(req.host or ""), "pref": pref,
            "hora": escape(hora),
            "estado": "LIGADO" if c.get("enabled") else "DESLIGADO",
            "modo": escape(str(c.get("modo"))), "fuso": escape(str(c.get("fuso_hora"))),
            "hh": hh, "mm": mm, "ss": ss, "data": escape(str(c.get("data") or "")),
            "d_sel": sel("d", c.get("modo"), "delta"), "e_sel": sel("e", c.get("modo"), "exato"),
            "am_sel": sel("am", ancora, "maxima"), "ap_sel": sel("ap", ancora, "primeira"),
            "an_sel": sel("an", ancora, "minima"),
            "on_sel": sel("on", bool(c.get("enabled")), True), "off_sel": sel("off", bool(c.get("enabled")), False),
            "logs": escape("\n".join(logs_ultimos(14))) or "(sem registros ainda)",
        }
        flow.response = http.Response.make(200, corpo.encode(), {"Content-Type": "text/html; charset=utf-8"})


addons = [Painel()]


# ---------- clientes.json: uma hora por aparelho ----------
def cli_ler():
    try:
        with open(CLI, encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else {"clientes": dados}
    except Exception:
        return {}


def cli_gravar(chave, ip=None, **novos):
    dados = cli_ler()
    lista = dados.setdefault("clientes", {})
    ent = dict(lista.get(chave) or {})
    ent.update({"hora": novos.get("hora") or ent.get("hora") or "12:34:56",
                "modo": novos.get("modo") or ent.get("modo") or "delta"})
    if ip:
        ent["ip"] = ip
    ent["ts"] = int(time.time())
    for k, v in novos.items():
        if v is not None:
            ent[k] = v
    lista[chave] = ent
    if ip:
        dados["ultimo_ip"] = ip
    tmp = CLI + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CLI)
    return ent
