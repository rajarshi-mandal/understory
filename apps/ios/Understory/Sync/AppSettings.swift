import Foundation
import Observation

@MainActor
@Observable
final class AppSettings {
    private let defaults: UserDefaults

    var serverAddress: String {
        didSet { defaults.set(serverAddress, forKey: Keys.serverAddress) }
    }

    var volunteerID: String {
        didSet { defaults.set(volunteerID, forKey: Keys.volunteerID) }
    }

    var showsDemoPatches: Bool {
        didSet { defaults.set(showsDemoPatches, forKey: Keys.showsDemoPatches) }
    }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        serverAddress = defaults.string(forKey: Keys.serverAddress) ?? "http://localhost:8000"
        volunteerID = defaults.string(forKey: Keys.volunteerID) ?? "v-rajarshi"
        showsDemoPatches = defaults.bool(forKey: Keys.showsDemoPatches)
    }

    nonisolated static func normalizedServerAddress(_ text: String) -> String {
        var address = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if let url = address.firstMatch(of: /https?:\/\/[^\s|"'<>]+/) {
            address = String(url.output)
        } else if let firstWord = address.split(whereSeparator: \.isWhitespace).first {
            address = String(firstWord)
        }
        guard !address.isEmpty else { return address }
        if !address.lowercased().hasPrefix("http://"), !address.lowercased().hasPrefix("https://") {
            let host = address.split(separator: "/").first.map(String.init) ?? address
            let isLocal = host.hasPrefix("localhost") || host.hasPrefix("127.") || host.hasPrefix("192.168.") || host.hasPrefix("10.")
                || host.hasPrefix("172.") || host.hasSuffix(".local") || host.contains(":")
            address = (isLocal ? "http://" : "https://") + address
        }
        while address.hasSuffix("/") {
            address.removeLast()
        }
        return address
    }

    var serverURL: URL? {
        let trimmed = serverAddress.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed), let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https", url.host() != nil
        else { return nil }
        return url
    }

    private enum Keys {
        static let serverAddress = "serverAddress"
        static let volunteerID = "volunteerID"
        static let showsDemoPatches = "showsDemoPatches"
    }
}
