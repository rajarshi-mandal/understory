import CoreLocation
import Foundation
import Observation
import OSLog
import SwiftData
import UIKit

@MainActor
@Observable
final class LiveStore {
    enum Connection: Equatable {
        case offline
        case connecting
        case live
        case reconnecting
        case closed(String)
    }

    struct Session: Codable, Equatable {
        var workday: Workday
        var joinCode: String?
        var volunteerID: String
        var isPractice: Bool
        var tasks: [String: TaskStatus] = [:]
        var startedAt: [String: Date] = [:]
        var messages: [WorkdayMessage] = []
        var progress: WorkdayProgress?
        var lastEventID: String?
        var sharesLocation = false
        var sharingSynced = true
        var pendingTasks: [String: TaskUpdate] = [:]
        var pendingMessages: [PendingMessage] = []
        var sawDemoActivity = false

        var leaderID: String? { workday.leaderID }
        var route: PlanResponse.Route? { workday.route(for: volunteerID) }
        var isLive: Bool { workday.status == .live }

        var thread: [WorkdayMessage] {
            messages.filter { message in
                message.fromID == volunteerID || message.toID == volunteerID || (message.toID == nil && message.fromID == leaderID)
            }
            .sorted { $0.at < $1.at }
        }

        var unreadCount: Int {
            thread.count { $0.fromID != volunteerID && !$0.readBy.contains(volunteerID) }
        }

        func state(of patchID: String) -> TaskStatus.State {
            pendingTasks[patchID]?.status ?? tasks[patchID]?.status ?? .pending
        }
    }

    struct PendingMessage: Codable, Equatable, Identifiable {
        var id: String
        var draft: MessageDraft
        var createdAt: Date
        var photoUploaded = false
        var failed = false
    }

    private(set) var roster: [Volunteer] = []
    private(set) var rosterIsFromServer = false
    private(set) var myWorkdays: [Workday] = []
    private(set) var myWorkdaysError: String?
    private(set) var isLoadingWorkdays = false

    private(set) var session: Session?
    private(set) var connection: Connection = .offline
    private(set) var isJoining = false
    var joinError: String?
    var actionError: String?
    var isChatVisible = false
    var isChatRequested = false

    private(set) var reminders: [String: [Reminder]] = [:]

    let notifier: LiveNotifier

    private let settings: AppSettings
    private let location: LocationService
    private let context: ModelContext
    private let sync: SyncEngine
    private let data: BundledData
    private let defaults: UserDefaults
    private let urlSession: URLSession
    private let makeBackend: @MainActor (URL) -> any LiveBackend
    private var practice: PracticeBackend?
    private var stream: Task<Void, Never>?
    private var sharing: Task<Void, Never>?
    private var pendingPings: [LocationPing] = []
    private var lastPing: (at: Date, location: CLLocation)?
    private var isFlushing = false
    private var isFlushRequested = false
    private var saveScheduled = false
    private var backgroundTask: UIBackgroundTaskIdentifier = .invalid

    private static let log = Logger(subsystem: "com.rajarshimandal.understory", category: "live")
    private static let sessionKey = "liveSession"

    init(settings: AppSettings, location: LocationService, context: ModelContext, sync: SyncEngine, data: BundledData,
         defaults: UserDefaults = .standard, urlSession: URLSession = .shared, notifier: LiveNotifier = LiveNotifier(),
         makeBackend: (@MainActor (URL) -> any LiveBackend)? = nil) {
        self.notifier = notifier
        self.settings = settings
        self.location = location
        self.context = context
        self.sync = sync
        self.data = data
        self.defaults = defaults
        self.urlSession = urlSession
        self.makeBackend = makeBackend ?? { HTTPLiveBackend(baseURL: $0, session: urlSession) }
        roster = Self.sampleRoster(data)
        if let saved = defaults.data(forKey: Self.sessionKey),
           let restored = try? ContractCoding.decoder().decode(Session.self, from: saved), !restored.isPractice {
            session = restored
        }
    }

    var me: String { session?.volunteerID ?? settings.volunteerID }

    func name(of volunteerID: String?) -> String {
        guard let volunteerID else { return "Lead Steward" }
        return session?.workday.name(of: volunteerID)
            ?? roster.first { $0.id == volunteerID }?.name
            ?? data.samplePlanRequest.volunteers.first { $0.id == volunteerID }?.name
            ?? volunteerID
    }

