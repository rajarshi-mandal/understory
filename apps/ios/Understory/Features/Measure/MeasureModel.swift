import CoreGraphics
import CoreLocation
import Observation
import simd

@MainActor
@Observable
final class MeasureModel {
    struct GeoAnchor: Equatable {
        let coordinate: GeoCoordinate
        let planarOrigin: SIMD2<Double>
        let accuracy: Double
    }

    enum Guidance: Equatable {
        case starting, findSurface, ready, slowDown, needsDetail, relocalizing, unavailable

        var message: String {
            switch self {
            case .starting: "Move your phone slowly to start"
            case .findSurface: "Aim at the ground near the patch edge"
            case .ready: "Tap, or press +, to drop a corner"
            case .slowDown: "Slow down a little"
            case .needsDetail: "Aim at textured ground, such as leaves, soil, or roots"
            case .relocalizing: "Hold steady while AR catches up"
            case .unavailable: "AR tracking isn’t available"
            }
        }
    }

    private(set) var walk = BoundaryWalk()
    private(set) var geoAnchor: GeoAnchor?
    private(set) var worldCorners: [SIMD3<Float>] = []

    var projectedCorners: [CGPoint?] = []
    var reticlePoint: CGPoint?
    var reticleWorld: SIMD3<Float>?
    var cameraWorld: SIMD3<Float>?
    var guidance: Guidance = .starting

    func drop(world point: SIMD3<Float>, location: CLLocation?) {
        guard !walk.isClosed else { return }
        if geoAnchor == nil, let location, let cameraWorld {
            geoAnchor = GeoAnchor(coordinate: GeoCoordinate(location.coordinate), planarOrigin: Self.planar(cameraWorld),
                                  accuracy: location.horizontalAccuracy)
        }
        worldCorners.append(point)
        walk.drop(Self.planar(point))
    }

    func drop(planar point: SIMD2<Double>, anchor: GeoCoordinate) {
        guard !walk.isClosed else { return }
        if geoAnchor == nil {
            geoAnchor = GeoAnchor(coordinate: anchor, planarOrigin: .zero, accuracy: 0)
        }
        walk.drop(point)
    }

    func close() {
        walk.close()
    }

    func undo() {
        let wasClosed = walk.isClosed
        walk.undo()
        if !wasClosed, !worldCorners.isEmpty { worldCorners.removeLast() }
        if walk.points.isEmpty { geoAnchor = nil }
    }

    func reset() {
        walk = BoundaryWalk()
        worldCorners = []
        projectedCorners = []
        geoAnchor = nil
    }

    var geographicRing: [GeoCoordinate]? {
        guard let geoAnchor, walk.points.count >= 3 else { return nil }
        let plane = LocalTangentPlane(origin: geoAnchor.coordinate)
        return walk.points.map { plane.coordinate($0 - geoAnchor.planarOrigin) }
    }

    var groundHeight: Double? {
        worldCorners.isEmpty ? nil : worldCorners.reduce(0) { $0 + Double($1.y) } / Double(worldCorners.count)
    }

    static func planar(_ world: SIMD3<Float>) -> SIMD2<Double> {
        SIMD2(Double(world.x), Double(-world.z))
    }
}
