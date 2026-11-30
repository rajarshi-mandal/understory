import Foundation

struct Species: RawRepresentable, Hashable, Codable, Sendable, Identifiable {
    let rawValue: String
    var id: String { rawValue }

    init(rawValue: String) {
        self.rawValue = rawValue
    }
}

enum SpeciesGroup: String, Sendable {
    case target
    case lookalike
    case invasiveOther = "invasive_other"
    case nativeBackground = "native_background"

    var isProtected: Bool {
        self == .lookalike || self == .nativeBackground
    }
}

struct SpeciesProfile: Sendable {
    let commonName: String
    let scientificName: String
    let group: SpeciesGroup
    var isInsect = false
}

extension Species {
    static let orientalBittersweet = Species(rawValue: "oriental_bittersweet")
    static let knotweed = Species(rawValue: "knotweed")
    static let burningBush = Species(rawValue: "burning_bush")
    static let treeOfHeaven = Species(rawValue: "tree_of_heaven")
    static let slfEggMass = Species(rawValue: "slf_egg_mass")
    static let slfNymph = Species(rawValue: "slf_nymph")
    static let slfAdult = Species(rawValue: "slf_adult")

    static let americanBittersweet = Species(rawValue: "american_bittersweet")
    static let staghornSumac = Species(rawValue: "staghorn_sumac")
    static let smoothSumac = Species(rawValue: "smooth_sumac")
    static let blackWalnut = Species(rawValue: "black_walnut")
    static let whiteAsh = Species(rawValue: "white_ash")
    static let highbushBlueberry = Species(rawValue: "highbush_blueberry")
    static let virginiaCreeper = Species(rawValue: "virginia_creeper")
    static let poisonIvy = Species(rawValue: "poison_ivy")
    static let grape = Species(rawValue: "grape")
    static let greenbrier = Species(rawValue: "greenbrier")
    static let spongyMothEggMass = Species(rawValue: "spongy_moth_egg_mass")

    static let otherInvasive = Species(rawValue: "other_invasive")
    static let otherNative = Species(rawValue: "other_native")

    static let targets: [Species] = [
        .orientalBittersweet, .knotweed, .burningBush, .treeOfHeaven, .slfEggMass, .slfNymph, .slfAdult,
    ]

    var profile: SpeciesProfile {
        Self.catalog[self] ?? SpeciesProfile(
            commonName: rawValue.replacingOccurrences(of: "_", with: " ").capitalized,
            scientificName: "",
            group: .nativeBackground
        )
    }

    var commonName: String { profile.commonName }
    var scientificName: String { profile.scientificName }
    var group: SpeciesGroup { profile.group }
    var isProtected: Bool { group.isProtected }
    var isInsect: Bool { profile.isInsect }
}

