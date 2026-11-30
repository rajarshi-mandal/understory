import Foundation
import UnderstorySim

struct SkipForecast: Sendable {
    struct Outcome: Sendable {
        let expectedM2: Double
        let ci90M2: ClosedRange<Double>
        let pInvaded: [Float]
    }

    let horizonYears: Int
    let skip: Outcome
    let remove: Outcome
    let resproutProbability: Double?
    let habitatSource: String
    let window: Grid
    let habitat: [Float]
    let patchCells: [UInt32]
    let simulations: Int
    let elapsed: Duration
    let habitatLoad: Duration

    var preventedM2: Double {
        skip.expectedM2 - remove.expectedM2
    }

    var regrowsAfterRemoval: Bool {
        (resproutProbability ?? 0) >= 0.95
    }
}

struct SkipForecastRequest: Hashable, Sendable {
    let patchID: String
    let propertyID: String?
    let species: Species
    let status: PatchStatus
    let anchor: GeoCoordinate
    let geometry: GeoJSONGeometry
    let areaM2: Double?
}

extension Patch {
    var skipForecastRequest: SkipForecastRequest {
        SkipForecastRequest(patchID: id, propertyID: propertyID, species: species, status: status,
                            anchor: coordinate, geometry: geometry, areaM2: areaM2)
    }
}

actor PatchForecaster {
    struct Configuration: Sendable {
        var horizonYears = 5
        var simulations = 50
        var windowRadiusM = 200.0
        var seed: UInt64 = 2026
    }

    enum Unavailable: LocalizedError, Equatable {
        case noSpreadModel
        case noHabitat
        case cleared

        var errorDescription: String? {
            switch self {
            case .noSpreadModel: "The spread model covers the four invasive plants, not this species."
            case .noHabitat: "No habitat map for this spot on this phone yet."
            case .cleared: "This patch is cleared, so there is nothing left to spread."
            }
        }
    }

    let configuration: Configuration
    private let resources: Bundle
    private var catalog: SpeciesCatalog?
    private var habitats: [String: HabitatBundle] = [:]
    private var results: [SkipForecastRequest: SkipForecast] = [:]

    init(resources: Bundle = .main, configuration: Configuration = Configuration()) {
        self.resources = resources
        self.configuration = configuration
    }

    nonisolated static let modelledSpecies: Set<Species> =
        Set(((try? SpeciesCatalog.bundled())?.speciesKeys ?? []).map(Species.init(rawValue:)))

    nonisolated static let resproutProbability: [Species: Double] = {
        guard let json = try? SpeciesCatalog.bundled().json,
              let root = try? JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any]
        else { return [:] }
        let species = root["species"] as? [String: Any] ?? root
        var probabilities: [Species: Double] = [:]
        for (key, parameters) in species {
            guard let demography = (parameters as? [String: Any])?["demography"] as? [String: Any],
                  let resprout = demography["resprout_probability"] as? [String: Any],
                  let value = resprout["value"] as? Double
            else { continue }
            probabilities[Species(rawValue: key)] = value
        }
        return probabilities
    }()

    nonisolated static func dataDirectory(in bundle: Bundle = .main) -> URL? {
        bundle.url(forResource: "Habitat", withExtension: nil)
    }

    nonisolated static func hasHabitat(for propertyID: String, in bundle: Bundle = .main) -> Bool {
        guard let directory = dataDirectory(in: bundle) else { return false }
        return FileManager.default.fileExists(atPath: directory.appending(path: "habitat/\(propertyID).npz").path(percentEncoded: false))
    }

    func forecast(_ request: SkipForecastRequest) throws -> SkipForecast {
        if let result = results[request] { return result }
        guard request.status != .cleared else { throw Unavailable.cleared }
        let start = ContinuousClock.now

        let catalog = try loadedCatalog()
        let species = request.species.rawValue
        guard catalog.speciesKeys.contains(species) else { throw Unavailable.noSpreadModel }
        let loadStart = ContinuousClock.now
        guard let propertyID = request.propertyID, let bundle = try loadedHabitat(propertyID, catalog: catalog),
              let suitability = bundle.habitat[species]
        else { throw Unavailable.noHabitat }
        let habitatLoad = ContinuousClock.now - loadStart

        let center = MassachusettsMainland.project(longitude: request.anchor.longitude, latitude: request.anchor.latitude)
        guard let window = Window(around: center, in: bundle.grid, radiusM: configuration.windowRadiusM) else {
            throw Unavailable.noHabitat
        }
        let habitat = window.crop(suitability)
        let water = bundle.water.map(window.crop)
        let patches = try InitialPatch.fromGeoJSON(Self.featureCollection(request, fitting: window.grid),
                                                   grid: window.grid, catalog: catalog)
        guard let patch = patches.first else { throw Unavailable.cleared }

        var options = LocalModel.Options()
        options.horizonYears = configuration.horizonYears
        options.simulations = configuration.simulations
        options.seed = configuration.seed
        options.attribution = false
        let left = try LocalModel.forecast(grid: window.grid, habitat: [species: habitat], water: water,
                                           patches: [patch], catalog: catalog, options: options)
        options.removedPatchIDs = [patch.id]
        let removed = try LocalModel.forecast(grid: window.grid, habitat: [species: habitat], water: water,
                                              patches: [patch], catalog: catalog, options: options)
        guard let skipYear = left.layers.last?.allSpecies, let removeYear = removed.layers.last?.allSpecies else {
            throw SimulationError.invalidInput("the forecast returned no years")
        }

        let result = SkipForecast(
            horizonYears: configuration.horizonYears,
            skip: SkipForecast.Outcome(expectedM2: skipYear.expectedInvadedM2, ci90M2: skipYear.ci90M2, pInvaded: skipYear.pInvaded),
            remove: SkipForecast.Outcome(expectedM2: removeYear.expectedInvadedM2, ci90M2: removeYear.ci90M2, pInvaded: removeYear.pInvaded),
            resproutProbability: Self.resproutProbability[request.species],
            habitatSource: (bundle.speciesSources[species] ?? bundle.source).rawValue,
            window: window.grid,
            habitat: habitat,
            patchCells: patch.cells,
            simulations: left.simulations,
            elapsed: .now - start,
            habitatLoad: habitatLoad
        )
        results[request] = result
        return result
    }

    private func loadedCatalog() throws -> SpeciesCatalog {
        if let catalog { return catalog }
        let loaded = try SpeciesCatalog.bundled()
        catalog = loaded
        return loaded
    }

    private func loadedHabitat(_ propertyID: String, catalog: SpeciesCatalog) throws -> HabitatBundle? {
        if let bundle = habitats[propertyID] { return bundle }
        guard Self.hasHabitat(for: propertyID, in: resources), let directory = Self.dataDirectory(in: resources) else { return nil }
        let learned = FileManager.default.fileExists(atPath: directory.appending(path: "habitat_sdm/model_card.json").path(percentEncoded: false))
        let bundle = try HabitatBundle(property: propertyID, dataDirectory: directory, source: learned ? .best : nil, catalog: catalog)
        habitats[propertyID] = bundle
        return bundle
    }

    private static func featureCollection(_ request: SkipForecastRequest, fitting grid: Grid) throws -> String {
        var geometry = request.geometry
        var area = request.areaM2
        if case .point = geometry {} else {
            let inside = geometry.allCoordinates.allSatisfy { grid.cellIndex(longitude: $0.longitude, latitude: $0.latitude) != nil }
            if !inside {
                area = area ?? geometry.polygons.first.map { PlanarPolygon(ring: $0.outerRing).area }
                geometry = .point(request.anchor)
            }
        }
        let collection = FeatureCollection(features: [
            .init(properties: .init(id: request.patchID, species: request.species.rawValue, areaM2: area), geometry: geometry),
        ])
        return String(decoding: try JSONEncoder().encode(collection), as: UTF8.self)
    }
}

