import PhotosUI
import SwiftUI

struct ScanView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @Environment(\.modelContext) private var modelContext
    @State private var camera = FieldCamera()
    @State private var scan = ScanModel()
    @State private var shutterCount = 0
    @State private var libraryItem: PhotosPickerItem?

    var body: some View {
        ZStack {
            FieldCameraView(camera: camera)
            if let frozen = scan.frozenImage {
                FrozenFrame(image: frozen)
                    .transition(.opacity)
            }
            switch scan.phase {
            case .framing: ViewfinderReticle()
            case .analyzing: AnalyzingSweep()
            case .result, .saved: EmptyView()
            }
        }
        .overlay(alignment: .top) { topChrome }
        .overlay(alignment: .bottom) { bottomChrome }
        .animation(.spring(duration: 0.45, bounce: 0.15), value: scan.phase)
        .task { await camera.start() }
        .onDisappear { Task { await camera.stop() } }
        .sensoryFeedback(.impact(weight: .light), trigger: shutterCount)
        .sensoryFeedback(trigger: scan.shots.count) { old, new in
            guard new > old, let verdict = scan.latest?.classification.decision.verdict else { return nil }
            return switch verdict {
            case .pull: .success
            case .dontPull, .otherInvasive: .warning
            case .inspect: .impact(weight: .medium)
            }
        }
        .sensoryFeedback(.success, trigger: scan.savedPatch?.id)
        .onChange(of: libraryItem) { _, item in
            guard let item else { return }
            libraryItem = nil
            Task {
                guard let data = try? await item.loadTransferable(type: Data.self) else {
                    scan.failImport()
                    return
                }
                await scan.analyze(libraryPhoto: data, classifier: services.classifier)
            }
        }
    }

    private var topChrome: some View {
        VStack(spacing: 10) {
            GlassEffectContainer(spacing: 12) {
                HStack {
                    LocationChip(location: services.location, atlas: services.atlas)
                    Spacer()
                }
            }
            if let hint = scan.hint, scan.phase == .framing {
                NextBestViewHint(view: hint)
                    .glassEffect(.regular, in: .rect(cornerRadius: 18))
                    .transition(.move(edge: .top).combined(with: .opacity))
            }
            if let error = scan.errorMessage {
                Label(error, systemImage: "exclamationmark.triangle.fill")
                    .font(.footnote.weight(.semibold))
                    .padding(.horizontal, 14)
                    .padding(.vertical, 8)
                    .glassEffect(.regular.tint(.red.opacity(0.3)), in: .capsule)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private var bottomChrome: some View {
        Group {
            switch scan.phase {
            case .framing:
                VStack(spacing: 18) {
                    if camera.isSimulated {
                        SamplePicker(camera: camera)
                    }
                    HStack(spacing: 32) {
                        Color.clear.frame(width: 50, height: 50)
                        ShutterButton(isEnabled: camera.status == .running) {
                            shutterCount += 1
                            let heading = services.location.heading
                            Task { await scan.capture(with: camera, classifier: services.classifier, heading: heading) }
                        }
                        PhotosPicker(selection: $libraryItem, matching: .images) {
                            Image(systemName: "photo.on.rectangle")
                                .font(.title3.weight(.semibold))
                                .frame(width: 50, height: 50)
                                .contentShape(.circle)
                        }
                        .buttonStyle(.plain)
                        .glassEffect(.regular.interactive(), in: .circle)
                        .accessibilityLabel("Choose a photo")
                    }
                }
            case .analyzing:
                Label("Analyzing", systemImage: "sparkle.magnifyingglass")
                    .font(.subheadline.weight(.semibold))
                    .symbolEffect(.pulse)
                    .padding(.horizontal, 18)
                    .padding(.vertical, 12)
                    .glassEffect(.regular, in: .capsule)
            case .result:
                if let shot = scan.latest {
                    resultPanel(shot)
                }
            case .saved:
                if let patch = scan.savedPatch {
                    SavedPatchCard(patch: patch, propertyName: services.atlas.property(id: patch.propertyID)?.name) {
                        router.measure(patch.id)
                        scan.startOver()
                    } onView: {
                        router.tab = .patches
                        router.patchPath = [patch.id]
                        scan.startOver()
                    } onScanAnother: {
                        scan.startOver()
                    }
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 12)
        .transition(.move(edge: .bottom).combined(with: .opacity))
    }

    private func resultPanel(_ shot: ScanModel.Shot) -> some View {
        let decision = shot.classification.decision
        return VStack(spacing: 12) {
            DecisionCard(classification: shot.classification, isPreview: services.classifier.isPreview,
                         isFollowUp: scan.isFollowUp, skills: services.live.mySkills)
            GlassEffectContainer(spacing: 10) {
                HStack(spacing: 10) {
                    Button("Retake", systemImage: "arrow.counterclockwise") { scan.retake() }
                        .labelStyle(.iconOnly)
                        .buttonStyle(.glass)
                        .buttonBorderShape(.circle)
                    switch decision.verdict {
                    case .pull:
                        saveButton(title: "Save patch", tint: decision.label.buttonTint, prominent: true)
                            .frame(maxWidth: .infinity)
                    case .inspect:
                        saveButton(title: "Save", tint: Palette.inspect.mix(with: .black, by: 0.45), prominent: false)
                            .fixedSize()
                        Button("Follow up", systemImage: "camera.on.rectangle") { scan.takeFollowUp() }
                            .lineLimit(1)
                            .buttonStyle(.glassProminent)
                            .tint(Palette.inspect.mix(with: .black, by: 0.2))
                            .frame(maxWidth: .infinity)
                    case .dontPull:
                        Button("Leave it", systemImage: "checkmark") { scan.startOver() }
                            .buttonStyle(.glassProminent)
                            .tint(Palette.safe.mix(with: .black, by: 0.2))
                            .frame(maxWidth: .infinity)
                    case .otherInvasive:
                        saveButton(title: "Map it", tint: Palette.otherInvasive.mix(with: .black, by: 0.25), prominent: true)
                            .frame(maxWidth: .infinity)
                    }
                }
                .controlSize(.large)
            }
        }
    }

    private func saveButton(title: String, tint: Color, prominent: Bool) -> some View {
        let location = services.location.location
        let label = location != nil ? title : services.location.access == .denied ? "Location off" : "Finding GPS…"
        return Button(label, systemImage: "mappin.and.ellipse") {
            guard let location else { return }
            scan.save(at: location, atlas: services.atlas, context: modelContext, sync: services.sync)
        }
        .disabled(location == nil)
        .glassButtonStyle(prominent: prominent)
        .tint(tint)
    }
}

private struct FrozenFrame: View {
    let image: CGImage

    var body: some View {
        GeometryReader { proxy in
            Image(decorative: image, scale: 1)
                .resizable()
                .scaledToFill()
                .frame(width: proxy.size.width, height: proxy.size.height)
                .clipped()
        }
        .ignoresSafeArea()
    }
}

private struct LocationChip: View {
    let location: LocationService
    let atlas: Atlas

    var body: some View {
        let coordinate = location.coordinate
        let place = coordinate.flatMap(atlas.property(containing:))?.name ?? (coordinate == nil ? "Locating…" : "Lexington")
        HStack(spacing: 6) {
            Image(systemName: coordinate == nil ? "location.slash" : "location.fill")
                .symbolEffect(.pulse, isActive: coordinate == nil)
            Text(place)
                .lineLimit(1)
            if let accuracy = location.accuracy {
                Text("±\(Int(accuracy.rounded())) m")
                    .font(.data(.caption))
                    .foregroundStyle(.secondary)
            }
        }
        .font(.footnote.weight(.semibold))
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .glassEffect(.regular, in: .capsule)
    }
}

private struct ShutterButton: View {
    let isEnabled: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Circle()
                .fill(.white)
                .frame(width: 64, height: 64)
                .padding(6)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .glassEffect(.regular.interactive(), in: .circle)
        .disabled(!isEnabled)
        .opacity(isEnabled ? 1 : 0.5)
        .accessibilityLabel("Take photo")
    }
}

private struct ViewfinderReticle: View {
    var body: some View {
        CornerBrackets()
            .stroke(.white.opacity(0.85), style: StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))
            .frame(width: 250, height: 250)
            .shadow(color: .black.opacity(0.35), radius: 6)
            .offset(y: -40)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
    }
}

private struct CornerBrackets: Shape {
    func path(in rect: CGRect) -> Path {
        let arm = rect.width * 0.14, r: CGFloat = 18
        var path = Path()
        for (corner, dx, dy) in [(CGPoint(x: rect.minX, y: rect.minY), 1.0, 1.0), (CGPoint(x: rect.maxX, y: rect.minY), -1.0, 1.0),
                                 (CGPoint(x: rect.minX, y: rect.maxY), 1.0, -1.0), (CGPoint(x: rect.maxX, y: rect.maxY), -1.0, -1.0)] {
            path.move(to: CGPoint(x: corner.x, y: corner.y + dy * (arm + r)))
            path.addLine(to: CGPoint(x: corner.x, y: corner.y + dy * r))
            path.addQuadCurve(to: CGPoint(x: corner.x + dx * r, y: corner.y), control: corner)
            path.addLine(to: CGPoint(x: corner.x + dx * (arm + r), y: corner.y))
        }
        return path
    }
}

private struct AnalyzingSweep: View {
    var body: some View {
        GeometryReader { proxy in
            ZStack {
                Color.black.opacity(0.28)
                LinearGradient(colors: [.clear, Palette.safe.opacity(0.65), .clear], startPoint: .top, endPoint: .bottom)
                    .frame(height: 160)
                    .blendMode(.plusLighter)
                    .phaseAnimator([-0.45, 0.45]) { band, position in
                        band.offset(y: position * proxy.size.height)
                    } animation: { _ in .easeInOut(duration: 1.1) }
            }
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
    }
}

private struct SavedPatchCard: View {
    let patch: Patch
    let propertyName: String?
    let onMeasure: () -> Void
    let onView: () -> Void
    let onScanAnother: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Patch saved", systemImage: "checkmark.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Palette.safe)
            HStack(spacing: 10) {
                SpeciesSwatch(species: patch.species, size: 26, showsSymbol: true)
                VStack(alignment: .leading, spacing: 1) {
                    Text(patch.species.commonName).font(.display(.title3))
                    Text(propertyName ?? "Lexington")
                        .font(.subheadline)
                    Text(Format.coordinate(patch.coordinate))
                        .font(.data(.caption))
                        .foregroundStyle(.secondary)
                }
            }
            Text("Queued to sync with the map. Walk the boundary next so the forecast knows how big it is.")
                .font(.footnote)
                .foregroundStyle(.secondary)
            GlassEffectContainer(spacing: 10) {
                HStack(spacing: 10) {
                    Button("Measure", systemImage: "ruler", action: onMeasure)
                        .buttonStyle(.glassProminent)
                        .fixedSize()
                    Button("View", systemImage: "leaf", action: onView)
                        .buttonStyle(.glass)
                        .fixedSize()
                    Spacer(minLength: 0)
                    Button("Scan another", systemImage: "camera.viewfinder", action: onScanAnother)
                        .labelStyle(.iconOnly)
                        .buttonStyle(.glass)
                        .buttonBorderShape(.circle)
                }
                .controlSize(.large)
            }
        }
        .glassPanel(cornerRadius: 30, padding: 18)
    }
}