private extension Species {
    static let catalog: [Species: SpeciesProfile] = [
        .orientalBittersweet: .init(commonName: "Oriental bittersweet", scientificName: "Celastrus orbiculatus", group: .target),
        .knotweed: .init(commonName: "Knotweed", scientificName: "Reynoutria spp.", group: .target),
        .burningBush: .init(commonName: "Burning bush", scientificName: "Euonymus alatus", group: .target),
        .treeOfHeaven: .init(commonName: "Tree of heaven", scientificName: "Ailanthus altissima", group: .target),
        .slfEggMass: .init(commonName: "Lanternfly egg mass", scientificName: "Lycorma delicatula", group: .target, isInsect: true),
        .slfNymph: .init(commonName: "Lanternfly nymph", scientificName: "Lycorma delicatula", group: .target, isInsect: true),
        .slfAdult: .init(commonName: "Lanternfly adult", scientificName: "Lycorma delicatula", group: .target, isInsect: true),

        .americanBittersweet: .init(commonName: "American bittersweet", scientificName: "Celastrus scandens", group: .lookalike),
        .staghornSumac: .init(commonName: "Staghorn sumac", scientificName: "Rhus typhina", group: .lookalike),
        .smoothSumac: .init(commonName: "Smooth sumac", scientificName: "Rhus glabra", group: .lookalike),
        .blackWalnut: .init(commonName: "Black walnut", scientificName: "Juglans nigra", group: .lookalike),
        .whiteAsh: .init(commonName: "White ash", scientificName: "Fraxinus americana", group: .lookalike),
        .highbushBlueberry: .init(commonName: "Highbush blueberry", scientificName: "Vaccinium corymbosum", group: .lookalike),
        .virginiaCreeper: .init(commonName: "Virginia creeper", scientificName: "Parthenocissus quinquefolia", group: .lookalike),
        .poisonIvy: .init(commonName: "Poison ivy", scientificName: "Toxicodendron radicans", group: .lookalike),
        .grape: .init(commonName: "Wild grape", scientificName: "Vitis spp.", group: .lookalike),
        .greenbrier: .init(commonName: "Greenbrier", scientificName: "Smilax rotundifolia", group: .lookalike),
        .spongyMothEggMass: .init(commonName: "Spongy moth egg mass", scientificName: "Lymantria dispar", group: .lookalike, isInsect: true),

        Species(rawValue: "japanese_barberry"): .init(commonName: "Japanese barberry", scientificName: "Berberis thunbergii", group: .invasiveOther),
        Species(rawValue: "multiflora_rose"): .init(commonName: "Multiflora rose", scientificName: "Rosa multiflora", group: .invasiveOther),
        Species(rawValue: "glossy_buckthorn"): .init(commonName: "Glossy buckthorn", scientificName: "Frangula alnus", group: .invasiveOther),
        Species(rawValue: "common_buckthorn"): .init(commonName: "Common buckthorn", scientificName: "Rhamnus cathartica", group: .invasiveOther),
        Species(rawValue: "morrows_honeysuckle"): .init(commonName: "Morrow’s honeysuckle", scientificName: "Lonicera morrowii", group: .invasiveOther),
        Species(rawValue: "garlic_mustard"): .init(commonName: "Garlic mustard", scientificName: "Alliaria petiolata", group: .invasiveOther),
        Species(rawValue: "black_swallowwort"): .init(commonName: "Black swallow-wort", scientificName: "Vincetoxicum nigrum", group: .invasiveOther),
        Species(rawValue: "porcelain_berry"): .init(commonName: "Porcelain berry", scientificName: "Ampelopsis glandulosa", group: .invasiveOther),
        Species(rawValue: "norway_maple"): .init(commonName: "Norway maple", scientificName: "Acer platanoides", group: .invasiveOther),

        Species(rawValue: "red_maple"): .init(commonName: "Red maple", scientificName: "Acer rubrum", group: .nativeBackground),
        Species(rawValue: "sugar_maple"): .init(commonName: "Sugar maple", scientificName: "Acer saccharum", group: .nativeBackground),
        Species(rawValue: "northern_red_oak"): .init(commonName: "Northern red oak", scientificName: "Quercus rubra", group: .nativeBackground),
        Species(rawValue: "white_oak"): .init(commonName: "White oak", scientificName: "Quercus alba", group: .nativeBackground),
        Species(rawValue: "eastern_white_pine"): .init(commonName: "Eastern white pine", scientificName: "Pinus strobus", group: .nativeBackground),
        Species(rawValue: "black_cherry"): .init(commonName: "Black cherry", scientificName: "Prunus serotina", group: .nativeBackground),
        Species(rawValue: "sassafras"): .init(commonName: "Sassafras", scientificName: "Sassafras albidum", group: .nativeBackground),
        Species(rawValue: "witch_hazel"): .init(commonName: "Witch hazel", scientificName: "Hamamelis virginiana", group: .nativeBackground),
        Species(rawValue: "gray_birch"): .init(commonName: "Gray birch", scientificName: "Betula populifolia", group: .nativeBackground),
        Species(rawValue: "american_beech"): .init(commonName: "American beech", scientificName: "Fagus grandifolia", group: .nativeBackground),
        Species(rawValue: "eastern_hemlock"): .init(commonName: "Eastern hemlock", scientificName: "Tsuga canadensis", group: .nativeBackground),
        Species(rawValue: "cinnamon_fern"): .init(commonName: "Cinnamon fern", scientificName: "Osmundastrum cinnamomeum", group: .nativeBackground),
        Species(rawValue: "goldenrod"): .init(commonName: "Goldenrod", scientificName: "Solidago spp.", group: .nativeBackground),
        Species(rawValue: "silky_dogwood"): .init(commonName: "Silky dogwood", scientificName: "Cornus amomum", group: .nativeBackground),
        Species(rawValue: "arrowwood"): .init(commonName: "Arrowwood", scientificName: "Viburnum dentatum", group: .nativeBackground),
        Species(rawValue: "spicebush"): .init(commonName: "Spicebush", scientificName: "Lindera benzoin", group: .nativeBackground),

        .otherInvasive: .init(commonName: "Other invasive plant", scientificName: "", group: .invasiveOther),
        .otherNative: .init(commonName: "Other native plant", scientificName: "", group: .nativeBackground),
    ]
}
