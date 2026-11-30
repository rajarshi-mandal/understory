import SwiftUI

struct DecisionCard: View {
    let classification: Classification
    let isPreview: Bool
    let isFollowUp: Bool
    var skills: Set<VolunteerSkill> = []

    private var decision: Decision { classification.decision }
    private var verdict: Verdict { decision.verdict }
    private var tint: Color { verdict.tint(for: decision.label) }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            header
            VStack(alignment: .leading, spacing: 2) {
                Text(decision.label.commonName)
                    .font(.display(.title2))
                if !decision.label.scientificName.isEmpty {
                    Text(decision.label.scientificName)
                        .font(.subheadline.italic())
                        .foregroundStyle(.secondary)
                }
            }
            statement
            if verdict == .inspect {
                NextBestViewHint(view: classification.retake?.view ?? NextBestView.suggestion(for: decision))
            }
        }
        .glassPanel(cornerRadius: 30, tint: tint.opacity(0.16), padding: 18)
    }

    private var header: some View {
        HStack(alignment: .center, spacing: 10) {
            Image(systemName: verdict.symbol)
                .font(.title2.weight(.semibold))
                .foregroundStyle(tint)
                .symbolEffect(.bounce, value: decision)
            Text(verdict.title)
                .font(.system(.title, design: .default, weight: .black))
                .tracking(1.5)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
                .layoutPriority(1)
            Spacer(minLength: 8)
            ViewThatFits(in: .horizontal) {
                badges(showingTitles: true)
                badges(showingTitles: false)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func badges(showingTitles: Bool) -> some View {
        HStack(spacing: 6) {
            if isFollowUp {
                Badge(text: "Follow-up", symbol: "camera.on.rectangle", showsTitle: showingTitles)
            }
            if isPreview {
                Badge(text: "Preview", symbol: "flask", showsTitle: showingTitles)
            }
        }
    }

    @ViewBuilder
    private var statement: some View {
        switch verdict {
        case .pull:
            VStack(alignment: .leading, spacing: 6) {
                let treatment = Treatment.for(decision.label, skills: skills)
                Text(treatment.method)
                    .font(.footnote.weight(.semibold))
                    .fixedSize(horizontal: false, vertical: true)
                if let caution = treatment.caution {
                    Label(caution, systemImage: "exclamationmark.triangle")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        case .dontPull:
            Label(verdict.statement ?? "", systemImage: "leaf.circle")
                .font(.footnote.weight(.semibold))
        case .inspect:
            Label(classification.retake?.statement ?? verdict.statement ?? "",
                  systemImage: classification.retake == nil ? "exclamationmark.shield" : "camera.badge.ellipsis")
                .font(.footnote.weight(.semibold))
                .fixedSize(horizontal: false, vertical: true)
        case .otherInvasive:
            Label(verdict.statement ?? "", systemImage: "mappin.and.ellipse")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(Palette.otherInvasive.mix(with: .primary, by: 0.35))
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

private struct Badge: View {
    let text: String
    let symbol: String
    let showsTitle: Bool

    var body: some View {
        Group {
            if showsTitle {
                Label(text, systemImage: symbol)
                    .lineLimit(1)
                    .fixedSize()
            } else {
                Image(systemName: symbol)
                    .accessibilityLabel(text)
            }
        }
        .font(.caption2.weight(.semibold))
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(.ultraThinMaterial, in: .capsule)
    }
}

struct NextBestViewHint: View {
    let view: NextBestView

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: view.symbol)
                .font(.title3)
                .foregroundStyle(Palette.inspect)
                .frame(width: 28)
            VStack(alignment: .leading, spacing: 3) {
                Text(view.instruction)
                    .font(.subheadline.weight(.semibold))
                Text(view.rationale)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Palette.inspect.opacity(0.12), in: .rect(cornerRadius: 16))
    }
}
