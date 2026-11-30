import SwiftData
import SwiftUI

struct AssignmentView: View {
    let session: LiveStore.Session
    @Environment(AppServices.self) private var services
    @Query private var patches: [Patch]
    @State private var isChatOpen = false
    @State private var isConfirmingLeave = false

    private var live: LiveStore { services.live }

    private var patchesByID: [String: Patch] {
        Dictionary(patches.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
    }

    var body: some View {
        let byID = patchesByID
        let workday = session.workday
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                AssignmentHeader(session: session, leaderName: live.name(of: session.leaderID), connection: live.connection)
                if let error = live.actionError {
                    ErrorBanner(message: error) { live.actionError = nil }
                }
                if workday.status == .live {
                    LocationShareCard(isOn: Binding { session.sharesLocation } set: { live.setSharing($0) },
                                      isSharing: live.isSharingLocation, access: services.location.access)
                }
                MessageLeaderCard(session: session, leaderName: live.name(of: session.leaderID)) { isChatOpen = true }
                if let progress = session.progress {
                    TeamProgressCard(progress: progress, name: live.name(of:), me: session.volunteerID,
                                     isDemo: session.sawDemoActivity, isPractice: session.isPractice)
                }
                stops(byID: byID)
                if workday.status == .done {
                    Label(workday.endedAt.map { "Ended by the lead steward at \(Format.clockAm(workday.onWorkdayClock($0))). Thank you for coming out!" }
                          ?? "This workday has ended. Thank you for coming out!", systemImage: "checkmark.seal")
                        .font(.subheadline.weight(.semibold))
                        .card(tint: Palette.safe.opacity(0.12))
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Color.canvas)
        .refreshable { await live.refresh() }
        .displayNavigationTitle(workday.title ?? "Workday")
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                SyncStatusButton()
            }
            if live.isSharingLocation {
                ToolbarItem(placement: .topBarTrailing) {
                    SharingIndicator()
                }
            }
            ToolbarItem(placement: .topBarTrailing) {
                Menu("Workday", systemImage: "ellipsis") {
                    Button("Refresh", systemImage: "arrow.clockwise") { Task { await live.refresh() } }
                    NavigationLink(value: WorkdayRoute.planPreview) {
                        Label("Example plan", systemImage: "point.topleft.down.to.point.bottomright.curvepath")
                    }
                    Button("Leave workday", systemImage: "rectangle.portrait.and.arrow.right", role: .destructive) {
                        isConfirmingLeave = true
                    }
                }
            }
        }
        .confirmationDialog("Leave this workday on this phone?", isPresented: $isConfirmingLeave, titleVisibility: .visible) {
            Button("Leave workday", role: .destructive) { live.leave() }
        } message: {
            Text(session.isPractice ? "The practice run ends." : "Location sharing stops. You can join again with the code.")
        }
        .sheet(isPresented: $isChatOpen) {
            WorkdayChatView()
        }
        .onChange(of: live.isChatRequested, initial: true) { _, requested in
            guard requested else { return }
            live.isChatRequested = false
            isChatOpen = true
        }
    }

    @ViewBuilder
    private func stops(byID: [String: Patch]) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Text(session.route.map { $0.members.count > 1 ? "Your group’s stops" : "Your stops" } ?? "Your stops")
                    .font(.display(.title3))
                Spacer()
                if let route = session.route, !route.stops.isEmpty {
                    let done = route.stops.count { [.done, .skipped].contains(session.state(of: $0.patchID)) }
                    Text("\(done) of \(route.stops.count)")
                        .font(.data(.caption))
                        .foregroundStyle(.secondary)
                        .contentTransition(.numericText())
                }
            }
            if let route = session.route, route.members.count > 1 {
                let teammates = route.members.filter { $0.volunteerID != session.volunteerID }.map(\.name)
                Text("\(route.groupName), with \(teammates.formatted(.list(type: .and))). You walk and work together, and anyone can check a stop off.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            if let route = session.route, !route.stops.isEmpty {
                RouteMapView(route: route, groupIndex: session.workday.plan?.routes.firstIndex { $0.groupID == route.groupID } ?? 0,
                             patches: byID, fallback: session.workday.patches ?? session.workday.assignment?.patches ?? [])
                    .frame(height: 220)
                    .clipShape(.rect(cornerRadius: 26))
                if session.workday.status == .published {
                    Label("You can check stops off once \(live.name(of: session.leaderID)) starts the workday.", systemImage: "clock")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                ForEach(route.stops, id: \.patchID) { stop in
                    let point = session.workday.patchPoint(stop.patchID)
                    AssignmentStopCard(
                        stop: stop,
                        patch: byID[stop.patchID],
                        fallbackSpecies: point?.species,
                        planned: session.workday.plan?.task(for: stop.patchID),
                        propertyName: session.workday.propertyIDs.count > 1
                            ? services.atlas.property(id: byID[stop.patchID]?.propertyID ?? point?.propertyID)?.name : nil,
                        start: session.workday.startDate,
                        state: session.state(of: stop.patchID),
                        isWaiting: session.pendingTasks[stop.patchID] != nil,
                        canAct: session.workday.status == .live,
                        skills: live.groupSkills
                    ) { state in
                        live.set(state, for: stop)
                    }
                }
            } else {
                Text("You have no stops in this plan. Check in with \(live.name(of: session.leaderID)) for a job.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .card(padding: 14)
            }
        }
    }
}

