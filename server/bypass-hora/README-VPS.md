# BYPASS HORA — o que subir na VPS

Tudo que precisa ir para o servidor está **nesta pasta**. Nada além disso.

## 1. Arquivos (13)

| Arquivo | Para que serve |
|---|---|
| `instalar.sh` | instala tudo, cria o serviço e testa |
| `bypass-hora.service` | unit do systemd (mitmproxy na porta 8881) |
| `addon_hora.py` | **patcher**: reescreve a hora nas respostas do jogo |
| `addon_painel.py` | painel web `/bh` + rotas `/bh/hora`, `/bh/cert`, `/bh/perfil` |
| `addon_pedidos.py` | guarda requisições do jogo em `capture/reqs` |
| `addon_espiao.py` | observa o tráfego (não injeta nada) |
| `addon_assetfix.py` | asset de fallback quando o CDN responde 403/404 |
| `pbtime.py` `decode_pb.py` `scan_pb.py` `scan_tempo.py` `replay.py` | ferramentas de estudo do protobuf (não rodam sozinhas) |
| `README-VPS.md` | este arquivo |

`venv/`, `logs/`, `capture/`, `FALLBACK/`, `config.json` e `clientes.json` são
**criados no servidor** pelo instalador. Não precisa mandar.

## 2. Subir e instalar

No seu PC, na pasta que contém `bypass-hora/`:

```bash
scp -r bypass-hora root@SEU_IP:/root/
```

No VPS:

```bash
ssh root@SEU_IP
cd /root/bypass-hora
bash instalar.sh
```

No fim aparece:

```
  PRONTO.
  Painel:      http://SEU_IP:8881/bh
  Certificado: http://SEU_IP:8881/bh/cert
```

Se falhar no passo 6:

```bash
systemctl status bypass-hora --no-pager
journalctl -u bypass-hora -n 50 --no-pager
```

## 3. Firewall

Só uma porta: **TCP 8881**. Se o provedor (Contabo, Hetzner, Oracle, AWS…)
tem firewall no painel, libere lá também — o `ufw` do servidor não resolve isso
sozinho.

```bash
ufw allow 8881/tcp
# teste de fora, do seu PC:
curl -s -o /dev/null -w '%{http_code}\n' http://SEU_IP:8881/bh
# tem que responder 200
```

## 4. Ligar no app

1. Abra a aba **Bypass Hora** (menu lateral, entre Avatar e Skin).
2. No card **SERVIDOR**, digite o IP da VPS e toque em **TESTAR** (o selo fica "ok").
   O IP fica salvo no aparelho; o app já vem apontando para `187.127.45.32` como padrão.
3. Escolha hora/minuto/segundo → **APLICAR HORA** (grava a hora só do seu aparelho
   no `clientes.json`, casada pelo IP).
4. **ATIVAR** → aceite a VPN na primeira vez.
5. Abra o jogo. Na tela "Toque para começar", desligue a VPN.

O painel do VPS (`/bh`) faz o mesmo de forma global: liga/desliga o patcher,
escolhe hora, modo (`delta` desloca tudo, `exato` grava a hora em cada campo),
fuso e data, e mostra os últimos registros.

## 5. Certificado (só no modo alternativo)

A VPN do app (PacketTunnel) **não** precisa de certificado: ela fala com o proxy
direto. O certificado só é necessário se você usar o **modo alternativo**
(perfil de Wi-Fi), porque aí o iOS faz MITM e precisa confiar na CA:

1. `http://SEU_IP:8881/bh/cert` no Safari → instalar perfil.
2. Ajustes → Geral → Sobre → Configurações de Certificado de Confiança → ligar.
3. Ajustes → Geral → VPN e Dispositivo → instalar o `.mobileconfig` gerado em
   `/bh/perfil?ssid=NomeDoWifi`.

## 6. Manutenção

```bash
systemctl restart bypass-hora     # reiniciar
systemctl stop bypass-hora        # parar
tail -f /opt/bypass-hora/logs/hora.log     # o que ele reescreveu
tail -f /opt/bypass-hora/logs/painel.log   # quem pediu hora
cat /opt/bypass-hora/clientes.json         # hora por aparelho (por IP)
cat /opt/bypass-hora/config.json           # config global
```

Desligar o patcher sem parar o proxy:

```bash
python3 - <<'EOF'
import json, pathlib
p = pathlib.Path('/opt/bypass-hora/config.json')
c = json.loads(p.read_text()); c['enabled'] = False
p.write_text(json.dumps(c, indent=2))
EOF
```

## 7. Observações

- `BH_MITM_DOMAINS` no `.service` limita quais domínios passam por MITM. Se o jogo
  atualizar e parar de pegar a hora, é o primeiro lugar a olhar.
- `addon_assetfix` usa `BH_FALLBACK_DIR` (`/opt/bypass-hora/FALLBACK`); vazio ele
  só registra aviso e não atrapalha.
- O patcher **não** mexe no relógio do aparelho nem exige root: ele reescreve o
  campo de tempo nas respostas que passam pelo proxy.
- Fuso: o painel grava `fuso_hora` (padrão -3, Brasil). A hora escolhida é
  convertida para UTC antes de comparar com os campos do protobuf — se você
  mudar de fuso, ajuste esse campo no painel.