    var mySkills: Set<VolunteerSkill> {
        skills(of: me)
    }

    var groupSkills: Set<VolunteerSkill> {
        guard let members = session?.route?.members, !members.isEmpty else { return mySkills }
        return members.reduce(into: Set<VolunteerSkill>()) { $0.formUnion(skills(of: $1.volunteerID)) }
    }

    private func skills(of volunteerID: String) -> Set<VolunteerSkill> {
        Set(session?.workday.crew?.first { $0.id == volunteerID }?.skills
            ?? roster.first { $0.id == volunteerID }?.skills
            ?? data.samplePlanRequest.volunteers.first { $0.id == volunteerID }?.skills ?? [])
    }

    var isSharingLocation: Bool {
        guard let session, session.sharesLocation, session.isLive else { return false }
        if case .closed = connection { return false }
        return true
    }

    private var serverBackend: (any LiveBackend)? {
        settings.serverURL.map(makeBackend)
    }

    private var backend: (any LiveBackend)? {
        session?.isPractice == true ? practice : serverBackend
    }

    private var writeCode: String? {
        session.flatMap { $0.joinCode ?? ($0.isPractice ? PracticeBackend.joinCode : nil) }
    }

    func refreshRoster() async {
        guard let backend = serverBackend else { return }
        do {
            let volunteers = try await backend.volunteers().filter(\.active)
            if !volunteers.isEmpty {
                roster = volunteers
                rosterIsFromServer = true
            }
        } catch {
            Self.log.info("Roster unavailable: \(error.localizedDescription, privacy: .public)")
        }
    }

    private static func sampleRoster(_ data: BundledData) -> [Volunteer] {
        data.samplePlanRequest.volunteers.map { Volunteer(id: $0.id, name: $0.name, skills: $0.skills) }
    }

    func refreshMyWorkdays() async {
        guard let backend = serverBackend else {
            myWorkdays = []
            myWorkdaysError = LiveError.noServer.localizedDescription
            return
        }
        isLoadingWorkdays = true
        defer { isLoadingWorkdays = false }
        do {
            myWorkdays = try await backend.workdays(volunteerID: settings.volunteerID)
                .filter { $0.status != .draft && ($0.volunteerIDs.isEmpty || $0.volunteerIDs.contains(settings.volunteerID)) }
                .sorted { ($0.status == .live ? 0 : 1, $0.date) < ($1.status == .live ? 0 : 1, $1.date) }
            myWorkdaysError = nil
        } catch {
            myWorkdaysError = Self.describe(LiveError(error))
        }
    }

    func join(code raw: String) async {
        let code = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !code.isEmpty else { return }
        joinError = nil
        if code.normalizedJoinCode == PracticeBackend.joinCode {
            await startPractice()
            return
        }
        guard let backend = serverBackend else {
            joinError = LiveError.noServer.localizedDescription
            return
        }
        isJoining = true
        defer { isJoining = false }
        do {
            guard let workday = try await backend.workday(joinCode: code) else {
                joinError = LiveError.wrongCode.localizedDescription
                return
            }
            await begin(workday, code: workday.joinCode ?? code, backend: backend, volunteerID: settings.volunteerID)
        } catch is CancellationError {
            return
        } catch let error as URLError where error.code == .cancelled {
            return
        } catch {
            joinError = Self.describe(LiveError(error))
        }
    }

    private static func describe(_ failure: LiveError) -> String {
        failure == .notFound ? "This server doesn’t offer live workdays yet." : failure.localizedDescription
    }

    var codePrompt: Workday?

    func join(_ workday: Workday) async {
        guard let code = workday.joinCode else {
            joinError = nil
            codePrompt = workday
            return
        }
        guard let backend = serverBackend else {
            joinError = LiveError.noServer.localizedDescription
            return
        }
        isJoining = true
        defer { isJoining = false }
        await begin(workday, code: code, backend: backend, volunteerID: settings.volunteerID)
    }

    func startPractice(timing: PracticeBackend.Timing = .init()) async {
        let practice = PracticeBackend(plan: data.samplePlan, request: data.samplePlanRequest, seedPatches: data.seedPatches,
                                       me: settings.volunteerID, timing: timing)
        self.practice = practice
        guard let workday = try? await practice.workday(id: "", volunteerID: practice.volunteerID, code: nil) else { return }
        await begin(workday, code: PracticeBackend.joinCode, backend: practice, volunteerID: practice.volunteerID)
    }

