import Foundation

enum GeoJSONGeometry: Codable, Hashable, Sendable {
    case point(GeoCoordinate)
    case lineString([GeoCoordinate])
    case multiLineString([[GeoCoordinate]])
    case polygon([[GeoCoordinate]])
    case multiPolygon([[[GeoCoordinate]]])

    private enum CodingKeys: String, CodingKey { case type, coordinates }

    init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let type = try container.decode(String.self, forKey: .type)
        switch type {
        case "Point":
            self = .point(try Self.coordinate(container.decode([Double].self, forKey: .coordinates), in: container))
        case "LineString":
            self = .lineString(try container.decode([[Double]].self, forKey: .coordinates).map { try Self.coordinate($0, in: container) })
        case "MultiLineString":
            self = .multiLineString(try container.decode([[[Double]]].self, forKey: .coordinates).map { try $0.map { try Self.coordinate($0, in: container) } })
        case "Polygon":
            self = .polygon(try container.decode([[[Double]]].self, forKey: .coordinates).map { try $0.map { try Self.coordinate($0, in: container) } })
        case "MultiPolygon":
            self = .multiPolygon(try container.decode([[[[Double]]]].self, forKey: .coordinates).map { try $0.map { try $0.map { try Self.coordinate($0, in: container) } } })
        default:
            throw DecodingError.dataCorruptedError(forKey: .type, in: container, debugDescription: "Unsupported geometry type \(type)")
        }
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        func position(_ c: GeoCoordinate) -> [Double] { [c.longitude, c.latitude] }
        switch self {
        case .point(let c):
            try container.encode("Point", forKey: .type)
            try container.encode(position(c), forKey: .coordinates)
        case .lineString(let line):
            try container.encode("LineString", forKey: .type)
            try container.encode(line.map(position), forKey: .coordinates)
        case .multiLineString(let lines):
            try container.encode("MultiLineString", forKey: .type)
            try container.encode(lines.map { $0.map(position) }, forKey: .coordinates)
        case .polygon(let rings):
            try container.encode("Polygon", forKey: .type)
            try container.encode(rings.map { $0.map(position) }, forKey: .coordinates)
        case .multiPolygon(let polygons):
            try container.encode("MultiPolygon", forKey: .type)
            try container.encode(polygons.map { $0.map { $0.map(position) } }, forKey: .coordinates)
        }
    }

    private static func coordinate(_ position: [Double], in container: KeyedDecodingContainer<CodingKeys>) throws -> GeoCoordinate {
        guard position.count >= 2 else {
            throw DecodingError.dataCorruptedError(forKey: .coordinates, in: container, debugDescription: "A position needs longitude and latitude")
        }
        return GeoCoordinate(latitude: position[1], longitude: position[0])
    }
}

extension GeoJSONGeometry {
    var polygons: [GeoPolygon] {
        switch self {
        case .polygon(let rings): [GeoPolygon(rings: rings)]
        case .multiPolygon(let polygons): polygons.map(GeoPolygon.init(rings:))
        case .point, .lineString, .multiLineString: []
        }
    }

    var lines: [[GeoCoordinate]] {
        switch self {
        case .lineString(let line): [line]
        case .multiLineString(let lines): lines
        case .point, .polygon, .multiPolygon: []
        }
    }

    var allCoordinates: [GeoCoordinate] {
        switch self {
        case .point(let c): [c]
        case .lineString(let line): line
        case .multiLineString(let lines): lines.flatMap { $0 }
        case .polygon(let rings): rings.flatMap { $0 }
        case .multiPolygon(let polygons): polygons.flatMap { $0.flatMap { $0 } }
        }
    }
}

struct GeoJSONFeatureCollection<Properties: Decodable & Sendable>: Decodable, Sendable {
    struct Feature: Decodable, Sendable {
        var geometry: GeoJSONGeometry
        var properties: Properties
    }

    var features: [Feature]
}
