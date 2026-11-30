import CoreGraphics
import CoreImage
import Foundation
import Observation

@MainActor
@Observable
final class DepthSession {
    enum Status: Equatable {
        case unavailable
        case starting
        case metric(points: Int)
        case relative
    }

    private(set) var status: Status
    private(set) var overlay: CGImage?
    private(set) var sourceSize = CGSize(width: 4, height: 3)
    private(set) var structure: PatchStructure?
    var isOverlayVisible = true

    private let estimator: DepthAnythingEstimator?
    private var isBusy = false
    private var lastFrame = ContinuousClock.now - .seconds(1)
    private var grid: StructureGrid?

    nonisolated private static let frameInterval = Duration.milliseconds(250)
    nonisolated private static let minimumPoints = 20

    init(estimator: DepthAnythingEstimator? = DepthAnythingEstimator(), showsOverlay: Bool = true) {
        self.estimator = estimator
        status = estimator == nil ? .unavailable : .starting
        isOverlayVisible = showsOverlay
    }

    var isAvailable: Bool { estimator != nil }

    func track(boundary: [SIMD2<Double>]?, groundHeight: Double?) {
        if let boundary, let groundHeight {
            grid = StructureGrid(boundary: boundary, groundHeight: groundHeight)
        } else {
            grid = nil
        }
        structure = nil
    }

    func submit(_ image: CIImage, camera: CameraSnapshot, featurePoints: [SIMD3<Float>]) {
        guard let estimator, !isBusy, ContinuousClock.now - lastFrame >= Self.frameInterval else { return }
        isBusy = true
        lastFrame = .now
        let samplesStructure = grid != nil
        Task {
            defer { isBusy = false }
            guard let map = try? await estimator.relativeDepth(of: image) else { return }
            let frame = await Self.analyze(map, camera: camera, featurePoints: featurePoints, sampleWorld: samplesStructure)
            overlay = frame.overlay
            sourceSize = CGSize(width: camera.imageSize.x, height: camera.imageSize.y)
            status = frame.alignment.map { .metric(points: $0.inlierCount) } ?? .relative
            if var grid, !frame.world.isEmpty {
                grid.add(frame.world)
                self.grid = grid
                structure = grid.estimate
            }
        }
    }

    func preview(_ image: CGImage) async {
        guard let estimator, let map = try? await estimator.relativeDepth(of: CIImage(cgImage: image)) else { return }
        overlay = await Self.render(map)
        sourceSize = CGSize(width: image.width, height: image.height)
        status = .relative
    }

    @concurrent
    private static func render(_ map: RelativeDepthMap) async -> CGImage? {
        DepthOverlay.render(map, alignment: nil)
    }

    @concurrent
    private static func analyze(_ map: RelativeDepthMap, camera: CameraSnapshot, featurePoints: [SIMD3<Float>],
                                sampleWorld: Bool) async -> (alignment: DepthAlignment?, overlay: CGImage?, world: [SIMD3<Double>]) {
        let correspondences = DepthCorrespondence.collect(points: featurePoints, camera: camera, depth: map)
        let alignment = DepthScaleAligner.align(correspondences).flatMap { $0.inlierCount >= minimumPoints ? $0 : nil }
        var world: [SIMD3<Double>] = []
        if sampleWorld, let alignment {
            for row in stride(from: 3, to: map.height, by: 6) {
                for column in stride(from: 3, to: map.width, by: 6) {
                    let point = SIMD2((Double(column) + 0.5) / Double(map.width), (Double(row) + 0.5) / Double(map.height))
                    guard let metres = alignment.metricDepth(fromRelative: Double(map.values[row * map.width + column])),
                          metres < 12
                    else { continue }
                    world.append(camera.unproject(point, depth: metres))
                }
            }
        }
        return (alignment, DepthOverlay.render(map, alignment: alignment), world)
    }
}
