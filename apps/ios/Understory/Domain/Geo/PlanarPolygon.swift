import Foundation
import simd

struct PlanarPolygon: Sendable, Equatable {
    var vertices: [SIMD2<Double>]

    var signedArea: Double {
        guard vertices.count >= 3 else { return 0 }
        var sum = 0.0
        for (a, b) in edges {
            sum += a.x * b.y - b.x * a.y
        }
        return sum / 2
    }

    var area: Double { abs(signedArea) }

    var perimeter: Double {
        vertices.count >= 2 ? edges.reduce(0) { $0 + simd_distance($1.0, $1.1) } : 0
    }

    var pathLength: Double {
        zip(vertices, vertices.dropFirst()).reduce(0) { $0 + simd_distance($1.0, $1.1) }
    }

    var isSelfIntersecting: Bool {
        let e = edges
        guard e.count > 3 else { return false }
        for i in e.indices {
            for j in (i + 1)..<e.count where j != i + 1 && !(i == 0 && j == e.count - 1) {
                if Self.segmentsCross(e[i], e[j]) { return true }
            }
        }
        return false
    }

    private var edges: [(SIMD2<Double>, SIMD2<Double>)] {
        guard let first = vertices.first else { return [] }
        return Array(zip(vertices, vertices.dropFirst() + [first]))
    }

    private static func segmentsCross(_ s: (SIMD2<Double>, SIMD2<Double>), _ t: (SIMD2<Double>, SIMD2<Double>)) -> Bool {
        func orientation(_ a: SIMD2<Double>, _ b: SIMD2<Double>, _ c: SIMD2<Double>) -> Double {
            (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
        }
        let d1 = orientation(t.0, t.1, s.0), d2 = orientation(t.0, t.1, s.1)
        let d3 = orientation(s.0, s.1, t.0), d4 = orientation(s.0, s.1, t.1)
        return (d1 > 0) != (d2 > 0) && (d3 > 0) != (d4 > 0) && d1 != 0 && d2 != 0 && d3 != 0 && d4 != 0
    }
}

extension PlanarPolygon {
    init(ring: [GeoCoordinate]) {
        guard let origin = ring.first else {
            self.init(vertices: [])
            return
        }
        let plane = LocalTangentPlane(origin: origin)
        var points = ring.map(plane.planar)
        if points.count > 1, points.first == points.last { points.removeLast() }
        self.init(vertices: points)
    }
}
