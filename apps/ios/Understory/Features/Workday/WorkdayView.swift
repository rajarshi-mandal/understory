import SwiftData
import SwiftUI

struct WorkdayView: View {
    @Environment(AppServices.self) private var services

    var body: some View {
        NavigationStack {
            Group {
                if let session = services.live.session {
                    AssignmentView(session: session)
                } else {
                    JoinWorkdayView()
                }
            }
            .navigationDestination(for: String.self) { PatchDetailView(patchID: $0) }
            .navigationDestination(for: WorkdayRoute.self) { route in
                switch route {
                case .planPreview: PlanPreviewView()
                }
            }
        }
    }
}

enum WorkdayRoute: Hashable {
    case planPreview
}

struct PlanPreviewView: View {
    @Environment(AppServices.self) private var services
    @Environment(\.modelContext) private var modelContext
    @Query private var patches: [Patch]
    @State private var loggedCount = 0
    @State private var shownGroupID: String?
    @State private var askedAt: Date?

    private var model: WorkdayModel { services.workday }

    private var patchesByID: [String: Patch] {
        Dictionary(patches.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    }

    var body: some View {
        let settings = services.settings
        let route = shownGroupID.flatMap(model.route(group:)) ?? model.route(for: settings.volunteerID)
        let byID = patchesByID
        let skills = route.map(model.skills(of:)) ?? []

        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                header
                PlanImpactCard(plan: model.plan, crewSize: model.request.volunteers.count)
                if model.plan.routes.count > 1 {
                    Picker("Group", selection: Binding { route?.groupID ?? "" } set: { shownGroupID = $0 }) {
                        ForEach(model.plan.routes, id: \.groupID) { group in
                            Text(group.groupName).tag(group.groupID)
                        }
                    }
                    .pickerStyle(.segmented)
                }
                if let route {
                    let groupIndex = model.plan.routes.firstIndex { $0.groupID == route.groupID } ?? 0
                    RouteMapView(route: route, groupIndex: groupIndex, patches: byID)
                        .frame(height: 250)
                        .clipShape(.rect(cornerRadius: 26))
                        .id(route.groupID)
                    let stops = route.stops.map { stop in
                        let planned = model.plan.task(for: stop.patchID)
                        return (stop: stop, patch: byID[stop.patchID], planned: planned,
                                tasks: byID[stop.patchID].map {
                                    WorkdayTask.tasks(for: stop, species: $0.species, skills: skills, method: planned?.removalMethod)
                                } ?? [])
                    }
                    let names = route.members.map(\.name)
                    let grouped = route.members.count > 1
                    if stops.isEmpty {
                        EmptyRoute(name: grouped ? route.groupName : names.joined(), assigned: model.plan.selectedPatchIDs.count)
                    } else {
                        RouteProgress(title: grouped ? route.groupName : "\(names.joined())’s route",
                                      members: grouped ? names.joined(separator: ", ") : nil, color: Palette.route(groupIndex),
                                      tasks: stops.flatMap(\.tasks), isDone: isDone)
                    }
                    let splitsAcrossProperties = model.request.propertyIDs.count > 1
                    ForEach(stops, id: \.stop.patchID) { entry in
                        StopCard(stop: entry.stop, patch: entry.patch, planned: entry.planned,
                                 propertyName: splitsAcrossProperties ? services.atlas.property(id: entry.patch?.propertyID)?.name : nil,
                                 startTime: model.startTime, tasks: entry.tasks, isDone: isDone, onComplete: complete)
                    }
                }
                if let ending = endOfDay {
                    VStack(alignment: .leading, spacing: 8) {
                        Eyebrow("End of the day")
                        Text(ending)
                            .font(.subheadline)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .card(padding: 14)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Color.canvas)
        .refreshable { await model.refresh(from: settings.serverURL) }
        .navigationTitle("Example plan")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                if model.isRefreshing {
                    ProgressView()
                        .onAppear { askedAt = .now }
                } else {
                    Button("Ask the planner", systemImage: "arrow.clockwise") {
                        Task { await model.refresh(from: settings.serverURL) }
                    }
                }
            }
        }
        .sensoryFeedback(.success, trigger: loggedCount)
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(model.startTime.formatted(.dateTime.weekday(.wide).month(.wide).day()))
                .font(.display(.title2))
            Text(subtitle)
                .font(.subheadline)
                .foregroundStyle(.secondary)
            Group {
                if model.isRefreshing {
                    PlanningNote(since: askedAt ?? .now)
                } else if let error = model.refreshError {
                    Label(error, systemImage: "wifi.slash")
                        .foregroundStyle(Palette.inspect.mix(with: .primary, by: 0.3))
                } else {
                    switch model.source {
                    case .sample:
                        Label("Sample plan. Pull down to ask the planner.", systemImage: "doc.text.magnifyingglass")
                    case .planner(let date):
                        Label("From the planner, \(date.formatted(.relative(presentation: .named)))", systemImage: "checkmark.icloud")
                    }
                }
            }
            .font(.caption.weight(.medium))
            .foregroundStyle(.secondary)
        }
    }

    private var subtitle: String {
        let places = model.request.propertyIDs.compactMap { services.atlas.property(id: $0)?.name }
        let hours = Double(model.request.minutesAvailable) / 60
        let span = hours == 1 ? "1 hour" : "\(hours.formatted(.number.precision(.fractionLength(0...1)))) hours"
        let parts = [places.joined(separator: " & "), "\(model.request.volunteers.count) volunteers", span]
        return parts.filter { !$0.isEmpty }.joined(separator: ", ")
    }

    private var endOfDay: String? {
        guard let day = model.plan.day else { return nil }
        let at = { (minute: Double) in Format.clockAm(model.startTime.addingTimeInterval(minute * 60)) }
        if let pile = day.sites.first(where: { $0.loadingMinutes > 0 }) {
            return "Everyone meets at the trailhead at \(at(pile.lastReturnMinute)), brings in the brush piles, and loads the dumpster "
                + "together (\(max(1, Int(pile.loadingMinutes.rounded()))) min), done at \(at(day.endMinute))."
        }
        return "Everyone is back at the trailhead by \(at(day.endMinute))."
    }

    private func isDone(_ task: WorkdayTask) -> Bool {
        patches.first { $0.id == task.patchID }?.visits.contains {
            $0.action == task.action && Calendar.current.isDateInToday($0.at)
        } ?? false
    }

    private func complete(_ task: WorkdayTask) {
        let ids = task.patchIDs.isEmpty ? [task.patchID] : task.patchIDs
        let spot = ids.compactMap { id in patches.first { $0.id == id } }
        guard spot.first?.id == task.patchID else { return }
        let share = max(task.personMinutes / spot.count, 1)
        for (index, patch) in spot.enumerated() {
            let minutes = index == 0 ? max(task.personMinutes - share * (spot.count - 1), 1) : share
            let visit = Visit(action: task.action, effortPersonMinutes: minutes, notes: "Workday \(model.request.date): \(task.title)")
            patch.visits.append(visit)
            patch.record(task.action, cleared: false)
            modelContext.saveOrLog()
            services.sync.queueUpsert(of: patch)
            services.sync.queueUpsert(of: visit)
        }
        loggedCount += 1
    }
}

