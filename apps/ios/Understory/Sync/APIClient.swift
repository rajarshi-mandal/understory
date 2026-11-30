import Foundation

struct Endpoint: Sendable {
    var method: String
    var path: String
    var query: [URLQueryItem] = []
    var body: Data?
    var contentType: String?
    var headers: [String: String] = [:]

    static let health = Endpoint(method: "GET", path: "health")

    static func patches(propertyIDs: [String]) -> Endpoint {
        Endpoint(method: "GET", path: "patches", query: [URLQueryItem(name: "property_id", value: propertyIDs.joined(separator: ","))])
    }

    static func putPatch(id: String, json: Data) -> Endpoint {
        Endpoint(method: "PUT", path: "patches/\(id)", body: json, contentType: "application/json")
    }

    static func putVisit(id: String, json: Data) -> Endpoint {
        Endpoint(method: "PUT", path: "visits/\(id)", body: json, contentType: "application/json")
    }

    static func putPhoto(id: String, jpeg: Data) -> Endpoint {
        Endpoint(method: "PUT", path: PatchPhoto.uploadPath(for: id), body: jpeg, contentType: "image/jpeg")
    }

    static func plan(_ request: PlanRequest) throws -> Endpoint {
        Endpoint(method: "POST", path: "plan", body: try ContractCoding.encoder().encode(request), contentType: "application/json")
    }
}

enum APIError: LocalizedError {
    case invalidResponse
    case status(Int, String)

    var errorDescription: String? {
        switch self {
        case .invalidResponse: "The server sent something that isn’t HTTP."
        case .status(let code, let body): code >= 500 ? "Unexpected server error." : Self.message(in: body) ?? "The server answered \(code)."
        }
    }

    private static func message(in body: String) -> String? {
        struct Envelope: Decodable { let message: String? }
        return (try? JSONDecoder().decode(Envelope.self, from: Data(body.utf8)))?.message.flatMap { $0.isEmpty ? nil : $0 }
    }
}

struct APIClient: Sendable {
    let baseURL: URL
    var session: URLSession = .shared
    var timeout: TimeInterval = 60

    @discardableResult
    func send(_ endpoint: Endpoint) async throws -> Data {
        let url = baseURL.appending(path: endpoint.path).appending(queryItems: endpoint.query)
        var request = URLRequest(url: url, timeoutInterval: timeout)
        request.httpMethod = endpoint.method
        request.httpBody = endpoint.body
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let contentType = endpoint.contentType {
            request.setValue(contentType, forHTTPHeaderField: "Content-Type")
        }
        for (field, value) in endpoint.headers {
            request.setValue(value, forHTTPHeaderField: field)
        }
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw APIError.invalidResponse }
        guard (200..<300).contains(http.statusCode) else {
            throw APIError.status(http.statusCode, String(decoding: data, as: UTF8.self))
        }
        return data
    }

    func send<Response: Decodable>(_ endpoint: Endpoint, decoding type: Response.Type) async throws -> Response {
        try ContractCoding.decoder().decode(Response.self, from: try await send(endpoint))
    }
}

extension URLError {
    var isConnectivity: Bool {
        switch code {
        case .notConnectedToInternet, .networkConnectionLost, .cannotConnectToHost, .cannotFindHost,
             .timedOut, .dnsLookupFailed, .internationalRoamingOff, .dataNotAllowed, .secureConnectionFailed:
            true
        default:
            false
        }
    }
}
