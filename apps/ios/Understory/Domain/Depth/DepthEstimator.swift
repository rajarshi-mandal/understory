import CoreImage

protocol DepthEstimator: Sendable {
    func relativeDepth(of image: CIImage) async throws -> RelativeDepthMap
}

struct RelativeDepthMap: Sendable {
    let width: Int
    let height: Int
    let values: [Float]

    init(width: Int, height: Int, values: [Float]) {
        precondition(width > 0 && height > 0 && values.count == width * height, "Depth map size mismatch")
        self.width = width
        self.height = height
        self.values = values
    }

    func value(at point: SIMD2<Double>) -> Double? {
        guard (0...1).contains(point.x), (0...1).contains(point.y) else { return nil }
        let x = min(max(point.x * Double(width) - 0.5, 0), Double(width - 1))
        let y = min(max(point.y * Double(height) - 0.5, 0), Double(height - 1))
        let x0 = Int(x), y0 = Int(y)
        let x1 = min(x0 + 1, width - 1), y1 = min(y0 + 1, height - 1)
        let fx = x - Double(x0), fy = y - Double(y0)
        func v(_ col: Int, _ row: Int) -> Double { Double(values[row * width + col]) }
        let top = v(x0, y0) * (1 - fx) + v(x1, y0) * fx
        let bottom = v(x0, y1) * (1 - fx) + v(x1, y1) * fx
        return top * (1 - fy) + bottom * fy
    }
}
