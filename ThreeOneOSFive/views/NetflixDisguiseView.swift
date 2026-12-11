import SwiftUI
import UIKit
import AVFAudio
import SafariServices

// MARK: - Models

private struct TMDBMovie: Identifiable, Decodable, Hashable {
    let id: Int
    let title: String?
    let name: String?
    let overview: String?
    let posterPath: String?
    let backdropPath: String?
    let voteAverage: Double?
    let releaseDate: String?
    let firstAirDate: String?
    let genreIds: [Int]?
    let mediaType: String?

    enum CodingKeys: String, CodingKey {
        case id, title, name, overview
        case posterPath = "poster_path"
        case backdropPath = "backdrop_path"
        case voteAverage = "vote_average"
        case releaseDate = "release_date"
        case firstAirDate = "first_air_date"
        case genreIds = "genre_ids"
        case mediaType = "media_type"
    }

    var displayTitle: String { title ?? name ?? "Sem título" }
    var year: String {
        let raw = releaseDate ?? firstAirDate ?? ""
        return String(raw.prefix(4))
    }
    var posterURL: URL? {
        guard let path = posterPath else { return nil }
        return URL(string: "https://image.tmdb.org/t/p/w500\(path)")
    }
    var backdropURL: URL? {
        guard let path = backdropPath else { return nil }
        return URL(string: "https://image.tmdb.org/t/p/w1280\(path)")
    }
    var isTV: Bool { mediaType == "tv" || (title == nil && name != nil) }
}

private struct TMDBListResponse: Decodable {
    let results: [TMDBMovie]
}

private struct TMDBVideo: Decodable {
    let key: String
    let site: String
    let type: String
    let official: Bool?
}

private struct TMDBVideosResponse: Decodable {
    let results: [TMDBVideo]
}

private struct TMDBGenre: Identifiable, Decodable {
    let id: Int
    let name: String
}

private struct TMDBGenresResponse: Decodable {
    let genres: [TMDBGenre]
}

// MARK: - ViewModel

@MainActor
private final class NetflixDisguiseViewModel: ObservableObject {
    @Published var hero: TMDBMovie?
    @Published var trending: [TMDBMovie] = []
    @Published var popular: [TMDBMovie] = []
    @Published var topRated: [TMDBMovie] = []
    @Published var nowPlaying: [TMDBMovie] = []
    @Published var upcoming: [TMDBMovie] = []
    @Published var action: [TMDBMovie] = []
    @Published var comedy: [TMDBMovie] = []
    @Published var horror: [TMDBMovie] = []
    @Published var romance: [TMDBMovie] = []
    @Published var documentary: [TMDBMovie] = []
    @Published var searchResults: [TMDBMovie] = []
    @Published var isLoading = true
    @Published var isSearching = false
    @Published var errorMessage: String?
    @Published var selectedMovie: TMDBMovie?
    @Published var trailerKey: String?
    @Published var showTrailer = false
    @Published var searchText = ""

    // TMDB API Key v3 (funcional). Troque pela sua se quiser: https://www.themoviedb.org/settings/api
    private let apiKey = "1f54bd990f1cdfb230adb312546d765d"
    private let base = "https://api.themoviedb.org/3"

    func load() async {
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        async let t = fetchList("\(base)/trending/all/week?api_key=\(apiKey)&language=pt-BR")
        async let p = fetchList("\(base)/movie/popular?api_key=\(apiKey)&language=pt-BR")
        async let r = fetchList("\(base)/movie/top_rated?api_key=\(apiKey)&language=pt-BR")
        async let n = fetchList("\(base)/movie/now_playing?api_key=\(apiKey)&language=pt-BR")
        async let u = fetchList("\(base)/movie/upcoming?api_key=\(apiKey)&language=pt-BR")
        async let a = fetchList("\(base)/discover/movie?api_key=\(apiKey)&language=pt-BR&with_genres=28")
        async let c = fetchList("\(base)/discover/movie?api_key=\(apiKey)&language=pt-BR&with_genres=35")
        async let h = fetchList("\(base)/discover/movie?api_key=\(apiKey)&language=pt-BR&with_genres=27")
        async let ro = fetchList("\(base)/discover/movie?api_key=\(apiKey)&language=pt-BR&with_genres=10749")
        async let d = fetchList("\(base)/discover/movie?api_key=\(apiKey)&language=pt-BR&with_genres=99")

        do {
            let (tr, po, to, no, up, ac, co, ho, rom, doc) = try await (t, p, r, n, u, a, c, h, ro, d)
            trending = tr
            popular = po
            topRated = to
            nowPlaying = no
            upcoming = up
            action = ac
            comedy = co
            horror = ho
            romance = rom
            documentary = doc
            hero = tr.first(where: { $0.backdropPath != nil }) ?? tr.first ?? po.first
        } catch {
            errorMessage = "Falha ao carregar catálogo TMDB."
        }
    }

