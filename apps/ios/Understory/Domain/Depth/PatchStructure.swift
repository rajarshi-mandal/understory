import Foundation
import simd

struct PatchStructure: Sendable, Equatable {
    var heightM: Double
    var observedAreaM2: Double
    var coverFraction: Double
}

struct StructureGrid: Sendable {
    static let vegetationThresholdM = 0.3

    let boundary: PlanarPolygon
    let groundHeight: Double
    let cellSize: Double
    private var heightSum: [SIMD2<Int>: Double] = [:]
    private var frames: [SIMD2<Int>: Int] = [:]

    init(boundary: [SIMD2<Double>], groundHeight: Double, cellSize: Double = 0.5) {
        self.boundary = PlanarPolygon(vertices: boundary)
        self.groundHeight = groundHeight
        self.cellSize = cellSize
    }

    mutating func add(_ worldPoints: [SIMD3<Double>]) {
        var tallest: [SIMD2<Int>: Double] = [:]
        for p in worldPoints {
            let planar = SIMD2(p.x, -p.z)
            guard boundary.contains(planar) else { continue }
            let cell = SIMD2(Int((planar.x / cellSize).rounded(.down)), Int((planar.y / cellSize).rounded(.down)))
            tallest[cell] = max(tallest[cell] ?? 0, max(0, p.y - groundHeight))
        }
        for (cell, height) in tallest {
            heightSum[cell, default: 0] += height
            frames[cell, default: 0] += 1
        }
    }

    var estimate: PatchStructure? {
        let heights = heightSum.map { $0.value / Double(frames[$0.key] ?? 1) }.sorted()
        let area = Double(heights.count) * cellSize * cellSize
        guard area >= 2 else { return nil }
        let p90 = heights[min(heights.count - 1, Int(Double(heights.count) * 0.9))]
        return PatchStructure(
            heightM: p90,
            observedAreaM2: min(area, boundary.area),
            coverFraction: Double(heights.count { $0 > Self.vegetationThresholdM }) / Double(heights.count)
        )
    }
}

extension PlanarPolygon {
    func contains(_ p: SIMD2<Double>) -> Bool {
        var inside = false
        var j = vertices.count - 1
        for i in vertices.indices {
            let a = vertices[i], b = vertices[j]
            if (a.y > p.y) != (b.y > p.y), p.x < a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y) {
                inside.toggle()
            }
            j = i
        }
        return inside
    }
}
