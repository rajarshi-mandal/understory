import Foundation

actor PracticeBackend: LiveBackend {
    struct Timing: Sendable {
        var crewStep: Duration? = .seconds(9)
        var leaderReply: Duration = .seconds(4)
    }

    static let joinCode = "PRACTICE"

    nonisolated var isPractice: Bool { true }

    private var workday: Workday
    private let roster: [Volunteer]
    private let me: String
    private let timing: Timing
    private var tasks: [String: TaskStatus]
    private var messages: [WorkdayMessage]
    private var photos: [String: Data] = [:]
    private var sharingVolunteers: [String: Bool] = [:]
    private var receivedPings = 0
    private var subscribers: [UUID: AsyncThrowingStream<LiveStreamItem, any Error>.Continuation] = [:]
    private var eventCounter = 0
    private var crew: Task<Void, Never>?
    private let seedPatches: [RemotePatch]

    init(plan: PlanResponse, request: PlanRequest, seedPatches: [RemotePatch], me: String, timing: Timing = Timing(), now: Date = .now) {
        let routes = plan.routes.filter { !$0.stops.isEmpty }
        let leader = request.volunteers.contains { $0.id == me } ? me : request.volunteers.first?.id
        let group = (routes.first { route in leader.map(route.includes) ?? false } ?? routes.first)?.members.map(\.volunteerID) ?? []
        let worker = group.first { $0 != leader }
            ?? routes.flatMap { $0.members.map(\.volunteerID) }.first { $0 != leader }
            ?? request.volunteers.first { $0.id != leader }?.id ?? me
        let groupIndex = Dictionary(plan.routes.enumerated().flatMap { index, route in route.members.map { ($0.volunteerID, index) } },
                                    uniquingKeysWith: { first, _ in first })
        roster = request.volunteers.enumerated().map { index, volunteer in
            Volunteer(id: volunteer.id, name: volunteer.name, role: volunteer.id == leader ? .lead : .steward,
                      skills: volunteer.skills, color: Palette.routeHex[(groupIndex[volunteer.id] ?? index) % Palette.routeHex.count])
        }
        self.me = worker
        self.timing = timing
        self.seedPatches = seedPatches

        let start = Calendar.current.date(bySettingHour: 9, minute: 0, second: 0, of: now) ?? now
        let day = start.formatted(.iso8601.year().month().day())
        let time = "09:00"
        let workdayID = "practice-\(day)"
        workday = Workday(id: workdayID, title: "Practice workday", date: day, startTime: time,
                          propertyIDs: request.propertyIDs, leaderID: leader, volunteerIDs: request.volunteers.map(\.id),
                          minutesAvailable: request.minutesAvailable, status: .live, plan: plan, joinCode: Self.joinCode,
                          createdAt: start, publishedAt: start, startedAt: start)
        var tasks: [String: TaskStatus] = [:]
        for route in plan.routes {
            for stop in route.stops {
                tasks[stop.patchID] = TaskStatus(workdayID: workdayID, patchID: stop.patchID,
                                                 volunteerID: route.members.first?.volunteerID, status: .pending, updatedAt: start,
                                                 groupID: route.groupID)
            }
        }
        self.tasks = tasks
        messages = leader.map { leader in
            [WorkdayMessage(id: "practice-welcome", workdayID: workdayID, fromID: leader, toID: nil, kind: .text,
                            body: "Morning! This is a practice workday, so nothing you do here is saved. Start with your first stop, and message me if you need anything.",
                            at: now.addingTimeInterval(-120), isDemo: true)]
        } ?? []
    }

    nonisolated var volunteerID: String { me }

    func volunteers() async throws -> [Volunteer] { roster }

    func workdays(volunteerID: String?) async throws -> [Workday] { [workday] }

    func workday(joinCode: String) async throws -> Workday? {
        joinCode.normalizedJoinCode == Self.joinCode ? workday : nil
    }

    func workday(id: String, volunteerID: String, code: String?) async throws -> Workday {
        var current = workday
        current.tasks = Array(tasks.values)
        return current
    }

    func updateTask(_ update: TaskUpdate, patchID: String, workdayID: String, code: String) async throws -> TaskStatus? {
        guard var task = tasks[patchID] else { throw LiveError.notFound }
        task.status = update.status
        task.note = update.note
        task.visitID = update.visitID
        task.updatedAt = .now
        tasks[patchID] = task
        publish(.task(task), demo: false)
        publishProgress()
        return task
    }

    func setSharing(_ sharing: Bool, volunteerID: String, workdayID: String, code: String) async throws {
        sharingVolunteers[volunteerID] = sharing
    }

    func sendLocations(_ pings: [LocationPing], workdayID: String, code: String) async throws {
        guard workday.status == .live else { throw LiveError.notLive }
        guard pings.allSatisfy({ sharingVolunteers[$0.volunteerID] == true }) else { throw LiveError.sharingOff }
        receivedPings += pings.count
    }

    func pingCount() -> Int { receivedPings }

    func messages(workdayID: String, volunteerID: String, since: Date?, code: String?) async throws -> [WorkdayMessage] {
        guard let since else { return messages }
        return messages.filter { $0.at > since }
    }

    func send(_ draft: MessageDraft, workdayID: String, code: String) async throws -> WorkdayMessage? {
        if let id = draft.id, let sent = messages.first(where: { $0.id == id }) { return sent }
        let message = WorkdayMessage(id: draft.id ?? "practice-\(UUID().uuidString.lowercased())", workdayID: workday.id, fromID: draft.fromID,
                                     toID: draft.toID, kind: draft.kind, body: draft.body, photoID: draft.photoID,
                                     lat: draft.lat, lon: draft.lon, at: .now)
        messages.append(message)
        publish(.message(message), demo: false)
        scheduleReply(to: message)
        return message
    }

    func markRead(messageID: String, workdayID: String, volunteerID: String, code: String) async throws {
        guard let index = messages.firstIndex(where: { $0.id == messageID }) else { return }
        if !messages[index].readBy.contains(volunteerID) { messages[index].readBy.append(volunteerID) }
    }

    func progress(workdayID: String, code: String?) async throws -> WorkdayProgress { currentProgress() }

    func reminders(propertyID: String) async throws -> [Reminder] {
        let calendar = Calendar.current
        let today = Date.now
        func day(_ date: Date) -> String { date.formatted(.iso8601.year().month().day()) }
        func nextMonth(_ month: Int, day: Int = 1) -> Date {
            let year = calendar.component(.year, from: today) + (calendar.component(.month, from: today) >= month ? 1 : 0)
            return calendar.date(from: DateComponents(year: year, month: month, day: day)) ?? today
        }
        return seedPatches.compactMap { remote -> Reminder? in
            let p = remote.dto.properties
            guard p.propertyID == propertyID else { return nil }
            let kind: Reminder.Kind, due: Date, message: String
            switch p.species {
            case .knotweed, .treeOfHeaven:
                (kind, due, message) = (.revisitResprout, calendar.date(byAdding: .weekOfYear, value: 6, to: today) ?? today,
                                        "Check for resprouts six weeks after cutting, and again next June.")
            case .orientalBittersweet:
                (kind, due, message) = (.fruiting, nextMonth(9), "Come back in September, when fruit makes seedlings easy to spot.")
            case .burningBush:
                (kind, due, message) = (.seasonal, nextMonth(10, day: 15), "Red now, easiest to spot: sweep the patch in mid-October.")
            default:
                return nil
            }
            return Reminder(id: "practice-\(p.id)", patchID: p.id, propertyID: propertyID, dueDate: day(due), kind: kind,
                            message: message, status: .open)
        }
    }

    func uploadPhoto(id: String, jpeg: Data) async throws {
        photos[id] = jpeg
    }

    nonisolated func photoURL(id: String) -> URL? { nil }

    func photo(id: String) -> Data? { photos[id] }

    nonisolated func events(workdayID: String, volunteerID: String, code: String?, lastEventID: String?) -> AsyncThrowingStream<LiveStreamItem, any Error> {
        AsyncThrowingStream { continuation in
            let id = UUID()
            Task { await self.subscribe(id, continuation) }
            continuation.onTermination = { _ in
                Task { await self.unsubscribe(id) }
            }
        }
    }

    private func subscribe(_ id: UUID, _ continuation: AsyncThrowingStream<LiveStreamItem, any Error>.Continuation) {
        subscribers[id] = continuation
        continuation.yield(.connected)
        continuation.yield(.event(LiveEvent(id: nextEventID(), payload: .progress(currentProgress()), isDemo: true)))
        if crew == nil, let step = timing.crewStep {
            crew = Task { [weak self] in
                while !Task.isCancelled {
                    try? await Task.sleep(for: step)
                    guard let self, await self.advanceCrew() else { return }
                }
            }
        }
    }

    private func unsubscribe(_ id: UUID) {
        subscribers[id] = nil
        if subscribers.isEmpty {
            crew?.cancel()
            crew = nil
        }
    }

    private func advanceCrew() -> Bool {
        let others = (workday.plan?.routes ?? []).filter { !$0.includes(me) }
        for route in others {
            for stop in route.stops {
                guard var task = tasks[stop.patchID] else { continue }
                switch task.status {
                case .pending: task.status = .inProgress
                case .inProgress: task.status = .done
                case .done, .skipped: continue
                }
                task.updatedAt = .now
                tasks[stop.patchID] = task
                publish(.task(task), demo: true)
                publishProgress()
                return true
            }
        }
        return false
    }

    private func scheduleReply(to message: WorkdayMessage) {
        guard let leader = workday.leaderID, message.fromID != leader else { return }
        let reply = switch message.kind {
        case .help: "I’m on my way!"
        case .found: "Noted, it looks like a large patch so we probably won’t have time on today’s schedule."
        case .status: "Thanks, noted it!"
        case .text: "Perfect!"
        }
        let delay = timing.leaderReply
        Task { [weak self] in
            try? await Task.sleep(for: delay)
            await self?.deliver(WorkdayMessage(id: "practice-\(UUID().uuidString.lowercased())", workdayID: message.workdayID,
                                               fromID: leader, toID: message.fromID, kind: .text, body: reply, at: .now, isDemo: true))
        }
    }

    private func deliver(_ message: WorkdayMessage) {
        messages.append(message)
        publish(.message(message), demo: true)
    }

    private func publishProgress() {
        publish(.progress(currentProgress()), demo: true)
    }

    private func publish(_ payload: LiveEvent.Payload, demo: Bool) {
        let event = LiveEvent(id: nextEventID(), payload: payload, isDemo: demo)
        for continuation in subscribers.values {
            continuation.yield(.event(event))
        }
    }

    private func nextEventID() -> String {
        eventCounter += 1
        return "practice-\(eventCounter)"
    }

    private func currentProgress() -> WorkdayProgress {
        let all = Array(tasks.values)
        let values = Dictionary((workday.plan?.routes ?? []).flatMap(\.stops).map { ($0.patchID, $0) }, uniquingKeysWith: { first, _ in first })
        let perVolunteer = (workday.plan?.routes ?? []).flatMap { route in
            let rows = all.filter { $0.groupID == route.groupID }
            return route.members.map { member in
                WorkdayProgress.Volunteer(volunteerID: member.volunteerID, done: rows.count { $0.status == .done }, total: rows.count,
                                          lastSeenAt: .now, lastLat: nil, lastLon: nil)
            }
        }
        let done = all.filter { $0.status == .done }
        var progress = WorkdayProgress(
            workdayID: workday.id, tasksTotal: all.count, tasksDone: done.count,
            tasksInProgress: all.count { $0.status == .inProgress },
            personMinWorked: done.compactMap { values[$0.patchID].map { $0.effortPersonMinutes ?? Double($0.workMinutes) } }.reduce(0, +),
            walkM: 0,
            preventedM2Done: done.compactMap { values[$0.patchID]?.valueM2 }.reduce(0, +),
            preventedM2Planned: values.values.compactMap(\.valueM2).reduce(0, +),
            perVolunteer: perVolunteer, updatedAt: .now
        )
        progress.tasksSkipped = all.count { $0.status == .skipped }
        progress.preventedM2PlannedJoint = workday.plan?.metrics.preventedM2Over5Years
        return progress
    }
}
