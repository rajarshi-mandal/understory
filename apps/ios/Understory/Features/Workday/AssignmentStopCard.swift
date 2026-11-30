import SwiftUI

struct AssignmentStopCard: View {
    let stop: PlanResponse.Stop
    let patch: Patch?
    var fallbackSpecies: Species? = nil
    var planned: PlanResponse.CandidateTask? = nil
    let propertyName: String?
    let start: Date?
    let state: TaskStatus.State
    let isWaiting: Bool
    let canAct: Bool
    let skills: Set<VolunteerSkill>
    let onChange: (TaskStatus.State) -> Void

    @Environment(\.dynamicTypeSize) private var dynamicTypeSize

    private var isStacked: Bool { dynamicTypeSize >= .xxLarge }

    private var stopTitle: String {
        let name = (patch?.species ?? fallbackSpecies)?.commonName ?? "Patch"
        return stop.allPatchIDs.count > 1 ? "\(name) ×\(stop.allPatchIDs.count)" : name
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            NavigationLink(value: stop.patchID) {
                HStack(spacing: 12) {
                    if let species = patch?.species ?? fallbackSpecies {
                        SpeciesSwatch(species: species, size: 22)
                            .frame(width: StopBadge.width)
                            .opacity(state == .skipped ? 0.45 : 1)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        Text(stopTitle)
                            .font(.display(.title3))
                            .foregroundStyle(.primary)
                            .strikethrough(state == .skipped, color: .secondary)
                        if let propertyName {
                            Text(propertyName)
                                .font(.data(.caption))
                                .foregroundStyle(.secondary)
                                .lineLimit(isStacked ? 2 : 1)
                        }
                        if let value = stop.valueM2 {
                            Text("Prevents \(Format.area(value)) m² over five years")
                                .font(.data(.caption, weight: .semibold))
                                .foregroundStyle(Color.accent)
                                .lineLimit(isStacked ? 2 : 1)
                                .minimumScaleFactor(0.8)
                        }
                        if isStacked {
                            Text([start.map { Format.clock($0, plus: stop.arriveMinute) }, Format.duration(minutes: stop.workMinutes)]
                                .compactMap { $0 }.joined(separator: ", "))
                                .font(.data(.subheadline, weight: .semibold))
                                .foregroundStyle(.primary)
                                .padding(.top, 2)
                        }
                    }
                    Spacer(minLength: 0)
                    if !isStacked {
                        VStack(alignment: .trailing, spacing: 2) {
                            if let start {
                                Text(Format.clock(start, plus: stop.arriveMinute))
                                    .font(.data(.subheadline, weight: .semibold))
                                    .foregroundStyle(.primary)
                            }
                            Text(Format.duration(minutes: stop.workMinutes))
                                .font(.data(.caption))
                                .foregroundStyle(.secondary)
                        }
                        .fixedSize()
                    }
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .disabled(patch == nil)

            if let method = planned?.removalMethod {
                RemovalMethodLabel(method: method, requiredSkill: planned?.requiredSkill)
                    .padding(.leading, (patch?.species ?? fallbackSpecies) == nil ? 0 : StopBadge.width + 12)
                    .opacity(state == .skipped ? 0.45 : 1)
            }

            if let species = patch?.species ?? fallbackSpecies, state != .done, state != .skipped {
                Text(Treatment.for(species, method: planned?.removalMethod, skills: skills).method)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack(spacing: 10) {
                StopStatePill(state: state)
                if isWaiting {
                    Image(systemName: "clock.arrow.circlepath")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .accessibilityLabel("Waiting to send")
                }
                Spacer(minLength: 6)
                actions
            }
        }
        .card(tint: tint)
        .animation(.snappy, value: state)
        .sensoryFeedback(.success, trigger: state) { _, new in new == .done }
        .sensoryFeedback(.impact(weight: .light), trigger: state) { _, new in new == .inProgress }
    }

    @ViewBuilder
    private var actions: some View {
        GlassEffectContainer(spacing: 8) {
            HStack(spacing: 8) {
                switch state {
                case .pending:
                    Button("Skip") { onChange(.skipped) }
                        .buttonStyle(.glass)
                    Button("Start", systemImage: "play.fill") { onChange(.inProgress) }
                        .buttonStyle(.glassProminent)
                        .tint(patch?.species.buttonTint ?? Color.accent)
                case .inProgress:
                    Button("Skip") { onChange(.skipped) }
                        .buttonStyle(.glass)
                    Button("Done", systemImage: "checkmark") { onChange(.done) }
                        .buttonStyle(.glassProminent)
                        .tint(Palette.safe)
                case .done, .skipped:
                    Button("Reopen", systemImage: "arrow.uturn.backward") { onChange(.pending) }
                        .buttonStyle(.glass)
                        .labelStyle(.iconOnly)
                        .accessibilityLabel("Reopen this stop")
                }
            }
            .controlSize(.small)
        }
        .disabled(!canAct)
    }

    private var tint: Color? {
        switch state {
        case .inProgress: (patch?.species.color ?? Color.accent).opacity(0.1)
        case .done: Palette.safe.opacity(0.1)
        case .pending, .skipped: nil
        }
    }
}

struct StopStatePill: View {
    let state: TaskStatus.State

    var body: some View {
        Label(title, systemImage: symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(color.mix(with: .primary, by: 0.25))
            .padding(.horizontal, 9)
            .padding(.vertical, 4)
            .background(color.opacity(0.15), in: .capsule)
            .contentTransition(.symbolEffect(.replace))
    }

    private var title: String {
        switch state {
        case .pending: "To do"
        case .inProgress: "Working"
        case .done: "Done"
        case .skipped: "Skipped"
        }
    }

    private var symbol: String {
        switch state {
        case .pending: "circle"
        case .inProgress: "figure.walk"
        case .done: "checkmark.circle.fill"
        case .skipped: "forward.fill"
        }
    }

    private var color: Color {
        switch state {
        case .pending: .secondary
        case .inProgress: Palette.inspect
        case .done: Palette.safe
        case .skipped: .secondary
        }
    }
}
