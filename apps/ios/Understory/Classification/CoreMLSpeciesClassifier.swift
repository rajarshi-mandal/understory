import CoreML
import Foundation
import OSLog
import Vision

actor CoreMLSpeciesClassifier: SpeciesClassifier {
    nonisolated let displayName: String
    nonisolated let calibration: ConformalCalibration
    nonisolated let isPreview = false

    private let modelURL: URL
    private var request: CoreMLRequest?
    private static let log = Logger(subsystem: "com.rajarshimandal.understory", category: "classifier")

    init?(bundle: Bundle) throws {
        guard let modelURL = bundle.url(forResource: "Understory", withExtension: "mlmodelc"),
              let sidecarURL = bundle.url(forResource: "Understory.conformal", withExtension: "json")
        else { return nil }
        let calibration = try JSONDecoder().decode(ConformalCalibration.self, from: Data(contentsOf: sidecarURL))
        if let version = calibration.decisionRuleVersion, version > DecisionPolicy.ruleVersion {
            throw ClassifierError.unsupportedDecisionRule(version)
        }
        if (calibration.decisionRuleVersion ?? 1) >= 3, calibration.captureGate == nil {
            throw ClassifierError.missingCaptureGate
        }
        self.modelURL = modelURL
        self.calibration = calibration
        self.displayName = calibration.modelVersion ?? "Understory model"
    }

    func classify(_ image: CGImage) async throws -> Classification {
        let clock = ContinuousClock()
        let start = clock.now
        let isFirstUse = request == nil
        let request = try loadedRequest()
        let loaded = clock.now
        let observations = try await request.perform(on: image, orientation: .up)
        let inferred = clock.now
        let classification = DecisionPolicy(calibration: calibration).evaluate(try probabilities(from: observations))

        let milliseconds = { (duration: Duration) in Int((duration / .milliseconds(1)).rounded()) }
        let load = isFirstUse ? " after a \(milliseconds(loaded - start)) ms model load" : ""
        let decision = classification.decision
        Self.log.notice(
            "Classified a \(image.width)×\(image.height) photo in \(milliseconds(inferred - loaded)) ms\(load, privacy: .public): \(decision.verdict.title, privacy: .public) \(decision.label.rawValue, privacy: .public)"
        )
        return classification
    }

    private func loadedRequest() throws -> CoreMLRequest {
        if let request { return request }
        let configuration = MLModelConfiguration()
        configuration.computeUnits = .all
        let model = try MLModel(contentsOf: modelURL, configuration: configuration)
        var request = CoreMLRequest(model: try CoreMLModelContainer(model: model))
        request.cropAndScaleAction = .centerCrop
        self.request = request
        return request
    }

    private func probabilities(from observations: [any VisionObservation]) throws -> [Species: Double] {
        let labelled = observations.compactMap { $0 as? ClassificationObservation }
        if !labelled.isEmpty {
            let pairs = labelled.map { (Species(rawValue: $0.identifier), Double($0.confidence)) }
            return try Self.validated(Self.tempered(Dictionary(pairs, uniquingKeysWith: max), temperature: calibration.temperature))
        }
        guard let classes = calibration.classes,
              let array = observations.lazy.compactMap({ ($0 as? CoreMLFeatureValueObservation)?.featureValue.shapedArrayValue(of: Float.self) }).first,
              array.scalarCount == classes.count
        else { throw ClassifierError.unexpectedModelOutput }

        let scores = array.scalars.map(Double.init)
        let looksLikeProbabilities = scores.allSatisfy { (0...1).contains($0) } && abs(scores.reduce(0, +) - 1) < 1e-3
        let probabilities = looksLikeProbabilities
            ? Self.tempered(Dictionary(uniqueKeysWithValues: zip(classes, scores)), temperature: calibration.temperature)
            : Dictionary(uniqueKeysWithValues: zip(classes, Self.softmax(scores, temperature: calibration.temperature ?? 1)))
        return try Self.validated(probabilities)
    }

    private static func validated(_ probabilities: [Species: Double]) throws -> [Species: Double] {
        let total = probabilities.values.reduce(0, +)
        guard !probabilities.isEmpty, probabilities.values.allSatisfy(\.isFinite), abs(total - 1) < 0.01 else {
            throw ClassifierError.unexpectedModelOutput
        }
        return probabilities
    }

    private static func tempered(_ probabilities: [Species: Double], temperature: Double?) -> [Species: Double] {
        guard let temperature, temperature != 1 else { return probabilities }
        let powered = probabilities.mapValues { pow(max($0, 1e-12), 1 / temperature) }
        let total = powered.values.reduce(0, +)
        return powered.mapValues { $0 / total }
    }

    private static func softmax(_ logits: [Double], temperature: Double) -> [Double] {
        let scaled = logits.map { $0 / temperature }
        let peak = scaled.max() ?? 0
        let exps = scaled.map { exp($0 - peak) }
        let total = exps.reduce(0, +)
        return exps.map { $0 / total }
    }
}

enum ClassifierError: LocalizedError {
    case unexpectedModelOutput
    case unsupportedDecisionRule(Int)
    case missingCaptureGate

    var errorDescription: String? {
        switch self {
        case .unexpectedModelOutput:
            "The species model returned an output this build doesn’t understand."
        case .unsupportedDecisionRule(let version):
            "Its sidecar uses decision rule v\(version); this build implements v\(DecisionPolicy.ruleVersion)."
        case .missingCaptureGate:
            "Its sidecar uses decision rule v3 but has no capture_gate."
        }
    }
}