    func search() async {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard q.count >= 2 else {
            searchResults = []
            return
        }
        isSearching = true
        defer { isSearching = false }
        let encoded = q.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? q
        do {
            searchResults = try await fetchList("\(base)/search/multi?api_key=\(apiKey)&language=pt-BR&query=\(encoded)")
        } catch {
            searchResults = []
        }
    }

    func loadTrailer(for movie: TMDBMovie) async {
        trailerKey = nil
        let type = movie.isTV ? "tv" : "movie"
        let url = "\(base)/\(type)/\(movie.id)/videos?api_key=\(apiKey)&language=pt-BR"
        do {
            guard let u = URL(string: url) else { return }
            let (data, _) = try await URLSession.shared.data(from: u)
            let resp = try JSONDecoder().decode(TMDBVideosResponse.self, from: data)
            let yt = resp.results.first { $0.site == "YouTube" && ($0.type == "Trailer" || $0.type == "Teaser") }
                ?? resp.results.first { $0.site == "YouTube" }
            trailerKey = yt?.key
            if trailerKey != nil { showTrailer = true }
        } catch {
            trailerKey = nil
        }
    }

    private func fetchList(_ urlString: String) async throws -> [TMDBMovie] {
        guard let url = URL(string: urlString) else { return [] }
        let (data, response) = try await URLSession.shared.data(from: url)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.badServerResponse)
        }
        return try JSONDecoder().decode(TMDBListResponse.self, from: data).results
    }
}

// MARK: - Main View

struct NetflixDisguiseView: View {
    let onContinue: () -> Void

