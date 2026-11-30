import Foundation
internal import CUnderstorySim
internal import CxxStdlib

public enum SimulationError: Error, Equatable, LocalizedError {
  case invalidInput(String)

  public var errorDescription: String? {
    switch self {
    case .invalidInput(let message): "Invalid simulation input: \(message)"
    }
  }
}

public struct Grid: Sendable, Hashable, Codable {
  public var originX: Double
  public var originY: Double
  public var cellMeters: Double
  public var width: Int
  public var height: Int

  public init(originX: Double = 0, originY: Double = 0, cellMeters: Double = 2, width: Int, height: Int) {
    self.originX = originX
    self.originY = originY
    self.cellMeters = cellMeters
    self.width = width
    self.height = height
  }

  public var cellCount: Int { width * height }

  public func cellIndex(x: Double, y: Double) -> Int? {
    let column = Int(((x - originX) / cellMeters).rounded(.down))
    let row = Int(((originY - y) / cellMeters).rounded(.down))
    guard (0..<width).contains(column), (0..<height).contains(row) else { return nil }
    return row * width + column
  }
}

public enum MassachusettsMainland {
  public static func project(longitude: Double, latitude: Double) -> (x: Double, y: Double) {
    let p = understory_bridge.lonlat_to_epsg26986(longitude, latitude)
    return (p.first, p.second)
  }

  public static func unproject(x: Double, y: Double) -> (longitude: Double, latitude: Double) {
    let p = understory_bridge.epsg26986_to_lonlat(x, y)
    return (p.first, p.second)
  }
}

extension Grid {
  public func cellIndex(longitude: Double, latitude: Double) -> Int? {
    let p = MassachusettsMainland.project(longitude: longitude, latitude: latitude)
    return cellIndex(x: p.x, y: p.y)
  }
}

public enum HabitatSource: String, Sendable, Codable {
  case best
  case sdm
  case rules
}

public struct HabitatBundle: Sendable {
  public let propertyID: String
  public let source: HabitatSource
  public let speciesSources: [String: HabitatSource]
  public let grid: Grid
  public let bands: [String: [Float]]
  public let habitat: [String: [Float]]
  public let water: [Float]?

  public init(sidecarJSON: String, npz: Data, riparianScaleMeters: Double = 15) throws {
    let result = npz.withUnsafeBytes { buffer in
      understory_bridge.read_habitat_bundle_bytes(
        std.string(sidecarJSON), buffer.bindMemory(to: UInt8.self).baseAddress, buffer.count, riparianScaleMeters)
    }
    try self.init(result)
  }

  public init(contentsOf url: URL, riparianScaleMeters: Double = 15) throws {
    try self.init(understory_bridge.read_habitat_bundle_path(std.string(url.path), riparianScaleMeters))
  }

  public init(property propertyID: String, dataDirectory: URL, source: HabitatSource? = nil,
              catalog: SpeciesCatalog, riparianScaleMeters: Double = 15) throws {
    try self.init(understory_bridge.read_property(
      std.string(dataDirectory.path), std.string(propertyID), std.string(source?.rawValue ?? ""),
      std.string(catalog.json), riparianScaleMeters))
  }

  private init(_ result: understory_bridge.BundleResult) throws {
    guard result.ok else { throw SimulationError.invalidInput(String(result.error)) }
    grid = Grid(originX: result.origin_x, originY: result.origin_y, cellMeters: result.cell_m,
                width: Int(result.width), height: Int(result.height))
    propertyID = String(result.property_id)
    source = HabitatSource(rawValue: String(result.source)) ?? .rules
    let n = grid.cellCount
    func layers(_ names: [String], _ values: [Float]) -> [String: [Float]] {
      Dictionary(uniqueKeysWithValues: names.enumerated().map { i, name in (name, Array(values[(i * n)..<((i + 1) * n)])) })
    }
    bands = layers(result.band_names.map { String($0) }, Array(result.bands))
    let species = result.habitat_species.map { String($0) }
    habitat = layers(species, Array(result.habitat))
    speciesSources = Dictionary(uniqueKeysWithValues: zip(species, result.habitat_sources.map {
      HabitatSource(rawValue: String($0)) ?? .rules
    }))
    water = result.water.isEmpty ? nil : Array(result.water)
  }
}

