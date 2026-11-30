import SwiftUI

struct JoinWorkdayView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @State private var code = ""
    @FocusState private var isCodeFocused: Bool

    private var live: LiveStore { services.live }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text("Join your crew’s workday to get your stops, check them off, share your location, and message the leader.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                joinCard
                MyWorkdaysCard()
                practiceCard
                NavigationLink(value: WorkdayRoute.planPreview) {
                    HStack(spacing: 12) {
                        Image(systemName: "point.topleft.down.to.point.bottomright.curvepath")
                            .font(.title3)
                            .foregroundStyle(Color.accent)
                            .frame(width: 36)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Example plan").font(.headline)
                            Text("How the planner splits the crew into groups and plans their day")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Image(systemName: "chevron.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(.tertiary)
                    }
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .card(padding: 14)
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Color.canvas)
        .scrollDismissesKeyboard(.interactively)
        .displayNavigationTitle("Workday")
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                SyncStatusButton()
            }
        }
        .refreshable {
            await live.refreshMyWorkdays()
            await live.refreshRoster()
        }
        .task {
            await live.refreshRoster()
            await live.refreshMyWorkdays()
        }
        .onChange(of: live.codePrompt) { _, prompt in
            if prompt != nil { isCodeFocused = true }
        }
        .task(id: router.pendingJoinCode) {
            guard let pending = router.pendingJoinCode else { return }
            code = pending
            await live.join(code: pending)
            router.pendingJoinCode = nil
        }
    }

    private var joinCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Eyebrow("Join with a code")
            HStack(spacing: 10) {
                TextField("Join code", text: $code)
                    .font(.data(.title3, weight: .semibold))
                    .textInputAutocapitalization(.characters)
                    .autocorrectionDisabled()
                    .submitLabel(.join)
                    .focused($isCodeFocused)
                    .onSubmit(join)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                    .background(.background.opacity(0.55), in: .rect(cornerRadius: 14))
                Button(action: join) {
                    if live.isJoining {
                        ProgressView()
                    } else {
                        Text("Join")
                    }
                }
                .buttonStyle(.glassProminent)
                .controlSize(.large)
                .disabled(code.trimmingCharacters(in: .whitespaces).isEmpty || live.isJoining)
            }
            if let error = live.joinError {
                Label(error, systemImage: "exclamationmark.circle")
                    .font(.footnote)
                    .foregroundStyle(Palette.inspect.mix(with: .primary, by: 0.35))
                    .fixedSize(horizontal: false, vertical: true)
            } else if let prompt = live.codePrompt {
                Label("Enter the join code for \(prompt.title ?? "this workday"). Your leader has it.", systemImage: "key")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Color.accent)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Text("Your leader shares the code (or a QR link) when the workday is published.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .card()
    }

    private var practiceCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Eyebrow("New here?")
            Text("Try a practice workday on today’s sample plan, live on this phone, with a pretend crew and lead steward. Nothing is saved or sent.")
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)
            Button("Start a practice workday", systemImage: "figure.walk.motion") {
                Task { await live.startPractice() }
            }
            .buttonStyle(.glass)
        }
        .card()
    }

    private func join() {
        isCodeFocused = false
        Task { await live.join(code: code) }
    }
}

private struct MyWorkdaysCard: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router

    private var live: LiveStore { services.live }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Eyebrow("My workdays")
                Spacer()
                Button {
                    router.isSettingsPresented = true
                } label: {
                    Label("as \(live.name(of: services.settings.volunteerID))", systemImage: "person.crop.circle")
                        .font(.caption.weight(.semibold))
                }
                .buttonStyle(.plain)
                .foregroundStyle(Color.accent)
            }
            if live.isLoadingWorkdays, live.myWorkdays.isEmpty {
                ProgressView().frame(maxWidth: .infinity)
            } else if live.myWorkdays.isEmpty {
                Text(live.myWorkdaysError ?? "No workdays for you yet. When a coordinator publishes one with you on the crew, it shows up here.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(live.myWorkdays) { workday in
                WorkdayRow(workday: workday, propertyNames: workday.propertyIDs.compactMap { services.atlas.property(id: $0)?.name }) {
                    Task { await live.join(workday) }
                }
            }
        }
        .card()
    }
}

private struct WorkdayRow: View {
    let workday: Workday
    let propertyNames: [String]
    let onJoin: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(workday.title ?? "Workday").font(.headline)
                    WorkdayStatusPill(status: workday.status)
                }
                Text(workday.startDate.map { Format.dayAndTime($0) } ?? workday.date)
                    .font(.data(.caption))
                    .foregroundStyle(.secondary)
                if !propertyNames.isEmpty {
                    Text(propertyNames.joined(separator: " & "))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            Spacer(minLength: 8)
            Button("Join", action: onJoin)
                .buttonStyle(.glass)
                .disabled(workday.status == .done)
        }
    }
}

struct WorkdayStatusPill: View {
    let status: Workday.Status

    var body: some View {
        HStack(spacing: 5) {
            if status == .live {
                Circle()
                    .fill(Palette.burningBush)
                    .frame(width: 7, height: 7)
                    .phaseAnimator([1.0, 0.35]) { dot, opacity in dot.opacity(opacity) } animation: { _ in .easeInOut(duration: 0.9) }
            }
            Text(title)
        }
        .font(.caption2.weight(.bold))
        .textCase(.uppercase)
        .tracking(0.6)
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .foregroundStyle(status == .live ? Palette.burningBush.mix(with: .primary, by: 0.15) : .secondary)
        .background((status == .live ? Palette.burningBush : Color.secondary).opacity(0.14), in: .capsule)
    }

    private var title: String {
        switch status {
        case .draft: "Draft"
        case .published: "Published"
        case .live: "Live"
        case .done: "Ended"
        }
    }
}
