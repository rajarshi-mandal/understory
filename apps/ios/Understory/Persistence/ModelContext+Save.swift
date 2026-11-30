import OSLog
import SwiftData

extension Logger {
    static let store = Logger(subsystem: "com.rajarshimandal.understory", category: "store")
}

extension ModelContext {
    func saveOrLog() {
        do {
            try save()
        } catch {
            Logger.store.error("Saving the patch store failed: \(error.localizedDescription, privacy: .public)")
        }
    }
}