extension InitialPatch {
  public static func fromGeoJSON(
    _ geojson: String, grid: Grid, catalog: SpeciesCatalog, propertyID: String? = nil, defaultPointAreaM2: Double = 25
  ) throws -> [InitialPatch] {
    let result = understory_bridge.patches_from_geojson(
      std.string(geojson), grid.originX, grid.originY, grid.cellMeters, Int32(grid.width), Int32(grid.height),
      std.string(catalog.json), std.string(propertyID ?? ""), defaultPointAreaM2)
    guard result.ok else { throw SimulationError.invalidInput(String(result.error)) }
    let ids = result.ids.map { String($0) }
    let species = result.species.map { String($0) }
    let adults = Array(result.adults_per_cell)
    let offsets = Array(result.offsets).map(Int.init)
    let cells = Array(result.cells)
    return ids.indices.map { i in
      InitialPatch(id: ids[i], species: species[i], cells: Array(cells[offsets[i]..<offsets[i + 1]]),
                   adultsPerCell: adults[i])
    }
  }
}

public struct SpeciesCatalog: Sendable {
  public let json: String
  public let speciesKeys: [String]

  public init(json: String) throws {
    let error = String(understory_bridge.validate_species_params(std.string(json)))
    guard error.isEmpty else { throw SimulationError.invalidInput(error) }
    self.json = json
    self.speciesKeys = understory_bridge.species_keys(std.string(json)).map { String($0) }
  }

  public static func bundled() throws -> SpeciesCatalog {
    try SpeciesCatalog(json: String(understory_bridge.default_species_params()))
  }
}

public enum RemovalMethod: String, Sendable, Codable, CaseIterable {
  case cut
  case pull
  case treat
}

public struct InitialPatch: Sendable, Hashable {
  public var id: String
  public var species: String
  public var cells: [UInt32]
  public var adultsPerCell: UInt32

  public init(id: String, species: String, cells: [UInt32], adultsPerCell: UInt32 = 1) {
    self.id = id
    self.species = species
    self.cells = cells
    self.adultsPerCell = adultsPerCell
  }
}

public struct InvasionSummary: Sendable {
  public let pInvaded: [Float]
  public let expectedInvadedM2: Double
  public let standardErrorM2: Double
  public let ci90M2: ClosedRange<Double>
}

public struct LocalForecast: Sendable {
  public struct Layer: Sendable {
    public let year: Int
    public let allSpecies: InvasionSummary
    public let bySpecies: [String: InvasionSummary]
  }

  public let grid: Grid
  public let simulations: Int
  public let species: [String]
  public let layers: [Layer]
  public let patchPreventedM2: [String: [Double]]
  public let patchPreventedStandardErrorM2: [String: [Double]]
  public let patchRemovalMethods: [String: RemovalMethod]
}

public enum LocalModel {
  public struct Options: Sendable {
    public var horizonYears = 5
    public var simulations = 200
    public var seed: UInt64 = 0
    public var threads = 0
    public var removedPatchIDs: [String] = []
    public var removalMethods: [String: RemovalMethod] = [:]
    public var attribution = true
    public var parameterDraws = 0

    public init() {}
  }