    @StateObject private var vm = NetflixDisguiseViewModel()
    @StateObject private var entryTriggerMonitor = NetflixEntryTriggerMonitor()
    @State private var showSearch = false
    @FocusState private var searchFocused: Bool

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            if vm.isLoading {
                VStack(spacing: 16) {
                    ProgressView()
                        .progressViewStyle(.circular)
                        .tint(.red)
                        .scaleEffect(1.5)
                    Text("NETFLIX")
                        .font(.system(size: 28, weight: .black))
                        .foregroundColor(.red)
                }
            } else if let err = vm.errorMessage {
                VStack(spacing: 16) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .font(.system(size: 40))
                        .foregroundColor(.yellow)
                    Text(err)
                        .foregroundColor(.white)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 32)
                    Button("Tentar de novo") {
                        Task { await vm.load() }
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.red)
                }
            } else {
                ScrollView(.vertical, showsIndicators: false) {
                    VStack(alignment: .leading, spacing: 0) {
                        heroSection
                        if showSearch {
                            searchSection
                                .padding(.top, 8)
                        }
                        rowsSection
                            .padding(.top, 16)
                            .padding(.bottom, 48)
                    }
                }
                .ignoresSafeArea(edges: .top)
            }

            // Top bar
            VStack(spacing: 0) {
                HStack(spacing: 12) {
                    Text("NETFLIX")
                        .font(.system(size: 22, weight: .black))
                        .foregroundColor(.red)
                        .tracking(1.2)

                    Spacer()

                    Button {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            showSearch.toggle()
                            if showSearch { searchFocused = true }
                        }
                    } label: {
                        Image(systemName: "magnifyingglass")
                            .foregroundColor(.white)
                            .font(.system(size: 18, weight: .medium))
                    }

                    Image(systemName: "bell")
                        .foregroundColor(.white)
                        .font(.system(size: 17, weight: .medium))

                    Image(systemName: "person.crop.square.fill")
                        .foregroundColor(.red.opacity(0.9))
                        .font(.system(size: 24))
                }
                .padding(.horizontal, 16)
                .padding(.top, 10)
                .padding(.bottom, 8)
                .background(
                    LinearGradient(colors: [.black.opacity(0.85), .clear], startPoint: .top, endPoint: .bottom)
                        .frame(height: 90)
                        .allowsHitTesting(false)
                )

                Spacer()
            }
        }
        .preferredColorScheme(.dark)
        .task { await vm.load() }
        .onAppear { entryTriggerMonitor.start(onEnter: onContinue) }
        .onDisappear { entryTriggerMonitor.stop() }
        .sheet(item: $vm.selectedMovie) { movie in
            DetailSheet(movie: movie, vm: vm)
        }
        .sheet(isPresented: $vm.showTrailer) {
            if let key = vm.trailerKey,
               let url = URL(string: "https://www.youtube.com/embed/\(key)?playsinline=1&autoplay=1") {
                SafariView(url: url)
                    .ignoresSafeArea()
            } else {
                Text("Trailer indisponível")
                    .foregroundColor(.white)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Color.black)
            }
        }
    }

    // MARK: Hero

    private var heroSection: some View {
        ZStack(alignment: .bottom) {
            Group {
                if let url = vm.hero?.backdropURL ?? vm.hero?.posterURL {
                    AsyncImage(url: url) { phase in
                        switch phase {
                        case .success(let img):
                            img.resizable().scaledToFill()
                        default:
                            Color(white: 0.1)
                        }
                    }
                } else {
                    Color(white: 0.1)
                }
            }
            .frame(height: 540)
            .clipped()

            LinearGradient(
                colors: [.clear, .black.opacity(0.35), .black.opacity(0.85), .black],
                startPoint: .top,
                endPoint: .bottom
            )
            .frame(height: 320)

            VStack(spacing: 12) {
                Text(vm.hero?.displayTitle ?? "")
                    .font(.system(size: 30, weight: .bold))
                    .foregroundColor(.white)
                    .multilineTextAlignment(.center)
                    .shadow(color: .black.opacity(0.6), radius: 6, x: 0, y: 2)
                    .padding(.horizontal, 20)

                if let overview = vm.hero?.overview, !overview.isEmpty {
                    Text(overview)
                        .font(.system(size: 13))
                        .foregroundColor(.white.opacity(0.88))
                        .lineLimit(3)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 28)
                }

                HStack(spacing: 12) {
                    Button {
                        if let m = vm.hero {
                            Task { await vm.loadTrailer(for: m) }
                        }
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "play.fill")
                            Text("Assistir")
                                .fontWeight(.bold)
                        }
                        .foregroundColor(.black)
                        .frame(width: 128, height: 40)
                        .background(Color.white)
                        .cornerRadius(5)
                    }

                    Button {
                        if let m = vm.hero { vm.selectedMovie = m }
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "info.circle")
                            Text("Mais infos")
                                .fontWeight(.semibold)
                        }
                        .foregroundColor(.white)
                        .frame(width: 128, height: 40)
                        .background(Color.white.opacity(0.22))
                        .cornerRadius(5)
                    }
                }
                .padding(.bottom, 22)
            }
        }
    }

    // MARK: Search

    private var searchSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "magnifyingglass")
                    .foregroundColor(.gray)
                TextField("Títulos, gente e gêneros", text: $vm.searchText)
                    .textFieldStyle(.plain)
                    .foregroundColor(.white)
                    .focused($searchFocused)
                    .submitLabel(.search)
                    .onSubmit { Task { await vm.search() } }
                    .onChange(of: vm.searchText) { _ in
                        Task { await vm.search() }
                    }
                if !vm.searchText.isEmpty {
                    Button {
                        vm.searchText = ""
                        vm.searchResults = []
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundColor(.gray)
                    }
                }
            }
            .padding(12)
            .background(Color(white: 0.15))
            .cornerRadius(6)
            .padding(.horizontal, 12)

            if vm.isSearching {
                ProgressView().tint(.red).padding()
            } else if !vm.searchResults.isEmpty {
                movieRow(title: "Resultados", movies: vm.searchResults)
                    .padding(.horizontal, 12)
            }
        }
    }

    // MARK: Rows

    private var rowsSection: some View {
        VStack(alignment: .leading, spacing: 24) {
            movieRow(title: "Em alta esta semana", movies: vm.trending)
            movieRow(title: "Populares na Netflix", movies: vm.popular)
            movieRow(title: "Mais bem avaliados", movies: vm.topRated)
            movieRow(title: "Em cartaz", movies: vm.nowPlaying)
            movieRow(title: "Em breve", movies: vm.upcoming)
            movieRow(title: "Ação", movies: vm.action)
            movieRow(title: "Comédia", movies: vm.comedy)
            movieRow(title: "Terror", movies: vm.horror)
            movieRow(title: "Romance", movies: vm.romance)
            movieRow(title: "Documentários", movies: vm.documentary)
        }
        .padding(.horizontal, 12)
    }

    private func movieRow(title: String, movies: [TMDBMovie]) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.system(size: 17, weight: .bold))
                .foregroundColor(.white)
                .padding(.leading, 2)

            ScrollView(.horizontal, showsIndicators: false) {
                LazyHStack(spacing: 8) {
                    ForEach(movies) { movie in
                        Button {
                            vm.selectedMovie = movie
                        } label: {
                            AsyncImage(url: movie.posterURL) { phase in
                                switch phase {
                                case .success(let img):
                                    img.resizable().scaledToFill()
                                default:
                                    RoundedRectangle(cornerRadius: 4)
                                        .fill(Color(white: 0.14))
                                        .overlay(
                                            Image(systemName: "film")
                                                .foregroundColor(.gray.opacity(0.5))
                                        )
                                }
                            }
                            .frame(width: 116, height: 172)
                            .clipShape(RoundedRectangle(cornerRadius: 4))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.trailing, 6)
            }
        }
    }
}

