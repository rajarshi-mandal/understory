import Foundation

struct DecisionPolicy: Sendable {
    static let ruleVersion = 3

    let calibration: ConformalCalibration

    func evaluate(_ probabilities: [Species: Double], capture: CaptureQuality?) -> Classification {
        gated(evaluate(probabilities), capture: capture)
    }

    func gated(_ classification: Classification, capture: CaptureQuality?) -> Classification {
        guard let gate = calibration.captureGate, let capture, classification.decision.action == .pull,
              let reason = gate.reason(for: capture)
        else { return classification }
        var gated = classification
        let decision = classification.decision
        gated.decision = Decision(label: decision.label, predictionSet: decision.predictionSet, action: .inspect,
                                  alpha: decision.alpha, decidedBy: decision.decidedBy)
        gated.retake = CaptureGate.Retake(reason: reason, zoom: capture.zoom, hint: gate.retakeHint)
        return gated
    }

    func evaluate(_ probabilities: [Species: Double]) -> Classification {
        precondition(!probabilities.isEmpty, "A classifier must score at least one class.")

        let order = Dictionary((calibration.classes ?? []).enumerated().map { ($1, $0) }) { first, _ in first }
        let ranked = probabilities.sorted { lhs, rhs in
            if lhs.value != rhs.value { return lhs.value > rhs.value }
            let (l, r) = (order[lhs.key] ?? .max, order[rhs.key] ?? .max)
            return l != r ? l < r : lhs.key.rawValue < rhs.key.rawValue
        }
        let top = ranked[0].key
        let predictionSet = ranked.enumerated()
            .filter { index, entry in index == 0 || calibration.includes(entry.key, probability: entry.value) }
            .map(\.element)

        let group = { (species: Species) in calibration.group(of: species) }
        func mass(where isMember: (SpeciesGroup) -> Bool) -> Double {
            predictionSet.reduce(0) { isMember(group($1.key)) ? $0 + $1.value : $0 }
        }
        let targetMass = mass { $0 == .target }
        let otherMass = mass { $0 == .invasiveOther }
        let nullMass = mass(where: \.isProtected)
        let targetness = calibration.targetness(of: probabilities)

        let verdict: Verdict
        if let targetness, targetness > calibration.pullThreshold, group(top) != .invasiveOther {
            verdict = .pull
        } else if group(top) == .invasiveOther || (otherMass >= targetMass && otherMass >= nullMass) {
            verdict = .otherInvasive
        } else if group(top).isProtected || nullMass >= targetMass {
            verdict = .dontPull
        } else {
            verdict = .inspect
        }

        let label: Species = switch verdict {
        case .pull:
            ranked.first { group($0.key) == .target }?.key ?? top
        case .otherInvasive:
            group(top) == .invasiveOther ? top : predictionSet.first { group($0.key) == .invasiveOther }?.key ?? top
        case .dontPull:
            group(top).isProtected ? top : predictionSet.first { group($0.key).isProtected }?.key ?? top
        case .inspect:
            top
        }

        return Classification(
            probabilities: probabilities,
            decision: Decision(label: label, predictionSet: predictionSet.map(\.key), action: verdict.action, alpha: calibration.alpha),
            targetness: targetness
        )
    }
}
