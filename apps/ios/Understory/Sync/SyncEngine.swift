import Foundation
import Network
import Observation
import OSLog
import SwiftData

@MainActor
@Observable
final class SyncEngine {
    enum State: Equatable {
        case idle
        case syncing
        case offline
        case notConfigured
    }

    private(set) var state: State = .idle
    private(set) var pendingCount = 0
    private(set) var stuckCount = 0
    private(set) var lastSyncedAt: Date?

    private let context: ModelContext
    private let settings: AppSettings
    private let session: URLSession
    private let propertyIDs: [String]
    private let pathMonitor = NWPathMonitor()
    private var isMonitoring = false
    private static let maxAttempts = 5
    private static let log = Logger(subsystem: "com.rajarshimandal.understory", category: "sync")

    init(context: ModelContext, settings: AppSettings, propertyIDs: [String], session: URLSession = .shared) {
        self.context = context
        self.settings = settings
        self.propertyIDs = propertyIDs
        self.session = session
        refreshCounts()
    }

    func startMonitoring() {
        guard !isMonitoring else { return }
        isMonitoring = true
        pathMonitor.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in await self?.flush() }
        }
        pathMonitor.start(queue: .global(qos: .utility))
    }

    func queueUpload(of photo: PatchPhoto) {
        guard photo.patch?.isDemo != true else { return }
        context.insert(OutboxItem(kind: .photo, entityID: photo.id, payload: nil))
        commit()
    }

    func queueUpsert(of patch: Patch) {
        guard !patch.isDemo else { return }
        let json: Data
        do {
            json = try patch.uploadJSON()
        } catch {
            Self.log.error("Couldn't encode patch \(patch.id, privacy: .public): \(error.localizedDescription, privacy: .public)")
            return
        }
        let kind = OutboxItem.Kind.patch.rawValue, id = patch.id
        let pending = try? context.fetch(FetchDescriptor<OutboxItem>(predicate: #Predicate { $0.kindRaw == kind && $0.entityID == id }))
        if let existing = pending?.first {
            existing.payload = json
            existing.attempts = 0
            existing.lastError = nil
        } else {
            context.insert(OutboxItem(kind: .patch, entityID: patch.id, payload: json))
        }
        commit()
    }

    func queueUpsert(of visit: Visit) {
        guard visit.patch?.isDemo != true, let dto = visit.dto, let json = try? ContractCoding.encoder().encode(dto) else { return }
        context.insert(OutboxItem(kind: .visit, entityID: visit.id, payload: json))
        commit()
    }

    func flush() async {
        guard state != .syncing else { return }
        guard let baseURL = settings.serverURL else {
            state = .notConfigured
            return
        }
        state = .syncing
        let client = APIClient(baseURL: baseURL, session: session)
        let queue = (try? context.fetch(FetchDescriptor<OutboxItem>(sortBy: [SortDescriptor(\.createdAt)]))) ?? []

        for item in queue where item.attempts < Self.maxAttempts {
            do {
                try await send(item, with: client)
                context.delete(item)
            } catch let error as URLError where error.isConnectivity {
                state = .offline
                commit()
                return
            } catch {
                item.attempts += 1
                item.lastError = error.localizedDescription
            }
            commit()
        }

        do {
            try await pull(with: client)
            lastSyncedAt = .now
            state = .idle
        } catch let error as URLError where error.isConnectivity {
            state = .offline
        } catch {
            Self.log.error("Pull failed: \(error.localizedDescription, privacy: .public)")
            state = .idle
        }
    }

    private func pull(with client: APIClient) async throws {
        let data = try await client.send(.patches(propertyIDs: propertyIDs))
        let remote = try RemotePatch.features(in: data)
        let kind = OutboxItem.Kind.patch.rawValue
        let unsent = Set(((try? context.fetch(FetchDescriptor<OutboxItem>(predicate: #Predicate { $0.kindRaw == kind }))) ?? []).map(\.entityID))
        let local = Dictionary(((try? context.fetch(FetchDescriptor<Patch>())) ?? []).map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })

        for patch in remote where !unsent.contains(patch.dto.properties.id) {
            if let existing = local[patch.dto.properties.id] {
                existing.apply(patch)
            } else {
                context.insert(Patch(remote: patch, isSeed: false))
            }
        }
        commit()
    }

    private func send(_ item: OutboxItem, with client: APIClient) async throws {
        switch item.kind {
        case .photo:
            let id = item.entityID
            guard let photo = try context.fetch(FetchDescriptor<PatchPhoto>(predicate: #Predicate { $0.id == id })).first,
                  let jpeg = photo.jpegData
            else { return }
            try await client.send(.putPhoto(id: id, jpeg: await Self.downscaled(jpeg)))
        case .patch:
            try await client.send(.putPatch(id: item.entityID, json: item.payload ?? Data()))
        case .visit:
            try await client.send(.putVisit(id: item.entityID, json: item.payload ?? Data()))
        case nil:
            return
        }
    }

    @concurrent
    private static func downscaled(_ jpeg: Data) async -> Data {
        ImageDecoding.uploadJPEG(jpeg)
    }

    private func commit() {
        context.saveOrLog()
        refreshCounts()
    }

    private func refreshCounts() {
        let all = (try? context.fetch(FetchDescriptor<OutboxItem>())) ?? []
        pendingCount = all.count
        stuckCount = all.count { $0.attempts >= Self.maxAttempts }
    }
}
