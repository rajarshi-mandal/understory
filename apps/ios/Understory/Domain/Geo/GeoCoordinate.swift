import CoreLocation
import simd

struct GeoCoordinate: Hashable, Codable, Sendable {
    var latitude: Double
    var longitude: Double
}

extension GeoCoordinate {
    init(_ coordinate: CLLocationCoordinate2D) {
        self.init(latitude: coordinate.latitude, longitude: coordinate.longitude)
    }

    var clCoordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }

    func distance(to other: GeoCoordinate) -> Double {
        let plane = LocalTangentPlane(origin: self)
        return simd_length(plane.planar(other))
    }
}

struct GeoPolygon: Hashable, Sendable {
    var rings: [[GeoCoordinate]]

    var outerRing: [GeoCoordinate] { rings.first ?? [] }

    func contains(_ point: GeoCoordinate) -> Bool {
        guard let outer = rings.first, Self.ring(outer, contains: point) else { return false }
        return !rings.dropFirst().contains { Self.ring($0, contains: point) }
    }

    private static func ring(_ ring: [GeoCoordinate], contains p: GeoCoordinate) -> Bool {
        var inside = false
        var j = ring.count - 1
        for i in ring.indices {
            let a = ring[i], b = ring[j]
            if (a.latitude > p.latitude) != (b.latitude > p.latitude) {
                let crossing = a.longitude + (p.latitude - a.latitude) * (b.longitude - a.longitude) / (b.latitude - a.latitude)
                if p.longitude < crossing { inside.toggle() }
            }
            j = i
        }
        return inside
    }
}

struct GeoBounds: Hashable, Sendable {
    var minLatitude: Double
    var maxLatitude: Double
    var minLongitude: Double
    var maxLongitude: Double

    init?(_ coordinates: some Sequence<GeoCoordinate>) {
        var iterator = coordinates.makeIterator()
        guard let first = iterator.next() else { return nil }
        minLatitude = first.latitude; maxLatitude = first.latitude
        minLongitude = first.longitude; maxLongitude = first.longitude
        while let c = iterator.next() {
            minLatitude = min(minLatitude, c.latitude); maxLatitude = max(maxLatitude, c.latitude)
            minLongitude = min(minLongitude, c.longitude); maxLongitude = max(maxLongitude, c.longitude)
        }
    }

    var center: GeoCoordinate {
        GeoCoordinate(latitude: (minLatitude + maxLatitude) / 2, longitude: (minLongitude + maxLongitude) / 2)
    }

    var size: SIMD2<Double> {
        let sw = GeoCoordinate(latitude: minLatitude, longitude: minLongitude)
        let extent = LocalTangentPlane(origin: sw).planar(GeoCoordinate(latitude: maxLatitude, longitude: maxLongitude))
        return SIMD2(abs(extent.x), abs(extent.y))
    }

    var span: Double {
        max(size.x, size.y)
    }
}
