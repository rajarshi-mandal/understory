import CoreGraphics
import Foundation

actor PreviewClassifier: SpeciesClassifier {
    nonisolated let displayName = "Preview model"
    nonisolated let calibration = ConformalCalibration(alpha: 0.01, qhat: 0.9, pullThreshold: 0.9, targetClasses: Species.targets, modelVersion: "preview")
    nonisolated let isPreview = true

    private let bundle: Bundle
    private var sampleFingerprints: [UInt64: Scenario]?

    init(bundle: Bundle) {
        self.bundle = bundle
    }

    func classify(_ image: CGImage) async throws -> Classification {
        try await Task.sleep(for: .milliseconds(700))
        let fingerprint = Self.fingerprint(image)
        let scenario = knownSamples()[fingerprint] ?? Scenario.fallbacks[Int(fingerprint % UInt64(Scenario.fallbacks.count))]
        return DecisionPolicy(calibration: calibration).evaluate(scenario.probabilities)
    }

    private func knownSamples() -> [UInt64: Scenario] {
        if let sampleFingerprints { return sampleFingerprints }
        var table: [UInt64: Scenario] = [:]
        for shot in SampleShot.all {
            guard let scenario = Scenario.bySample[shot.id], let image = shot.loadImage(bundle: bundle) else { continue }
            table[Self.fingerprint(image)] = scenario
        }
        sampleFingerprints = table
        return table
    }

    static func fingerprint(_ image: CGImage) -> UInt64 {
        var pixels = [UInt8](repeating: 0, count: 64)
        pixels.withUnsafeMutableBytes { buffer in
            guard let context = CGContext(
                data: buffer.baseAddress, width: 8, height: 8, bitsPerComponent: 8, bytesPerRow: 8,
                space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue
            ) else { return }
            context.interpolationQuality = .medium
            context.draw(image, in: CGRect(x: 0, y: 0, width: 8, height: 8))
        }
        let mean = pixels.reduce(0) { $0 + Int($1) } / pixels.count
        return pixels.enumerated().reduce(UInt64(0)) { hash, cell in
            Int(cell.element) > mean ? hash | (1 << UInt64(cell.offset)) : hash
        }
    }
}

private struct Scenario: Sendable {
    let probabilities: [Species: Double]

    init(_ scores: KeyValuePairs<Species, Double>) {
        probabilities = Dictionary(uniqueKeysWithValues: scores.map { ($0.key, $0.value) })
    }

    static let bySample: [String: Scenario] = [
        "knotweed-stand": knotweedStand,
        "red-leaves": Scenario([.burningBush: 0.968, Species(rawValue: "japanese_barberry"): 0.014, Species(rawValue: "multiflora_rose"): 0.010, .grape: 0.008]),
        "orange-berries": Scenario([.orientalBittersweet: 0.951, .americanBittersweet: 0.027, Species(rawValue: "spicebush"): 0.012, .grape: 0.010]),
        "five-leaflets": creeper,
        "red-berries": Scenario([Species(rawValue: "japanese_barberry"): 0.934, .burningBush: 0.031, Species(rawValue: "spicebush"): 0.020, .orientalBittersweet: 0.015]),
    ]

    static let fallbacks: [Scenario] = [
        knotweedStand,
        bittersweetPair,
        creeper,
        Scenario([.slfEggMass: 0.951, .spongyMothEggMass: 0.033, .slfNymph: 0.009, .slfAdult: 0.007]),
        Scenario([.treeOfHeaven: 0.541, .staghornSumac: 0.368, .blackWalnut: 0.051, .smoothSumac: 0.040]),
    ]

    private static let knotweedStand = Scenario([.knotweed: 0.962, .burningBush: 0.012, .grape: 0.010, Species(rawValue: "japanese_barberry"): 0.009, .whiteAsh: 0.007])
    private static let bittersweetPair = Scenario([.orientalBittersweet: 0.583, .americanBittersweet: 0.312, .grape: 0.046, .virginiaCreeper: 0.035, .poisonIvy: 0.024])
    private static let creeper = Scenario([.virginiaCreeper: 0.826, .poisonIvy: 0.118, .orientalBittersweet: 0.031, .grape: 0.025])
}