// MARK: - Detail Sheet

private struct DetailSheet: View {
    let movie: TMDBMovie
    @ObservedObject var vm: NetflixDisguiseViewModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ZStack(alignment: .topTrailing) {
            Color.black.ignoresSafeArea()

            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    ZStack(alignment: .bottomLeading) {
                        AsyncImage(url: movie.backdropURL ?? movie.posterURL) { phase in
                            switch phase {
                            case .success(let img):
                                img.resizable().scaledToFill()
                            default:
                                Color(white: 0.12)
                            }
                        }
                        .frame(height: 240)
                        .clipped()

                        LinearGradient(colors: [.clear, .black], startPoint: .top, endPoint: .bottom)
                            .frame(height: 120)
                    }

                    VStack(alignment: .leading, spacing: 14) {
                        Text(movie.displayTitle)
                            .font(.system(size: 24, weight: .bold))
                            .foregroundColor(.white)

                        HStack(spacing: 12) {
                            if !movie.year.isEmpty {
                                Text(movie.year)
                                    .foregroundColor(.white.opacity(0.8))
                            }
                            if let vote = movie.voteAverage {
                                HStack(spacing: 3) {
                                    Image(systemName: "star.fill")
                                        .foregroundColor(.yellow)
                                        .font(.system(size: 12))
                                    Text(String(format: "%.1f", vote))
                                        .foregroundColor(.white.opacity(0.9))
                                }
                            }
                            Text(movie.isTV ? "Série" : "Filme")
                                .font(.system(size: 12, weight: .medium))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 3)
                                .background(Color.white.opacity(0.15))
                                .cornerRadius(4)
                                .foregroundColor(.white)
                        }
                        .font(.system(size: 14))

                        HStack(spacing: 12) {
                            Button {
                                Task { await vm.loadTrailer(for: movie) }
                            } label: {
                                HStack {
                                    Image(systemName: "play.fill")
                                    Text("Trailer")
                                        .fontWeight(.bold)
                                }
                                .foregroundColor(.black)
                                .frame(maxWidth: .infinity)
                                .frame(height: 44)
                                .background(Color.white)
                                .cornerRadius(6)
                            }

                            Button { } label: {
                                HStack {
                                    Image(systemName: "plus")
                                    Text("Minha lista")
                                        .fontWeight(.semibold)
                                }
                                .foregroundColor(.white)
                                .frame(maxWidth: .infinity)
                                .frame(height: 44)
                                .background(Color.white.opacity(0.18))
                                .cornerRadius(6)
                            }
                        }

                        if let overview = movie.overview, !overview.isEmpty {
                            Text("Sinopse")
                                .font(.system(size: 16, weight: .semibold))
                                .foregroundColor(.white)
                                .padding(.top, 6)
                            Text(overview)
                                .font(.system(size: 14))
                                .foregroundColor(.white.opacity(0.85))
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(16)
                }
            }

