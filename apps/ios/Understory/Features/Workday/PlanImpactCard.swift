import SwiftUI

struct PlanImpactCard: View {
    let plan: PlanResponse
    let crewSize: Int

    @State private var revealed = false

    var body: some View {
        let prevented = plan.metrics.preventedM2Over5Years
        let groups = plan.day?.groups ?? plan.routes.count
        VStack(alignment: .leading, spacing: 6) {
            Eyebrow("\(crewSize) \(crewSize == 1 ? "volunteer" : "volunteers") in \(groups) \(groups == 1 ? "group" : "groups")")
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(Format.area(revealed ? prevented : 0))
                    .font(.data(.largeTitle, weight: .semibold))
                    .contentTransition(.numericText(value: revealed ? prevented : 0))
                Text("m²")
                    .font(.data(.title3))
                    .foregroundStyle(.secondary)
            }
            .padding(.top, 4)
            Text("of future spread prevented over five years")
                .font(.subheadline)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .card()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(Format.area(prevented)) square meters of future spread prevented over five years")
        .onAppear {
            withAnimation(.smooth(duration: 1.1)) { revealed = true }
        }
    }
}
