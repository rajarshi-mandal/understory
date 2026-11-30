import Foundation

struct ConformalCalibration: Codable, Hashable, Sendable {
    var alpha: Double
    var qhat: Double
    var classQhat: [String: Double]?
    var classes: [Species]?
    var temperature: Double?
    var calibrationCount: Int?
    var modelVersion: String?
    var pullThreshold: Double
    var pullScore: String?
    var targetClasses: [Species]?
    var groupOf: [String: String]?
    var guaranteeText: String?
    var decisionRuleVersion: Int?
    var captureGate: CaptureGate?
    var metrics: [String: CalibrationMetric]?

    enum CodingKeys: String, CodingKey {
        case alpha, qhat, classes, temperature, metrics
        case classQhat = "class_qhat"
        case calibrationCount = "calibration_n"
        case modelVersion = "model_version"
        case pullThreshold = "pull_threshold"
        case pullScore = "pull_score"
        case targetClasses = "target_classes"
        case groupOf = "group_of"
        case guaranteeText = "guarantee_text"
        case decisionRuleVersion = "decision_rule_version"
        case captureGate = "capture_gate"
    }

    static let sumOfTargetProbabilities = "sum_softmax_targets"

    init(alpha: Double, qhat: Double, pullThreshold: Double, targetClasses: [Species]? = nil, modelVersion: String? = nil) {
        self.alpha = alpha
        self.qhat = qhat
        self.pullThreshold = pullThreshold
        self.pullScore = Self.sumOfTargetProbabilities
        self.targetClasses = targetClasses
        self.modelVersion = modelVersion
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        alpha = try c.decode(Double.self, forKey: .alpha)
        qhat = try c.decode(Double.self, forKey: .qhat)
        classQhat = try c.decodeIfPresent([String: Double].self, forKey: .classQhat)
        classes = try c.decodeIfPresent([Species].self, forKey: .classes)
        temperature = try c.decodeIfPresent(Double.self, forKey: .temperature)
        calibrationCount = try c.decodeIfPresent(Int.self, forKey: .calibrationCount)
        modelVersion = try c.decodeIfPresent(String.self, forKey: .modelVersion)
        pullThreshold = try c.decode(Double.self, forKey: .pullThreshold)
        pullScore = try c.decodeIfPresent(String.self, forKey: .pullScore)
        targetClasses = try c.decodeIfPresent([Species].self, forKey: .targetClasses)
        groupOf = try c.decodeIfPresent([String: String].self, forKey: .groupOf)
        guaranteeText = try c.decodeIfPresent(String.self, forKey: .guaranteeText)
        decisionRuleVersion = try c.decodeIfPresent(Int.self, forKey: .decisionRuleVersion)
        captureGate = try c.decodeIfPresent(CaptureGate.self, forKey: .captureGate)
        metrics = (try? c.decodeIfPresent([String: LossyMetric].self, forKey: .metrics))?.compactMapValues(\.value)
    }

    private struct LossyMetric: Decodable {
        let value: CalibrationMetric?

        init(from decoder: any Decoder) throws {
            value = try? CalibrationMetric(from: decoder)
        }
    }

    var shortModelName: String {
        guard let match = modelVersion?.firstMatch(of: #/\d+(?:\.\d+)+/#) else { return "On-device model" }
        return "Model \(match.output)"
    }

    var targets: Set<Species> {
        if let targetClasses { return Set(targetClasses) }
        if let groupOf {
            let targets = groupOf.filter { $0.value == SpeciesGroup.target.rawValue }.keys.map(Species.init(rawValue:))
            if !targets.isEmpty { return Set(targets) }
        }
        return Set(Species.targets)
    }

    func targetness(of probabilities: [Species: Double]) -> Double? {
        guard pullScore == nil || pullScore == Self.sumOfTargetProbabilities else { return nil }
        let targets = targets
        return probabilities.reduce(0) { targets.contains($1.key) ? $0 + $1.value : $0 }
    }

    var displayMetrics: [(name: String, metric: CalibrationMetric)] {
        let known: [(key: String, name: String)] = [
            ("p_pull_given_nontarget_ma_block_cv", "PULL on a non-target (MA)"),
            ("p_pull_given_target_ma_block_cv", "PULL on a target (MA)"),
            ("ma_holdout_top1", "Top-1 accuracy (MA)"),
            ("ma_holdout_macro_f1", "Macro F1 (MA)"),
            ("ma_holdout_ece", "Calibration error (MA)"),
            ("set_coverage_ma", "Set coverage (MA)"),
            ("set_mean_size_ma", "Mean set size (MA)"),
            ("p_pull_given_nontarget_other_states_calibration", "PULL on a non-target (other states)"),
            ("p_pull_given_target_other_states_calibration", "PULL on a target (other states)"),
            ("observed_fdr_among_pulls_other_states_calibration", "Wrong among PULLs (other states)"),
        ]
        let metrics = metrics ?? [:]
        let named = known.compactMap { entry in metrics[entry.key].map { (entry.name, $0) } }
        let rest = metrics.filter { key, _ in !known.contains { $0.key == key } }.sorted { $0.key < $1.key }
            .map { ($0.key.replacingOccurrences(of: "_", with: " ").capitalized(with: nil), $0.value) }
        return named + rest
    }

    func group(of species: Species) -> SpeciesGroup {
        if targets.contains(species) { return .target }
        return groupOf?[species.rawValue].flatMap(SpeciesGroup.init(rawValue:)) ?? species.group
    }

    func threshold(for species: Species) -> Double {
        classQhat?[species.rawValue] ?? qhat
    }

    func includes(_ species: Species, probability: Double) -> Bool {
        1 - probability <= threshold(for: species)
    }
}

struct CalibrationMetric: Codable, Hashable, Sendable {
    var estimate: Double
    var interval: ClosedRange<Double>?

    init(estimate: Double, interval: ClosedRange<Double>? = nil) {
        self.estimate = estimate
        self.interval = interval
    }

    init(from decoder: any Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let number = try? container.decode(Double.self) {
            self.init(estimate: number)
            return
        }
        let numbers = try container.decode([Double].self)
        guard let estimate = numbers.first else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "An empty metric")
        }
        self.init(estimate: estimate,
                  interval: numbers.count >= 3 ? min(numbers[1], numbers[2])...max(numbers[1], numbers[2]) : nil)
    }

    func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        if let interval {
            try container.encode([estimate, interval.lowerBound, interval.upperBound])
        } else {
            try container.encode(estimate)
        }
    }

    var formatted: String {
        let style = FloatingPointFormatStyle<Double>.number.precision(.significantDigits(1...3))
        guard let interval else { return estimate.formatted(style) }
        return "\(estimate.formatted(style)) (\(interval.lowerBound.formatted(style))–\(interval.upperBound.formatted(style)))"
    }
}
