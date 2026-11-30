import SwiftUI

struct TeamProgressCard: View {
    let progress: WorkdayProgress
    let name: (String?) -> String
    let me: String
    let isDemo: Bool
    let isPractice: Bool

    private var prevented: (done: Double, total: Double) {
        let planned = progress.preventedM2Planned
        let total = progress.preventedM2PlannedJoint ?? planned
        return (planned > 0 ? progress.preventedM2Done / planned * total : 0, total)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Eyebrow("Team progress")
                Spacer()
                if let updated = progress.updatedAt {
                    Text(updated, format: .relative(presentation: .named))
                        .font(.data(.caption2))
                        .foregroundStyle(.tertiary)
                }
            }
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("\(progress.tasksDone)")
                    .font(.data(.largeTitle, weight: .semibold))
                    .monospacedDigit()
                    .contentTransition(.numericText(value: Double(progress.tasksDone)))
                    .lineLimit(1)
                    .fixedSize()
                Text("of \(progress.tasksTotal) stops done" + (progress.tasksInProgress > 0 ? ", \(progress.tasksInProgress) underway" : ""))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ProgressView(value: Double(progress.tasksDone), total: Double(max(progress.tasksTotal, 1)))
                .tint(Color.accent)
            Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 12) {
                GridRow {
                    MetricView(label: "Prevented", value: Format.compactArea(prevented.done), unit: "m²",
                               spokenValue: Format.area(prevented.done))
                        .frame(maxWidth: .infinity, alignment: .leading)
                    MetricView(label: "Worked", value: Format.duration(minutes: Int(progress.personMinWorked.rounded())))
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                GridRow {
                    MetricView(label: "Walked", value: progress.walkM > 0 ? Format.length(progress.walkM / 1000) : "—",
                               unit: progress.walkM > 0 ? "km" : nil)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                }
            }
            if !progress.perVolunteer.isEmpty {
                ScrollView(.horizontal) {
                    HStack(spacing: 8) {
                        ForEach(progress.perVolunteer, id: \.volunteerID) { volunteer in
                            HStack(spacing: 6) {
                                Text(volunteer.volunteerID == me ? "You" : name(volunteer.volunteerID))
                                    .font(.caption.weight(.semibold))
                                Text("\(volunteer.done)/\(volunteer.total)")
                                    .font(.data(.caption))
                                    .foregroundStyle(.secondary)
                                    .contentTransition(.numericText())
                            }
                            .padding(.horizontal, 10)
                            .padding(.vertical, 6)
                            .background(.background.opacity(0.4), in: .capsule)
                        }
                    }
                }
                .scrollIndicators(.hidden)
            }
            Text("\(Format.area(prevented.done)) of \(Format.area(prevented.total)) m² prevented so far.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .contentTransition(.numericText())
            if isPractice || isDemo {
                Label(isPractice ? "This is practice, so the rest of the crew is pretend." : "Includes demo replay activity.",
                      systemImage: isPractice ? "figure.walk.motion" : "play.circle")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .card()
        .animation(.snappy, value: progress)
    }
}