    private func begin(_ listed: Workday, code: String, backend: any LiveBackend, volunteerID: String) async {
        stopStream()
        stopSharing()
        joinError = nil
        var workday = listed
        if let full = try? await backend.workday(id: listed.id, volunteerID: volunteerID, code: code) {
            workday = full
        }
        workday.joinCode = workday.joinCode ?? code
        var session = Session(workday: workday, joinCode: code, volunteerID: volunteerID, isPractice: backend.isPractice)
        for task in (workday.assignment?.tasks ?? []) + (workday.tasks ?? []) {
            session.tasks[task.patchID] = task
        }
        session.sharesLocation = workday.crew?.first { $0.id == volunteerID }?.sharing ?? false
        codePrompt = nil
        self.session = session
        save()
        connect()
        await refreshThread()
        await refreshProgress()
        Task { await notifier.requestAuthorization() }
        if !backend.isPractice {
            await sync.flush()
        }
    }

    func leave() {
        if let session, session.sharesLocation, session.isLive, let backend, let code = writeCode {
            let (volunteer, workday) = (session.volunteerID, session.workday.id)
            Task { try? await backend.setSharing(false, volunteerID: volunteer, workdayID: workday, code: code) }
        }
        stopSharing()
        stopStream()
        session = nil
        practice = nil
        connection = .offline
        actionError = nil
        save()
    }

    private func connect() {
        guard let session, let backend else { return }
        stream?.cancel()
        connection = .connecting
        let events = backend.events(workdayID: session.workday.id, volunteerID: session.volunteerID, code: session.joinCode,
                                    lastEventID: session.lastEventID)
        stream = Task { [weak self] in
            do {
                for try await item in events {
                    guard let self else { return }
                    await self.handle(item)
                }
            } catch {
                self?.connection = .closed(LiveError(error).localizedDescription)
            }
        }
    }

    private func stopStream() {
        stream?.cancel()
        stream = nil
    }

    private func handle(_ item: LiveStreamItem) async {
        switch item {
        case .connected:
            connection = .live
            await refreshThread()
            await flushPending()
        case .reconnecting:
            connection = .reconnecting
        case .event(let event):
            apply(event)
        }
    }

    func apply(_ event: LiveEvent) {
        guard var session else { return }
        if let id = event.id { session.lastEventID = id }
        if event.isDemo { session.sawDemoActivity = true }
        var arrived: WorkdayMessage?
        switch event.payload {
        case .workday(let update):
            if var workday = update.workday, workday.id == session.workday.id {
                workday.joinCode = workday.joinCode ?? session.workday.joinCode
                workday.plan = workday.plan ?? session.workday.plan
                workday.assignment = workday.assignment ?? session.workday.assignment
                session.workday = workday
                for task in workday.tasks ?? [] where session.pendingTasks[task.patchID] == nil {
                    session.tasks[task.patchID] = task
                }
            } else if let status = update.status {
                session.workday.status = status
            }
        case .task(let task) where task.workdayID.isEmpty || task.workdayID == session.workday.id:
            session.tasks[task.patchID] = task
        case .message(let message) where message.workdayID.isEmpty || message.workdayID == session.workday.id:
            if let index = session.messages.firstIndex(where: { $0.id == message.id }) {
                session.messages[index] = message
            } else {
                session.messages.append(message)
                session.pendingMessages.removeAll { $0.id == message.id }
                if message.fromID != session.volunteerID { arrived = message }
            }
        case .progress(let progress):
            session.progress = progress
        case .task, .message, .location:
            break
        }
        self.session = session
        scheduleSave()
        if session.workday.status != .live { stopSharing() } else { updateSharing() }
        if let arrived, session.thread.contains(where: { $0.id == arrived.id }) {
            if isChatVisible, UIApplication.shared.applicationState == .active {
                markThreadRead()
            } else {
                let sender = name(of: arrived.fromID)
                notifier.notify(arrived, from: arrived.fromID == session.leaderID ? "\(sender) (Lead Steward)" : sender)
            }
        }
    }

