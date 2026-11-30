import CoreGraphics
import Foundation
import OSLog

struct Classification: Sendable {
    var probabilities: [Species: Double]
    var decision: Decision
    var targetness: Double?
    var retake: CaptureGate.Retake? = nil

    func ranked(limit: Int) -> [(species: Species, probability: Double)] {
        probabilities
            .sorted { $0.value != $1.value ? $0.value > $1.value : $0.key.rawValue < $1.key.rawValue }
            .prefix(limit)
            .map { ($0.key, $0.value) }
    }
}

protocol SpeciesClassifier: Sendable {
    var displayName: String { get }
    var calibration: ConformalCalibration { get }
    var isPreview: Bool { get }

    func classify(_ image: CGImage) async throws -> Classification
}

enum Classifiers {
    static func makeDefault(bundle: Bundle = .main) -> (classifier: any SpeciesClassifier, note: String?) {
        do {
            if let model = try CoreMLSpeciesClassifier(bundle: bundle) {
                return (model, nil)
            }
            return (PreviewClassifier(bundle: bundle), nil)
        } catch {
            Logger(subsystem: "com.rajarshimandal.understory", category: "classifier")
                .error("Species model unusable: \(error.localizedDescription, privacy: .public)")
            return (PreviewClassifier(bundle: bundle), "Understory.mlpackage is bundled but its sidecar can’t be read: \(error.localizedDescription)")
        }
    }
}