private struct Window {
    let grid: Grid
    private let source: Grid
    private let firstColumn: Int
    private let firstRow: Int

    init?(around point: (x: Double, y: Double), in source: Grid, radiusM: Double) {
        let column = Int(((point.x - source.originX) / source.cellMeters).rounded(.down))
        let row = Int(((source.originY - point.y) / source.cellMeters).rounded(.down))
        guard (0..<source.width).contains(column), (0..<source.height).contains(row) else { return nil }
        let reach = Int((radiusM / source.cellMeters).rounded(.up))
        let columns = max(0, column - reach)..<min(source.width, column + reach + 1)
        let rows = max(0, row - reach)..<min(source.height, row + reach + 1)
        self.source = source
        firstColumn = columns.lowerBound
        firstRow = rows.lowerBound
        grid = Grid(originX: source.originX + Double(columns.lowerBound) * source.cellMeters,
                    originY: source.originY - Double(rows.lowerBound) * source.cellMeters,
                    cellMeters: source.cellMeters, width: columns.count, height: rows.count)
    }

    func crop(_ values: [Float]) -> [Float] {
        var out: [Float] = []
        out.reserveCapacity(grid.cellCount)
        for row in firstRow..<(firstRow + grid.height) {
            let start = row * source.width + firstColumn
            out.append(contentsOf: values[start..<(start + grid.width)])
        }
        return out
    }
}

private struct FeatureCollection: Encodable {
    struct Feature: Encodable {
        struct Properties: Encodable {
            let id: String
            let species: String
            let areaM2: Double?

            enum CodingKeys: String, CodingKey {
                case id, species
                case areaM2 = "area_m2"
            }
        }

        var type = "Feature"
        let properties: Properties
        let geometry: GeoJSONGeometry
    }

    var type = "FeatureCollection"
    let features: [Feature]
}