    func refreshThread() async {
        guard let session, let backend else { return }
        let since = session.messages.map(\.at).max()
        guard let fresh = try? await backend.messages(workdayID: session.workday.id, volunteerID: session.volunteerID,
                                                      since: since, code: session.joinCode)
        else { return }
        mutate { session in
            for message in fresh where !session.messages.contains(where: { $0.id == message.id }) {
                session.messages.append(message)
            }
        }
    }

    func refreshProgress() async {
        guard let session, let backend,
              let progress = try? await backend.progress(workdayID: session.workday.id, code: session.joinCode)
        else { return }
        mutate { $0.progress = progress }
    }

    func refresh() async {
        guard let session, let backend else { return }
        if var workday = try? await backend.workday(id: session.workday.id, volunteerID: session.volunteerID, code: session.joinCode) {
            workday.joinCode = workday.joinCode ?? session.joinCode
            mutate { current in
                current.workday = workday
                for task in (workday.assignment?.tasks ?? []) + (workday.tasks ?? []) where current.pendingTasks[task.patchID] == nil {
                    current.tasks[task.patchID] = task
                }
            }
        }
        await refreshThread()
        await refreshProgress()
        await flushPending()
        if stream == nil || connection != .live { connect() }
    }

    func set(_ state: TaskStatus.State, for stop: PlanResponse.Stop) {
        guard let session, session.isLive else { return }
        let visit = state == .done ? logVisit(for: stop, in: session) : nil
        mutate { session in
            if state == .inProgress { session.startedAt[stop.patchID] = .now }
            let visitID = visit?.syncs == true ? visit?.id : nil
            let update = TaskUpdate(status: state, note: nil, visitID: visitID, volunteerID: session.volunteerID, action: visit?.action)
            session.pendingTasks[stop.patchID] = update
            session.tasks[stop.patchID] = TaskStatus(workdayID: session.workday.id, patchID: stop.patchID, volunteerID: session.volunteerID,
                                                     status: state, updatedAt: .now, visitID: visitID, note: nil,
                                                     groupID: session.route?.groupID)
        }
        Task { await flushPending() }
    }

