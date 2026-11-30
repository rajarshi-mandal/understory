import SwiftUI

extension Species {
    var color: Color {
        switch self {
        case .orientalBittersweet: Palette.bittersweet
        case .burningBush: Palette.burningBush
        case .knotweed: Palette.knotweed
        case .treeOfHeaven: Palette.treeOfHeaven
        case .slfEggMass, .slfNymph, .slfAdult: Palette.lanternfly
        default:
            switch group {
            case .invasiveOther: Palette.otherInvasive
            case .lookalike, .nativeBackground: Palette.safe
            case .target: Color(hex: 0x9A8F7E)
            }
        }
    }

    var gradient: LinearGradient {
        let colors: [Color] = switch self {
        case .treeOfHeaven: [Palette.treeOfHeaven, Palette.treeOfHeavenDeep]
        case .slfEggMass, .slfNymph, .slfAdult: [Palette.lanternfly, Palette.lanternfly.mix(with: Palette.lanternflyBlack, by: 0.55)]
        default: [color, color.mix(with: .black, by: 0.25)]
        }
        return LinearGradient(colors: colors, startPoint: .topLeading, endPoint: .bottomTrailing)
    }

    var buttonTint: Color {
        color.mix(with: .black, by: 0.3)
    }

    enum MarkShape { case circle, triangle, diamond, square, hexagon }

    var markShape: MarkShape {
        switch self {
        case .knotweed: .triangle
        case .burningBush: .diamond
        case .treeOfHeaven: .square
        case .slfEggMass, .slfNymph, .slfAdult: .hexagon
        default: .circle
        }
    }

    var symbol: String {
        switch self {
        case .treeOfHeaven, .blackWalnut, .whiteAsh: "tree.fill"
        case .slfEggMass, .spongyMothEggMass: "circle.hexagongrid.fill"
        case .slfNymph, .slfAdult: "ladybug.fill"
        default: "leaf.fill"
        }
    }
}

extension Verdict {
    func tint(for species: Species) -> Color {
        switch self {
        case .pull: species.color
        case .dontPull: Palette.safe
        case .inspect: Palette.inspect
        case .otherInvasive: Palette.otherInvasive
        }
    }

    var symbol: String {
        switch self {
        case .pull: "checkmark.seal.fill"
        case .dontPull: "hand.raised.fill"
        case .inspect: "eye.fill"
        case .otherInvasive: "exclamationmark.triangle.fill"
        }
    }
}

extension PatchStatus {
    var color: Color {
        switch self {
        case .active: Color(hex: 0xD9622B)
        case .treated: Palette.inspect
        case .cleared: Palette.safe
        case .monitoring: Color(hex: 0x6B8F9C)
        }
    }

    var symbol: String {
        switch self {
        case .active: "flame.fill"
        case .treated: "drop.fill"
        case .cleared: "checkmark.circle.fill"
        case .monitoring: "binoculars.fill"
        }
    }
}
