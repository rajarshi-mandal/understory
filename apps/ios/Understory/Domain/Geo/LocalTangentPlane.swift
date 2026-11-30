import Foundation
import simd

struct LocalTangentPlane: Sendable {
    let origin: GeoCoordinate

    private let originECEF: SIMD3<Double>
    private let sinLat: Double, cosLat: Double
    private let sinLon: Double, cosLon: Double

    init(origin: GeoCoordinate) {
        self.origin = origin
        let lat = origin.latitude * .pi / 180, lon = origin.longitude * .pi / 180
        sinLat = sin(lat); cosLat = cos(lat)
        sinLon = sin(lon); cosLon = cos(lon)
        originECEF = Self.ecef(latitude: lat, longitude: lon)
    }

    func planar(_ coordinate: GeoCoordinate) -> SIMD2<Double> {
        let d = Self.ecef(latitude: coordinate.latitude * .pi / 180, longitude: coordinate.longitude * .pi / 180) - originECEF
        return SIMD2(
            -sinLon * d.x + cosLon * d.y,
            -sinLat * cosLon * d.x - sinLat * sinLon * d.y + cosLat * d.z
        )
    }

    func coordinate(east: Double, north: Double) -> GeoCoordinate {
        let d = SIMD3(
            -sinLon * east - sinLat * cosLon * north,
            cosLon * east - sinLat * sinLon * north,
            cosLat * north
        )
        return Self.geodetic(originECEF + d)
    }

    func coordinate(_ planar: SIMD2<Double>) -> GeoCoordinate {
        coordinate(east: planar.x, north: planar.y)
    }
}

private extension LocalTangentPlane {
    static let a = 6_378_137.0
    static let f = 1 / 298.257_223_563
    static let e2 = f * (2 - f)

    static func ecef(latitude: Double, longitude: Double) -> SIMD3<Double> {
        let n = a / sqrt(1 - e2 * sin(latitude) * sin(latitude))
        return SIMD3(
            n * cos(latitude) * cos(longitude),
            n * cos(latitude) * sin(longitude),
            n * (1 - e2) * sin(latitude)
        )
    }

    static func geodetic(_ p: SIMD3<Double>) -> GeoCoordinate {
        let lon = atan2(p.y, p.x)
        let r = (p.x * p.x + p.y * p.y).squareRoot()
        var lat = atan2(p.z, r * (1 - e2))
        for _ in 0..<5 {
            let n = a / sqrt(1 - e2 * sin(lat) * sin(lat))
            let h = r / cos(lat) - n
            lat = atan2(p.z, r * (1 - e2 * n / (n + h)))
        }
        return GeoCoordinate(latitude: lat * 180 / .pi, longitude: lon * 180 / .pi)
    }
}
