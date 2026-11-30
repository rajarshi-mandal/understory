import Foundation

protocol LenientEnum: RawRepresentable, Codable, Hashable, Sendable where RawValue == String {
    static var fallback: Self { get }
}

extension LenientEnum {
    init(from decoder: any Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        self = Self(rawValue: raw) ?? Self.fallback
    }
}

struct Volunteer: Codable, Hashable, Sendable, Identifiable {
    enum Role: String, LenientEnum {
        case steward, lead, coordinator
        static let fallback = Role.steward

        var title: String {
            switch self {
            case .steward: "Steward"
            case .lead: "Lead Steward"
            case .coordinator: "Coordinator"
            }
        }
    }

    var id: String
    var name: String
    var role: Role
    var skills: [VolunteerSkill]
    var color: String?
    var active: Bool

    enum CodingKeys: String, CodingKey {
        case id, name, role, skills, color, active
    }

    init(id: String, name: String, role: Role = .steward, skills: [VolunteerSkill] = [], color: String? = nil, active: Bool = true) {
        self.id = id
        self.name = name
        self.role = role
        self.skills = skills
        self.color = color
        self.active = active
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? id
        role = try c.decodeIfPresent(Role.self, forKey: .role) ?? .steward
        skills = (try c.decodeIfPresent([String].self, forKey: .skills) ?? []).compactMap(VolunteerSkill.init(rawValue:))
        color = try c.decodeIfPresent(String.self, forKey: .color)
        active = try c.decodeIfPresent(Bool.self, forKey: .active) ?? true
    }
}

struct Workday: Codable, Hashable, Sendable, Identifiable {
    enum Status: String, LenientEnum {
        case draft, published, live, done
        static let fallback = Status.published
    }

    var id: String
    var title: String?
    var date: String
    var startTime: String?
    var propertyIDs: [String]
    var leaderID: String?
    var volunteerIDs: [String]
    var minutesAvailable: Int?
    var status: Status
    var plan: PlanResponse?
    var joinCode: String?
    var createdAt: Date?
    var publishedAt: Date?
    var startedAt: Date?
    var endedAt: Date?
    var startsAt: Date?
    var endsAt: Date?
    var tasks: [TaskStatus]?
    var crew: [CrewMember]?
    var assignment: Assignment?
    var patches: [PatchPoint]?
    var isDemo = false

    enum CodingKeys: String, CodingKey {
        case id, title, date, status, plan, tasks, assignment, patches
        case startTime = "start_time"
        case startsAt = "starts_at"
        case endsAt = "ends_at"
        case crew = "volunteers"
        case isDemo = "demo"
        case propertyIDs = "property_ids"
        case leaderID = "leader_id"
        case volunteerIDs = "volunteer_ids"
        case minutesAvailable = "minutes_available"
        case joinCode = "join_code"
        case createdAt = "created_at"
        case publishedAt = "published_at"
        case startedAt = "started_at"
        case endedAt = "ended_at"
    }

    init(id: String, title: String?, date: String, startTime: String?, propertyIDs: [String], leaderID: String?,
         volunteerIDs: [String], minutesAvailable: Int?, status: Status, plan: PlanResponse?, joinCode: String?,
         createdAt: Date? = nil, publishedAt: Date? = nil, startedAt: Date? = nil, endedAt: Date? = nil, tasks: [TaskStatus]? = nil) {
        self.id = id
        self.title = title
        self.date = date
        self.startTime = startTime
        self.propertyIDs = propertyIDs
        self.leaderID = leaderID
        self.volunteerIDs = volunteerIDs
        self.minutesAvailable = minutesAvailable
        self.status = status
        self.plan = plan
        self.joinCode = joinCode
        self.createdAt = createdAt
        self.publishedAt = publishedAt
        self.startedAt = startedAt
        self.endedAt = endedAt
        self.tasks = tasks
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = try c.decodeIfPresent(String.self, forKey: .title)
        date = try c.decodeIfPresent(String.self, forKey: .date) ?? ""
        startTime = try c.decodeIfPresent(String.self, forKey: .startTime)
        propertyIDs = try c.decodeIfPresent([String].self, forKey: .propertyIDs) ?? []
        leaderID = try c.decodeIfPresent(String.self, forKey: .leaderID)
        volunteerIDs = try c.decodeIfPresent([String].self, forKey: .volunteerIDs) ?? []
        minutesAvailable = try c.decodeIfPresent(Int.self, forKey: .minutesAvailable)
        status = try c.decodeIfPresent(Status.self, forKey: .status) ?? .published
        plan = try? c.decodeIfPresent(PlanResponse.self, forKey: .plan)
        joinCode = try c.decodeIfPresent(String.self, forKey: .joinCode)
        createdAt = try? c.decodeIfPresent(Date.self, forKey: .createdAt)
        publishedAt = try? c.decodeIfPresent(Date.self, forKey: .publishedAt)
        startedAt = try? c.decodeIfPresent(Date.self, forKey: .startedAt)
        endedAt = try? c.decodeIfPresent(Date.self, forKey: .endedAt)
        startsAt = try? c.decodeIfPresent(Date.self, forKey: .startsAt)
        endsAt = try? c.decodeIfPresent(Date.self, forKey: .endsAt)
        tasks = try? c.decodeIfPresent([TaskStatus].self, forKey: .tasks)
        crew = try? c.decodeIfPresent([CrewMember].self, forKey: .crew)
        assignment = try? c.decodeIfPresent(Assignment.self, forKey: .assignment)
        patches = try? c.decodeIfPresent([PatchPoint].self, forKey: .patches)
        isDemo = (try? c.decodeIfPresent(Bool.self, forKey: .isDemo)) ?? false
    }

