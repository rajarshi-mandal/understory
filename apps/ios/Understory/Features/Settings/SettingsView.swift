import SwiftUI

struct SettingsView: View {
    @Environment(AppServices.self) private var services
    @Environment(\.dismiss) private var dismiss
    @State private var connection: ConnectionCheck = .idle

    private enum ConnectionCheck: Equatable {
        case idle, checking, reachable, failed(String)
    }

    var body: some View {
        @Bindable var settings = services.settings
        NavigationStack {
            Form {
                serverSection(address: $settings.serverAddress)
                syncSection
                identitySection(volunteerID: $settings.volunteerID)
                dataSection(showsDemoPatches: $settings.showsDemoPatches)
                Section("About") {
                    LabeledContent("Version", value: Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "—")
                    Text("Created and maintained by Rajarshi Mandal.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                    Text("Titles are set in Fraunces and numbers in Chivo Mono, both under the SIL Open Font License.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .scrollContentBackground(.hidden)
            .background(Color.canvas)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done", systemImage: "checkmark") { dismiss() }
                }
            }
        }
    }

    private func identitySection(volunteerID: Binding<String>) -> some View {
        let live = services.live
        return Section {
            Picker("You are", selection: volunteerID) {
                ForEach(live.roster) { volunteer in
                    Text(volunteer.role == .steward ? volunteer.name : "\(volunteer.name) (\(volunteer.role.title))")
                        .tag(volunteer.id)
                }
                if !live.roster.contains(where: { $0.id == volunteerID.wrappedValue }) {
                    Text(volunteerID.wrappedValue).tag(volunteerID.wrappedValue)
                }
            }
            if let session = live.session {
                LabeledContent("Joined", value: session.workday.title ?? session.workday.date)
            }
        } header: {
            Text("Workday")
        } footer: {
            Text(live.rosterIsFromServer
                 ? "From the crew roster on the server. Your workdays and messages use this name."
                 : "The sample crew, until the server’s roster can be reached.")
        }
        .task { await live.refreshRoster() }
    }

    private func serverSection(address: Binding<String>) -> some View {
        Section {
            HStack {
                TextField("https://….trycloudflare.com", text: address)
                    .font(.data(.body))
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.done)
                    .onSubmit { address.wrappedValue = AppSettings.normalizedServerAddress(address.wrappedValue) }
                    .onChange(of: address.wrappedValue) { connection = .idle }
                PasteButton(payloadType: String.self) { strings in
                    guard let pasted = strings.first else { return }
                    address.wrappedValue = AppSettings.normalizedServerAddress(pasted)
                    Task { await checkConnection() }
                }
                .labelStyle(.iconOnly)
                .buttonBorderShape(.capsule)
                .accessibilityLabel("Paste server address")
            }
            Button {
                Task { await checkConnection() }
            } label: {
                HStack {
                    Text("Test connection")
                    Spacer()
                    connectionStatus
                }
            }
            .disabled(connection == .checking)
        } header: {
            Text("Understory API")
        } footer: {
            Text("At the trailhead, the laptop’s address (like 192.168.1.20:8000). In the woods, run `cloudflared tunnel --url localhost:8000` on the Mac and paste the https address it prints. Everything you log waits in the outbox until the phone can reach the server.")
        }
    }

    @ViewBuilder
    private var connectionStatus: some View {
        switch connection {
        case .idle: EmptyView()
        case .checking: ProgressView()
        case .reachable: Label("Reachable", systemImage: "checkmark.circle.fill").foregroundStyle(Palette.safe)
        case .failed(let reason): Text(reason).font(.caption).foregroundStyle(.secondary).lineLimit(2)
        }
    }

    private var syncSection: some View {
        let sync = services.sync
        return Section("Sync") {
            LabeledContent("Waiting to upload") {
                Text("\(sync.pendingCount)").font(.data(.body))
            }
            if sync.stuckCount > 0 {
                LabeledContent("Rejected by the server") {
                    Text("\(sync.stuckCount)").font(.data(.body)).foregroundStyle(Palette.inspect)
                }
            }
            LabeledContent("Last sync", value: sync.lastSyncedAt?.formatted(.relative(presentation: .named)) ?? "Not yet")
            Button {
                Task { await sync.flush() }
            } label: {
                HStack {
                    Text("Sync now")
                    Spacer()
                    if sync.state == .syncing { ProgressView() }
                    if sync.state == .offline { Text("Offline").foregroundStyle(.secondary) }
                }
            }
            .disabled(sync.state == .syncing)
        }
    }

    private func dataSection(showsDemoPatches: Binding<Bool>) -> some View {
        let data = services.data
        return Section {
            LabeledContent("Properties", value: "\(data.properties.count)")
            LabeledContent("Trails", value: "\(data.trails.count)")
            LabeledContent("Mapped patches", value: "\(data.seedPatches.count { !$0.dto.properties.id.hasPrefix("demo-") })")
            LabeledContent("Demo patches", value: "\(data.seedPatches.count { $0.dto.properties.id.hasPrefix("demo-") })")
            Toggle("Show demo patches", isOn: showsDemoPatches)
            LabeledContent("Habitat maps", value: "\(data.properties.count { PatchForecaster.hasHabitat(for: $0.id) })")
        } header: {
            Text("Lexington data")
        } footer: {
            Text("Conservation land from MassGIS and the Town of Lexington. Trails from the Town of Lexington and "
                 + "© OpenStreetMap contributors. Patches from the lead steward’s field surveys.")
        }
    }

    private func checkConnection() async {
        guard let url = services.settings.serverURL else {
            connection = .failed("Not a valid http(s) address")
            return
        }
        connection = .checking
        do {
            try await APIClient(baseURL: url, timeout: 6).send(.health)
            connection = .reachable
            await services.sync.flush()
        } catch {
            connection = .failed(error.localizedDescription)
        }
    }
}
