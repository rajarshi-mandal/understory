import SwiftUI

struct MessagePhotoCapture: View {
    let onCapture: (Data) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var camera = FieldCamera()
    @State private var isCapturing = false

    var body: some View {
        ZStack {
            FieldCameraView(camera: camera)
        }
        .overlay(alignment: .topLeading) {
            Button("Cancel", systemImage: "xmark") { dismiss() }
                .labelStyle(.iconOnly)
                .buttonStyle(.glass)
                .buttonBorderShape(.circle)
                .controlSize(.large)
                .padding(16)
        }
        .overlay(alignment: .bottom) {
            VStack(spacing: 16) {
                if camera.isSimulated {
                    SamplePicker(camera: camera)
                }
                Button {
                    Task { await capture() }
                } label: {
                    Circle()
                        .fill(.white)
                        .frame(width: 64, height: 64)
                        .padding(6)
                        .contentShape(.circle)
                }
                .buttonStyle(.plain)
                .glassEffect(.regular.interactive(), in: .circle)
                .disabled(isCapturing)
                .accessibilityLabel("Take photo")
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .task { await camera.start() }
        .onDisappear { Task { await camera.stop() } }
        .statusBarHidden()
    }

    private func capture() async {
        isCapturing = true
        defer { isCapturing = false }
        if camera.status != .running { await camera.start() }
        guard let jpeg = try? await camera.capture() else { return }
        onCapture(jpeg)
        dismiss()
    }
}
