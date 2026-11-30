import SwiftData
import SwiftUI

struct MeasureView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @Environment(\.modelContext) private var modelContext
    @Query private var patches: [Patch]
    @State private var model = MeasureModel()
    @State private var depth = DepthSession(showsOverlay: ARBoundaryView.isSupported)
    @State private var isChoosingPatch = false
    @State private var confirmation: String?
    @State private var isOnScreen = false

    private let usesAR = ARBoundaryView.isSupported

    private var target: Patch? {
        router.measureTargetID.flatMap { id in patches.first { $0.id == id } }
    }

    private var tint: Color { target?.species.color ?? Color.accent }
    private var buttonTint: Color { target?.species.buttonTint ?? Color.accent }

    var body: some View {
        ZStack {
            if usesAR {
                ARBoundaryView(model: model, depth: depth, location: services.location, isActive: isOnScreen)
                    .ignoresSafeArea()
                if depth.isOverlayVisible, let overlay = depth.overlay {
                    CameraAlignedImage(image: overlay, sensorSize: depth.sourceSize)
                        .transition(.opacity)
                }
                BoundaryOverlay(model: model, tint: tint)
                    .ignoresSafeArea()
            } else if depth.isOverlayVisible, depth.isAvailable {
                DepthPreview(depth: depth)
            } else {
                RecordedWalkView(model: model, tint: tint)
            }
        }
        .overlay(alignment: .top) { hud }
        .overlay(alignment: .bottom) { controls }
        .animation(.spring(duration: 0.35, bounce: 0.2), value: model.walk)
        .sensoryFeedback(.impact(weight: .medium), trigger: model.walk.points.count)
        .sensoryFeedback(trigger: model.walk.isClosed) { _, closed in closed ? .success : nil }
        .sheet(isPresented: $isChoosingPatch) {
            AttachBoundarySheet(area: model.walk.area, center: model.geographicRing.flatMap(GeoBounds.init)?.center ?? services.location.coordinate,
                                patches: patches.shown(includingDemo: services.settings.showsDemoPatches), atlas: services.atlas,
                                onAttach: attach, onCreate: createPatch)
        }
        .onChange(of: router.measureTargetID) { model.reset() }
        .onChange(of: model.walk.isClosed) { _, closed in
            depth.track(boundary: closed ? model.walk.points : nil, groundHeight: closed ? model.groundHeight : nil)
        }
        .onAppear { isOnScreen = true }
        .onDisappear { isOnScreen = false }
    }

    private var hud: some View {
        VStack(spacing: 10) {
            HStack(spacing: 10) {
                TargetChip(target: target, propertyName: services.atlas.property(id: target?.propertyID)?.name) {
                    router.measureTargetID = nil
                }
                Spacer()
                if depth.isAvailable {
                    DepthChip(depth: depth)
                }
                if !usesAR, !depth.isOverlayVisible {
                    Label("Sample walk", systemImage: "figure.walk")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                        .glassEffect(.regular, in: .capsule)
                        .accessibilityLabel("Simulator: replaying a sample boundary walk")
                }
                if usesAR, model.walk.points.count >= 2 {
                    PlanView(walk: model.walk, tint: tint, showsAnnotations: false)
                        .frame(width: 96, height: 96)
                        .clipShape(.rect(cornerRadius: 20))
                        .glassEffect(.regular, in: .rect(cornerRadius: 20))
                }
            }
            MetricsPanel(walk: model.walk, structure: depth.structure)
            if let message = statusMessage {
                Label(message.text, systemImage: message.symbol)
                    .font(.footnote.weight(.semibold))
                    .padding(.horizontal, 14)
                    .padding(.vertical, 9)
                    .glassEffect(.regular.tint(message.isWarning ? Palette.inspect.opacity(0.35) : nil), in: .capsule)
                    .contentTransition(.opacity)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private var statusMessage: (text: String, symbol: String, isWarning: Bool)? {
        if let confirmation { return (confirmation, "checkmark.circle.fill", false) }
        if model.walk.crossesItself { return ("The boundary crosses itself, so undo the last corner", "exclamationmark.triangle.fill", true) }
        if model.walk.isClosed {
            return usesAR && depth.isAvailable && depth.structure == nil
                ? ("Sweep the camera across the patch to measure its height", "camera.metering.matrix", false)
                : ("Boundary closed. Save it to a patch.", "checkmark.seal", false)
        }
        if !usesAR, depth.isOverlayVisible { return ("Depth Anything V2 on a sample photo. Metric depth needs AR on iPhone.", "cube.transparent", false) }
        if usesAR { return (model.guidance.message, "viewfinder", false) }
        return model.walk.nextSampleCorner != nil
            ? ("Press + to walk to the next corner", "figure.walk", false)
            : ("Every corner is walked, so close the boundary", "point.3.filled.connected.trianglepath.dotted", false)
    }

    private var controls: some View {
        GlassEffectContainer(spacing: 16) {
            HStack(spacing: 16) {
                Button("Undo", systemImage: "arrow.uturn.backward") { model.undo() }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.glass)
                    .buttonBorderShape(.circle)
                    .disabled(model.walk.points.isEmpty)
                if model.walk.isClosed {
                    Button("Save", systemImage: "square.and.arrow.down") { save() }
                        .buttonStyle(.glassProminent)
                        .tint(buttonTint)
                    Button("Start over", systemImage: "arrow.counterclockwise") { model.reset() }
                        .labelStyle(.iconOnly)
                        .buttonStyle(.glass)
                        .buttonBorderShape(.circle)
                } else {
                    Button("Drop corner", systemImage: "plus") { dropCorner() }
                        .labelStyle(.iconOnly)
                        .font(.title.weight(.semibold))
                        .buttonStyle(.glassProminent)
                        .buttonBorderShape(.circle)
                        .tint(buttonTint)
                        .disabled(!canDrop)
                    Button("Close", systemImage: "point.topleft.down.to.point.bottomright.curvepath") { model.close() }
                        .buttonStyle(.glass)
                        .disabled(!model.walk.canClose)
                }
            }
            .controlSize(.extraLarge)
        }
        .padding(.bottom, 16)
    }

    private var canDrop: Bool {
        usesAR ? model.reticleWorld != nil : model.walk.nextSampleCorner != nil
    }

    private func dropCorner() {
        if usesAR {
            if let point = model.reticleWorld {
                model.drop(world: point, location: services.location.location)
            }
        } else if let corner = model.walk.nextSampleCorner {
            model.drop(planar: corner, anchor: target?.coordinate ?? services.location.coordinate ?? fallbackAnchor)
        }
    }

    private var fallbackAnchor: GeoCoordinate {
        services.atlas.featured.first?.bounds?.center ?? GeoCoordinate(latitude: 42.4473, longitude: -71.2245)
    }

    private func save() {
        if let target {
            attach(target)
        } else {
            isChoosingPatch = true
        }
    }

    private func attach(_ patch: Patch) {
        if let ring = model.geographicRing {
            patch.applyBoundary(ring, area: model.walk.area)
        } else {
            patch.areaM2 = model.walk.area
        }
        finish(patch, message: "Saved \(Format.area(model.walk.area)) m² to \(patch.species.commonName)")
    }

    private func createPatch(_ species: Species) {
        guard let ring = model.geographicRing, let center = GeoBounds(ring)?.center else { return }
        let patch = Patch(propertyID: services.atlas.property(containing: center)?.id, species: species, coordinate: center)
        modelContext.insert(patch)
        patch.applyBoundary(ring, area: model.walk.area)
        finish(patch, message: "New \(species.commonName.lowercased()) patch, \(Format.area(model.walk.area)) m²")
    }

    private func finish(_ patch: Patch, message: String) {
        if let structure = depth.structure {
            patch.heightM = structure.heightM
        }
        modelContext.saveOrLog()
        services.sync.queueUpsert(of: patch)
        router.measureTargetID = nil
        model.reset()
        confirmation = message
        Task {
            try? await Task.sleep(for: .seconds(3))
            confirmation = nil
        }
    }
}

private struct TargetChip: View {
    let target: Patch?
    let propertyName: String?
    let onClear: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            if let target {
                SpeciesSwatch(species: target.species, size: 16)
                VStack(alignment: .leading, spacing: 0) {
                    Text(target.species.commonName).font(.footnote.weight(.semibold))
                    Text(propertyName ?? "Lexington").font(.caption2).foregroundStyle(.secondary)
                }
                Button("Measure a new boundary", systemImage: "xmark.circle.fill", action: onClear)
                    .labelStyle(.iconOnly)
                    .foregroundStyle(.secondary)
            } else {
                Image(systemName: "ruler")
                Text("New boundary").font(.footnote.weight(.semibold))
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .glassEffect(.regular, in: .capsule)
    }
}

private struct MetricsPanel: View {
    let walk: BoundaryWalk
    let structure: PatchStructure?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .top) {
                MetricView(label: "Area", value: Format.area(walk.area), unit: "m²", valueFont: .data(.title2, weight: .semibold))
                Spacer()
                MetricView(label: walk.isClosed ? "Perimeter" : "Walked", value: Format.length(walk.perimeter), unit: "m")
                Spacer()
                MetricView(label: "Corners", value: "\(walk.points.count)")
            }
            if let structure {
                Divider()
                HStack(alignment: .top) {
                    MetricView(label: "Height", value: Format.length(structure.heightM), unit: "m")
                    Spacer()
                    MetricView(label: "Seen", value: Format.area(structure.observedAreaM2), unit: "m²")
                    Spacer()
                    MetricView(label: "Cover", value: Format.percent(structure.coverFraction))
                }
                .transition(.opacity)
            }
        }
        .glassPanel(cornerRadius: 22, padding: 14)
        .animation(.snappy, value: walk.points.count)
        .animation(.snappy, value: structure)
    }
}

