import SwiftData
import SwiftUI

struct RevisitView: View {
    let patch: Patch

    @Environment(\.dismiss) private var dismiss
    @Environment(AppServices.self) private var services
    @Environment(\.modelContext) private var modelContext
    @State private var camera = FieldCamera()
    @State private var ghost: CGImage?
    @State private var outline: CGImage?
    @State private var ghostOpacity = 0.45
    @State private var showsOutline = false
    @State private var shot: (jpeg: Data, image: CGImage, heading: Double?)?
    @State private var isCapturing = false
    @State private var log = VisitLog()

    private var reference: PatchPhoto? { patch.latestPhoto }

    var body: some View {
        ZStack {
            FieldCameraView(camera: camera)
            if let shot {
                FullBleedImage(image: shot.image)
                    .transition(.opacity)
            } else {
                GhostLayer(ghost: ghost, outline: outline, opacity: ghostOpacity, showsOutline: showsOutline)
            }
        }
        .overlay(alignment: .top) { header }
        .overlay(alignment: .bottom) {
            Group {
                if shot != nil {
                    LogVisitPanel(log: $log, onRetake: { withAnimation { shot = nil } }, onSave: save)
                } else {
                    alignmentControls
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 8)
        }
        .animation(.spring(duration: 0.4), value: shot == nil)
        .sensoryFeedback(.impact(weight: .light), trigger: isCapturing) { _, capturing in capturing }
        .sensoryFeedback(.selection, trigger: showsOutline)
        .task {
            await camera.start()
            await loadReference()
        }
        .onDisappear { Task { await camera.stop() } }
        .statusBarHidden()
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            Button("Close", systemImage: "xmark") { dismiss() }
                .labelStyle(.iconOnly)
                .buttonStyle(.glass)
                .buttonBorderShape(.circle)
                .controlSize(.large)
            VStack(alignment: .leading, spacing: 2) {
                Text("Revisit the \(patch.species.commonName.lowercased())")
                    .font(.headline)
                Group {
                    if let reference {
                        let heading = reference.headingDegrees.map { ", facing \(Format.bearing($0))" } ?? ""
                        Text("Line up with \(reference.takenAt.formatted(date: .abbreviated, time: .omitted))\(heading)")
                    } else {
                        Text("No earlier photo, so this one becomes the reference")
                    }
                }
                .font(.caption)
                .foregroundStyle(.secondary)
                if shot == nil, let target = reference?.headingDegrees, let current = services.location.heading {
                    TurnGuide(turn: headingTurn(from: current, to: target))
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
            .glassEffect(.regular, in: .rect(cornerRadius: 18))
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private var alignmentControls: some View {
        VStack(spacing: 14) {
            if camera.isSimulated {
                SamplePicker(camera: camera)
            }
            if ghost != nil {
                HStack(spacing: 12) {
                    Image(systemName: "circle.dashed")
                    Slider(value: $ghostOpacity, in: 0.1...0.9)
                        .disabled(showsOutline)
                        .accessibilityLabel("Ghost opacity")
                    Image(systemName: "circle.fill")
                    Toggle(isOn: $showsOutline.animation(.easeInOut(duration: 0.2))) {
                        Label("Edges", systemImage: "scribble.variable")
                    }
                    .toggleStyle(.button)
                    .buttonStyle(.glass)
                    .disabled(outline == nil)
                }
                .font(.footnote.weight(.semibold))
                .glassPanel(cornerRadius: 22, padding: 12)
            }
            Button {
                Task { await takePhoto() }
            } label: {
                Circle()
                    .fill(.white)
                    .frame(width: 64, height: 64)
                    .padding(6)
            }
            .buttonStyle(.plain)
            .glassEffect(.regular.interactive(), in: .circle)
            .disabled(isCapturing || camera.status != .running)
            .accessibilityLabel("Take revisit photo")
        }
    }

    private func loadReference() async {
        guard let reference else { return }
        ghost = await PhotoLoader.shared.image(for: reference.loaderSource(server: services.settings.serverURL), maxPixelSize: 1600)
        if let ghost {
            outline = await EdgeTracer.outline(of: ghost)
        }
    }

    private func takePhoto() async {
        isCapturing = true
        defer { isCapturing = false }
        let heading = services.location.heading
        guard let jpeg = try? await camera.capture(), let image = await ImageDecoding.decode(jpeg) else { return }
        log = VisitLog(action: patch.status == .active ? .removed : .survey)
        shot = (jpeg, image, heading)
    }

    private func save() {
        guard let shot else { return }
        let photo = PatchPhoto(takenAt: .now, headingDegrees: shot.heading, jpegData: shot.jpeg)
        let visit = Visit(action: log.action, effortPersonMinutes: log.minutes, photoIDs: [photo.id], notes: log.notes)
        patch.photos.append(photo)
        patch.visits.append(visit)
        patch.record(log.action, cleared: log.isCleared)
        modelContext.saveOrLog()
        services.sync.queueUpload(of: photo)
        services.sync.queueUpsert(of: patch)
        services.sync.queueUpsert(of: visit)
        dismiss()
    }
}

private struct TurnGuide: View {
    let turn: Double

    var body: some View {
        let degrees = Int(abs(turn).rounded())
        Group {
            if degrees <= 5 {
                Label("Facing the same way", systemImage: "checkmark.circle.fill")
                    .foregroundStyle(Palette.safe)
            } else {
                Label("Turn \(degrees)° \(turn > 0 ? "right" : "left")", systemImage: turn > 0 ? "arrow.turn.up.right" : "arrow.turn.up.left")
            }
        }
        .font(.caption.weight(.semibold))
        .contentTransition(.numericText())
        .animation(.snappy, value: degrees)
        .sensoryFeedback(.success, trigger: degrees <= 5) { _, aligned in aligned }
    }
}

struct VisitLog {
    var action: VisitAction = .survey
    var minutes = 15
    var notes = ""
    var isCleared = false
}

private struct GhostLayer: View {
    let ghost: CGImage?
    let outline: CGImage?
    let opacity: Double
    let showsOutline: Bool

    var body: some View {
        ZStack {
            if showsOutline, let outline {
                FullBleedImage(image: outline)
                    .transition(.opacity)
            } else if let ghost {
                FullBleedImage(image: ghost)
                    .opacity(opacity)
                    .transition(.opacity)
            }
        }
        .allowsHitTesting(false)
    }
}

private struct FullBleedImage: View {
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

private struct LogVisitPanel: View {
    @Binding var log: VisitLog
    let onRetake: () -> Void
    let onSave: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Eyebrow("Log this visit")
            Picker("What happened", selection: $log.action) {
                ForEach(VisitAction.allCases) { action in
                    Label(action.title, systemImage: action.symbol).tag(action)
                }
            }
            .pickerStyle(.segmented)
            HStack {
                Text("Effort")
                    .font(.subheadline)
                Spacer()
                Text("\(log.minutes) person-min")
                    .font(.data(.subheadline, weight: .semibold))
                    .contentTransition(.numericText(value: Double(log.minutes)))
                Stepper("Effort", value: $log.minutes.animation(.snappy), in: 0...600, step: 5)
                    .labelsHidden()
            }
            TextField("Notes, such as regrowth, seedlings nearby, or access", text: $log.notes, axis: .vertical)
                .lineLimit(1...3)
                .font(.subheadline)
            if log.action != .survey {
                Toggle("Patch fully cleared", isOn: $log.isCleared)
                    .font(.subheadline)
            }
            GlassEffectContainer(spacing: 10) {
                HStack(spacing: 10) {
                    Button("Retake", systemImage: "arrow.counterclockwise", action: onRetake)
                        .buttonStyle(.glass)
                    Button("Save visit", systemImage: "checkmark", action: onSave)
                        .buttonStyle(.glassProminent)
                        .frame(maxWidth: .infinity)
                }
                .controlSize(.large)
            }
        }
        .glassPanel(cornerRadius: 28, padding: 18)
    }
}
