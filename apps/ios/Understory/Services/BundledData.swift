import Foundation

struct BundledData: Sendable {
    struct Manifest: Decodable, Sendable {
        var source: String
        var description: String
        var generatedAt: String

        enum CodingKeys: String, CodingKey {
            case source, description
            case generatedAt = "generated_at"
        }

        var isPlaceholder: Bool { source == "placeholder" }
    }

    struct PropertyAttributes: Decodable, Sendable {
        var id: String
        var name: String
        var town: String
        var areaM2: Double
        var demo: Bool?

        enum CodingKeys: String, CodingKey {
            case id, name, town, demo
            case areaM2 = "area_m2"
        }
    }

    struct TrailAttributes: Decodable, Sendable {
        var id: String?
        var name: String?
        var propertyIDs: [String]?

        enum CodingKeys: String, CodingKey {
            case id, name
            case propertyIDs = "property_ids"
        }
    }

    var manifest: Manifest
    var properties: [ConservationProperty]
    var trails: [Trail]
    var seedPatches: [RemotePatch]
    var samplePlanRequest: PlanRequest
    var samplePlan: PlanResponse

    static func load(from bundle: Bundle = .main) -> BundledData {
        do {
            let properties = try decode(GeoJSONFeatureCollection<PropertyAttributes>.self, "properties.geojson", bundle).features.map {
                ConservationProperty(id: $0.properties.id, name: $0.properties.name, town: $0.properties.town,
                                     areaM2: $0.properties.areaM2, isDemo: $0.properties.demo ?? false, polygons: $0.geometry.polygons)
            }
            let trails = try decode(GeoJSONFeatureCollection<TrailAttributes>.self, "trails.geojson", bundle).features.enumerated().map { index, feature in
                Trail(id: feature.properties.id ?? "trail-\(index)", name: feature.properties.name,
                      propertyIDs: feature.properties.propertyIDs ?? [], lines: feature.geometry.lines)
            }
            return BundledData(
                manifest: try decode(Manifest.self, "manifest.json", bundle),
                properties: properties,
                trails: trails,
                seedPatches: try RemotePatch.features(in: data("patches_seed.geojson", bundle))
                    + RemotePatch.features(in: data("demo_patches.geojson", bundle)),
                samplePlanRequest: try decode(PlanRequest.self, "sample_plan_request.json", bundle),
                samplePlan: try decode(PlanResponse.self, "sample_plan.json", bundle)
            )
        } catch {
            fatalError("Bundled data is malformed: \(error)")
        }
    }

    private static func decode<T: Decodable>(_ type: T.Type, _ file: String, _ bundle: Bundle) throws -> T {
        try ContractCoding.decoder().decode(T.self, from: data(file, bundle))
    }

    private static func data(_ file: String, _ bundle: Bundle) throws -> Data {
        let name = (file as NSString).deletingPathExtension, ext = (file as NSString).pathExtension
        guard let url = bundle.url(forResource: name, withExtension: ext) else {
            throw CocoaError(.fileNoSuchFile, userInfo: [NSFilePathErrorKey: file])
        }
        return try Data(contentsOf: url)
    }
}
