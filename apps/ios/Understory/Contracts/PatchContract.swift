import Foundation

enum PatchStatus: String, Codable, Sendable, CaseIterable, Identifiable {
    case active, treated, cleared, monitoring
    var id: String { rawValue }

    var title: String { rawValue.capitalized }
}

enum PatchSource: String, Codable, Sendable {
    case field, inat, manual

    var title: String {
        switch self {
        case .field: "Field survey"
        case .inat: "iNaturalist"
        case .manual: "Manual entry"
        }
    }
}

struct Phenology: Codable, Hashable, Sendable {
    var fruiting: Bool?
    var coloredLeaves: Bool?

    enum CodingKeys: String, CodingKey {
        case fruiting
        case coloredLeaves = "colored_leaves"
    }
}

struct PhotoDTO: Codable, Hashable, Sendable {
    var id: String
    var url: String
    var takenAt: Date
    var headingDegrees: Double?

    enum CodingKeys: String, CodingKey {
        case id, url
        case takenAt = "taken_at"
        case headingDegrees = "heading_deg"
    }
}

struct PatchProperties: Codable, Hashable, Sendable {
    var id: String
    var propertyID: String?
    var species: Species
    var status: PatchStatus
    var areaM2: Double?
    var heightM: Double?
    var phenology: Phenology?
    var observedAt: Date
    var photos: [PhotoDTO]
    var decision: Decision?
    var source: PatchSource
    var notes: String?
    var forecast: Bool? = nil

    enum CodingKeys: String, CodingKey {
        case id
        case propertyID = "property_id"
        case species, status
        case areaM2 = "area_m2"
        case heightM = "height_m"
        case phenology
        case observedAt = "observed_at"
        case photos, decision, source, notes, forecast
    }
}

struct PatchDTO: Codable, Hashable, Sendable {
    var geometry: GeoJSONGeometry
    var properties: PatchProperties

    private enum CodingKeys: String, CodingKey { case geometry }

    init(geometry: GeoJSONGeometry, properties: PatchProperties) {
        self.geometry = geometry
        self.properties = properties
    }

    init(from decoder: any Decoder) throws {
        properties = try PatchProperties(from: decoder)
        geometry = try decoder.container(keyedBy: CodingKeys.self).decode(GeoJSONGeometry.self, forKey: .geometry)
    }

    func encode(to encoder: any Encoder) throws {
        try properties.encode(to: encoder)
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(geometry, forKey: .geometry)
    }
}

struct VisitDTO: Codable, Hashable, Sendable {
    var id: String
    var patchID: String
    var at: Date
    var action: VisitAction
    var effortPersonMinutes: Int
    var photoIDs: [String]
    var notes: String

    enum CodingKeys: String, CodingKey {
        case id
        case patchID = "patch_id"
        case at, action
        case effortPersonMinutes = "effort_person_min"
        case photoIDs = "photo_ids"
        case notes
    }
}
