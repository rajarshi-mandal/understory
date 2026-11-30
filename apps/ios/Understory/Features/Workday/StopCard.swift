import SwiftUI

struct StopCard: View {
    let stop: PlanResponse.Stop
    let patch: Patch?
    var planned: PlanResponse.CandidateTask? = nil
    let propertyName: String?
    let startTime: Date
    let tasks: [WorkdayTask]
    let isDone: (WorkdayTask) -> Bool
    let onComplete: (WorkdayTask) -> Void

    private var stopTitle: String {
        let name = patch?.species.commonName ?? "Patch"
        return stop.allPatchIDs.count > 1 ? "\(name) ×\(stop.allPatchIDs.count)" : name
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            NavigationLink(value: stop.patchID) {
                HStack(spacing: 12) {
                    if let patch {
                        SpeciesSwatch(species: patch.species, size: 22)
                            .frame(width: StopBadge.width)
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        Text(stopTitle)
                            .font(.display(.title3))
                            .foregroundStyle(.primary)
                        Text([propertyName, patch?.areaM2.map { "\(Format.area($0)) m²" }].compactMap { $0 }.joined(separator: ", "))
                            .font(.data(.caption))
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .minimumScaleFactor(0.85)
                        if let value = stop.valueM2 {
                            Label("Prevents \(Format.area(value)) m²", systemImage: "leaf.arrow.trianglehead.clockwise")
                                .font(.data(.caption, weight: .semibold))
                                .foregroundStyle(Color.accent)
                                .lineLimit(1)
                                .minimumScaleFactor(0.8)
                        }
                    }
                    Spacer()
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(Format.clock(startTime, plus: stop.arriveMinute))
                            .font(.data(.subheadline, weight: .semibold))
                            .foregroundStyle(.primary)
                        Text(Format.duration(minutes: stop.workMinutes))
                            .font(.data(.caption))
                            .foregroundStyle(.secondary)
                    }
                }
            }
            .buttonStyle(.plain)
            .disabled(patch == nil)

            if let method = planned?.removalMethod {
                RemovalMethodLabel(method: method, requiredSkill: planned?.requiredSkill)
                    .padding(.leading, patch == nil ? 0 : StopBadge.width + 12)
            }

            Divider()

            ForEach(tasks) { task in
                TaskRow(task: task, isDone: isDone(task)) { onComplete(task) }
            }
        }
        .card()
    }
}

private struct TaskRow: View {
    let task: WorkdayTask
    let isDone: Bool
    let onComplete: () -> Void

    var body: some View {
        Button(action: onComplete) {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: isDone ? "checkmark.circle.fill" : "circle")
                    .font(.title3)
                    .foregroundStyle(isDone ? AnyShapeStyle(Palette.safe) : AnyShapeStyle(.secondary))
                    .contentTransition(.symbolEffect(.replace))
                VStack(alignment: .leading, spacing: 2) {
                    Text(task.title)
                        .font(.subheadline)
                        .foregroundStyle(isDone ? .secondary : .primary)
                        .fixedSize(horizontal: false, vertical: true)
                    if let caution = task.caution {
                        Text(caution)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 8)
                Text(isDone ? "Logged" : "\(task.minutes) min")
                    .font(.data(.caption))
                    .foregroundStyle(isDone ? AnyShapeStyle(Palette.safe) : AnyShapeStyle(.secondary))
            }
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .disabled(isDone)
        .accessibilityLabel(task.title)
        .accessibilityValue(isDone ? "Logged" : "\(task.minutes) minutes, not done")
        .accessibilityHint(isDone ? "" : "Logs a \(task.action.title.lowercased()) visit for this patch")
    }
}

struct RemovalMethodLabel: View {
    let method: RemovalMethod
    let requiredSkill: VolunteerSkill?

    var body: some View {
        Label(method.title(requiredSkill: requiredSkill), systemImage: method.symbol)
            .font(.footnote.weight(.semibold))
            .foregroundStyle(Color.accent)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Color.accent.opacity(0.12), in: .capsule)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityLabel("Method: \(method.title(requiredSkill: requiredSkill))")
    }
}
