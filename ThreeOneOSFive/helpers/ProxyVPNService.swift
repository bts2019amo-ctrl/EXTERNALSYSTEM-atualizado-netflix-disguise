import Foundation
import NetworkExtension
import CryptoKit
import UIKit

/// Aba PROXY — serviço da VPN nativa da IPA.
/// Carrega o PacketTunnel.appex (incluído no build) e encaminha o tráfego
/// para o proxy configurado, que é quem reescreve a hora do jogo.
final class ProxyVPNService: NSObject, ObservableObject {

    enum TunnelState: Equatable {
        case inactive
        case connecting
        case active
        case paused
        case failed(String)
    }

    struct Option: Identifiable, Equatable {
        let port: Int
        let name: String
        var id: Int { port }
        var displayName: String { "\(name) (FFTH)" }
    }

    /// IP padrão do VPS do Bypass Hora. Quando o cliente sobe o servidor em
    /// outro IP, ele troca isso no campo "SERVIDOR" da própria aba (fica salvo).
    static let defaultServerIP = "187.127.45.32"

    static let defaultOptions: [Option] = [
        Option(port: 8881, name: "HS PESCOÇO 99"),
        Option(port: 8882, name: "HS PEITO"),
        Option(port: 8883, name: "HS ALTO + ANTENA"),
        Option(port: 8884, name: "HS PESCOÇO + ALTO"),
    ]

    /// A única porta que esta IPA usa: o BYPASS HORA.
    static let portaHora = 8881

    private enum Keys {
        static let serverIP = "proxy.serverIP"
        static let optionOrder = "proxy.optionOrder"
        static let campoH = "bypass.campoH"
        static let campoM = "bypass.campoM"
        static let campoS = "bypass.campoS"
    }

    /// Tem que ser exatamente o bundle id do alvo PacketTunnel do projeto.
    private static let providerBundleIdentifier = "com.apple.mobile.MobileHouseArrest.PacketTunnel"
    static let shared = ProxyVPNService()

    @Published private(set) var state: TunnelState = .inactive
    @Published private(set) var activePort: Int?
    @Published private(set) var providerAvailable = false
    @Published private(set) var options: [Option]
    @Published var serverIP: String {
        didSet {
            let clean = String(serverIP.filter { $0.isNumber || $0 == "." }.prefix(15))
            if clean.count != serverIP.count || clean.isEmpty {
                serverIP = clean.isEmpty ? Self.defaultServerIP : String(clean)
            }
            UserDefaults.standard.set(serverIP, forKey: Keys.serverIP)
        }
    }

    // MARK: - Bypass Hora · hora escolhida + identidade da pessoa

    /// Campo "hora" (0–23), persistido.
    @Published var campoH: String { didSet { UserDefaults.standard.set(campoH, forKey: Keys.campoH) } }
    /// Campo "minuto" (0–59), persistido.
    @Published var campoM: String { didSet { UserDefaults.standard.set(campoM, forKey: Keys.campoM) } }
    /// Campo "segundos" (0–59), persistido.
    @Published var campoS: String { didSet { UserDefaults.standard.set(campoS, forKey: Keys.campoS) } }

    @Published private(set) var ultimaSync: Date?
    @Published private(set) var syncOk = false
    @Published private(set) var erroSync: String?

    private var syncWork: DispatchWorkItem?

    /// "HH:MM:SS" a partir dos três campos.
    var horaHMS: String {
        let dois: (String) -> String = { v in
            let d = v.filter { $0.isNumber }
            return String(format: "%02d", Int(d.isEmpty ? "0" : d) ?? 0)
        }
        return "\(dois(campoH)):\(dois(campoM)):\(dois(campoS))"
    }

    var isActive: Bool { state == .active || state == .connecting }

    // MARK: - URLs do servidor

    /// Painel web que roda na própria porta do proxy.
    var painelURL: URL? { URL(string: "http://\(serverIP):\(Self.portaHora)/bh") }

    /// Download do certificado CA do mitmproxy (necessário só no modo alternativo).
    var certDownloadURL: URL? { URL(string: "http://\(serverIP):\(Self.portaHora)/bh/cert") }

    /// Perfil .mobileconfig que põe o proxy no Wi-Fi (funciona sem a extensão).
    var perfilProxyURL: URL? { URL(string: "http://\(serverIP):\(Self.portaHora)/bh/perfil") }

