# BYPASS HORA — como foi encaixado neste projeto

A aba **Bypass Hora** entrou no menu lateral, logo depois de **Avatar**
(ordem: Cachê · Avatar · **Bypass Hora** · Skin · External · Holograma).
Ela não lista patch nenhum: abre a tela da VPN que conversa com o servidor
e reescreve a hora da partida.

## O que veio do pacote `BypassHora`

| Origem | Destino no projeto | O que é |
|---|---|---|
| `app/ProxyTabView.swift` | `ThreeOneOSFive/views/ProxyTabView.swift` | a tela da aba (hora, botão ATIVAR, servidor, certificado, guia) |
| `app/ProxyVPNService.swift` | `ThreeOneOSFive/helpers/ProxyVPNService.swift` | serviço da VPN (NetworkExtension) + POST `/bh/hora` |
| `tunel/PacketTunnelProvider.swift` | `PacketTunnel/PacketTunnelProvider.swift` | túnel de pacotes (extensão `PacketTunnel.appex`) |
| `tunel/PacketTunnel-Info.plist` | `PacketTunnel/Info.plist` | extensão do tipo `packet-tunnel-provider` |
| `tunel/PacketTunnel.entitlements` | `PacketTunnel/PacketTunnel.entitlements` | entitlement da extensão |
| `servidor/*` | `server/bypass-hora/` | os addons do mitmproxy + instalador + README |

A parte de servidor também sai empacotada pronta para subir na VPS
(`bypass-hora-vps.tar.gz`), com o passo a passo em `server/bypass-hora/README-VPS.md`.

## O que mudou no projeto Xcode

- `ThreeOneOSFive.xcodeproj` ganhou o alvo **PacketTunnel**
  (`com.apple.app-extension`, `com.apple.networkextension.packet-tunnel`),
  com **Embed App Extensions** e dependência no alvo do app.
- `ProxyTabView.swift` e `ProxyVPNService.swift` entraram no alvo do app
  (grupos `views` e `helpers`).
- `ContentView.swift`: `GameTab` ganhou `.bypassHora`; `category` virou opcional
  (a aba não tem categoria de patch); `dashboardPage` passou a mostrar
  `ProxyTabView()` quando a aba escolhida é a Bypass Hora.
- `Info.plist`: `NSAppTransportSecurity` liberado (o app fala com o VPS por
  `http://` na 8881).
- `FilzaCompatibility.entitlements`: mantém o App Group do Filza e soma
  `com.apple.developer.networking.networkextension` = `packet-tunnel-provider`.

## Onde trocar o IP do servidor

Duas opções:

1. **No app** — card **SERVIDOR** da aba Bypass Hora. Fica salvo no aparelho.
2. **No código** — `ProxyVPNService.defaultServerIP` e o valor inicial de
   `proxyHost` em `PacketTunnel/PacketTunnelProvider.swift`
   (hoje `187.127.45.32`). Serve de padrão para quem instalar de novo.

## Assinatura (importante)

O túnel nativo exige perfil com a capability **Network Extension**
(`packet-tunnel-provider`). Conta gratuita da Apple não emite esse entitlement:
nesse caso o app instala, mas o botão **ATIVAR** falha e a própria aba mostra o
**modo alternativo** (perfil de Wi-Fi `.mobileconfig` + certificado do painel),
que funciona sem a extensão.

Build sem assinatura continua igual:

```bash
bash build_unsigned.sh          # gera build/Filza-External-V1000-unsigned.ipa
```

Depois assine com eSign / Sideloadly / TrollStore.

## Arquivos que mudaram nesta integração

```
ThreeOneOSFive/ContentView.swift                  (aba nova)
ThreeOneOSFive/Info.plist                         (ATS)
ThreeOneOSFive/FilzaCompatibility.entitlements    (+ network extension)
ThreeOneOSFive/views/ProxyTabView.swift           (novo)
ThreeOneOSFive/helpers/ProxyVPNService.swift      (novo)
PacketTunnel/                                     (novo: alvo de extensão)
server/bypass-hora/                               (novo: servidor)
ThreeOneOSFive.xcodeproj/project.pbxproj          (alvo + embeds + sources)
```

Também foram removidas ligações órfãs que já vinham no `project.pbxproj`
(IDs `3105Q2xx`, `3105P2xx` e `3105M200` apontando para objetos que não existiam
mais) — sem isso o Xcode não abre o projeto.
