import Foundation

struct NextBestView: Sendable, Equatable {
    let instruction: String
    let rationale: String
    let symbol: String

    static func suggestion(for decision: Decision) -> NextBestView {
        let candidates = Set(decision.predictionSet).union([decision.label])
        return rules.first { $0.matches(candidates) }?.view ?? fallback
    }
}

private extension NextBestView {
    struct Rule {
        let first: Set<Species>
        let second: Set<Species>
        let view: NextBestView

        func matches(_ candidates: Set<Species>) -> Bool {
            !candidates.isDisjoint(with: first) && !candidates.isDisjoint(with: second)
        }
    }

    static let rules: [Rule] = [
        Rule(
            first: [.orientalBittersweet], second: [.americanBittersweet],
            view: .init(
                instruction: "Photograph where the fruit sits on the stem",
                rationale: "Oriental bittersweet fruits along the stem, American only at the tips.",
                symbol: "camera.macro"
            )
        ),
        Rule(
            first: [.treeOfHeaven], second: [.staghornSumac, .smoothSumac, .blackWalnut],
            view: .init(
                instruction: "Photograph the base of one leaflet up close",
                rationale: "Tree of heaven has one or two glandular notches there and smooth edges; sumac and walnut are toothed all the way along.",
                symbol: "leaf"
            )
        ),
        Rule(
            first: [.treeOfHeaven], second: [.whiteAsh],
            view: .init(
                instruction: "Photograph where the leaves meet the twig",
                rationale: "Ash leaves grow in opposite pairs; tree of heaven’s alternate.",
                symbol: "arrow.left.and.right"
            )
        ),
        Rule(
            first: [.burningBush], second: [.highbushBlueberry],
            view: .init(
                instruction: "Photograph a twig with its leaves attached",
                rationale: "Burning bush has corky wings and paired leaves; blueberry leaves alternate along smooth, speckled twigs.",
                symbol: "camera.macro"
            )
        ),
        Rule(
            first: [.orientalBittersweet], second: [.virginiaCreeper, .poisonIvy, .grape, .greenbrier],
            view: .init(
                instruction: "Photograph one whole leaf and the vine it grows on",
                rationale: "Bittersweet has simple round leaves and twines without tendrils; creeper has five leaflets, poison ivy three.",
                symbol: "leaf"
            )
        ),
        Rule(
            first: [.slfEggMass], second: [.spongyMothEggMass],
            view: .init(
                instruction: "Photograph the egg mass in raking light",
                rationale: "Lanternfly masses look like cracked gray mud or rows of seeds; spongy moth masses are fuzzy and tan.",
                symbol: "flashlight.on.fill"
            )
        ),
        Rule(
            first: [.knotweed], second: [.virginiaCreeper, .poisonIvy, .grape, .greenbrier, .whiteAsh],
            view: .init(
                instruction: "Photograph the stem where a leaf joins it",
                rationale: "Knotweed stems are hollow and jointed like bamboo, with a papery sheath at each node.",
                symbol: "camera.macro"
            )
        ),
    ]

    static let fallback = NextBestView(
        instruction: "Move closer so leaves, stem, and any fruit fill the frame",
        rationale: "Shoot in open shade rather than backlight, and tap to focus on the plant.",
        symbol: "viewfinder"
    )
}
