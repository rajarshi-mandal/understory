import SwiftData
import SwiftUI

struct PatchListView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @Query(sort: \Patch.observedAt, order: .reverse) private var patches: [Patch]
    @State private var statusFilter: PatchStatus?
    @State private var searchText = ""

    private var shownPatches: [Patch] {
        patches.shown(includingDemo: services.settings.showsDemoPatches)
    }

    private var visible: [Patch] {
        shownPatches.filter { patch in
            (statusFilter == nil || patch.status == statusFilter)
                && (searchText.isEmpty
                    || patch.species.commonName.localizedStandardContains(searchText)
                    || (services.atlas.property(id: patch.propertyID)?.name.localizedStandardContains(searchText) ?? false))
        }
    }

    private var sections: [(title: String, patches: [Patch])] {
        Dictionary(grouping: visible) { services.atlas.property(id: $0.propertyID)?.name ?? "Elsewhere in Lexington" }
            .map { ($0.key, $0.value.sorted { $0.lastActivity > $1.lastActivity }) }
            .sorted { $0.patches.count != $1.patches.count ? $0.patches.count > $1.patches.count : $0.title < $1.title }
    }

    var body: some View {
        @Bindable var router = router
        NavigationStack(path: $router.patchPath) {
            List {
                Section {
                    PatchSummary(patches: shownPatches)
                        .listRowInsets(EdgeInsets())
                        .listRowBackground(Color.clear)
                }
                ForEach(sections, id: \.title) { section in
                    Section {
                        ForEach(section.patches) { patch in
                            NavigationLink(value: patch.id) {
                                PatchRow(patch: patch)
                            }
                            .listRowBackground(Color.raised)
                        }
                    } header: {
                        Text(section.title)
                            .font(.display(.headline))
                            .foregroundStyle(.primary)
                            .textCase(nil)
                    }
                }
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Color.canvas)
            .overlay {
                if visible.isEmpty {
                    ContentUnavailableView.search(text: searchText)
                }
            }
            .displayNavigationTitle("Patches")
            .navigationDestination(for: String.self) { PatchDetailView(patchID: $0) }
            .searchable(text: $searchText, prompt: "Species or property")
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    SyncStatusButton()
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Menu("Filter", systemImage: statusFilter == nil ? "line.3.horizontal.decrease" : "line.3.horizontal.decrease.circle.fill") {
                        Picker("Status", selection: $statusFilter) {
                            Text("All patches").tag(PatchStatus?.none)
                            ForEach(PatchStatus.allCases) { status in
                                Label(status.title, systemImage: status.symbol).tag(Optional(status))
                            }
                        }
                    }
                }
            }
        }
    }
}

private struct PatchSummary: View {
    let patches: [Patch]

    var body: some View {
        HStack(alignment: .top) {
            MetricView(label: "Active", value: "\(patches.count { $0.status == .active })")
            Spacer()
            MetricView(label: "Treated", value: "\(patches.count { $0.status == .treated || $0.status == .cleared })")
            Spacer()
            let measured = patches.compactMap(\.areaM2)
            MetricView(label: "Measured", value: measured.isEmpty ? "—" : Format.area(measured.reduce(0, +)),
                       unit: measured.isEmpty ? nil : "m²")
            Spacer()
            MetricView(label: "Visits", value: "\(patches.reduce(0) { $0 + $1.visits.count })")
        }
        .card(padding: 16)
    }
}

struct PatchRow: View {
    let patch: Patch

    var body: some View {
        HStack(spacing: 12) {
            PatchPhotoView(photo: patch.latestPhoto, species: patch.species, maxPixelSize: 180)
                .frame(width: 52, height: 52)
                .clipShape(.rect(cornerRadius: 12))
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    SpeciesSwatch(species: patch.species, size: 9)
                    Text(patch.species.commonName)
                        .font(.headline)
                        .lineLimit(1)
                        .minimumScaleFactor(0.85)
                    if patch.isDemo {
                        DemoBadge()
                    }
                }
                Text(detail)
                    .font(.data(.caption))
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
            Spacer(minLength: 6)
            StatusBadge(status: patch.status)
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
        .accessibilityValue(patch.status.title)
    }

    private var detail: String {
        let area = patch.areaM2.map { "\(Format.area($0)) m²" }
        let when = patch.lastActivity.formatted(.relative(presentation: .named))
        return [area, when].compactMap { $0 }.joined(separator: ", ")
    }
}

struct SyncStatusButton: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router

    var body: some View {
        let sync = services.sync
        Button {
            router.isSettingsPresented = true
        } label: {
            Label {
                Text("Settings")
            } icon: {
                Image(systemName: icon(for: sync))
                    .symbolEffect(.rotate, isActive: sync.state == .syncing)
            }
        }
        .badge(sync.pendingCount)
        .accessibilityLabel(sync.pendingCount == 0 ? "Settings, all changes synced" : "Settings, \(sync.pendingCount) changes waiting to sync")
    }

    private func icon(for sync: SyncEngine) -> String {
        switch sync.state {
        case .syncing: "arrow.triangle.2.circlepath"
        case .offline, .notConfigured: sync.pendingCount > 0 ? "icloud.slash" : "gearshape"
        case .idle: sync.pendingCount > 0 ? "arrow.up.circle" : "gearshape"
        }
    }
}