private struct PlanningNote: View {
    let since: Date

    var body: some View {
        TimelineView(.periodic(from: since, by: 1)) { context in
            let seconds = max(0, Int(context.date.timeIntervalSince(since)))
            HStack(spacing: 6) {
                Text(seconds < 30 ? "Crunching the numbers… (around 20 seconds)" : "Still working, the server may be busy with another visitor’s plan.")
                Text("\(seconds) s")
                    .monospacedDigit()
            }
        }
    }
}

private struct EmptyRoute: View {
    let name: String
    let assigned: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("No stops for \(name) today")
                .font(.display(.headline))
            Text(assigned == 0
                 ? "Nothing on these properties fits the day yet."
                 : "The other groups cover all \(assigned) selected patches. Pull down to replan once more patches are mapped.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .card(padding: 14)
    }
}

private struct RouteProgress: View {
    let title: String
    let members: String?
    let color: Color
    let tasks: [WorkdayTask]
    let isDone: (WorkdayTask) -> Bool

    var body: some View {
        let done = tasks.filter(isDone)
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Circle()
                    .fill(color)
                    .frame(width: 10, height: 10)
                Text(title)
                    .font(.display(.headline))
                if let members {
                    Text(members)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            ProgressView(value: Double(done.count), total: Double(max(tasks.count, 1)))
                .tint(color)
            Text("\(done.count) of \(tasks.count) tasks")
                .font(.data(.caption))
                .foregroundStyle(.secondary)
                .contentTransition(.numericText())
        }
        .card(padding: 14)
        .animation(.snappy, value: done.count)
    }
}