  public static func forecast(
    grid: Grid,
    habitat: [String: [Float]],
    water: [Float]? = nil,
    patches: [InitialPatch],
    catalog: SpeciesCatalog,
    options: Options = Options()
  ) throws -> LocalForecast {
    var request = understory_bridge.LocalRequest()
    request.origin_x = grid.originX
    request.origin_y = grid.originY
    request.cell_m = grid.cellMeters
    request.width = Int32(grid.width)
    request.height = Int32(grid.height)
    request.horizon_years = Int32(options.horizonYears)
    request.n_sims = Int32(options.simulations)
    request.seed = options.seed
    request.n_threads = Int32(options.threads)
    request.attribution = options.attribution
    request.parameter_draws = Int32(options.parameterDraws)
    request.species_params_json = std.string(catalog.json)
    for (species, values) in habitat.sorted(by: { $0.key < $1.key }) {
      values.withUnsafeBufferPointer { request.add_habitat(std.string(species), $0.baseAddress, $0.count) }
    }
    water?.withUnsafeBufferPointer { request.set_water($0.baseAddress, $0.count) }
    for patch in patches {
      patch.cells.withUnsafeBufferPointer {
        request.add_patch(std.string(patch.id), std.string(patch.species), $0.baseAddress, $0.count, patch.adultsPerCell)
      }
    }
    for id in options.removedPatchIDs { request.remove_patch(std.string(id)) }
    for (id, method) in options.removalMethods.sorted(by: { $0.key < $1.key }) {
      request.set_removal_method(std.string(id), std.string(method.rawValue))
    }

    let result = understory_bridge.run_local(request)
    guard result.ok else { throw SimulationError.invalidInput(String(result.error)) }

    let years = Int(result.years)
    let cells = Int(result.cells)
    let species = result.species.map { String($0) }
    let maps = Array(result.p_invaded)
    let speciesMaps = Array(result.species_p_invaded)
    func summary(_ maps: [Float], _ e: [Double], _ se: [Double], _ lo: [Double], _ hi: [Double], _ i: Int) -> InvasionSummary {
      InvasionSummary(pInvaded: Array(maps[(i * cells)..<((i + 1) * cells)]), expectedInvadedM2: e[i],
                      standardErrorM2: se[i], ci90M2: lo[i]...hi[i])
    }
    let (e, se, lo, hi) = (Array(result.expected_m2), Array(result.se_m2), Array(result.ci90_lo_m2), Array(result.ci90_hi_m2))
    let (se_, sse, slo, shi) = (Array(result.species_expected_m2), Array(result.species_se_m2),
                                Array(result.species_ci90_lo_m2), Array(result.species_ci90_hi_m2))
    let layers = (0..<years).map { y in
      LocalForecast.Layer(
        year: y + 1,
        allSpecies: summary(maps, e, se, lo, hi, y),
        bySpecies: Dictionary(uniqueKeysWithValues: species.enumerated().map { s, key in
          (key, summary(speciesMaps, se_, sse, slo, shi, s * years + y))
        }))
    }

    let ids = result.patch_ids.map { String($0) }
    let prevented = Array(result.patch_prevented_m2)
    let preventedSE = Array(result.patch_prevented_se_m2)
    func byPatch(_ values: [Double]) -> [String: [Double]] {
      Dictionary(uniqueKeysWithValues: ids.enumerated().map { i, id in (id, Array(values[(i * years)..<((i + 1) * years)])) })
    }
    let methods = Dictionary(uniqueKeysWithValues: zip(result.method_patch_ids.map { String($0) },
                                                       result.method_names.map { RemovalMethod(rawValue: String($0)) ?? .cut }))
    return LocalForecast(grid: grid, simulations: Int(result.n_sims), species: species, layers: layers,
                         patchPreventedM2: byPatch(prevented), patchPreventedStandardErrorM2: byPatch(preventedSE),
                         patchRemovalMethods: methods)
  }
}

public struct RegionalForecast: Sendable {
  public let towns: Int
  public let horizonYears: Int
  public let pInfestedByYear: [[Double]]
  public let nextYearMean: [Double]
  public let nextYearCI90: [ClosedRange<Double>]
  public let infestedTownsMean: [Double]
  public let infestedTownsCI90: [ClosedRange<Double>]
}

public enum RegionalModel {
  public enum Link: Int32, Sendable {
    case logit = 0
    case cloglog = 1
    case additive = 2
  }

  public struct Feature: Sendable {
    public enum Aggregate: Int32, Sendable { case sum = 0, min = 1 }
    public enum Transform: Int32, Sendable { case identity = 0, log1p = 1, log = 2 }

    public var matrix: [[Double]]
    public var aggregate: Aggregate
    public var transform: Transform
    public var center: Double
    public var scale: Double
    public var emptyValue: Double

    public init(matrix: [[Double]], aggregate: Aggregate = .sum, transform: Transform = .identity,
                center: Double = 0, scale: Double = 1, emptyValue: Double = 0) {
      self.matrix = matrix
      self.aggregate = aggregate
      self.transform = transform
      self.center = center
      self.scale = scale
      self.emptyValue = emptyValue
    }
  }

  public struct Draw: Sendable {
    public var baseline: [Double]
    public var coefficients: [Double]
    public var yearEffects: [Double]

    public init(baseline: [Double], coefficients: [Double] = [], yearEffects: [Double] = []) {
      self.baseline = baseline
      self.coefficients = coefficients
      self.yearEffects = yearEffects
    }
  }

