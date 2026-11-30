import SwiftUI

struct PatchMarker: View {
    let patch: Patch
    let isSelected: Bool

    var body: some View {
        ZStack {
            SpeciesSwatch(species: patch.species, size: isSelected ? 30 : 18, showsSymbol: isSelected)
                .shadow(color: .black.opacity(0.35), radius: 3, y: 1)
                .opacity(patch.status == .cleared ? 0.55 : 1)
            if patch.isDemo {
                Circle()
                    .strokeBorder(.white.opacity(0.9), style: StrokeStyle(lineWidth: 1.5, dash: [2.5, 2.5]))
                    .frame(width: isSelected ? 38 : 26, height: isSelected ? 38 : 26)
            }
        }
        .frame(width: 46, height: 46)
        .animation(.snappy, value: isSelected)
        .accessibilityLabel("\(patch.species.commonName), \(patch.status.title)\(patch.isDemo ? ", demo" : "")")
    }
}

struct PropertySummaryCard: View {
    let focus: MapFocus
    let atlas: Atlas
    let patches: [Patch]

    var body: some View {
        let property: ConservationProperty? = if case .property(let id) = focus { atlas.property(id: id) } else { nil }
        let scoped = property.map { p in patches.filter { $0.propertyID == p.id } } ?? patches
        let active = scoped.filter { $0.status == .active }
        let acres = property?.acres ?? atlas.properties.reduce(0) { $0 + $1.acres }
        let acreage = "\(Format.acres(acres)) \(acres == 1 ? "acre" : "acres")"

        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(property?.name ?? "Lexington conservation land")
                        .font(.display(.title2))
                        .lineLimit(1)
                        .minimumScaleFactor(0.8)
                    Text(property.map { "\($0.town) conservation land, \(acreage)" } ?? "\(atlas.properties.count) properties, \(acreage)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer()
            }
            HStack(alignment: .top) {
                MetricView(label: "Active", value: "\(active.count)", unit: active.count == 1 ? "patch" : "patches")
                Spacer()
                let measured = scoped.compactMap(\.areaM2)
                MetricView(label: "Measured", value: measured.isEmpty ? "—" : Format.area(measured.reduce(0, +)),
                           unit: measured.isEmpty ? nil : "m²")
            }
            if !active.isEmpty {
                SpeciesTally(patches: active)
            }
        }
        .glassPanel(cornerRadius: 28)
    }
}

private struct SpeciesTally: View {
    let patches: [Patch]

    var body: some View {
        let counts = Dictionary(grouping: patches, by: \.species).map { ($0.key, $0.value.count) }
            .sorted { $0.1 != $1.1 ? $0.1 > $1.1 : $0.0.commonName < $1.0.commonName }
        ScrollView(.horizontal) {
            HStack(spacing: 8) {
                ForEach(counts, id: \.0) { species, count in
                    HStack(spacing: 6) {
                        SpeciesSwatch(species: species, size: 10)
                        Text(species.commonName).font(.caption.weight(.medium))
                        Text("\(count)").font(.data(.caption, weight: .semibold)).foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(.background.opacity(0.35), in: .capsule)
                }
            }
        }
        .scrollIndicators(.hidden)
    }
}

struct PatchPeekCard: View {
    let patch: Patch
    let propertyName: String?
    let onOpen: () -> Void
    let onDismiss: () -> Void

    var body: some View {
        HStack(spacing: 14) {
            PatchPhotoView(photo: patch.latestPhoto, species: patch.species, maxPixelSize: 240)
                .frame(width: 64, height: 64)
                .clipShape(.rect(cornerRadius: 16))
            VStack(alignment: .leading, spacing: 4) {
                Text(patch.species.commonName)
                    .font(.display(.title3))
                Text([propertyName, patch.areaM2.map { "\(Format.area($0)) m²" }].compactMap { $0 }.joined(separator: ", "))
                    .font(.data(.caption))
                    .foregroundStyle(.secondary)
                HStack(spacing: 6) {
                    StatusPill(status: patch.status)
                    if patch.isDemo {
                        DemoBadge()
                    }
                }
            }
            Spacer(minLength: 0)
            VStack(spacing: 10) {
                Button("Close", systemImage: "xmark", action: onDismiss)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.glass)
                    .buttonBorderShape(.circle)
                    .controlSize(.small)
                Button("Open patch", systemImage: "chevron.right", action: onOpen)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.glassProminent)
                    .buttonBorderShape(.circle)
            }
        }
        .glassPanel(cornerRadius: 28, padding: 14)
    }
}
