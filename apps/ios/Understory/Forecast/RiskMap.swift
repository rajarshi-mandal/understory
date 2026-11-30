import CoreGraphics
import Foundation

enum RiskMap {
    struct Pair: Sendable {
        let skip: CGImage?
        let remove: CGImage?
        let patch: CGPoint
        let widthM: Double
        let aspectRatio: CGFloat
    }

    private static let barren = SIMD3<Double>(0x1C, 0x26, 0x21) / 255
    private static let suitable = SIMD3<Double>(0x2E, 0x4A, 0x3B) / 255
    private static let invaded = SIMD3<Double>(0xE8, 0x76, 0x2B) / 255
    private static let saved = SIMD3<Double>(0x9B, 0xE6, 0xBF) / 255

    static func pair(for forecast: SkipForecast) -> Pair {
        let grid = forecast.window
        let center = centerCell(of: forecast.patchCells, width: grid.width)
        let crop = Crop(around: center, holding: forecast.skip.pInvaded, width: grid.width, height: grid.height, minimumRadius: 15)
        let skip = crop.apply(forecast.skip.pInvaded)
        let remove = crop.apply(forecast.remove.pInvaded)
        let habitat = crop.apply(forecast.habitat)
        let prevented = zip(skip, remove).map { max(0, $0 - $1) }
        return Pair(
            skip: render(invaded: skip, saved: nil, habitat: habitat, width: crop.width, height: crop.height),
            remove: render(invaded: remove, saved: prevented, habitat: habitat, width: crop.width, height: crop.height),
            patch: CGPoint(x: (center.x - Double(crop.x)) / Double(crop.width), y: (center.y - Double(crop.y)) / Double(crop.height)),
            widthM: Double(crop.width) * grid.cellMeters,
            aspectRatio: CGFloat(crop.width) / CGFloat(max(1, crop.height))
        )
    }

    static func render(invaded p: [Float], saved s: [Float]?, habitat: [Float], width: Int, height: Int) -> CGImage? {
        let count = width * height
        guard count > 0, p.count == count, habitat.count == count, s.map({ $0.count == count }) ?? true else { return nil }
        var pixels = [UInt8](repeating: 255, count: count * 4)
        for i in 0..<count {
            var rgb = barren + (suitable - barren) * Double(min(1, max(0, habitat[i])))
            if let s {
                rgb += (saved - rgb) * pow(Double(min(1, max(0, s[i]))), 0.7)
            }
            rgb += (invaded - rgb) * pow(Double(min(1, max(0, p[i]))), 0.7)
            pixels[i * 4] = UInt8((rgb.x * 255).rounded())
            pixels[i * 4 + 1] = UInt8((rgb.y * 255).rounded())
            pixels[i * 4 + 2] = UInt8((rgb.z * 255).rounded())
        }
        guard let provider = CGDataProvider(data: Data(pixels) as CFData),
              let space = CGColorSpace(name: CGColorSpace.sRGB)
        else { return nil }
        return CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
                       space: space, bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }

    static func centerCell(of cells: [UInt32], width: Int) -> SIMD2<Double> {
        guard !cells.isEmpty, width > 0 else { return .zero }
        let sum = cells.reduce(into: SIMD2<Double>.zero) { sum, cell in
            sum += SIMD2(Double(Int(cell) % width) + 0.5, Double(Int(cell) / width) + 0.5)
        }
        return sum / Double(cells.count)
    }

    private struct Crop {
        let x: Int
        let y: Int
        let width: Int
        let height: Int
        private let sourceWidth: Int

        init(around center: SIMD2<Double>, holding pInvaded: [Float], width: Int, height: Int, minimumRadius: Int) {
            var weighted: [(distance: Double, p: Double)] = []
            for i in pInvaded.indices where pInvaded[i] > 0 {
                let dx = abs(Double(i % width) + 0.5 - center.x), dy = abs(Double(i / width) + 0.5 - center.y)
                weighted.append((max(dx, dy), Double(pInvaded[i])))
            }
            weighted.sort { $0.distance < $1.distance }
            let total = weighted.reduce(0) { $0 + $1.p }
            var radius = Double(minimumRadius), running = 0.0
            for entry in weighted {
                running += entry.p
                if running >= 0.9 * total {
                    radius = max(radius, entry.distance * 1.15)
                    break
                }
            }
            let r = Int(radius.rounded(.up)), cx = Int(center.x), cy = Int(center.y)
            x = max(0, cx - r)
            y = max(0, cy - r)
            self.width = min(width, cx + r + 1) - x
            self.height = min(height, cy + r + 1) - y
            sourceWidth = width
        }

        func apply(_ values: [Float]) -> [Float] {
            var out: [Float] = []
            out.reserveCapacity(width * height)
            for row in y..<(y + height) {
                let start = row * sourceWidth + x
                out.append(contentsOf: values[start..<(start + width)])
            }
            return out
        }
    }
}
