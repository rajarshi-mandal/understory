import Foundation

struct ServerSentEvent: Equatable, Sendable {
    var event: String
    var data: String
    var id: String?
}

struct ServerSentEventParser: Sendable {
    private var line: [UInt8] = []
    private var afterCarriageReturn = false
    private var eventType = ""
    private var dataLines: [String] = []
    private(set) var lastEventID: String?
    private(set) var retryMilliseconds: Int?

    mutating func feed(_ byte: UInt8) -> ServerSentEvent? {
        switch byte {
        case 0x0A where afterCarriageReturn:
            afterCarriageReturn = false
            return nil
        case 0x0A:
            return endLine()
        case 0x0D:
            afterCarriageReturn = true
            return endLine()
        default:
            afterCarriageReturn = false
            line.append(byte)
            return nil
        }
    }

    mutating func feed(_ bytes: some Sequence<UInt8>) -> [ServerSentEvent] {
        bytes.compactMap { feed($0) }
    }

    private mutating func endLine() -> ServerSentEvent? {
        defer { line.removeAll(keepingCapacity: true) }
        guard !line.isEmpty else { return dispatch() }
        let text = String(decoding: line, as: UTF8.self)
        guard !text.hasPrefix(":") else { return nil }
        let field: Substring
        var value: Substring = ""
        if let colon = text.firstIndex(of: ":") {
            field = text[..<colon]
            value = text[text.index(after: colon)...]
            if value.hasPrefix(" ") { value = value.dropFirst() }
        } else {
            field = Substring(text)
        }
        switch field {
        case "event": eventType = String(value)
        case "data": dataLines.append(String(value))
        case "id" where !value.contains("\0"): lastEventID = String(value)
        case "retry": retryMilliseconds = Int(value) ?? retryMilliseconds
        default: break
        }
        return nil
    }

    private mutating func dispatch() -> ServerSentEvent? {
        defer {
            eventType = ""
            dataLines = []
        }
        guard !dataLines.isEmpty else { return nil }
        return ServerSentEvent(event: eventType.isEmpty ? "message" : eventType, data: dataLines.joined(separator: "\n"), id: lastEventID)
    }
}

struct LiveEvent: Sendable {
    enum Payload: Sendable {
        case workday(WorkdayUpdate)
        case task(TaskStatus)
        case location(LocationPing)
        case message(WorkdayMessage)
        case progress(WorkdayProgress)
    }

    var id: String?
    var payload: Payload
    var isDemo: Bool

    init?(_ event: ServerSentEvent) {
        let data = Data(event.data.utf8)
        let envelope = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        let isDemo = envelope?["demo"] as? Bool ?? false
        func decode<T: Decodable>(_ type: T.Type) -> T? {
            Self.payload(type, from: data, envelope: envelope, eventName: event.event)
        }
        let payload: Payload
        switch event.event {
        case "workday":
            guard let update = decode(WorkdayUpdate.self) else { return nil }
            payload = .workday(update)
        case "task":
            guard let task = decode(TaskStatus.self) else { return nil }
            payload = .task(task)
        case "location":
            guard let ping = decode(LocationPing.self) else { return nil }
            payload = .location(ping)
        case "message":
            guard var message = decode(WorkdayMessage.self) else { return nil }
            message.isDemo = message.isDemo || isDemo
            payload = .message(message)
        case "progress":
            guard let progress = decode(WorkdayProgress.self) else { return nil }
            payload = .progress(progress)
        default:
            return nil
        }
        self.init(id: event.id, payload: payload, isDemo: isDemo)
    }

    init(id: String?, payload: Payload, isDemo: Bool) {
        self.id = id
        self.payload = payload
        self.isDemo = isDemo
    }

    private static func payload<T: Decodable>(_ type: T.Type, from data: Data, envelope: [String: Any]?, eventName: String) -> T? {
        let decoder = ContractCoding.decoder()
        if let value = try? decoder.decode(T.self, from: data) { return value }
        for key in [eventName, "data", "payload"] {
            guard let nested = envelope?[key], JSONSerialization.isValidJSONObject(nested),
                  let nestedData = try? JSONSerialization.data(withJSONObject: nested),
                  let value = try? decoder.decode(T.self, from: nestedData)
            else { continue }
            return value
        }
        return nil
    }
}

struct WorkdayUpdate: Decodable, Sendable {
    var workday: Workday?
    var status: Workday.Status?

    private enum CodingKeys: String, CodingKey { case status }

    init(workday: Workday?, status: Workday.Status?) {
        self.workday = workday
        self.status = status ?? workday?.status
    }

    init(from decoder: any Decoder) throws {
        workday = (try? Workday(from: decoder)).flatMap { $0.date.isEmpty ? nil : $0 }
        status = try decoder.container(keyedBy: CodingKeys.self).decodeIfPresent(Workday.Status.self, forKey: .status) ?? workday?.status
        guard workday != nil || status != nil else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Neither a workday nor a status"))
        }
    }
}
