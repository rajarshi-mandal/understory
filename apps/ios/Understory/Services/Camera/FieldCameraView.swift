import SwiftUI

struct FieldCameraView: View {
    let camera: FieldCamera

    var body: some View {
        ZStack {
            Color.black
            if let source = camera.previewSource {
                CameraPreview(source: source)
            } else {
                SampleViewfinder(sample: camera.sample)
            }
            if camera.status == .denied {
                CameraDeniedView()
            }
        }
        .ignoresSafeArea()
    }
}

private struct SampleViewfinder: View {
    let sample: SampleShot
    @State private var image: Image?

    var body: some View {
        GeometryReader { proxy in
            if let image {
                image
                    .resizable()
                    .scaledToFill()
                    .frame(width: proxy.size.width, height: proxy.size.height)
                    .phaseAnimator([false, true]) { view, drifted in
                        view
                            .scaleEffect(drifted ? 1.035 : 1.0)
                            .offset(x: drifted ? -4 : 3, y: drifted ? 3 : -2)
                    } animation: { _ in .easeInOut(duration: 3.2) }
                    .clipped()
                    .transition(.opacity)
            }
        }
        .task(id: sample) {
            let decoded = await sample.decodedImage()
            withAnimation(.easeOut(duration: 0.25)) {
                image = decoded.map { Image(decorative: $0, scale: 1) }
            }
        }
    }
}

struct SamplePicker: View {
    @Bindable var camera: FieldCamera

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Simulator, with sample field photos", systemImage: "photo.on.rectangle.angled")
                .font(.caption2.weight(.semibold))
                .foregroundStyle(.secondary)
                .padding(.horizontal, 4)
            ScrollView(.horizontal) {
                HStack(spacing: 10) {
                    ForEach(SampleShot.all) { shot in
                        SampleThumbnail(shot: shot, isSelected: shot == camera.sample)
                            .onTapGesture {
                                withAnimation(.snappy) { camera.sample = shot }
                            }
                            .accessibilityLabel(shot.title)
                            .accessibilityAddTraits(shot == camera.sample ? [.isButton, .isSelected] : .isButton)
                    }
                }
                .padding(.horizontal, 2)
            }
            .scrollIndicators(.hidden)
        }
        .padding(12)
        .glassEffect(.regular, in: .rect(cornerRadius: 24))
        .sensoryFeedback(.selection, trigger: camera.sample)
    }
}

private struct SampleThumbnail: View {
    let shot: SampleShot
    let isSelected: Bool
    @State private var image: Image?

    var body: some View {
        VStack(spacing: 4) {
            ZStack {
                RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.white.opacity(0.12))
                image?.resizable().scaledToFill()
            }
            .frame(width: 58, height: 58)
            .clipShape(.rect(cornerRadius: 12, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .strokeBorder(Color.accent, lineWidth: isSelected ? 2.5 : 0)
            }
            .scaleEffect(isSelected ? 1.06 : 1)
            Text(shot.title)
                .font(.caption2.weight(isSelected ? .semibold : .regular))
                .foregroundStyle(isSelected ? .primary : .secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.85)
                .frame(width: 72)
        }
        .task {
            image = await shot.decodedImage(maxPixelSize: 180).map { Image(decorative: $0, scale: 1) }
        }
    }
}

private struct CameraDeniedView: View {
    var body: some View {
        ContentUnavailableView {
            Label("Camera access is off", systemImage: "camera.badge.ellipsis")
        } description: {
            Text("Understory needs the camera to identify plants. Turn it on in Settings.")
        } actions: {
            Button("Open Settings") {
                if let url = URL(string: UIApplication.openSettingsURLString) {
                    UIApplication.shared.open(url)
                }
            }
            .buttonStyle(.glassProminent)
        }
        .foregroundStyle(.white)
    }
}