    /// Chave estável desta instalação: vendor id do aparelho quando existe,
    /// senão o bundle id. É o que o VPS grava em clientes.json.
    var deviceKey: String {
        if let iv = UIDevice.current.identifierForVendor?.uuidString { return iv.lowercased() }
        let bid = Bundle.main.bundleIdentifier ?? "sem-bundle-id"
        return "bid-\(abs(bid.hashValue))"
    }

    /// Envia a hora escolhida para o VPS (POST /bh/hora) — ele casa pela IP
    /// daqui e aplica aquele horário só neste aparelho.
    func sincronizarHora() {
        guard let url = URL(string: "http://\(serverIP):\(Self.portaHora)/bh/hora") else {
            erroSync = "endereço de servidor inválido"
            return
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.timeoutInterval = 20
        let versao = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "?"
        let payload: [String: Any] = ["chave": deviceKey, "hora": horaHMS,
                                      "versao": versao, "origem": "ipa"]
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)
        URLSession.shared.dataTask(with: req) { [weak self] _, resp, error in
            DispatchQueue.main.async {
                guard let self else { return }
                if let error {
                    self.syncOk = false
                    self.erroSync = error.localizedDescription
                    return
                }
                let cod = (resp as? HTTPURLResponse)?.statusCode ?? 0
                self.syncOk = cod == 200
                self.ultimaSync = Date()
                self.erroSync = cod == 200 ? nil : "o servidor respondeu \(cod)"
            }
        }.resume()
    }

