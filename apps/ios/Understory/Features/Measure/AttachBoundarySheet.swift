import SwiftUI

struct AttachBoundarySheet: View {
    let area: Double
    let center: GeoCoordinate?
    let patches: [Patch]
    let atlas: Atlas
    let onAttach: (Patch) -> Void
    let onCreate: (Species) -> Void

    @Environment(\.dismiss) private var dismiss

    private static let attachRadius = 50.0

    private var nearby: [(patch: Patch, distance: Double?)] {
        guard let center else {
            return patches.sorted { $0.lastActivity > $1.lastActivity }.prefix(6).map { ($0, nil) }
        }
        return patches
            .map { ($0, center.distance(to: $0.coordinate)) }
            .filter { $0.1 < Self.attachRadius }
            .sorted { $0.1 < $1.1 }
            .prefix(6)
            .map { ($0.0, $0.1) }
    }

    var body: some View {
        NavigationStack {
            List {
                Section("Nearby patches") {
                    if nearby.isEmpty {
                        Text("No mapped patches within \(Int(Self.attachRadius)) m, so save it as a new patch.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(nearby, id: \.patch.id) { entry in
                        Button {
                            onAttach(entry.patch)
                            dismiss()
                        } label: {
                            HStack(spacing: 12) {
                                SpeciesSwatch(species: entry.patch.species, size: 22, showsSymbol: true)
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(entry.patch.species.commonName)
                                    Text(atlas.property(id: entry.patch.propertyID)?.name ?? "Lexington")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                                Spacer()
                                if let distance = entry.distance {
                                    Text("\(Int(distance.rounded())) m")
                                        .font(.data(.footnote))
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                        .tint(.primary)
                    }
                }
                Section("New patch") {
                    ForEach(Species.targets) { species in
                        Button {
                            onCreate(species)
                            dismiss()
                        } label: {
                            Label {
                                Text(species.commonName)
                            } icon: {
                                SpeciesSwatch(species: species, size: 18)
                            }
                        }
                        .tint(.primary)
                    }
                }
            }
            .navigationTitle("Save \(Format.area(area)) m²")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel", systemImage: "xmark", role: .cancel) { dismiss() }
                }
            }
        }
        .presentationDetents([.medium, .large])
    }
}
