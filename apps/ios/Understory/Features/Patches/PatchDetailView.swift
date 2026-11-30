import MapKit
import SwiftData
import SwiftUI

struct PatchDetailView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @Environment(\.modelContext) private var modelContext
    @Query private var matches: [Patch]
    @State private var isRevisiting = false

    init(patchID: String) {
        _matches = Query(filter: #Predicate<Patch> { $0.id == patchID })
    }

    var body: some View {
        if let patch = matches.first {
            content(patch)
        } else {
            ContentUnavailableView("Patch not found", systemImage: "leaf", description: Text("It isn’t on this phone."))
        }
    }

    private func content(_ patch: Patch) -> some View {
        let propertyName = services.atlas.property(id: patch.propertyID)?.name
        return ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                PatchHero(patch: patch, propertyName: propertyName)
                PatchFacts(patch: patch)
                if patch.isDemo {
                    Label("Demo patch: a placeholder until the real ones are mapped on October 17–18. It stays on this phone and never syncs.",
                          systemImage: "info.circle")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .card(padding: 14)
                }
                if let notes = patch.notes, !notes.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Eyebrow("Field notes")
                        Text(notes)
                            .font(.body)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .card()
                }
                if let decision = patch.decision {
                    DecisionSummary(decision: decision)
                }
                let reminders = services.live.reminders(for: patch)
                if !reminders.isEmpty {
                    RemindersCard(reminders: reminders)
                }
                if PatchForecaster.modelledSpecies.contains(patch.species), patch.status != .cleared, patch.isInForecasts {
                    SkipForecastCard(request: patch.skipForecastRequest)
                }
                TreatmentCard(species: patch.species, skills: services.live.mySkills)
                PatchLocationCard(patch: patch, propertyName: propertyName)
                VisitTimeline(visits: patch.sortedVisits)
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .background(Color.canvas)
        .task(id: patch.propertyID) {
            if let propertyID = patch.propertyID {
                await services.live.loadReminders(propertyID: propertyID)
            }
        }
        .navigationTitle(patch.species.commonName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Picker("Status", selection: statusBinding(for: patch)) {
                        ForEach(PatchStatus.allCases) { status in
                            Label(status.title, systemImage: status.symbol).tag(status)
                        }
                    }
                } label: {
                    Label("Status", systemImage: patch.status.symbol)
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            GlassEffectContainer(spacing: 12) {
                HStack(spacing: 12) {
                    Button("Revisit", systemImage: "camera.on.rectangle") { isRevisiting = true }
                        .buttonStyle(.glassProminent)
                        .tint(patch.species.buttonTint)
                    Button("Measure", systemImage: "ruler") { router.measure(patch.id) }
                        .buttonStyle(.glass)
                }
                .controlSize(.large)
            }
            .padding(.bottom, 8)
        }
        .fullScreenCover(isPresented: $isRevisiting) {
            RevisitView(patch: patch)
        }
    }

    private func statusBinding(for patch: Patch) -> Binding<PatchStatus> {
        Binding {
            patch.status
        } set: { status in
            patch.status = status
            modelContext.saveOrLog()
            services.sync.queueUpsert(of: patch)
        }
    }
}

private struct PatchHero: View {
    let patch: Patch
    let propertyName: String?

    var body: some View {
        let photos = patch.sortedPhotos
        ZStack(alignment: .bottomLeading) {
            if photos.count >= 2, let first = photos.first, let last = photos.last {
                BeforeAfterView(before: first, after: last, species: patch.species)
            } else {
                PatchPhotoView(photo: photos.last, species: patch.species, maxPixelSize: 1400)
            }
            LinearGradient(colors: [.clear, .black.opacity(0.6)], startPoint: .center, endPoint: .bottom)
                .allowsHitTesting(false)
            VStack(alignment: .leading, spacing: 6) {
                Text(patch.species.commonName)
                    .font(.display(.largeTitle, weight: .bold))
                if !patch.species.scientificName.isEmpty {
                    Text(patch.species.scientificName)
                        .font(.subheadline.italic())
                        .opacity(0.85)
                }
                HStack(spacing: 8) {
                    StatusPill(status: patch.status, isFilled: true)
                    if patch.isDemo {
                        DemoBadge(isFilled: true)
                    }
                    if let propertyName {
                        Label(propertyName, systemImage: "mappin")
                            .font(.caption.weight(.semibold))
                    }
                }
            }
            .foregroundStyle(.white)
            .padding(18)
            .allowsHitTesting(false)
        }
        .frame(height: 360)
        .clipShape(.rect(cornerRadius: 28))
    }
}

