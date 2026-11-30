import ARKit
import RealityKit
import SwiftUI

struct ARBoundaryView: UIViewRepresentable {
    let model: MeasureModel
    let depth: DepthSession
    let location: LocationService
    let isActive: Bool

    static var isSupported: Bool { ARWorldTrackingConfiguration.isSupported }

    func makeCoordinator() -> Coordinator {
        Coordinator(model: model, depth: depth, location: location)
    }

    func makeUIView(context: Context) -> ARView {
        let view = ARView(frame: .zero, cameraMode: .ar, automaticallyConfigureSession: false)
        view.renderOptions = [.disableMotionBlur, .disableDepthOfField, .disablePersonOcclusion]

        let coaching = ARCoachingOverlayView()
        coaching.session = view.session
        coaching.goal = .horizontalPlane
        coaching.activatesAutomatically = true
        coaching.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(coaching)
        NSLayoutConstraint.activate([
            coaching.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            coaching.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            coaching.topAnchor.constraint(equalTo: view.topAnchor),
            coaching.bottomAnchor.constraint(equalTo: view.bottomAnchor),
        ])

        view.addGestureRecognizer(UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handleTap)))
        context.coordinator.attach(to: view)
        return view
    }

    func updateUIView(_ uiView: ARView, context: Context) {
        context.coordinator.setRunning(isActive)
    }

    static func dismantleUIView(_ uiView: ARView, coordinator: Coordinator) {
        coordinator.detach()
        uiView.session.pause()
    }

    @MainActor
    final class Coordinator: NSObject {
        private let model: MeasureModel
        private let depth: DepthSession
        private let location: LocationService
        private weak var view: ARView?
        private var displayLink: CADisplayLink?
        private var isRunning = false

        init(model: MeasureModel, depth: DepthSession, location: LocationService) {
            self.model = model
            self.depth = depth
            self.location = location
        }

        func attach(to view: ARView) {
            self.view = view
            let link = CADisplayLink(target: self, selector: #selector(step))
            link.add(to: .main, forMode: .common)
            displayLink = link
        }

        func detach() {
            displayLink?.invalidate()
            displayLink = nil
        }

        func setRunning(_ running: Bool) {
            guard let view, running != isRunning else { return }
            isRunning = running
            displayLink?.isPaused = !running
            if running {
                let configuration = ARWorldTrackingConfiguration()
                configuration.planeDetection = [.horizontal]
                configuration.worldAlignment = .gravityAndHeading
                view.session.run(configuration)
            } else {
                view.session.pause()
            }
        }

        @objc private func step() {
            guard let view, let frame = view.session.currentFrame else { return }
            let center = CGPoint(x: view.bounds.midX, y: view.bounds.midY)
            let hit = groundHit(at: center, in: view)

            model.cameraWorld = frame.camera.transform.translation
            model.reticleWorld = hit
            model.reticlePoint = hit.flatMap { view.project($0) }
            model.projectedCorners = model.worldCorners.map { view.project($0) }

            let guidance = Self.guidance(for: frame.camera.trackingState, hasSurface: hit != nil)
            if model.guidance != guidance { model.guidance = guidance }

            if depth.isAvailable, case .normal = frame.camera.trackingState {
                depth.submit(CIImage(cvPixelBuffer: frame.capturedImage), camera: CameraSnapshot(frame.camera),
                             featurePoints: frame.rawFeaturePoints?.points ?? [])
            }
        }

        @objc func handleTap(_ gesture: UITapGestureRecognizer) {
            guard let view, let hit = groundHit(at: gesture.location(in: view), in: view) else { return }
            model.drop(world: hit, location: location.location)
        }

        private func groundHit(at point: CGPoint, in view: ARView) -> SIMD3<Float>? {
            let result = view.raycast(from: point, allowing: .existingPlaneGeometry, alignment: .horizontal).first
                ?? view.raycast(from: point, allowing: .estimatedPlane, alignment: .horizontal).first
            return result?.worldTransform.translation
        }

        private static func guidance(for state: ARCamera.TrackingState, hasSurface: Bool) -> MeasureModel.Guidance {
            switch state {
            case .notAvailable: .unavailable
            case .limited(.initializing): .starting
            case .limited(.excessiveMotion): .slowDown
            case .limited(.insufficientFeatures): .needsDetail
            case .limited(.relocalizing): .relocalizing
            case .limited: .starting
            case .normal: hasSurface ? .ready : .findSurface
            }
        }
    }
}

private extension simd_float4x4 {
    var translation: SIMD3<Float> { SIMD3(columns.3.x, columns.3.y, columns.3.z) }
}

private extension CameraSnapshot {
    init(_ camera: ARCamera) {
        self.init(transform: camera.transform, intrinsics: camera.intrinsics,
                  imageSize: SIMD2(Double(camera.imageResolution.width), Double(camera.imageResolution.height)))
    }
}
