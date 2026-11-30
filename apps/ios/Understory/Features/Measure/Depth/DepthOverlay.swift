import CoreGraphics
import Foundation

enum DepthOverlay {
    private struct Stop {
        let at: Double
        let rgb: SIMD3<Double>
        let alpha: Double
    }

    private static let ramp = [
        Stop(at: 0, rgb: [0.878, 0.690, 0.000], alpha: 0.55),
        Stop(at: 0.35, rgb: [0.910, 0.463, 0.169], alpha: 0.48),
        Stop(at: 0.7, rgb: [0.247, 0.639, 0.478], alpha: 0.38),
        Stop(at: 1, rgb: [0.086, 0.145, 0.114], alpha: 0.12),
    ]

    static func render(_ map: RelativeDepthMap, alignment: DepthAlignment?) -> CGImage? {
        let w = map.width, h = map.height
        var nearness = [Double](repeating: 1, count: w * h)
        var band = [Int](repeating: -1, count: w * h)
        for i in 0..<(w * h) {
            let r = Double(map.values[i])
            if let alignment {
                guard let metres = alignment.metricDepth(fromRelative: r), metres < 30 else { continue }
                nearness[i] = min(1, max(0, log(max(metres, 0.5) / 0.5) / log(16)))
                band[i] = Int(metres.rounded(.down))
            } else {
                nearness[i] = 1 - min(1, max(0, r))
            }
        }

        var pixels = [UInt8](repeating: 0, count: w * h * 4)
        for y in 0..<h {
            for x in 0..<w {
                let i = y * w + x
                let isContour = band[i] >= 0
                    && ((x + 1 < w && band[i + 1] != band[i]) || (y + 1 < h && band[i + w] != band[i]))
                let (rgb, alpha) = isContour ? (SIMD3<Double>(1, 1, 1), 0.55) : color(at: nearness[i])
                let o = i * 4
                pixels[o] = UInt8(rgb.x * alpha * 255)
                pixels[o + 1] = UInt8(rgb.y * alpha * 255)
                pixels[o + 2] = UInt8(rgb.z * alpha * 255)
                pixels[o + 3] = UInt8(alpha * 255)
            }
        }
        guard let provider = CGDataProvider(data: Data(pixels) as CFData),
              let space = CGColorSpace(name: CGColorSpace.sRGB)
        else { return nil }
        return CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: w * 4, space: space,
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }

    private static func color(at t: Double) -> (SIMD3<Double>, Double) {
        guard let upper = ramp.firstIndex(where: { $0.at >= t }), upper > 0 else { return (ramp[0].rgb, ramp[0].alpha) }
        let a = ramp[upper - 1], b = ramp[upper]
        let f = (t - a.at) / (b.at - a.at)
        return (a.rgb + (b.rgb - a.rgb) * f, a.alpha + (b.alpha - a.alpha) * f)
    }
}
