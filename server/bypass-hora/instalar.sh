#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════
#  BYPASS HORA · instalador do servidor (rodar NO VPS, como root)
#
#  Uso:
#     cd /root/bypass-hora && bash instalar.sh
#
#  O que ele faz:
#   1. instala python3-venv + curl e cria o venv com o mitmproxy
#   2. copia os addons para /opt/bypass-hora
#   3. cria config.json (desligado), logs/, capture/, clientes.json
#   4. registra e sobe o serviço bypass-hora na porta 8881
#   5. libera a porta no ufw (se existir)
#   6. testa o painel em http://127.0.0.1:8881/bh
# ══════════════════════════════════════════════════════════════════════
set -euo pipefail

DIR=/opt/bypass-hora
PORT=8881
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> 1/6 dependencias"
export DEBIAN_FRONTEND=noninteractive
if command -v apt-get >/dev/null 2>&1; then
    apt-get update -qq
    apt-get install -y -qq python3 python3-venv python3-pip curl openssl ca-certificates >/dev/null
elif command -v dnf >/dev/null 2>&1; then
    dnf install -y -q python3 python3-pip curl openssl >/dev/null
elif command -v yum >/dev/null 2>&1; then
    yum install -y -q python3 python3-pip curl openssl >/dev/null
fi

echo "==> 2/6 copiando arquivos para $DIR"
mkdir -p "$DIR/logs" "$DIR/capture/reqs" "$DIR/capture/bodies" "$DIR/FALLBACK"
install -m 644 "$AQUI"/addon_*.py "$DIR"/
install -m 644 "$AQUI"/pbtime.py "$AQUI"/decode_pb.py "$AQUI"/scan_pb.py "$AQUI"/scan_tempo.py "$AQUI"/replay.py "$DIR"/ 2>/dev/null || true
install -m 644 "$AQUI"/bypass-hora.service /etc/systemd/system/bypass-hora.service

echo "==> 3/6 ambiente python + mitmproxy"
if [ ! -x "$DIR/venv/bin/mitmdump" ]; then
    python3 -m venv "$DIR/venv"
    "$DIR/venv/bin/pip" install --upgrade pip wheel >/dev/null
    "$DIR/venv/bin/pip" install "mitmproxy>=10,<12" >/dev/null
fi
"$DIR/venv/bin/mitmdump" --version | head -1

echo "==> 4/6 config inicial"
if [ ! -f "$DIR/config.json" ]; then
    cat > "$DIR/config.json" <<'JSON'
{
  "enabled": false,
  "modo": "delta",
  "hora": "12:34:56",
  "data": null,
  "fuso_hora": -3,
  "alvos": [
    { "url": "GetLoginHistory", "paths": ["1.1"], "onde": "todos", "ancora": "maxima" }
  ]
}
JSON
fi
[ -f "$DIR/clientes.json" ] || echo '{"clientes":{}}' > "$DIR/clientes.json"

echo "==> 5/6 firewall"
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow "$PORT"/tcp >/dev/null || true
    echo "    ufw: porta $PORT/tcp liberada"
else
    echo "    ufw inativo/ausente — libere $PORT/tcp no painel da hospedagem tambem"
fi

echo "==> 6/6 subindo servico"
systemctl daemon-reload
systemctl enable bypass-hora >/dev/null 2>&1 || true
systemctl restart bypass-hora
sleep 4

if systemctl is-active --quiet bypass-hora; then
    echo "    servico ATIVO"
else
    echo "!! servico nao subiu. Veja: journalctl -u bypass-hora -n 50 --no-pager"
    exit 1
fi

COD=""
for i in 1 2 3 4 5 6 7 8 9 10; do
    COD="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/bh" || true)"
    [ "$COD" = "200" ] && break
    sleep 1
done

if [ "$COD" = "200" ]; then
    IP="$(curl -s -m 5 ifconfig.me || hostname -I 2>/dev/null | awk '{print $1}')"
    echo
    echo "  PRONTO."
    echo "  Painel:      http://$IP:$PORT/bh"
    echo "  Certificado: http://$IP:$PORT/bh/cert"
    echo "  No app: aba Bypass Hora -> card SERVIDOR -> cole $IP -> TESTAR."
else
    echo "!! painel respondeu $COD. Veja: journalctl -u bypass-hora -n 50 --no-pager"
    exit 1
fi