private struct DepthChip: View {
    @Bindable var depth: DepthSession

    var body: some View {
        Button {
            withAnimation(.easeInOut(duration: 0.25)) { depth.isOverlayVisible.toggle() }
        } label: {
            Label(title, systemImage: depth.isOverlayVisible ? "cube.transparent.fill" : "cube.transparent")
                .font(.caption.weight(.semibold))
                .contentTransition(.symbolEffect(.replace))
        }
        .buttonStyle(.glass)
        .accessibilityLabel(depth.isOverlayVisible ? "Hide depth" : "Show depth")
        .sensoryFeedback(.selection, trigger: depth.isOverlayVisible)
    }

    private var title: String {
        switch depth.status {
        case .metric(let points): "Depth, \(points) points"
        case .relative: "Depth, relative"
        case .starting, .unavailable: "Depth"
        }
    }
}

private struct CameraAlignedImage: View {
    let image: CGImage
    let sensorSize: CGSize

    var body: some View {
        GeometryReader { proxy in
            Image(decorative: image, scale: 1, orientation: .right)
                .resizable()
                .interpolation(.high)
                .aspectRatio(CGSize(width: sensorSize.height, height: sensorSize.width), contentMode: .fill)
                .frame(width: proxy.size.width, height: proxy.size.height)
                .clipped()
        }
        .ignoresSafeArea()
        .allowsHitTesting(false)
    }
}

private struct DepthPreview: View {
    let depth: DepthSession
    @State private var photo: CGImage?

    var body: some View {
        GeometryReader { proxy in
            ZStack {
                Color.black
                if let photo {
                    Image(decorative: photo, scale: 1).resizable().scaledToFill()
                        .frame(width: proxy.size.width, height: proxy.size.height)
                }
                if let overlay = depth.overlay {
                    Image(decorative: overlay, scale: 1).resizable().interpolation(.high)
                        .aspectRatio(depth.sourceSize, contentMode: .fill)
                        .frame(width: proxy.size.width, height: proxy.size.height)
                        .transition(.opacity)
                } else {
                    ProgressView("Running Depth Anything V2…")
                        .padding(16)
                        .glassEffect(.regular, in: .rect(cornerRadius: 16))
                }
            }
            .clipped()
        }
        .ignoresSafeArea()
        .task {
            guard photo == nil else { return }
            photo = await SampleShot.groundLevel.decodedImage(maxPixelSize: 1600)
            if let photo, depth.overlay == nil { await depth.preview(photo) }
        }
    }
}
