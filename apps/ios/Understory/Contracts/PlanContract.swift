import Foundation

struct PlanRequest: Codable, Hashable, Sendable {
    struct Volunteer: Codable, Hashable, Sendable, Identifiable {
        var id: String
        var name: String
        var skills: [VolunteerSkill]
        var startNode: String?

        enum CodingKeys: String, CodingKey {
            case id, name, skills
            case startNode = "start_node"
        }
    }

    var propertyIDs: [String]
    var date: String
    var volunteers: [Volunteer]
    var minutesAvailable: Int
    var objective: String

    enum CodingKeys: String, CodingKey {
        case propertyIDs = "property_ids"
        case date, volunteers
        case minutesAvailable = "minutes_available"
        case objective
    }
}

struct PlanResponse: Codable, Hashable, Sendable {
    struct Stop: Codable, Hashable, Sendable {
        var patchID: String
        var patchIDs: [String]? = nil
        var arriveMinute: Int
        var workMinutes: Int
        var valueM2: Double?
        var effortPersonMinutes: Double?
        var workers: Int?

        enum CodingKeys: String, CodingKey {
            case patchID = "patch_id"
            case patchIDs = "patch_ids"
            case arriveMinute = "arrive_min"
            case workMinutes = "work_min"
            case valueM2 = "value_m2"
            case effortPersonMinutes = "effort_person_min"
            case workers
        }

        var allPatchIDs: [String] { patchIDs ?? [patchID] }
    }

    struct Member: Codable, Hashable, Sendable {
        var volunteerID: String
        var name: String

        enum CodingKeys: String, CodingKey {
            case volunteerID = "volunteer_id"
            case name
        }
    }

    struct Route: Codable, Hashable, Sendable {
        var groupID: String
        var groupName: String
        var members: [Member]
        var stops: [Stop]
        var path: GeoJSONGeometry
        var returnMinute: Double?

        enum CodingKeys: String, CodingKey {
            case groupID = "group_id"
            case groupName = "group_name"
            case members, stops, path
            case returnMinute = "return_min"
            case volunteerID = "volunteer_id"
            case volunteerName = "volunteer_name"
        }

        init(groupID: String, groupName: String, members: [Member], stops: [Stop], path: GeoJSONGeometry,
             returnMinute: Double? = nil) {
            self.groupID = groupID
            self.groupName = groupName
            self.members = members
            self.stops = stops
            self.path = path
            self.returnMinute = returnMinute
        }

        init(from decoder: any Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            stops = try c.decode([Stop].self, forKey: .stops)
            path = try c.decode(GeoJSONGeometry.self, forKey: .path)
            returnMinute = try c.decodeIfPresent(Double.self, forKey: .returnMinute)
            if let groupID = try c.decodeIfPresent(String.self, forKey: .groupID) {
                self.groupID = groupID
                groupName = try c.decodeIfPresent(String.self, forKey: .groupName) ?? groupID
                members = try c.decode([Member].self, forKey: .members)
            } else {
                let volunteerID = try c.decode(String.self, forKey: .volunteerID)
                let name = try c.decodeIfPresent(String.self, forKey: .volunteerName) ?? volunteerID
                groupID = volunteerID
                groupName = name
                members = [Member(volunteerID: volunteerID, name: name)]
            }
        }

        func encode(to encoder: any Encoder) throws {
            var c = encoder.container(keyedBy: CodingKeys.self)
            try c.encode(groupID, forKey: .groupID)
            try c.encode(groupName, forKey: .groupName)
            try c.encode(members, forKey: .members)
            try c.encode(stops, forKey: .stops)
            try c.encode(path, forKey: .path)
            try c.encodeIfPresent(returnMinute, forKey: .returnMinute)
        }

        func includes(_ volunteerID: String) -> Bool {
            members.contains { $0.volunteerID == volunteerID }
        }
    }

    struct Day: Codable, Hashable, Sendable {
        struct Site: Codable, Hashable, Sendable {
            var nodeID: String
            var people: Int
            var lastReturnMinute: Double
            var loadingMinutes: Double
            var endMinute: Double

            enum CodingKeys: String, CodingKey {
                case nodeID = "node_id"
                case people
                case lastReturnMinute = "last_return_min"
                case loadingMinutes = "loading_min"
                case endMinute = "end_min"
            }
        }

        var endMinute: Double
        var people: Int
        var groups: Int
        var sites: [Site]

        enum CodingKeys: String, CodingKey {
            case endMinute = "end_min"
            case people, groups, sites
        }
    }

    struct Baselines: Codable, Hashable, Sendable {
        var largestFirst: Double
        var nearestFirst: Double
        var random: Double

        enum CodingKeys: String, CodingKey {
            case largestFirst = "largest_first"
            case nearestFirst = "nearest_first"
            case random
        }
    }

    struct BaselineDetail: Codable, Hashable, Sendable {
        var selectedPatchIDs: [String]?
        var advantageM2: Double?
        var advantageCI90: [Double]?
        var pPlanBetter: Double?

        enum CodingKeys: String, CodingKey {
            case selectedPatchIDs = "selected_patch_ids"
            case advantageM2 = "advantage_m2"
            case advantageCI90 = "advantage_ci90"
            case pPlanBetter = "p_plan_better"
        }
    }

    struct Evaluation: Codable, Hashable, Sendable {
        var method: String?
        var simulations: Int?

        enum CodingKeys: String, CodingKey {
            case method
            case simulations = "n_sims"
        }
    }

    struct Metrics: Codable, Hashable, Sendable {
        var preventedM2Over5Years: Double
        var ci90: [Double]
        var baselines: Baselines
        var baselineDetails: [String: BaselineDetail]?
        var evaluation: Evaluation?

        enum CodingKeys: String, CodingKey {
            case preventedM2Over5Years = "prevented_m2_5yr"
            case ci90, baselines, evaluation
            case baselineDetails = "baseline_details"
        }
    }

    struct CandidateTask: Codable, Hashable, Sendable {
        var patchID: String
        var removalMethod: RemovalMethod?
        var requiredSkill: VolunteerSkill?

        enum CodingKeys: String, CodingKey {
            case patchID = "patch_id"
            case removalMethod = "removal_method"
            case requiredSkill = "required_skill"
        }

        init(patchID: String, removalMethod: RemovalMethod?, requiredSkill: VolunteerSkill?) {
            self.patchID = patchID
            self.removalMethod = removalMethod
            self.requiredSkill = requiredSkill
        }

        init(from decoder: any Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            patchID = try c.decode(String.self, forKey: .patchID)
            removalMethod = try? c.decodeIfPresent(RemovalMethod.self, forKey: .removalMethod)
            requiredSkill = try? c.decodeIfPresent(VolunteerSkill.self, forKey: .requiredSkill)
        }
    }

    var selectedPatchIDs: [String]
    var routes: [Route]
    var day: Day?
    var metrics: Metrics
    var tasks: [CandidateTask]?
    var warnings: [String]?

    enum CodingKeys: String, CodingKey {
        case selectedPatchIDs = "selected_patch_ids"
        case routes, day, metrics, tasks, warnings
    }

    func route(of volunteerID: String) -> Route? {
        routes.first { $0.includes(volunteerID) }
    }

    func task(for patchID: String) -> CandidateTask? {
        tasks?.first { $0.patchID == patchID }
    }
}

enum RemovalMethod: String, Codable, Sendable, CaseIterable {
    case cut, pull, treat
}
