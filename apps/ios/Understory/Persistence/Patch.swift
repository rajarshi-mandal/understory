import Foundation
import SwiftData

@Model
final class Patch {
    @Attribute(.unique) var id: String
    var propertyID: String?
    var speciesKey: String
    var statusRaw: String
    var sourceRaw: String
    var latitude: Double
    var longitude: Double
    var boundaryJSON: Data?
    var areaM2: Double?
    var heightM: Double?
    var fruiting: Bool?
    var coloredLeaves: Bool?
    var observedAt: Date
    var decisionJSON: Data?
    var notes: String?
    var forecast: Bool?
    var isSeed: Bool
    var serverJSON: Data?

    @Relationship(deleteRule: .cascade, inverse: \PatchPhoto.patch) var photos: [PatchPhoto] = []
    @Relationship(deleteRule: .cascade, inverse: \Visit.patch) var visits: [Visit] = []

    init(
        id: String = "patch-" + UUID().uuidString.lowercased(),
        propertyID: String?,
        species: Species,
        status: PatchStatus = .active,
        source: PatchSource = .field,
        coordinate: GeoCoordinate,
        observedAt: Date = .now,
        decision: Decision? = nil,
        isSeed: Bool = false
    ) {
        self.id = id
        self.propertyID = propertyID
        self.speciesKey = species.rawValue
        self.statusRaw = status.rawValue
        self.sourceRaw = source.rawValue
        self.latitude = coordinate.latitude
        self.longitude = coordinate.longitude
        self.observedAt = observedAt
        self.isSeed = isSeed
        self.decision = decision
    }
}

extension Patch {
    var species: Species {
        get { Species(rawValue: speciesKey) }
        set { speciesKey = newValue.rawValue }
    }

    var status: PatchStatus {
        get { PatchStatus(rawValue: statusRaw) ?? .active }
        set { statusRaw = newValue.rawValue }
    }

    var source: PatchSource {
        PatchSource(rawValue: sourceRaw) ?? .manual
    }

    var isDemo: Bool { id.hasPrefix("demo-") }

    var isInForecasts: Bool {
        forecast != false && species.group != .invasiveOther
    }

    var coordinate: GeoCoordinate {
        get { GeoCoordinate(latitude: latitude, longitude: longitude) }
        set { latitude = newValue.latitude; longitude = newValue.longitude }
    }

    var decision: Decision? {
        get { decisionJSON.flatMap { try? JSONDecoder().decode(Decision.self, from: $0) } }
        set { decisionJSON = newValue.flatMap { try? JSONEncoder().encode($0) } }
    }

    var boundary: [GeoCoordinate]? {
        get { boundaryJSON.flatMap { try? JSONDecoder().decode([GeoCoordinate].self, from: $0) } }
        set { boundaryJSON = newValue.flatMap { try? JSONEncoder().encode($0) } }
    }

    var sortedPhotos: [PatchPhoto] { photos.sorted { $0.takenAt < $1.takenAt } }
    var sortedVisits: [Visit] { visits.sorted { $0.at > $1.at } }
    var latestPhoto: PatchPhoto? { sortedPhotos.last }
    var lastActivity: Date { max(observedAt, visits.map(\.at).max() ?? observedAt) }

    func applyBoundary(_ ring: [GeoCoordinate], area: Double) {
        boundary = ring
        areaM2 = area
        if let centroid = GeoBounds(ring)?.center { coordinate = centroid }
    }

    func record(_ action: VisitAction, cleared: Bool) {
        switch action {
        case .survey where status == .treated || status == .cleared: status = .monitoring
        case .survey: break
        case .removed, .treated: status = cleared ? .cleared : .treated
        }
    }
}

@Model
final class PatchPhoto {
    @Attribute(.unique) var id: String
    var takenAt: Date
    var headingDegrees: Double?
    @Attribute(.externalStorage) var jpegData: Data?
    var remoteURL: String?
    var patch: Patch?

    init(id: String = "photo-" + UUID().uuidString.lowercased(), takenAt: Date = .now, headingDegrees: Double? = nil, jpegData: Data? = nil, remoteURL: String? = nil) {
        self.id = id
        self.takenAt = takenAt
        self.headingDegrees = headingDegrees
        self.jpegData = jpegData
        self.remoteURL = remoteURL
    }
}

@Model
final class Visit {
    @Attribute(.unique) var id: String
    var at: Date
    var actionRaw: String
    var effortPersonMinutes: Int
    var photoIDs: [String]
    var notes: String
    var patch: Patch?

    init(id: String = "visit-" + UUID().uuidString.lowercased(), at: Date = .now, action: VisitAction, effortPersonMinutes: Int, photoIDs: [String] = [], notes: String = "") {
        self.id = id
        self.at = at
        self.actionRaw = action.rawValue
        self.effortPersonMinutes = effortPersonMinutes
        self.photoIDs = photoIDs
        self.notes = notes
    }

    var action: VisitAction { VisitAction(rawValue: actionRaw) ?? .survey }
}

extension Sequence<Patch> {
    func shown(includingDemo: Bool) -> [Patch] {
        includingDemo ? Array(self) : filter { !$0.isDemo }
    }
}
