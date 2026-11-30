import SwiftUI

struct RemindersCard: View {
    let reminders: [Reminder]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Eyebrow("Reminders")
            ForEach(reminders) { reminder in
                HStack(alignment: .top, spacing: 12) {
                    Image(systemName: reminder.kind.symbol)
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(reminder.kind.color.mix(with: .primary, by: 0.2))
                        .frame(width: 30, height: 30)
                        .background(reminder.kind.color.opacity(0.16), in: .circle)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(reminder.message)
                            .font(.subheadline)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(dueText(reminder))
                            .font(.data(.caption))
                            .foregroundStyle(.secondary)
                    }
                }
                .accessibilityElement(children: .combine)
            }
        }
        .card()
    }

    private func dueText(_ reminder: Reminder) -> String {
        guard let due = reminder.due else { return reminder.kind.title }
        let date = due.formatted(.dateTime.month(.abbreviated).day().year())
        let relative = due.formatted(.relative(presentation: .named))
        return "\(reminder.kind.title) on \(date) (\(relative))"
    }
}

extension Reminder.Kind {
    var title: String {
        switch self {
        case .revisitResprout: "Resprout check"
        case .seasonal: "Seasonal"
        case .fruiting: "Fruiting"
        }
    }

    var symbol: String {
        switch self {
        case .revisitResprout: "arrow.trianglehead.2.clockwise"
        case .seasonal: "leaf.fill"
        case .fruiting: "circle.grid.cross.fill"
        }
    }

    var color: Color {
        switch self {
        case .revisitResprout: Palette.knotweed
        case .seasonal: Palette.burningBush
        case .fruiting: Palette.bittersweet
        }
    }
}
