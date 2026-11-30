import AVFoundation
import SwiftUI

struct CameraPreview: UIViewRepresentable {
    let source: PreviewSource

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        source.connect(view.previewLayer)
        return view
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {}

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }

        var previewLayer: AVCaptureVideoPreviewLayer {
            layer as! AVCaptureVideoPreviewLayer
        }

        init() {
            super.init(frame: .zero)
            previewLayer.videoGravity = .resizeAspectFill
            backgroundColor = .black
        }

        @available(*, unavailable)
        required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }
    }
}