private struct PatchFacts: View {
    let patch: Patch

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .top) {
                MetricView(label: "Area", value: patch.areaM2.map(Format.area) ?? "—", unit: patch.areaM2 == nil ? nil : "m²")
                Spacer()
                MetricView(label: "Height", value: patch.heightM.map(Format.length) ?? "—", unit: patch.heightM == nil ? nil : "m")
                Spacer()
                MetricView(label: "Found", value: patch.observedAt.formatted(.dateTime.month(.abbreviated).day()))
                Spacer()
                MetricView(label: "Source", value: patch.source.title, valueFont: .headline)
            }
            if patch.fruiting == true || patch.coloredLeaves == true {
                HStack(spacing: 8) {
                    if patch.fruiting == true { PhenologyChip(title: "Fruiting", symbol: "circle.grid.cross.fill") }
                    if patch.coloredLeaves == true { PhenologyChip(title: "Fall color", symbol: "leaf.fill") }
                }
            }
        }
        .card()
    }
}

private struct PhenologyChip: View {
    let title: String
    let symbol: String

    var body: some View {
        Label(title, systemImage: symbol)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(Palette.bittersweet.opacity(0.15), in: .capsule)
    }
}

private struct DecisionSummary: View {
    let decision: Decision

    var body: some View {
        let verdict = decision.verdict
        let tint = verdict.tint(for: decision.label)
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Label(verdict.title, systemImage: verdict.symbol)
                    .font(.headline.weight(.heavy))
                    .foregroundStyle(tint)
                Spacer()
            }
            if verdict == .otherInvasive, let statement = verdict.statement {
                Text(statement)
                    .font(.footnote)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if decision.decidedBy != nil {
                Text("Identified in the field by a steward.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .card(tint: tint.opacity(0.1))
    }
}

private struct TreatmentCard: View {
    let species: Species
    let skills: Set<VolunteerSkill>

    var body: some View {
        let treatment = Treatment.for(species, skills: skills)
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow(treatment.action == .survey ? "Field note" : "How to remove")
            Text(treatment.method)
                .font(.body)
            if let caution = treatment.caution {
                Label(caution, systemImage: "exclamationmark.triangle")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .card()
    }
}

private struct PatchLocationCard: View {
    let patch: Patch
    let propertyName: String?

    private var cameraDistance: Double {
        patch.boundary.flatMap(GeoBounds.init).map { max($0.span * 6, 90) } ?? 160
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Map(initialPosition: .camera(MapCamera(centerCoordinate: patch.coordinate.clCoordinate, distance: cameraDistance, heading: 0, pitch: 0)),
                interactionModes: []) {
                if let boundary = patch.boundary {
                    MapPolygon(coordinates: boundary.map(\.clCoordinate))
                        .foregroundStyle(patch.species.color.opacity(0.4))
                        .stroke(patch.species.color, lineWidth: 2)
                }
                Annotation(patch.species.commonName, coordinate: patch.coordinate.clCoordinate) {
                    PatchMarker(patch: patch, isSelected: true)
                }
                .annotationTitles(.hidden)
            }
            .mapStyle(.standard(elevation: .flat, pointsOfInterest: .excludingAll))
            .frame(height: 170)
            .clipShape(.rect(cornerRadius: 18))
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(propertyName ?? "Lexington").font(.subheadline.weight(.semibold))
                    Text(Format.coordinate(patch.coordinate)).font(.data(.caption)).foregroundStyle(.secondary)
                }
                Spacer()
            }
        }
        .card(padding: 12)
    }
}

private struct VisitTimeline: View {
    let visits: [Visit]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Eyebrow("Visits")
                Spacer()
                if !visits.isEmpty {
                    Text("\(visits.reduce(0) { $0 + $1.effortPersonMinutes }) person-min")
                        .font(.data(.caption))
                        .foregroundStyle(.secondary)
                }
            }
            if visits.isEmpty {
                Text("No visits logged yet. Revisit to rephotograph from the same spot and log the work.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            ForEach(visits) { visit in
                HStack(alignment: .top, spacing: 12) {
                    Image(systemName: visit.action.symbol)
                        .font(.footnote.weight(.semibold))
                        .frame(width: 30, height: 30)
                        .background(Color.accent.opacity(0.15), in: .circle)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("\(visit.action.title), \(Format.duration(minutes: visit.effortPersonMinutes))")
                            .font(.subheadline.weight(.semibold))
                        Text("\(visit.at.formatted(date: .abbreviated, time: .omitted)) at \(Format.clockAm(visit.at))")
                            .font(.data(.caption))
                            .foregroundStyle(.secondary)
                        if !visit.notes.isEmpty {
                            Text(visit.notes)
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
        .card()
    }
}