private struct AssignmentHeader: View {
    let session: LiveStore.Session
    let leaderName: String
    let connection: LiveStore.Connection

    var body: some View {
        let workday = session.workday
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                WorkdayStatusPill(status: workday.status)
                if session.isPractice {
                    TagPill(title: "Practice", symbol: "figure.walk.motion")
                } else if session.sawDemoActivity {
                    TagPill(title: "Demo replay", symbol: "play.circle")
                }
                Spacer()
                ConnectionLabel(connection: connection)
            }
            Text([workday.startDate.map { Format.dayAndTime($0, wide: true) } ?? workday.date, "led by \(leaderName)"].joined(separator: ", "))
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
    }
}

private struct ConnectionLabel: View {
    let connection: LiveStore.Connection

    var body: some View {
        Group {
            switch connection {
            case .live: Label("Live", systemImage: "dot.radiowaves.left.and.right")
            case .connecting: Label("Connecting…", systemImage: "antenna.radiowaves.left.and.right")
            case .reconnecting, .offline: Label("Offline, retrying", systemImage: "wifi.slash")
            case .closed(let reason): Label(reason, systemImage: "exclamationmark.triangle")
            }
        }
        .font(.caption2.weight(.semibold))
        .foregroundStyle(.secondary)
        .lineLimit(1)
    }
}

struct TagPill: View {
    let title: String
    let symbol: String

    var body: some View {
        Label(title, systemImage: symbol)
            .font(.caption2.weight(.bold))
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .foregroundStyle(Palette.inspect.mix(with: .primary, by: 0.45))
            .background(Palette.inspect.opacity(0.16), in: .capsule)
    }
}

struct SharingIndicator: View {
    var body: some View {
        Label("Sharing location", systemImage: "location.fill")
            .labelStyle(.iconOnly)
            .font(.footnote.weight(.semibold))
            .foregroundStyle(Color.accent)
            .symbolEffect(.pulse, options: .repeat(.continuous))
            .accessibilityLabel("Sharing your location with the leader")
    }
}

private struct ErrorBanner: View {
    let message: String
    let onDismiss: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(Palette.inspect)
            Text(message)
                .font(.footnote)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 4)
            Button("Dismiss", systemImage: "xmark", action: onDismiss)
                .labelStyle(.iconOnly)
                .font(.footnote.weight(.semibold))
                .buttonStyle(.plain)
                .foregroundStyle(.secondary)
        }
        .card(tint: Palette.inspect.opacity(0.12), padding: 12)
    }
}

private struct LocationShareCard: View {
    @Binding var isOn: Bool
    let isSharing: Bool
    let access: LocationService.Access

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: $isOn) {
                Text("Share my location with the leader until this workday ends.")
                    .font(.subheadline.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
            }
            .tint(Color.accent)
            .disabled(access == .denied)
            Group {
                if access == .denied {
                    Text("Location is off for Understory. Turn it on in Settings to share.")
                } else if isSharing {
                    Label("Sharing about every 20 seconds while Understory is open. Only the leader and coordinator see it.",
                          systemImage: "location.fill")
                } else {
                    Text("Only the leader and coordinator see it, and it stops by itself when the workday ends.")
                }
            }
            .font(.footnote)
            .foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        .card()
        .animation(.snappy, value: isSharing)
    }
}

private struct MessageLeaderCard: View {
    let session: LiveStore.Session
    let leaderName: String
    let onOpen: () -> Void

    var body: some View {
        let last = session.thread.last
        Button(action: onOpen) {
            HStack(spacing: 12) {
                Image(systemName: "bubble.left.and.text.bubble.right.fill")
                    .font(.title3)
                    .foregroundStyle(.white)
                    .frame(width: 42, height: 42)
                    .background(Color.accent, in: .circle)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Message \(leaderName)").font(.headline)
                    Text(last.map { ($0.fromID == session.volunteerID ? "You: " : "") + ($0.body.isEmpty ? "Photo" : $0.body) }
                        ?? "Need help, found something, running late?")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
                Spacer(minLength: 6)
                if session.unreadCount > 0 {
                    Text("\(session.unreadCount)")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(Palette.burningBush, in: .capsule)
                }
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.tertiary)
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .card(padding: 14)
        .accessibilityHint("Opens the chat with the workday leader")
    }
}
