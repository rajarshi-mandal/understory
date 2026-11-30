import Foundation
import SwiftData

@MainActor
enum SeedImporter {
    private static let versionKey = "seedVersion"

    static func importSeeds(_ seeds: [RemotePatch], version: String, into context: ModelContext, defaults: UserDefaults = .standard) throws {
        if defaults.string(forKey: versionKey) != version {
            let stale = try context.fetch(FetchDescriptor<Patch>(predicate: #Predicate { $0.isSeed }))
            for patch in stale where patch.visits.isEmpty && !patch.photos.contains(where: { $0.jpegData != nil }) {
                context.delete(patch)
            }
            try context.save()
        }

        let existing = Set(try context.fetch(FetchDescriptor<Patch>()).map(\.id))
        for seed in seeds where !existing.contains(seed.dto.properties.id) {
            context.insert(Patch(remote: seed, isSeed: true))
        }
        try context.save()
        defaults.set(version, forKey: versionKey)
    }
}