    var startDate: Date? {
        if let startsAt { return startsAt }
        if let startTime, startTime.contains("T"), let full = try? Date.ISO8601FormatStyle().parse(startTime) {
            return full
        }
        let day = date.split(separator: "-").compactMap { Int($0) }
        guard day.count == 3 else { return nil }
        let time = (startTime ?? "09:00").split(separator: ":").compactMap { Int($0.prefix(2)) }
        return Calendar.current.date(from: DateComponents(year: day[0], month: day[1], day: day[2],
                                                          hour: time.first ?? 9, minute: time.dropFirst().first ?? 0))
    }

    static let demoSpeed: Double = 60

    func onWorkdayClock(_ date: Date) -> Date {
        guard isDemo, let start = startDate, let startedAt else { return date }
        return start.addingTimeInterval(date.timeIntervalSince(startedAt) * Self.demoSpeed)
    }

    func route(for volunteerID: String) -> PlanResponse.Route? {
        plan?.route(of: volunteerID) ?? (assignment?.volunteerID == volunteerID ? assignment?.route : nil)
    }

    func name(of volunteerID: String) -> String? {
        crew?.first { $0.id == volunteerID }?.name
    }

    func patchPoint(_ patchID: String) -> PatchPoint? {
        patches?.first { $0.id == patchID } ?? assignment?.patches.first { $0.id == patchID }
    }
}

struct CrewMember: Codable, Hashable, Sendable, Identifiable {
    var id: String
    var name: String
    var role: Volunteer.Role
    var color: String?
    var skills: [VolunteerSkill]
    var sharing: Bool

    enum CodingKeys: String, CodingKey {
        case id, name, role, color, skills, sharing
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? id
        role = try c.decodeIfPresent(Volunteer.Role.self, forKey: .role) ?? .steward
        color = try c.decodeIfPresent(String.self, forKey: .color)
        skills = (try c.decodeIfPresent([String].self, forKey: .skills) ?? []).compactMap(VolunteerSkill.init(rawValue:))
        sharing = try c.decodeIfPresent(Bool.self, forKey: .sharing) ?? false
    }
}

struct Assignment: Codable, Hashable, Sendable {
    var volunteerID: String
    var groupID: String?
    var route: PlanResponse.Route?
    var tasks: [TaskStatus]
    var patches: [PatchPoint]

    enum CodingKeys: String, CodingKey {
        case route, tasks, patches
        case volunteerID = "volunteer_id"
        case groupID = "group_id"
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        volunteerID = try c.decode(String.self, forKey: .volunteerID)
        groupID = try? c.decodeIfPresent(String.self, forKey: .groupID)
        route = try? c.decodeIfPresent(PlanResponse.Route.self, forKey: .route)
        tasks = (try? c.decodeIfPresent([TaskStatus].self, forKey: .tasks)) ?? []
        patches = (try? c.decodeIfPresent([PatchPoint].self, forKey: .patches)) ?? []
    }
}

struct PatchPoint: Codable, Hashable, Sendable, Identifiable {
    var id: String
    var propertyID: String?
    var species: Species
    var lon: Double
    var lat: Double
    var areaM2: Double?

    enum CodingKeys: String, CodingKey {
        case id, species, lon, lat
        case propertyID = "property_id"
        case areaM2 = "area_m2"
    }

    var coordinate: GeoCoordinate { GeoCoordinate(latitude: lat, longitude: lon) }
}

struct TaskStatus: Codable, Hashable, Sendable {
    enum State: String, LenientEnum {
        case pending
        case inProgress = "in_progress"
        case done, skipped
        static let fallback = State.pending
    }

    var workdayID: String
    var patchID: String
    var volunteerID: String?
    var status: State
    var updatedAt: Date?
    var visitID: String?
    var note: String?
    var seq: Int?
    var groupID: String?

