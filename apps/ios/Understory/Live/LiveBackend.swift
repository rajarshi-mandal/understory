import Foundation
import OSLog

protocol LiveBackend: Sendable {
    var isPractice: Bool { get }

    func volunteers() async throws -> [Volunteer]
    func workdays(volunteerID: String?) async throws -> [Workday]
    func workday(joinCode: String) async throws -> Workday?
    func workday(id: String, volunteerID: String, code: String?) async throws -> Workday
    func updateTask(_ update: TaskUpdate, patchID: String, workdayID: String, code: String) async throws -> TaskStatus?
    func setSharing(_ sharing: Bool, volunteerID: String, workdayID: String, code: String) async throws
    func sendLocations(_ pings: [LocationPing], workdayID: String, code: String) async throws
    func messages(workdayID: String, volunteerID: String, since: Date?, code: String?) async throws -> [WorkdayMessage]
    func send(_ draft: MessageDraft, workdayID: String, code: String) async throws -> WorkdayMessage?
    func markRead(messageID: String, workdayID: String, volunteerID: String, code: String) async throws
    func progress(workdayID: String, code: String?) async throws -> WorkdayProgress
    func reminders(propertyID: String) async throws -> [Reminder]
    func uploadPhoto(id: String, jpeg: Data) async throws
    func photoURL(id: String) -> URL?
    func events(workdayID: String, volunteerID: String, code: String?, lastEventID: String?) -> AsyncThrowingStream<LiveStreamItem, any Error>
}

enum LiveStreamItem: Sendable {
    case connected
    case event(LiveEvent)
    case reconnecting
}

enum LiveError: LocalizedError, Equatable {
    case noServer
    case wrongCode
    case notFound
    case notLive
    case sharingOff
    case offline
    case server(Int)

    var errorDescription: String? {
        switch self {
        case .noServer: "Set the server address in Settings first."
        case .wrongCode: "That join code doesn’t match a workday. Check it with your leader."
        case .notFound: "That workday isn’t on the server anymore."
        case .notLive: "The workday isn’t live right now."
        case .sharingOff: "The server hasn’t recorded your location opt-in yet."
        case .offline: "No connection to the server right now."
        case .server(let code): code >= 500 ? "Unexpected server error." : "The server answered \(code)."
        }
    }

    init(_ error: any Error) {
        if let live = error as? LiveError {
            self = live
        } else if let url = error as? URLError {
            self = url.isConnectivity ? .offline : .server(url.code.rawValue)
        } else if case .status(let code, let body)? = error as? APIError {
            switch code {
            case 403 where body.contains("location_sharing_off"): self = .sharingOff
            case 401, 403: self = .wrongCode
            case 404: self = .notFound
            case 409: self = .notLive
            default: self = .server(code)
            }
        } else {
            self = .offline
        }
    }

    var isTransient: Bool {
        switch self {
        case .offline: true
        case .server(let code): code >= 500 || code < 100
        default: false
        }
    }
}

extension String {
    var normalizedJoinCode: String {
        uppercased().filter { $0.isLetter || $0.isNumber }
    }
}

struct HTTPLiveBackend: LiveBackend {
    let baseURL: URL
    var session: URLSession = .shared
    var isPractice: Bool { false }

    private static let log = Logger(subsystem: "com.rajarshimandal.understory", category: "live")

    private var client: APIClient { APIClient(baseURL: baseURL, session: session, timeout: 30) }

    private func codeHeader(_ code: String?) -> [String: String] {
        code.map { ["X-Workday-Code": $0] } ?? [:]
    }

    private func json(_ value: some Encodable) throws -> Data {
        try ContractCoding.encoder().encode(value)
    }

    func volunteers() async throws -> [Volunteer] {
        try await client.send(Endpoint(method: "GET", path: "volunteers"), decoding: LenientList<Volunteer>.self).items
    }

    func workdays(volunteerID: String?) async throws -> [Workday] {
        var query = [URLQueryItem(name: "status", value: "published,live")]
        if let volunteerID { query.append(URLQueryItem(name: "volunteer_id", value: volunteerID)) }
        return try await client.send(Endpoint(method: "GET", path: "workdays", query: query), decoding: LenientList<Workday>.self).items
    }

    func workday(joinCode: String) async throws -> Workday? {
        let code = joinCode.normalizedJoinCode
        guard !code.isEmpty else { return nil }
        let open = try await workdays(volunteerID: nil)
            .sorted { ($0.status == .live ? 0 : 1, $0.startDate ?? .distantFuture) < ($1.status == .live ? 0 : 1, $1.startDate ?? .distantFuture) }
        for candidate in open.prefix(30) {
            do {
                var workday = try await workday(id: candidate.id, volunteerID: "", code: code)
                workday.joinCode = workday.joinCode ?? code
                return workday
            } catch {
                let failure = LiveError(error)
                guard failure == .wrongCode || failure == .notFound else { throw error }
            }
        }
        return nil
    }

    func workday(id: String, volunteerID: String, code: String?) async throws -> Workday {
        let query = volunteerID.isEmpty ? [] : [URLQueryItem(name: "volunteer_id", value: volunteerID)]
        return try await client.send(Endpoint(method: "GET", path: "workdays/\(id)", query: query, headers: codeHeader(code)),
                                     decoding: Workday.self)
    }

    private func volunteerQuery(_ volunteerID: String?) -> [URLQueryItem] {
        volunteerID.map { [URLQueryItem(name: "volunteer_id", value: $0)] } ?? []
    }