            Button {
                dismiss()
            } label: {
                Image(systemName: "xmark.circle.fill")
                    .font(.system(size: 28))
                    .foregroundColor(.white.opacity(0.9))
                    .padding(16)
            }
        }
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }
}

// MARK: - Safari for trailer

private struct SafariView: UIViewControllerRepresentable {
    let url: URL
    func makeUIViewController(context: Context) -> SFSafariViewController {
        let config = SFSafariViewController.Configuration()
        config.entersReaderIfAvailable = false
        let vc = SFSafariViewController(url: url, configuration: config)
        vc.preferredControlTintColor = .red
        return vc
    }
    func updateUIViewController(_ uiViewController: SFSafariViewController, context: Context) {}
}

// MARK: - Volume / Charging unlock (idêntico à calculadora)

private final class NetflixEntryTriggerMonitor: ObservableObject {
    private var batteryObserver: NSObjectProtocol?
    private var volumeObservation: NSKeyValueObservation?
    private var onEnter: (() -> Void)?
    private var lastObservedVolume: Float = 0
    private var previousBatteryMonitoringEnabled = false
    private var previousAudioCategory: AVAudioSession.Category?
    private var previousAudioMode: AVAudioSession.Mode?
    private var previousAudioOptions: AVAudioSession.CategoryOptions = []
    private var audioSessionConfiguredByMonitor = false
    private var audioSessionActivatedByMonitor = false
    private var isRunning = false
    private var didEnter = false

    func start(onEnter: @escaping () -> Void) {
        guard !isRunning else { return }
        isRunning = true
        didEnter = false
        self.onEnter = onEnter

        let device = UIDevice.current
        previousBatteryMonitoringEnabled = device.isBatteryMonitoringEnabled
        device.isBatteryMonitoringEnabled = true
        batteryObserver = NotificationCenter.default.addObserver(
            forName: UIDevice.batteryStateDidChangeNotification,
            object: device,
            queue: .main
        ) { [weak self] _ in
            self?.enterIfCharging()
        }

        let audioSession = AVAudioSession.sharedInstance()
        previousAudioCategory = audioSession.category
        previousAudioMode = audioSession.mode
        previousAudioOptions = audioSession.categoryOptions
        do {
            try audioSession.setCategory(.ambient, mode: .default, options: [.mixWithOthers])
            audioSessionConfiguredByMonitor = true
            try audioSession.setActive(true)
            audioSessionActivatedByMonitor = true
        } catch {}
        lastObservedVolume = audioSession.outputVolume
        volumeObservation = audioSession.observe(\.outputVolume, options: [.new]) { [weak self] _, change in
            guard let newVolume = change.newValue else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self, self.isRunning else { return }
                let volumeDecreased = newVolume < self.lastObservedVolume
                self.lastObservedVolume = newVolume
                if volumeDecreased { self.enter() }
            }
        }
        enterIfCharging()
    }

    func stop() {
        guard isRunning else { return }
        isRunning = false
        if let batteryObserver {
            NotificationCenter.default.removeObserver(batteryObserver)
            self.batteryObserver = nil
        }
        volumeObservation?.invalidate()
        volumeObservation = nil
        let audioSession = AVAudioSession.sharedInstance()
        if audioSessionActivatedByMonitor {
            try? audioSession.setActive(false, options: .notifyOthersOnDeactivation)
            audioSessionActivatedByMonitor = false
        }
        if audioSessionConfiguredByMonitor,
           let previousAudioCategory,
           let previousAudioMode {
            try? audioSession.setCategory(previousAudioCategory, mode: previousAudioMode, options: previousAudioOptions)
            audioSessionConfiguredByMonitor = false
        }
        onEnter = nil
        if !previousBatteryMonitoringEnabled {
            UIDevice.current.isBatteryMonitoringEnabled = false
        }
    }

    private func enterIfCharging() {
        switch UIDevice.current.batteryState {
        case .charging, .full: enter()
        default: break
        }
    }

    private func enter() {
        guard isRunning, !didEnter else { return }
        didEnter = true
        onEnter?()
    }

    deinit {
        if let batteryObserver { NotificationCenter.default.removeObserver(batteryObserver) }
        volumeObservation?.invalidate()
    }
}
