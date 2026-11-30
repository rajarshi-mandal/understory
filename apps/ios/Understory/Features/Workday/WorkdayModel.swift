import Foundation
import Observation

@MainActor
@Observable
final class WorkdayModel {
    enum Source: Equatable {
        case sample
        case planner(Date)
    }

    let request: PlanRequest
    private(set) var plan: PlanResponse
    private(set) var source: Source = .sample
    private(set) var isRefreshing = false
    private(set) var refreshError: String?

    static let startHour = 9

    init(request: PlanRequest, plan: PlanResponse) {
        self.request = request
        self.plan = plan
    }

    func refresh(from baseURL: URL?) async {
        guard let baseURL else {
            refreshError = "Set the server address in Settings."
            return
        }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            plan = try await APIClient(baseURL: baseURL).send(try .plan(request), decoding: PlanResponse.self)
            source = .planner(.now)
            refreshError = nil
        } catch {
            refreshError = "The planner is unreachable, so this is the last plan it made."
        }
    }

    var startTime: Date {
        let parts = request.date.split(separator: "-").compactMap { Int($0) }
        let components = DateComponents(year: parts.first, month: parts.dropFirst().first, day: parts.dropFirst(2).first, hour: Self.startHour)
        return Calendar.current.date(from: components) ?? .now
    }

    func route(for volunteerID: String) -> PlanResponse.Route? {
        plan.route(of: volunteerID) ?? plan.routes.first
    }

    func route(group groupID: String) -> PlanResponse.Route? {
        plan.routes.first { $0.groupID == groupID }
    }

    func volunteer(_ id: String) -> PlanRequest.Volunteer? {
        request.volunteers.first { $0.id == id }
    }

    func skills(of route: PlanResponse.Route) -> Set<VolunteerSkill> {
        Set(route.members.flatMap { volunteer($0.volunteerID)?.skills ?? [] })
    }
}

struct WorkdayTask: Identifiable, Hashable {
    let patchID: String
    let action: VisitAction
    let title: String
    let caution: String?
    let minutes: Int
    var workers = 1
    var patchIDs: [String] = []

    var id: String { "\(patchID)/\(action.rawValue)" }
    var personMinutes: Int { minutes * workers }

    static func tasks(for stop: PlanResponse.Stop, species: Species, skills: Set<VolunteerSkill>, method: RemovalMethod? = nil) -> [WorkdayTask] {
        let survey = min(5, max(1, stop.workMinutes / 6))
        let treatment = Treatment.for(species, method: method, skills: skills)
        var tasks = [WorkdayTask(patchID: stop.patchID, action: .survey, title: "Survey and photograph the patch", caution: nil, minutes: survey)]
        if treatment.action != .survey {
            tasks.append(WorkdayTask(patchID: stop.patchID, action: treatment.action, title: treatment.method,
                                     caution: treatment.caution, minutes: max(stop.workMinutes - survey, 1),
                                     workers: max(stop.workers ?? 1, 1), patchIDs: stop.allPatchIDs))
        }
        return tasks
    }
}
