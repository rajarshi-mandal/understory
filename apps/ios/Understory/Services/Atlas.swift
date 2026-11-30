import Foundation

struct ConservationProperty: Identifiable, Hashable, Sendable {
    let id: String
    let name: String
    let town: String
    let areaM2: Double
    let isDemo: Bool
    let polygons: [GeoPolygon]

    var acres: Double { Self.officialAcres[id] ?? areaM2 / 4_046.856 }

    static let officialAcres: [String: Double] = [
        "dunback-meadow": 159.39,
        "hayden-woods": 119.33,
        "whipple-hill": 120.64,
        "willards-woods": 99.8,
        "lower-vine-brook": 101.04,
        "upper-vine-brook-cotton-farm": 57.44,
        "simonds-brook": 58.59,
        "tophet-swamp": 25.53,
        "paint-mine-hennessey-field": 45.55,
        "concord-avenue": 43.75,
        "north-street": 27.52,
        "juniper-hill": 26.87,
        "sutherland-woods": 24.93,
        "cranberry-hill": 23.46,
        "chiesa-farm": 25.12,
        "justin-bernard": 19.32,
        "parker-meadow": 17.69,
        "shaker-glen": 16.81,
        "wright-farm": 13.23,
        "turning-mill-pond": 12.55,
        "west-farm": 12.78,
        "idylwilde": 11.71,
        "wood-street": 12.4,
        "poor-farm": 11.61,
        "joyce-millers-meadow": 10.0,
        "burlington-strip": 8.59,
        "daisy-wilson-meadow": 8.01,
        "woodland-bird-sanctuary": 7.23,
        "liberty-heights": 5.61,
        "brown-homestead": 6.17,
        "cataldo-reservation": 5.37,
        "valley-road": 3.34,
        "orchard-lane": 3.69,
        "fiske-hill": 3.2,
        "tower-park": 2.3,
        "pheasant-brook-pond": 6.15,
        "bowman-park": 1.16,
        "hobbs-brook-reservoir": 1.4,
        "hammerhill": 0.86,
        "kendall-road": 0.51,

    ]

    var bounds: GeoBounds? { GeoBounds(polygons.flatMap(\.outerRing)) }

    func contains(_ coordinate: GeoCoordinate) -> Bool {
        polygons.contains { $0.contains(coordinate) }
    }
}

struct Trail: Identifiable, Hashable, Sendable {
    let id: String
    let name: String?
    let propertyIDs: [String]
    let lines: [[GeoCoordinate]]
}

struct Atlas: Sendable {
    let properties: [ConservationProperty]
    let trails: [Trail]

    var featured: [ConservationProperty] {
        let demo = properties.filter(\.isDemo)
        return demo.isEmpty ? Array(properties.prefix(3)) : demo
    }

    func property(id: String?) -> ConservationProperty? {
        guard let id else { return nil }
        return properties.first { $0.id == id }
    }

    func property(containing coordinate: GeoCoordinate) -> ConservationProperty? {
        properties.first { $0.contains(coordinate) }
    }

    var bounds: GeoBounds? {
        GeoBounds(properties.flatMap { $0.polygons.flatMap(\.outerRing) })
    }
}