    enum CodingKeys: String, CodingKey {
        case status, note, seq
        case workdayID = "workday_id"
        case patchID = "patch_id"
        case volunteerID = "volunteer_id"
        case updatedAt = "updated_at"
        case visitID = "visit_id"
        case groupID = "group_id"
    }
}

struct TaskUpdate: Codable, Hashable, Sendable {
    var status: TaskStatus.State
    var note: String?
    var visitID: String?
    var volunteerID: String?
    var action: VisitAction?

    enum CodingKeys: String, CodingKey {
        case status, note, action
        case visitID = "visit_id"
        case volunteerID = "volunteer_id"
    }

    init(status: TaskStatus.State, note: String? = nil, visitID: String? = nil, volunteerID: String? = nil, action: VisitAction? = nil) {
        self.status = status
        self.note = note
        self.visitID = visitID
        self.volunteerID = volunteerID
        self.action = action
    }
}

struct SharingUpdate: Codable, Hashable, Sendable {
    var volunteerID: String
    var sharing: Bool

    enum CodingKeys: String, CodingKey {
        case sharing
        case volunteerID = "volunteer_id"
    }
}

struct LocationPing: Codable, Hashable, Sendable {
    var workdayID: String
    var volunteerID: String
    var lat: Double
    var lon: Double
    var accuracyM: Double
    var headingDeg: Double?
    var at: Date

    enum CodingKeys: String, CodingKey {
        case lat, lon, at
        case workdayID = "workday_id"
        case volunteerID = "volunteer_id"
        case accuracyM = "accuracy_m"
        case headingDeg = "heading_deg"
    }
}

struct WorkdayMessage: Codable, Hashable, Sendable, Identifiable {
    enum Kind: String, LenientEnum, CaseIterable {
        case text, help, found, status
        static let fallback = Kind.text
    }

    var id: String
    var workdayID: String
    var fromID: String
    var toID: String?
    var kind: Kind
    var body: String
    var photoID: String?
    var lat: Double?
    var lon: Double?
    var at: Date
    var readBy: [String]
    var isDemo = false

    enum CodingKeys: String, CodingKey {
        case id, kind, body, lat, lon, at
        case workdayID = "workday_id"
        case fromID = "from_id"
        case toID = "to_id"
        case photoID = "photo_id"
        case readBy = "read_by"
        case isDemo = "demo"
    }

    init(id: String, workdayID: String, fromID: String, toID: String?, kind: Kind, body: String, photoID: String? = nil,
         lat: Double? = nil, lon: Double? = nil, at: Date, readBy: [String] = [], isDemo: Bool = false) {
        self.id = id
        self.workdayID = workdayID
        self.fromID = fromID
        self.toID = toID
        self.kind = kind
        self.body = body
        self.photoID = photoID
        self.lat = lat
        self.lon = lon
        self.at = at
        self.readBy = readBy
        self.isDemo = isDemo
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        workdayID = try c.decodeIfPresent(String.self, forKey: .workdayID) ?? ""
        fromID = try c.decode(String.self, forKey: .fromID)
        toID = try c.decodeIfPresent(String.self, forKey: .toID)
        kind = try c.decodeIfPresent(Kind.self, forKey: .kind) ?? .text
        body = try c.decodeIfPresent(String.self, forKey: .body) ?? ""
        photoID = try c.decodeIfPresent(String.self, forKey: .photoID)
        lat = try c.decodeIfPresent(Double.self, forKey: .lat)
        lon = try c.decodeIfPresent(Double.self, forKey: .lon)
        at = try c.decodeIfPresent(Date.self, forKey: .at) ?? .now
        readBy = try c.decodeIfPresent([String].self, forKey: .readBy) ?? []
        isDemo = try c.decodeIfPresent(Bool.self, forKey: .isDemo) ?? false
    }

    var coordinate: GeoCoordinate? {
        guard let lat, let lon else { return nil }
        return GeoCoordinate(latitude: lat, longitude: lon)
    }
}

struct MessageDraft: Codable, Hashable, Sendable {
    var id: String?
    var fromID: String
    var toID: String?
    var kind: WorkdayMessage.Kind
    var body: String
    var photoID: String?
    var lat: Double?
    var lon: Double?
    var at: Date?

    enum CodingKeys: String, CodingKey {
        case id, kind, body, lat, lon, at
        case fromID = "from_id"
        case toID = "to_id"
        case photoID = "photo_id"
    }
}

struct Reminder: Codable, Hashable, Sendable, Identifiable {
    enum Kind: String, LenientEnum {
        case revisitResprout = "revisit_resprout"
        case seasonal, fruiting
        static let fallback = Kind.seasonal
    }

    enum Status: String, LenientEnum {
        case open, done, dismissed
        static let fallback = Status.open
    }

