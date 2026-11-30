import Foundation

struct DepthCorrespondence: Sendable, Equatable {
    var relative: Double
    var metricDepth: Double
    var weight: Double = 1
}

struct DepthAlignment: Sendable, Equatable {
    var scale: Double
    var shift: Double
    var rmse: Double
    var inlierCount: Int

    func metricDepth(fromRelative value: Double) -> Double? {
        let inverse = scale * value + shift
        return inverse > 0 ? 1 / inverse : nil
    }
}

enum DepthScaleAligner {
    static func align(_ correspondences: [DepthCorrespondence], robust: Bool = true, minimumCount: Int = 8) -> DepthAlignment? {
        let samples = correspondences.filter {
            $0.metricDepth > 0 && $0.weight > 0 && $0.relative.isFinite && $0.metricDepth.isFinite
        }
        guard samples.count >= minimumCount else { return nil }

        let r = samples.map(\.relative)
        let y = samples.map { 1 / $0.metricDepth }
        let baseWeights = samples.map(\.weight)

        guard var fit = weightedLine(r, y, baseWeights) else { return nil }
        if robust {
            for _ in 0..<20 {
                let residuals = Self.residuals(fit, r, y)
                let sigma = robustSigma(residuals)
                guard sigma > noiseFloor else { break }
                let k = 1.345 * sigma
                let weights = zip(baseWeights, residuals).map { w, e in abs(e) <= k ? w : w * k / abs(e) }
                guard let next = weightedLine(r, y, weights) else { break }
                let converged = abs(next.scale - fit.scale) <= 1e-10 * max(1, abs(fit.scale))
                    && abs(next.shift - fit.shift) <= 1e-10 * max(1, abs(fit.shift))
                fit = next
                if converged { break }
            }
        }
        guard fit.scale > 0 else { return nil }

        let residuals = Self.residuals(fit, r, y)
        let cutoff = max(3 * robustSigma(residuals), noiseFloor)
        let inliers = robust ? residuals.filter { abs($0) <= cutoff } : residuals
        let rmse = (inliers.reduce(0) { $0 + $1 * $1 } / Double(inliers.count)).squareRoot()
        return DepthAlignment(scale: fit.scale, shift: fit.shift, rmse: rmse, inlierCount: inliers.count)
    }
}

private extension DepthScaleAligner {
    typealias Line = (scale: Double, shift: Double)

    static let noiseFloor = 1e-6

    static func weightedLine(_ r: [Double], _ y: [Double], _ w: [Double]) -> Line? {
        let totalWeight = w.reduce(0, +)
        guard totalWeight > 0 else { return nil }
        let rMean = zip(w, r).reduce(0) { $0 + $1.0 * $1.1 } / totalWeight
        let yMean = zip(w, y).reduce(0) { $0 + $1.0 * $1.1 } / totalWeight
        var srr = 0.0, sry = 0.0
        for i in r.indices {
            let dr = r[i] - rMean
            srr += w[i] * dr * dr
            sry += w[i] * dr * (y[i] - yMean)
        }
        guard srr > 1e-12 * totalWeight else { return nil }
        let scale = sry / srr
        return (scale, yMean - scale * rMean)
    }

    static func residuals(_ line: Line, _ r: [Double], _ y: [Double]) -> [Double] {
        zip(r, y).map { line.scale * $0 + line.shift - $1 }
    }

    static func robustSigma(_ values: [Double]) -> Double {
        let center = median(values)
        return 1.4826 * median(values.map { abs($0 - center) })
    }

    static func median(_ values: [Double]) -> Double {
        let sorted = values.sorted()
        let mid = sorted.count / 2
        return sorted.count.isMultiple(of: 2) ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid]
    }
}
