import Foundation

enum VolunteerSkill: String, Codable, Sendable, CaseIterable {
    case handPull = "hand_pull"
    case cut
    case herbicideLicensed = "herbicide_licensed"
}

enum VisitAction: String, Codable, Sendable, CaseIterable, Identifiable {
    case survey
    case removed
    case treated

    var id: String { rawValue }

    var title: String {
        switch self {
        case .survey: "Survey"
        case .removed: "Removed"
        case .treated: "Treated"
        }
    }

    var symbol: String {
        switch self {
        case .survey: "binoculars"
        case .removed: "leaf.arrow.trianglehead.clockwise"
        case .treated: "drop"
        }
    }
}

extension RemovalMethod {
    func title(requiredSkill: VolunteerSkill?) -> String {
        switch self {
        case .pull: "Pull out the whole plant, roots and all"
        case .cut: "Cut the stems and pull the seedlings"
        case .treat: "Herbicide, applied by a licensed applicator"
        }
    }

    var symbol: String {
        switch self {
        case .pull: "leaf"
        case .cut: "scissors"
        case .treat: "drop"
        }
    }
}

struct Treatment: Sendable {
    let method: String
    let caution: String?
    let action: VisitAction

    static func `for`(_ species: Species, method: RemovalMethod?, skills: Set<VolunteerSkill> = []) -> Treatment {
        guard let method, species.group == .target, !species.isInsect else { return .for(species, skills: skills) }
        return switch (method, species) {
        case (.treat, .knotweed), (.treat, .treeOfHeaven):
            .for(species, skills: [.herbicideLicensed])
        case (.treat, _):
            .init(method: "Cut stems near the ground and treat the cut surfaces right away.",
                  caution: "Licensed applicators only. Bag any fruit.", action: .treated)
        case (.pull, .orientalBittersweet):
            .init(method: "Pull vines and seedlings out, roots and all.",
                  caution: "Bag the fruit and don’t compost it, since birds spread the seeds.", action: .removed)
        case (.pull, .knotweed):
            .init(method: "Dig out the crowns and rhizomes and bag every piece.",
                  caution: "Fragments as small as a fingernail resprout.", action: .removed)
        case (.cut, .burningBush):
            .init(method: "Cut stems at the base and pull the seedlings.", caution: "Bag any berries.", action: .removed)
        default:
            .for(species)
        }
    }

    static func `for`(_ species: Species, skills: Set<VolunteerSkill> = []) -> Treatment {
        switch species {
        case .orientalBittersweet:
            .init(method: "Cut vines at the base and pull seedlings, roots and all.",
                  caution: "Bag the fruit and don’t compost it, since birds spread the seeds.", action: .removed)
        case .knotweed where skills.contains(.herbicideLicensed):
            .init(method: "Fall foliar treatment of the stand while it’s still green.",
                  caution: "Licensed applicators only. Near water, use an aquatic-labeled product.", action: .treated)
        case .knotweed:
            .init(method: "Don’t cut or dig it on your own. Map it so the workday’s licensed applicators can treat it.",
                  caution: "Cut stems regrow, and fragments as small as a fingernail start new plants.", action: .survey)
        case .burningBush:
            .init(method: "Pull small shrubs with the root, and use a weed wrench on larger ones.",
                  caution: "Bag any berries.", action: .removed)
        case .treeOfHeaven where skills.contains(.herbicideLicensed):
            .init(method: "Hack-and-squirt mature trees, and pull seedlings with the whole root.",
                  caution: "Licensed applicators only.", action: .treated)
        case .treeOfHeaven:
            .init(method: "Pull seedlings with the whole root, and flag mature trees for a licensed crew.",
                  caution: "Never cut a mature tree, since it answers with dozens of root suckers.", action: .removed)
        case .slfEggMass:
            .init(method: "Scrape egg masses into a bag of rubbing alcohol or hand sanitizer.",
                  caution: "Report the find to MDAR.", action: .removed)
        case .slfNymph, .slfAdult:
            .init(method: "Squash it, then check nearby tree of heaven and grape for more.",
                  caution: "Report the find to MDAR.", action: .removed)
        case _ where species.group == .invasiveOther:
            .init(method: "Another invasive, not one of Understory’s four targets. Map it, and remove it only if your workday covers it.",
                  caution: nil, action: .survey)
        default:
            .init(method: "Leave it in place and photograph it for the stewardship team.",
                  caution: nil, action: .survey)
        }
    }
}
