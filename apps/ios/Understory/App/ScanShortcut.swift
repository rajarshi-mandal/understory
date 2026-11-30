import AppIntents

struct StartScanIntent: AppIntent {
    static let title: LocalizedStringResource = "Scan a Plant"
    static let description: IntentDescription? = IntentDescription("Opens Understory’s camera to identify an invasive plant or spotted lanternfly.")
    static let supportedModes: IntentModes = .foreground(.immediate)

    @AppDependency private var router: Router

    @MainActor
    func perform() async throws -> some IntentResult {
        router.tab = .scan
        return .result()
    }
}

struct UnderstoryShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: StartScanIntent(),
            phrases: ["Scan with \(.applicationName)", "Identify a plant with \(.applicationName)"],
            shortTitle: "Scan a Plant",
            systemImageName: "camera.viewfinder"
        )
    }
}