  public struct Options: Sendable {
    public var horizonYears = 5
    public var simulations = 4000
    public var seed: UInt64 = 0
    public var threads = 0
    public var link = Link.logit

    public init() {}
  }

  public static func forecast(features: [Feature], draws: [Draw], infested: [Bool], options: Options = Options()) throws
    -> RegionalForecast
  {
    let n = infested.count
    var request = understory_bridge.RegionalRequest()
    request.n_towns = Int32(n)
    request.link = options.link.rawValue
    request.horizon_years = Int32(options.horizonYears)
    request.n_sims = Int32(options.simulations)
    request.seed = options.seed
    request.n_threads = Int32(options.threads)
    infested.map { $0 ? UInt8(1) : 0 }.withUnsafeBufferPointer { request.set_infested($0.baseAddress, $0.count) }
    for f in features {
      f.matrix.flatMap { $0 }.withUnsafeBufferPointer {
        request.add_feature($0.baseAddress, $0.count, f.aggregate.rawValue, f.transform.rawValue, f.center, f.scale,
                            f.emptyValue)
      }
    }
    for draw in draws {
      draw.baseline.withUnsafeBufferPointer { b in
        draw.coefficients.withUnsafeBufferPointer { c in
          draw.yearEffects.withUnsafeBufferPointer { y in
            request.add_draw(b.baseAddress, b.count, c.baseAddress, c.count, y.baseAddress, y.count)
          }
        }
      }
    }

    let result = understory_bridge.run_regional(request)
    guard result.ok else { throw SimulationError.invalidInput(String(result.error)) }
    let p = Array(result.p_infested_by_year)
    let years = options.horizonYears
    let (lo, hi) = (Array(result.next_year_lo), Array(result.next_year_hi))
    let (tlo, thi) = (Array(result.infested_towns_lo), Array(result.infested_towns_hi))
    return RegionalForecast(
      towns: n, horizonYears: years,
      pInfestedByYear: (0..<years).map { Array(p[($0 * n)..<(($0 + 1) * n)]) },
      nextYearMean: Array(result.next_year_mean),
      nextYearCI90: (0..<n).map { lo[$0]...hi[$0] },
      infestedTownsMean: Array(result.infested_towns_mean),
      infestedTownsCI90: (0..<years).map { tlo[$0]...thi[$0] })
  }
}

public struct SyntheticScene: Sendable {
  public let grid: Grid
  public let habitat: [String: [Float]]
  public let water: [Float]
  public let patches: [InitialPatch]

  public static func make(
    width: Int = 400, height: Int = 400, cellMeters: Double = 2,
    species: [String] = ["oriental_bittersweet", "burning_bush", "tree_of_heaven", "knotweed"],
    patchesPerSpecies: Int = 3, seed: UInt64 = 0
  ) throws -> SyntheticScene {
    var request = understory_bridge.SceneRequest()
    request.width = Int32(width)
    request.height = Int32(height)
    request.cell_m = cellMeters
    request.patches_per_species = Int32(patchesPerSpecies)
    request.seed = seed
    for key in species { request.add_species(std.string(key)) }
    let result = understory_bridge.synthetic_scene(request)
    guard result.ok else { throw SimulationError.invalidInput(String(result.error)) }

    let grid = Grid(cellMeters: cellMeters, width: width, height: height)
    let n = grid.cellCount
    let layers = Array(result.habitat)
    let keys = result.habitat_species.map { String($0) }
    let habitat = Dictionary(uniqueKeysWithValues: keys.enumerated().map { i, key in
      (key, Array(layers[(i * n)..<((i + 1) * n)]))
    })
    let cells = Array(result.cells)
    let offsets = Array(result.patch_offsets).map(Int.init)
    let ids = result.patch_ids.map { String($0) }
    let patchSpecies = result.patch_species.map { String($0) }
    let adults = Array(result.patch_adults)
    let patches = ids.indices.map { i in
      InitialPatch(id: ids[i], species: patchSpecies[i], cells: Array(cells[offsets[i]..<offsets[i + 1]]),
                   adultsPerCell: adults[i])
    }
    return SyntheticScene(grid: grid, habitat: habitat, water: Array(result.water), patches: patches)
  }
}
