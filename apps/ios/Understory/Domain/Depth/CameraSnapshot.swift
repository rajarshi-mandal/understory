import simd

struct CameraSnapshot: Sendable {
    var transform: simd_float4x4
    var intrinsics: simd_float3x3
    var imageSize: SIMD2<Double>

    private var fx: Double { Double(intrinsics[0][0]) }
    private var fy: Double { Double(intrinsics[1][1]) }
    private var cx: Double { Double(intrinsics[2][0]) }
    private var cy: Double { Double(intrinsics[2][1]) }

    func project(_ world: SIMD3<Float>) -> (point: SIMD2<Double>, depth: Double)? {
        let c = transform.inverse * SIMD4(world, 1)
        let depth = -Double(c.z)
        guard depth > 0 else { return nil }
        let u = fx * Double(c.x) / depth + cx
        let v = cy - fy * Double(c.y) / depth
        return (SIMD2(u / imageSize.x, v / imageSize.y), depth)
    }

    func unproject(_ point: SIMD2<Double>, depth: Double) -> SIMD3<Double> {
        let u = point.x * imageSize.x, v = point.y * imageSize.y
        let camera = SIMD4((u - cx) / fx * depth, (cy - v) / fy * depth, -depth, 1)
        let world = simd_double4x4(transform) * camera
        return SIMD3(world.x, world.y, world.z)
    }
}

extension simd_double4x4 {
    init(_ m: simd_float4x4) {
        self.init(SIMD4<Double>(m.columns.0), SIMD4<Double>(m.columns.1), SIMD4<Double>(m.columns.2), SIMD4<Double>(m.columns.3))
    }
}

extension DepthCorrespondence {
    static func collect(points: [SIMD3<Float>], camera: CameraSnapshot, depth: RelativeDepthMap) -> [DepthCorrespondence] {
        points.compactMap { point in
            guard let projection = camera.project(point), projection.depth > 0.1,
                  let relative = depth.value(at: projection.point)
            else { return nil }
            return DepthCorrespondence(relative: relative, metricDepth: projection.depth)
        }
    }
}
