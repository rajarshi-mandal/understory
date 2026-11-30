import Foundation

enum DecisionAction: String, Codable, Sendable {
    case pull
    case dontPull = "dont_pull"
    case inspect

    var title: String {
        switch self {
        case .pull: "PULL"
        case .dontPull: "DON’T PULL"
        case .inspect: "INSPECT"
        }
    }
}

struct Decision: Codable, Hashable, Sendable {
    var label: Species
    var predictionSet: [Species]
    var action: DecisionAction
    var alpha: Double?
    var decidedBy: String?

    enum CodingKeys: String, CodingKey {
        case label
        case predictionSet = "pred_set"
        case action
        case alpha
        case decidedBy = "decided_by"
    }

    init(label: Species, predictionSet: [Species], action: DecisionAction, alpha: Double?, decidedBy: String? = nil) {
        self.label = label
        self.predictionSet = predictionSet
        self.action = action
        self.alpha = alpha
        self.decidedBy = decidedBy
    }

    func guarantee(text: String?) -> String {
        if let text, !text.isEmpty { return text }
        let percent = (alpha ?? 0.01).formatted(.percent.precision(.fractionLength(0...1)).locale(Locale(identifier: "en_US_POSIX")))
        return "If this plant were a native or a look-alike, Understory would say PULL at most \(percent) of the time."
    }

    var verdict: Verdict {
        if action != .pull, label.group == .invasiveOther { return .otherInvasive }
        return switch action {
        case .pull: .pull
        case .dontPull: .dontPull
        case .inspect: .inspect
        }
    }
}

enum Verdict: Sendable, Equatable {
    case pull, dontPull, inspect, otherInvasive

    var title: String {
        switch self {
        case .pull: "PULL"
        case .dontPull: "DON’T PULL"
        case .inspect: "INSPECT"
        case .otherInvasive: "OTHER INVASIVE"
        }
    }

    var action: DecisionAction {
        switch self {
        case .pull: .pull
        case .dontPull, .otherInvasive: .dontPull
        case .inspect: .inspect
        }
    }

    var statement: String? {
        switch self {
        case .pull: nil
        case .dontPull: "A native look-alike is likely. Leave it standing."
        case .inspect: "Not sure enough to pull. Take the photo that settles it."
        case .otherInvasive: "Another invasive, not one of Understory’s four targets. Map it, and remove it only if your workday covers it."
        }
    }
}