    func updateTask(_ update: TaskUpdate, patchID: String, workdayID: String, code: String) async throws -> TaskStatus? {
        let data = try await client.send(Endpoint(method: "PUT", path: "workdays/\(workdayID)/tasks/\(patchID)",
                                                  query: volunteerQuery(update.volunteerID), body: try json(update),
                                                  contentType: "application/json", headers: codeHeader(code)))
        return try? ContractCoding.decoder().decode(TaskStatus.self, from: data)
    }

    func setSharing(_ sharing: Bool, volunteerID: String, workdayID: String, code: String) async throws {
        try await client.send(Endpoint(method: "PUT", path: "workdays/\(workdayID)/sharing", query: volunteerQuery(volunteerID),
                                       body: try json(SharingUpdate(volunteerID: volunteerID, sharing: sharing)),
                                       contentType: "application/json", headers: codeHeader(code)))
    }

    func sendLocations(_ pings: [LocationPing], workdayID: String, code: String) async throws {
        try await client.send(Endpoint(method: "POST", path: "workdays/\(workdayID)/locations", query: volunteerQuery(pings.first?.volunteerID),
                                       body: try json(pings), contentType: "application/json", headers: codeHeader(code)))
    }

    func messages(workdayID: String, volunteerID: String, since: Date?, code: String?) async throws -> [WorkdayMessage] {
        var query = [URLQueryItem(name: "volunteer_id", value: volunteerID)]
        if let since {
            query.append(URLQueryItem(name: "since", value: since.formatted(Date.ISO8601FormatStyle(includingFractionalSeconds: true))))
        }
        return try await client.send(Endpoint(method: "GET", path: "workdays/\(workdayID)/messages", query: query, headers: codeHeader(code)),
                                     decoding: LenientList<WorkdayMessage>.self).items
    }

    func send(_ draft: MessageDraft, workdayID: String, code: String) async throws -> WorkdayMessage? {
        let data = try await client.send(Endpoint(method: "POST", path: "workdays/\(workdayID)/messages", query: volunteerQuery(draft.fromID),
                                                  body: try json(draft), contentType: "application/json", headers: codeHeader(code)))
        return try? ContractCoding.decoder().decode(WorkdayMessage.self, from: data)
    }

    func markRead(messageID: String, workdayID: String, volunteerID: String, code: String) async throws {
        try await client.send(Endpoint(method: "POST", path: "workdays/\(workdayID)/messages/\(messageID)/read",
                                       query: [URLQueryItem(name: "volunteer_id", value: volunteerID)],
                                       body: try json(["volunteer_id": volunteerID]), contentType: "application/json",
                                       headers: codeHeader(code)))
    }

    func progress(workdayID: String, code: String?) async throws -> WorkdayProgress {
        try await client.send(Endpoint(method: "GET", path: "workdays/\(workdayID)/progress", headers: codeHeader(code)),
                              decoding: WorkdayProgress.self)
    }

    func reminders(propertyID: String) async throws -> [Reminder] {
        try await client.send(Endpoint(method: "GET", path: "reminders",
                                       query: [URLQueryItem(name: "property_id", value: propertyID), URLQueryItem(name: "status", value: "open")]),
                              decoding: LenientList<Reminder>.self).items
    }

    func uploadPhoto(id: String, jpeg: Data) async throws {
        try await client.send(.putPhoto(id: id, jpeg: jpeg))
    }

    func photoURL(id: String) -> URL? {
        baseURL.appending(path: PatchPhoto.uploadPath(for: id))
    }

    func events(workdayID: String, volunteerID: String, code: String?, lastEventID: String?) -> AsyncThrowingStream<LiveStreamItem, any Error> {
        let url = baseURL.appending(path: "workdays/\(workdayID)/events")
            .appending(queryItems: [URLQueryItem(name: "volunteer_id", value: volunteerID)])
        let session = session
        return AsyncThrowingStream { continuation in
            let task = Task {
                await Self.pump(url: url, code: code, lastEventID: lastEventID, session: session, into: continuation)
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    @concurrent
    private static func pump(url: URL, code: String?, lastEventID: String?, session: URLSession,
                             into continuation: AsyncThrowingStream<LiveStreamItem, any Error>.Continuation) async {
        var lastID = lastEventID
        var failures = 0
        var retry: Duration?
        while !Task.isCancelled {
            do {
                var request = URLRequest(url: url, timeoutInterval: 45)
                request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                request.setValue("no-cache", forHTTPHeaderField: "Cache-Control")
                if let code { request.setValue(code, forHTTPHeaderField: "X-Workday-Code") }
                if let lastID { request.setValue(lastID, forHTTPHeaderField: "Last-Event-ID") }
                let (bytes, response) = try await session.bytes(for: request)
                guard let http = response as? HTTPURLResponse else { throw APIError.invalidResponse }
                guard http.statusCode == 200 else { throw APIError.status(http.statusCode, "") }
                failures = 0
                continuation.yield(.connected)
                var parser = ServerSentEventParser()
                for try await byte in bytes {
                    guard let event = parser.feed(byte) else { continue }
                    lastID = event.id ?? lastID
                    if let live = LiveEvent(event) {
                        continuation.yield(.event(live))
                    }
                }
                retry = parser.retryMilliseconds.map { .milliseconds($0) }
            } catch {
                if Task.isCancelled { break }
                let live = LiveError(error)
                if !live.isTransient {
                    log.error("Event stream ended: \(live.localizedDescription, privacy: .public)")
                    continuation.finish(throwing: live)
                    return
                }
                failures += 1
            }
            continuation.yield(.reconnecting)
            let backoff = Duration.seconds(min(30, 1 << min(failures, 5)))
            try? await Task.sleep(for: max(retry ?? .seconds(1), failures == 0 ? .seconds(1) : backoff))
        }
        continuation.finish()
    }
}
