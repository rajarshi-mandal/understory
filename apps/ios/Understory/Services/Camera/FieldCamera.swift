import Foundation
import Observation

@MainActor
@Observable
final class FieldCamera {
    private(set) var status: CameraService.Status = .idle
    var sample: SampleShot = SampleShot.all[0]
    private(set) var lastZoom: Double?

    private let service: CameraService?

    init() {
        service = CameraService.isAvailable ? CameraService() : nil
    }

    var isSimulated: Bool { service == nil }
    var previewSource: PreviewSource? { service?.previewSource }

    func start() async {
        guard let service else {
            status = .running
            return
        }
        status = await service.start()
    }

    func stop() async {
        await service?.stop()
        status = .idle
    }

    func capture() async throws -> Data {
        if let service {
            let data = try await service.capturePhoto()
            lastZoom = await service.lastZoom
            return data
        }
        lastZoom = nil
        guard let data = sample.loadData() else { throw CameraService.CameraError.captureFailed }
        return data
    }
}
