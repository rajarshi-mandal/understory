import Foundation
import SwiftData

@Model
final class OutboxItem {
    enum Kind: String, Sendable {
        case photo
        case patch
        case visit
    }

    @Attribute(.unique) var id: UUID
    var createdAt: Date
    var kindRaw: String
    var entityID: String
    var payload: Data?
    var attempts: Int
    var lastError: String?

    init(kind: Kind, entityID: String, payload: Data?) {
        self.id = UUID()
        self.createdAt = .now
        self.kindRaw = kind.rawValue
        self.entityID = entityID
        self.payload = payload
        self.attempts = 0
    }

    var kind: Kind? { Kind(rawValue: kindRaw) }
}
