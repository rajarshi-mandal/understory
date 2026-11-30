import Accelerate
import CoreGraphics
import Foundation
import ImageIO

enum Sharpness {
    static let size = 256

    static func of(_ data: Data) -> Double? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
        else { return nil }
        let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
        let orientation = (properties?[kCGImagePropertyOrientation] as? NSNumber)
            .flatMap { CGImagePropertyOrientation(rawValue: $0.uint32Value) } ?? .up
        return of(image, orientation: orientation)
    }

    static func of(_ image: CGImage, orientation: CGImagePropertyOrientation = .up) -> Double? {
        let width = image.width, height = image.height
        guard width > 0, height > 0, let pixels = RGBPixels(image) else { return nil }

        let transposed = [.leftMirrored, .right, .rightMirrored, .left].contains(orientation)
        let (uprightWidth, uprightHeight) = transposed ? (height, width) : (width, height)
        let uprightXReversed: Bool, uprightYReversed: Bool
        switch orientation {
        case .up: (uprightXReversed, uprightYReversed) = (false, false)
        case .upMirrored: (uprightXReversed, uprightYReversed) = (true, false)
        case .down: (uprightXReversed, uprightYReversed) = (true, true)
        case .downMirrored: (uprightXReversed, uprightYReversed) = (false, true)
        case .leftMirrored: (uprightXReversed, uprightYReversed) = (false, false)
        case .right: (uprightXReversed, uprightYReversed) = (true, false)
        case .rightMirrored: (uprightXReversed, uprightYReversed) = (true, true)
        case .left: (uprightXReversed, uprightYReversed) = (false, true)
        @unknown default: (uprightXReversed, uprightYReversed) = (false, false)
        }

        let resize = min(uprightWidth, uprightHeight) != size
        let (outWidth, outHeight): (Int, Int) = !resize ? (uprightWidth, uprightHeight)
            : uprightWidth <= uprightHeight
            ? (size, Int((Double(uprightHeight) * Double(size) / Double(uprightWidth)).rounded(.toNearestOrEven)))
            : (Int((Double(uprightWidth) * Double(size) / Double(uprightHeight)).rounded(.toNearestOrEven)), size)
        let uprightX = Axis(inputLength: uprightWidth, outputLength: outWidth, cropStart: (outWidth - size) / 2, reversed: uprightXReversed)
        let uprightY = Axis(inputLength: uprightHeight, outputLength: outHeight, cropStart: (outHeight - size) / 2, reversed: uprightYReversed)
        let (storedX, storedY) = transposed ? (uprightY, uprightX) : (uprightX, uprightY)
        let columns = resize ? Taps(storedX) : Taps(identity: storedX)
        let rows = resize ? Taps(storedY) : Taps(identity: storedY)

        let rowSpan = rows.inputSpan, columnSpan = columns.inputSpan
        var horizontal = [Double](repeating: 0, count: rowSpan.count * size)
        horizontal.withUnsafeMutableBufferPointer { out in
            let out = SendableBuffer(out)
            let chunks = min(8, max(1, rowSpan.count / 64))
            DispatchQueue.concurrentPerform(iterations: chunks) { chunk in
                let first = rowSpan.lowerBound + chunk * rowSpan.count / chunks
                let last = rowSpan.lowerBound + (chunk + 1) * rowSpan.count / chunks
                let scratch = RGBPixels.Scratch(count: columnSpan.count)
                for y in first..<last {
                    pixels.luma(row: y, columns: columnSpan, scratch: scratch)
                    columns.apply(to: scratch.luma, offset: columnSpan.lowerBound, into: out.base + (y - rowSpan.lowerBound) * size)
                }
            }
        }

        var crop = [Double](repeating: 0, count: size * size)
        crop.withUnsafeMutableBufferPointer { crop in
            horizontal.withUnsafeBufferPointer { horizontal in
                for (row, taps) in rows.outputs.enumerated() {
                    let target = crop.baseAddress! + row * size
                    for (k, weight) in taps.weights.enumerated() {
                        var weight = weight
                        let source = horizontal.baseAddress! + (taps.first + k - rowSpan.lowerBound) * size
                        vDSP_vsmaD(source, 1, &weight, target, 1, target, 1, vDSP_Length(size))
                    }
                }
            }
        }
        return laplacianVariance(crop)
    }

    static func laplacianVariance(_ y: [Double]) -> Double {
        precondition(y.count == size * size)
        var laplacian = [Double](repeating: 0, count: size * size)
        y.withUnsafeBufferPointer { y in
            for row in 0..<size {
                let up = max(row - 1, 0), down = min(row + 1, size - 1)
                for x in 0..<size {
                    let left = max(x - 1, 0), right = min(x + 1, size - 1)
                    let centre = y[row * size + x]
                    laplacian[row * size + x] = y[up * size + x] + y[down * size + x] + y[row * size + left]
                        + y[row * size + right] - 4 * centre
                }
            }
        }
        let count = Double(laplacian.count)
        let mean = laplacian.reduce(0, +) / count
        return laplacian.reduce(0) { $0 + ($1 - mean) * ($1 - mean) } / count
    }

    static func keys(_ x: Double) -> Double {
        let x = abs(x)
        if x < 1 { return (1.5 * x - 2.5) * x * x + 1 }
        if x < 2 { return ((-0.5 * x + 2.5) * x - 4) * x + 2 }
        return 0
    }

    struct Axis {
        let inputLength: Int
        let outputLength: Int
        let cropStart: Int
        let reversed: Bool

        var storedCrop: Range<Int> {
            let start = reversed ? outputLength - cropStart - size : cropStart
            return start..<(start + size)
        }
    }

    struct Taps: Sendable {
        struct Output: Sendable {
            let first: Int
            let weights: [Double]
        }

        let outputs: [Output]

        init(_ axis: Axis) {
            let scale = Double(axis.inputLength) / Double(axis.outputLength)
            let stretch = max(scale, 1)
            let support = 2 * stretch
            outputs = axis.storedCrop.map { i in
                let centre = (Double(i) + 0.5) * scale
                let low = max(Int(centre - support + 0.5), 0)
                let high = min(Int(centre + support + 0.5), axis.inputLength)
                var weights = (low..<high).map { keys((Double($0) - centre + 0.5) / stretch) }
                let total = weights.reduce(0, +)
                for k in weights.indices { weights[k] /= total }
                return Output(first: low, weights: weights)
            }
        }

        init(identity axis: Axis) {
            outputs = axis.storedCrop.map { Output(first: $0, weights: [1]) }
        }

        var inputSpan: Range<Int> {
            let low = outputs.map(\.first).min() ?? 0
            let high = outputs.map { $0.first + $0.weights.count }.max() ?? 0
            return low..<high
        }

        func apply(to input: UnsafePointer<Double>, offset: Int, into output: UnsafeMutablePointer<Double>) {
            for (index, tap) in outputs.enumerated() {
                tap.weights.withUnsafeBufferPointer { weights in
                    vDSP_dotprD(weights.baseAddress!, 1, input + (tap.first - offset), 1, output + index, vDSP_Length(weights.count))
                }
            }
        }
    }

    struct RGBPixels: @unchecked Sendable {
        let width: Int
        let bytesPerRow: Int
        let bytes: [UInt8]

        init?(_ image: CGImage) {
            let space = image.colorSpace.flatMap { $0.model == .rgb ? $0 : nil } ?? CGColorSpace(name: CGColorSpace.sRGB)!
            width = image.width
            bytesPerRow = image.width * 4
            var bytes = [UInt8](repeating: 0, count: bytesPerRow * image.height)
            let drawn = bytes.withUnsafeMutableBytes { buffer -> Bool in
                guard let context = CGContext(data: buffer.baseAddress, width: image.width, height: image.height, bitsPerComponent: 8,
                                              bytesPerRow: image.width * 4, space: space,
                                              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
                else { return false }
                context.interpolationQuality = .none
                context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
                return true
            }
            guard drawn else { return nil }
            self.bytes = bytes
        }

        final class Scratch {
            let red, green, blue, luma: UnsafeMutablePointer<Double>
            private let count: Int

            init(count: Int) {
                self.count = count
                red = .allocate(capacity: count)
                green = .allocate(capacity: count)
                blue = .allocate(capacity: count)
                luma = .allocate(capacity: count)
            }

            deinit {
                [red, green, blue, luma].forEach { $0.deallocate() }
            }
        }

        func luma(row y: Int, columns: Range<Int>, scratch: Scratch) {
            let count = vDSP_Length(columns.count)
            bytes.withUnsafeBufferPointer { bytes in
                let start = bytes.baseAddress! + y * bytesPerRow + columns.lowerBound * 4
                vDSP_vfltu8D(start, 4, scratch.red, 1, count)
                vDSP_vfltu8D(start + 1, 4, scratch.green, 1, count)
                vDSP_vfltu8D(start + 2, 4, scratch.blue, 1, count)
            }
            var (r, g, b, divisor) = (0.299, 0.587, 0.114, 255.0)
            vDSP_vsmulD(scratch.red, 1, &r, scratch.luma, 1, count)
            vDSP_vsmaD(scratch.green, 1, &g, scratch.luma, 1, scratch.luma, 1, count)
            vDSP_vsmaD(scratch.blue, 1, &b, scratch.luma, 1, scratch.luma, 1, count)
            vDSP_vsdivD(scratch.luma, 1, &divisor, scratch.luma, 1, count)
        }
    }

    private struct SendableBuffer: @unchecked Sendable {
        let base: UnsafeMutablePointer<Double>
        init(_ buffer: UnsafeMutableBufferPointer<Double>) { base = buffer.baseAddress! }
    }
}
