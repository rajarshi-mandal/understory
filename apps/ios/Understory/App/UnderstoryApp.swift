import AppIntents
import OSLog
import SwiftData
import SwiftUI

@main
struct UnderstoryApp: App {
    private let modelContainer: ModelContainer
    @State private var services: AppServices
    @State private var router: Router
    @Environment(\.scenePhase) private var scenePhase

    init() {
        do {
            modelContainer = try ModelContainer(for: Patch.self, PatchPhoto.self, Visit.self, OutboxItem.self)
        } catch {
            fatalError("Couldn’t open the patch store: \(error)")
        }
        let services = AppServices(modelContainer: modelContainer)
        do {
            try SeedImporter.importSeeds(services.data.seedPatches, version: services.data.manifest.source + services.data.manifest.generatedAt,
                                         into: modelContainer.mainContext)
        } catch {
            Logger.store.error("Seed import failed: \(error.localizedDescription, privacy: .public)")
        }
        _services = State(initialValue: services)

        let router = Router()
        if let link = CommandLine.arguments.dropFirst().lazy.compactMap(URL.init(string:)).first(where: { $0.scheme == "understory" }) {
            router.open(link)
        }
        _router = State(initialValue: router)
        AppDependencyManager.shared.add(dependency: router)

        let live = services.live
        live.notifier.install()
        live.notifier.onOpen = {
            router.tab = .workday
            live.isChatRequested = true
        }
    }

    private static let isHostingTests = ["XCTestConfigurationFilePath", "XCTestBundlePath", "XCTestSessionIdentifier"]
        .contains { ProcessInfo.processInfo.environment[$0] != nil }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(services)
                .environment(router)
                .tint(Color.accent)
        }
        .modelContainer(modelContainer)
        .onChange(of: scenePhase, initial: true) { _, phase in
            switch phase {
            case .active:
                services.location.start()
                guard !Self.isHostingTests else { return }
                services.sync.startMonitoring()
                Task { await services.sync.flush() }
                services.live.sceneDidBecomeActive()
            case .background:
                services.location.stop()
                services.live.sceneDidEnterBackground()
            default:
                break
            }
        }
    }
}
