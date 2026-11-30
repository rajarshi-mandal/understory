import Foundation

enum ContractCoding {
    static func decoder() -> JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let text = try container.decode(String.self)
            if let date = (try? Date.ISO8601FormatStyle(includingFractionalSeconds: true).parse(text))
                ?? (try? Date.ISO8601FormatStyle().parse(text)) {
                return date
            }
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Not an ISO-8601 date: \(text)")
        }
        return decoder
    }

    static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .custom { date, encoder in
            var container = encoder.singleValueContainer()
            try container.encode(date.formatted(Date.ISO8601FormatStyle(includingFractionalSeconds: true)))
        }
        encoder.outputFormatting = [.sortedKeys]
        return encoder
    }

    static func merge(_ overlay: Data, onto base: Data?) throws -> Data {
        guard let base,
              var merged = try JSONSerialization.jsonObject(with: base) as? [String: Any],
              let fields = try JSONSerialization.jsonObject(with: overlay) as? [String: Any]
        else { return overlay }
        merged.merge(fields) { _, phone in phone }
        return try JSONSerialization.data(withJSONObject: merged, options: [.sortedKeys])
    }
}

struct RemotePatch: Sendable {
    let dto: PatchDTO
    let raw: Data

    static func features(in data: Data) throws -> [RemotePatch] {
        let typed = try ContractCoding.decoder().decode(GeoJSONFeatureCollection<PatchProperties>.self, from: data)
        let objects = (try JSONSerialization.jsonObject(with: data) as? [String: Any])?["features"] as? [[String: Any]] ?? []
        guard objects.count == typed.features.count else {
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "Feature count mismatch"))
        }
        return try zip(typed.features, objects).map { feature, object in
            var flat = object["properties"] as? [String: Any] ?? [:]
            flat["geometry"] = object["geometry"]
            return RemotePatch(dto: PatchDTO(geometry: feature.geometry, properties: feature.properties),
                               raw: try JSONSerialization.data(withJSONObject: flat, options: [.sortedKeys]))
        }
    }
}
