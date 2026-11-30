import Foundation
import Observation

enum AppTab: String, Hashable, CaseIterable {
    case workday, map, scan, patches, measure
}

@MainActor
@Observable
final class Router {
    var tab: AppTab = .map
    var patchPath: [String] = []
    var isSettingsPresented = false
    var measureTargetID: String?
    var pendingJoinCode: String?

    func open(_ url: URL) {
        guard url.scheme == "understory", let host = url.host() else { return }
        if let tab = AppTab(rawValue: host) {
            self.tab = tab
        } else if host == "patch", let id = url.pathComponents.dropFirst().first {
            tab = .patches
            patchPath = [id]
        } else if host == "settings" {
            isSettingsPresented = true
        } else if host == "join", let code = url.pathComponents.dropFirst().first, !code.isEmpty {
            tab = .workday
            pendingJoinCode = code
        }
    }

    func measure(_ patchID: String) {
        measureTargetID = patchID
        tab = .measure
    }
}