    var id: String
    var patchID: String
    var propertyID: String?
    var dueDate: String
    var kind: Kind
    var message: String
    var status: Status

    enum CodingKeys: String, CodingKey {
        case id, kind, message, status
        case patchID = "patch_id"
        case propertyID = "property_id"
        case dueDate = "due_date"
    }

    var due: Date? {
        if let full = try? Date.ISO8601FormatStyle().parse(dueDate) { return full }
        let parts = dueDate.prefix(10).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        return Calendar.current.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2], hour: 12))
    }
}

struct WorkdayProgress: Codable, Hashable, Sendable {
    struct Volunteer: Codable, Hashable, Sendable {
        var volunteerID: String
        var done: Int
        var total: Int
        var lastSeenAt: Date?
        var lastLat: Double?
        var lastLon: Double?

        enum CodingKeys: String, CodingKey {
            case done, total
            case volunteerID = "volunteer_id"
            case lastSeenAt = "last_seen_at"
            case lastLat = "last_lat"
            case lastLon = "last_lon"
        }
    }

    var workdayID: String
    var tasksTotal: Int
    var tasksDone: Int
    var tasksInProgress: Int
    var personMinWorked: Double
    var walkM: Double
    var preventedM2Done: Double
    var preventedM2Planned: Double
    var perVolunteer: [Volunteer]
    var updatedAt: Date?
    var tasksSkipped = 0
    var preventedM2PlannedJoint: Double?

    enum CodingKeys: String, CodingKey {
        case tasksSkipped = "tasks_skipped"
        case preventedM2PlannedJoint = "prevented_m2_planned_joint"
        case workdayID = "workday_id"
        case tasksTotal = "tasks_total"
        case tasksDone = "tasks_done"
        case tasksInProgress = "tasks_in_progress"
        case personMinWorked = "person_min_worked"
        case walkM = "walk_m"
        case preventedM2Done = "prevented_m2_done"
        case preventedM2Planned = "prevented_m2_planned"
        case perVolunteer = "per_volunteer"
        case updatedAt = "updated_at"
    }

    init(workdayID: String, tasksTotal: Int, tasksDone: Int, tasksInProgress: Int, personMinWorked: Double, walkM: Double,
         preventedM2Done: Double, preventedM2Planned: Double, perVolunteer: [Volunteer], updatedAt: Date?) {
        self.workdayID = workdayID
        self.tasksTotal = tasksTotal
        self.tasksDone = tasksDone
        self.tasksInProgress = tasksInProgress
        self.personMinWorked = personMinWorked
        self.walkM = walkM
        self.preventedM2Done = preventedM2Done
        self.preventedM2Planned = preventedM2Planned
        self.perVolunteer = perVolunteer
        self.updatedAt = updatedAt
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        workdayID = try c.decodeIfPresent(String.self, forKey: .workdayID) ?? ""
        tasksTotal = try c.decodeIfPresent(Int.self, forKey: .tasksTotal) ?? 0
        tasksDone = try c.decodeIfPresent(Int.self, forKey: .tasksDone) ?? 0
        tasksInProgress = try c.decodeIfPresent(Int.self, forKey: .tasksInProgress) ?? 0
        personMinWorked = try c.decodeIfPresent(Double.self, forKey: .personMinWorked) ?? 0
        walkM = try c.decodeIfPresent(Double.self, forKey: .walkM) ?? 0
        preventedM2Done = try c.decodeIfPresent(Double.self, forKey: .preventedM2Done) ?? 0
        preventedM2Planned = try c.decodeIfPresent(Double.self, forKey: .preventedM2Planned) ?? 0
        perVolunteer = try c.decodeIfPresent([Volunteer].self, forKey: .perVolunteer) ?? []
        updatedAt = try? c.decodeIfPresent(Date.self, forKey: .updatedAt)
        tasksSkipped = try c.decodeIfPresent(Int.self, forKey: .tasksSkipped) ?? 0
        preventedM2PlannedJoint = try c.decodeIfPresent(Double.self, forKey: .preventedM2PlannedJoint)
    }
}

struct LenientList<Element: Decodable & Sendable>: Decodable, Sendable {
    var items: [Element]

    private struct AnyKey: CodingKey {
        var stringValue: String
        var intValue: Int?
        init?(stringValue: String) { self.stringValue = stringValue }
        init?(intValue: Int) { nil }
    }

    init(from decoder: any Decoder) throws {
        if let items = try? decoder.singleValueContainer().decode([Element].self) {
            self.items = items
            return
        }
        let container = try decoder.container(keyedBy: AnyKey.self)
        for key in container.allKeys.sorted(by: { $0.stringValue < $1.stringValue }) {
            if let items = try? container.decode([Element].self, forKey: key) {
                self.items = items
                return
            }
        }
        throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "No list in the response"))
    }
}