    private func logVisit(for stop: PlanResponse.Stop, in session: Session) -> (id: String, action: VisitAction, syncs: Bool)? {
        guard !session.isPractice else { return nil }
        let patchID = stop.patchID
        guard let patch = try? context.fetch(FetchDescriptor<Patch>(predicate: #Predicate { $0.id == patchID })).first else { return nil }
        let action = Treatment.for(patch.species, method: session.workday.plan?.task(for: patchID)?.removalMethod, skills: groupSkills).action
        let minutes = session.startedAt[patchID].map { max(1, Int(Date.now.timeIntervalSince($0) / 60)) } ?? stop.workMinutes
        let visit = Visit(action: action, effortPersonMinutes: minutes * max(stop.workers ?? 1, 1),
                          notes: "Workday: \(session.workday.title ?? session.workday.date)")
        patch.visits.append(visit)
        patch.record(action, cleared: false)
        context.saveOrLog()
        sync.queueUpsert(of: patch)
        sync.queueUpsert(of: visit)
        Task { await sync.flush() }
        return (visit.id, action, !patch.isDemo)
    }

    func send(kind: WorkdayMessage.Kind, body: String, photo: Data?, includeLocation: Bool) {
        guard let session else { return }
        var photoID: String?
        if let photo {
            let id = "msg-" + UUID().uuidString.lowercased()
            if (try? photo.write(to: Self.photoFile(id), options: .atomic)) != nil { photoID = id }
        }
        let fix = includeLocation ? location.coordinate : nil
        let id = "msg-" + UUID().uuidString.lowercased()
        let draft = MessageDraft(id: id, fromID: session.volunteerID, toID: nil, kind: kind,
                                 body: body.trimmingCharacters(in: .whitespacesAndNewlines),
                                 photoID: photoID, lat: fix?.latitude, lon: fix?.longitude, at: .now)
        mutate { $0.pendingMessages.append(PendingMessage(id: id, draft: draft, createdAt: .now)) }
        Task { await flushPending() }
    }

    func retry(_ pending: PendingMessage) {
        mutate { session in
            guard let index = session.pendingMessages.firstIndex(where: { $0.id == pending.id }) else { return }
            session.pendingMessages[index].failed = false
        }
        Task { await flushPending() }
    }

    func discard(_ pending: PendingMessage) {
        mutate { $0.pendingMessages.removeAll { $0.id == pending.id } }
    }

    func markThreadRead() {
        guard let session, let backend, let code = writeCode else { return }
        let unread = session.thread.filter { $0.fromID != session.volunteerID && !$0.readBy.contains(session.volunteerID) }
        guard !unread.isEmpty else { return }
        mutate { current in
            for index in current.messages.indices where unread.contains(where: { $0.id == current.messages[index].id }) {
                current.messages[index].readBy.append(current.volunteerID)
            }
        }
        for message in unread {
            Task { try? await backend.markRead(messageID: message.id, workdayID: session.workday.id, volunteerID: session.volunteerID, code: code) }
        }
    }

    func photo(id: String) async -> Data? {
        if let local = try? Data(contentsOf: Self.photoFile(id)) { return local }
        if let practice, let data = await practice.photo(id: id) { return data }
        guard let url = backend?.photoURL(id: id), let loaded = try? await urlSession.data(from: url),
              (loaded.1 as? HTTPURLResponse)?.statusCode == 200
        else { return nil }
        return loaded.0
    }

    private static func photoFile(_ id: String) -> URL {
        let directory = URL.cachesDirectory.appending(path: "workday-photos", directoryHint: .isDirectory)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory.appending(path: "\(id).jpg")
    }

    func flushPending() async {
        guard !isFlushing else {
            isFlushRequested = true
            return
        }
        isFlushing = true
        defer { isFlushing = false }
        repeat {
            isFlushRequested = false
            await flushOnce()
        } while isFlushRequested
    }

    private func flushOnce() async {
        guard let session, let backend, let code = writeCode else { return }
        if !session.sharingSynced, session.isLive || !session.sharesLocation {
            do {
                try await backend.setSharing(session.sharesLocation, volunteerID: session.volunteerID, workdayID: session.workday.id, code: code)
                mutate { $0.sharingSynced = true }
            } catch {
                let failure = LiveError(error)
                if failure.isTransient { return }
                mutate { $0.sharingSynced = true }
                if session.sharesLocation { actionError = failure.localizedDescription }
            }
        }
        for (patchID, update) in session.pendingTasks.sorted(by: { $0.key < $1.key }) {
            do {
                let row = try await backend.updateTask(update, patchID: patchID, workdayID: session.workday.id, code: code)
                mutate { current in
                    if current.pendingTasks[patchID] == update { current.pendingTasks[patchID] = nil }
                    if let row { current.tasks[patchID] = row }
                }
            } catch {
                let failure = LiveError(error)
                if failure.isTransient { return }
                actionError = failure.localizedDescription
                mutate { $0.pendingTasks[patchID] = nil }
            }
        }
        for pending in session.pendingMessages where !pending.failed {
            do {
                if let photoID = pending.draft.photoID, !pending.photoUploaded {
                    let original = try Data(contentsOf: Self.photoFile(photoID))
                    try await backend.uploadPhoto(id: photoID, jpeg: await Self.downscaled(original))
                    mutate { current in
                        if let index = current.pendingMessages.firstIndex(where: { $0.id == pending.id }) {
                            current.pendingMessages[index].photoUploaded = true
                        }
                    }
                }
                let stored = try await backend.send(pending.draft, workdayID: session.workday.id, code: code)
                    ?? WorkdayMessage(id: pending.id, workdayID: session.workday.id, fromID: pending.draft.fromID, toID: pending.draft.toID,
                                      kind: pending.draft.kind, body: pending.draft.body, photoID: pending.draft.photoID,
                                      lat: pending.draft.lat, lon: pending.draft.lon, at: pending.createdAt)
                mutate { current in
                    current.pendingMessages.removeAll { $0.id == pending.id }
                    if !current.messages.contains(where: { $0.id == stored.id }) { current.messages.append(stored) }
                }
            } catch {
                let failure = LiveError(error)
                if failure.isTransient { return }
                mutate { current in
                    if let index = current.pendingMessages.firstIndex(where: { $0.id == pending.id }) {
                        current.pendingMessages[index].failed = true
                    }
                }
            }
        }
    }

    @concurrent
    private static func downscaled(_ jpeg: Data) async -> Data {
        ImageDecoding.uploadJPEG(jpeg)
    }

    func setSharing(_ on: Bool) {
        guard session?.isLive == true || !on, session?.sharesLocation != on else { return }
        mutate {
            $0.sharesLocation = on
            $0.sharingSynced = false
        }
        if on {
            location.start()
            updateSharing()
        } else {
            stopSharing()
        }
        Task { await flushPending() }
    }

    private func updateSharing() {
        guard isSharingLocation else {
            stopSharing()
            return
        }
        guard sharing == nil else { return }
        lastPing = nil
        sharing = Task { [weak self] in
            while !Task.isCancelled {
                await self?.sharingTick()
                try? await Task.sleep(for: .seconds(2))
            }
        }
    }

    private func stopSharing() {
        sharing?.cancel()
        sharing = nil
        pendingPings.removeAll()
        lastPing = nil
        if session?.sharesLocation == true, session?.isLive != true {
            mutate { $0.sharesLocation = false }
        }
    }

    func sharingTick(now: Date = .now) async {
        guard isSharingLocation, let session, let fix = location.location,
              fix.horizontalAccuracy >= 0, fix.horizontalAccuracy <= 100, now.timeIntervalSince(fix.timestamp) < 600
        else { return }
        if PingCadence.isDue(now: now, fix: fix, last: lastPing) {
            lastPing = (now, fix)
            let at = now.timeIntervalSince(fix.timestamp) > 30 ? now : fix.timestamp
            pendingPings.append(LocationPing(workdayID: session.workday.id, volunteerID: session.volunteerID,
                                             lat: fix.coordinate.latitude, lon: fix.coordinate.longitude,
                                             accuracyM: fix.horizontalAccuracy, headingDeg: location.heading, at: at))
            if pendingPings.count > 180 { pendingPings.removeFirst(pendingPings.count - 180) }
        }
        await flushPings()
    }

    private func flushPings() async {
        guard !pendingPings.isEmpty, let session, let backend, let code = writeCode else { return }
        guard session.sharingSynced else {
            await flushPending()
            return
        }
        let batch = Array(pendingPings.prefix(500))
        do {
            try await backend.sendLocations(batch, workdayID: session.workday.id, code: code)
            pendingPings.removeFirst(min(batch.count, pendingPings.count))
        } catch {
            let failure = LiveError(error)
            guard !failure.isTransient else { return }
            switch failure {
            case .sharingOff:
                mutate { $0.sharingSynced = false }
            case .notLive:
                pendingPings.removeAll()
                setSharing(false)
            default:
                pendingPings.removeAll()
            }
        }
    }

    func loadReminders(propertyID: String) async {
        guard let backend = backend else { return }
        if let fresh = try? await backend.reminders(propertyID: propertyID) {
            reminders[propertyID] = fresh
        }
    }

    func reminders(for patch: Patch) -> [Reminder] {
        (reminders[patch.propertyID ?? ""] ?? [])
            .filter { $0.patchID == patch.id && $0.status == .open }
            .sorted { ($0.due ?? .distantFuture) < ($1.due ?? .distantFuture) }
    }

    func sceneDidBecomeActive() {
        endBackgroundTask()
        guard session != nil else { return }
        Task { await refresh() }
    }

    func sceneDidEnterBackground() {
        guard session != nil, backgroundTask == .invalid else { return }
        backgroundTask = UIApplication.shared.beginBackgroundTask(withName: "Workday messages") { [weak self] in
            Task { @MainActor in self?.endBackgroundTask() }
        }
    }

    private func endBackgroundTask() {
        guard backgroundTask != .invalid else { return }
        UIApplication.shared.endBackgroundTask(backgroundTask)
        backgroundTask = .invalid
    }

    private func mutate(_ change: (inout Session) -> Void) {
        guard var current = session else { return }
        change(&current)
        session = current
        scheduleSave()
    }

    private func scheduleSave() {
        guard !saveScheduled else { return }
        saveScheduled = true
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(1))
            self?.saveScheduled = false
            self?.save()
        }
    }

    private func save() {
        guard let session, !session.isPractice, let data = try? ContractCoding.encoder().encode(session) else {
            defaults.removeObject(forKey: Self.sessionKey)
            return
        }
        defaults.set(data, forKey: Self.sessionKey)
    }
}

enum PingCadence {
    static let interval: TimeInterval = 20
    static let distance: CLLocationDistance = 15

    static func isDue(now: Date, fix: CLLocation, last: (at: Date, location: CLLocation)?) -> Bool {
        guard let last else { return true }
        return now.timeIntervalSince(last.at) >= interval || fix.distance(from: last.location) >= distance
    }
}
