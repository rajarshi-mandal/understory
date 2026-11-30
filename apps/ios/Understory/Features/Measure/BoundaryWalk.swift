import Foundation
import simd

struct BoundaryWalk: Equatable, Sendable {
    private(set) var points: [SIMD2<Double>] = []
    private(set) var isClosed = false

    var polygon: PlanarPolygon { PlanarPolygon(vertices: points) }
    var canClose: Bool { !isClosed && points.count >= 3 }

    var area: Double { points.count >= 3 ? polygon.area : 0 }

    var perimeter: Double { isClosed ? polygon.perimeter : polygon.pathLength }

    var crossesItself: Bool { points.count >= 4 && polygon.isSelfIntersecting }

    mutating func drop(_ point: SIMD2<Double>) {
        guard !isClosed else { return }
        points.append(point)
    }

    mutating func close() {
        if canClose { isClosed = true }
    }

    mutating func undo() {
        if isClosed {
            isClosed = false
        } else if !points.isEmpty {
            points.removeLast()
        }
    }
}

extension BoundaryWalk {
    static let sampleCorners: [SIMD2<Double>] = [
        [7.0, -0.1], [5.5, 3.2], [3.5, 4.9], [0.5, 5.5], [-3.9, 5.0], [-5.3, 3.0],
        [-7.4, 0.6], [-5.1, -2.6], [-3.1, -5.7], [0.3, -5.7], [2.6, -4.3], [5.3, -2.4],
    ]

    var nextSampleCorner: SIMD2<Double>? {
        Self.sampleCorners.indices.contains(points.count) ? Self.sampleCorners[points.count] : nil
    }
}