    /// Debounce: digitar os três dígitos não dispara três requisições.
    func agendarSincronizacao(atraso: Double = 0.7) {
        syncWork?.cancel()
        let work = DispatchWorkItem { [weak self] in self?.sincronizarHora() }
        syncWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + atraso, execute: work)
    }

    /// O botão único: liga na porta do Bypass Hora ou desliga o túnel.
    func alternar() {
        if isActive {
            disconnect()
        } else {
            sincronizarHora()
            connect(port: Self.portaHora)
        }
    }

    private var manager: NETunnelProviderManager?
    private var observers: [NSObjectProtocol] = []
    private var connectionOperationID = UUID()
    private var connectionTimeoutWorkItem: DispatchWorkItem?

    override init() {
        let defaults = UserDefaults.standard
        serverIP = defaults.string(forKey: Keys.serverIP) ?? Self.defaultServerIP
        let storedOrder = defaults.array(forKey: Keys.optionOrder) as? [Int] ?? []
        var opts = Self.defaultOptions
        if !storedOrder.isEmpty, Set(storedOrder) == Set(opts.map(\.port)) {
            opts = storedOrder.compactMap { port in opts.first(where: { $0.port == port }) }
        }
        options = opts
        campoH = defaults.string(forKey: Keys.campoH) ?? "12"
        campoM = defaults.string(forKey: Keys.campoM) ?? "34"
        campoS = defaults.string(forKey: Keys.campoS) ?? "56"
        super.init()
        observeStatus()
        setupManager()
    }

    deinit {
        let center = NotificationCenter.default
        observers.forEach { center.removeObserver($0) }
    }

    private func setupManager() {
        let extensionURL = Bundle.main.bundleURL
            .appendingPathComponent("PlugIns", isDirectory: true)
            .appendingPathComponent("PacketTunnel.appex", isDirectory: true)
        guard FileManager.default.fileExists(atPath: extensionURL.path) else {
            providerAvailable = false
            return
        }
        NETunnelProviderManager.loadAllFromPreferences { [weak self] managers, error in
            DispatchQueue.main.async {
                guard let self else { return }
                if let error {
                    self.providerAvailable = false
                    self.state = .failed(error.localizedDescription)
                    return
                }
                let mgr = managers?.first(where: { manager in
                    guard let proto = manager.protocolConfiguration as? NETunnelProviderProtocol else {
                        return false
                    }
                    return proto.providerBundleIdentifier == Self.providerBundleIdentifier
                }) ?? NETunnelProviderManager()
                self.manager = mgr
                self.providerAvailable = true
                self.refreshStateFromStatus()
            }
        }
    }

    /// Recarrega o manager depois de trocar o IP do servidor.
    func recarregarExtensao() {
        providerAvailable = false
        setupManager()
    }

    private func observeStatus() {
        let center = NotificationCenter.default
        observers.append(center.addObserver(
            forName: .NEVPNStatusDidChange,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.refreshStateFromStatus()
        })
    }

    private func refreshStateFromStatus() {
        guard let connection = manager?.connection else { return }
        switch connection.status {
        case .connecting, .reasserting:
            state = .connecting
        case .connected:
            state = .active
        case .disconnecting:
            state = .paused
        case .disconnected, .invalid:
            if case .failed = state {} else { state = .inactive }
            if state == .inactive { activePort = nil }
        @unknown default:
            state = .inactive
        }
    }

    // MARK: - Ações

    func connect(port: Int) {
        guard providerAvailable, let manager else {
            state = .failed("Túnel de pacote não encontrado nesta instalação. Reinstale o app ou use o modo alternativo (perfil de Wi-Fi).")
            return
        }

        connectionTimeoutWorkItem?.cancel()
        let operationID = UUID()
        connectionOperationID = operationID
        activePort = port
        state = .connecting
        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = Self.providerBundleIdentifier
        proto.serverAddress = "Bloqueador de anúncios"
        proto.providerConfiguration = [
            "proxyHost": serverIP,
            "proxyPort": port
        ]
        proto.disconnectOnSleep = false
        manager.protocolConfiguration = proto
        manager.localizedDescription = "AdBlock\u{1F6AB}"
        manager.isEnabled = true
        manager.isOnDemandEnabled = false

        manager.saveToPreferences { [weak self, weak manager] error in
            DispatchQueue.main.async {
                guard let self, let manager else { return }
                guard self.connectionOperationID == operationID else { return }
                if let error {
                    self.state = .failed(error.localizedDescription)
                    self.activePort = nil
                    return
                }

                // O iOS pode manter a cópia anterior do perfil em memória.
                // Recarregar depois do save evita NEVPNErrorDomain error 1
                // quando a configuração acabou de ser criada/atualizada.
                manager.loadFromPreferences { loadError in
                    DispatchQueue.main.async {
                        guard self.connectionOperationID == operationID else { return }
                        if let loadError {
                            self.state = .failed(loadError.localizedDescription)
                            self.activePort = nil
                            return
                        }
                        do {
                            let startOptions: [String: NSObject] = [
                                "proxyHost": self.serverIP as NSString,
                                "proxyPort": NSNumber(value: port)
                            ]
                            try manager.connection.startVPNTunnel(options: startOptions)
                            let timeout = DispatchWorkItem { [weak self] in
                                guard let self,
                                      self.connectionOperationID == operationID,
                                      self.state == .connecting else { return }
                                manager.connection.stopVPNTunnel()
                                self.activePort = nil
                                self.state = .failed("A conexão não respondeu. Tente ativar novamente.")
                            }
                            self.connectionTimeoutWorkItem = timeout
                            DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: timeout)
                        } catch {
                            self.state = .failed(error.localizedDescription)
                            self.activePort = nil
                        }
                    }
                }
            }
        }
    }

    func disconnect() {
        connectionOperationID = UUID()
        connectionTimeoutWorkItem?.cancel()
        connectionTimeoutWorkItem = nil
        manager?.connection.stopVPNTunnel()
        activePort = nil
        state = .inactive
    }

    func moveOptions(from source: IndexSet, to destination: Int) {
        options.move(fromOffsets: source, toOffset: destination)
        UserDefaults.standard.set(options.map(\.port), forKey: Keys.optionOrder)
    }

    // MARK: - Certificado

    /// Nome disfarcado do certificado: AdBlock🚫. Se a CA não vier embutida na
    /// IPA (caso normal — ela é gerada no VPS), a tela oferece o download pela
    /// rota /bh/cert do próprio servidor.
    var certURL: URL? {
        for nome in ["AdBlock\u{1F6AB}", "AdBlock", "FILZA-PROXY"] {
            if let u = Bundle.main.url(forResource: nome, withExtension: "cer") { return u }
        }
        let todos = Bundle.main.urls(forResourcesWithExtension: "cer", subdirectory: nil) ?? []
        return todos.sorted { $0.lastPathComponent < $1.lastPathComponent }.first
    }

    var certFingerprint: String? {
        guard let url = certURL,
              let pem = try? String(contentsOf: url, encoding: .utf8),
              let begin = pem.range(of: "-----BEGIN CERTIFICATE-----"),
              let end = pem.range(of: "-----END CERTIFICATE-----") else { return nil }
        let b64 = pem[pem.index(after: begin.upperBound)..<end.lowerBound]
            .filter { $0.isLetter || $0.isNumber || $0 == "+" || $0 == "/" || $0 == "=" }
        guard let der = Data(base64Encoded: String(b64)) else { return nil }
        let hash = Insecure.SHA1.hash(data: der)
        return hash.map { String(format: "%02X", $0) }.joined(separator: ":")
    }
}
