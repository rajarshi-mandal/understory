@preconcurrency import AVFoundation

actor CameraService {
    enum Status: Equatable {
        case idle, running, denied, unavailable
    }

    enum CameraError: LocalizedError {
        case notRunning, captureFailed

        var errorDescription: String? {
            switch self {
            case .notRunning: "The camera isn’t running."
            case .captureFailed: "The photo couldn’t be captured."
            }
        }
    }

    static var isAvailable: Bool {
        AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) != nil
    }

    nonisolated let previewSource: PreviewSource
    nonisolated var unownedExecutor: UnownedSerialExecutor { sessionQueue.asUnownedSerialExecutor() }

    private nonisolated let sessionQueue = DispatchSerialQueue(label: "com.rajarshimandal.understory.camera")
    private let session = AVCaptureSession()
    private let photoOutput = AVCapturePhotoOutput()
    private var device: AVCaptureDevice?
    private(set) var lastZoom: Double?

    static let maxZoom = 2.0
    private var rotationCoordinator: AVCaptureDevice.RotationCoordinator?
    private var inFlight: [Int64: PhotoCaptureDelegate] = [:]
    private var isConfigured = false

    init() {
        previewSource = PreviewSource(session: session)
    }

    func start() async -> Status {
        guard Self.isAvailable else { return .unavailable }
        guard await Self.authorize() else { return .denied }
        do {
            try configureIfNeeded()
        } catch {
            return .unavailable
        }
        if !session.isRunning { session.startRunning() }
        return .running
    }

    func stop() {
        if session.isRunning { session.stopRunning() }
    }

    func capturePhoto() async throws -> Data {
        guard session.isRunning else { throw CameraError.notRunning }
        if let connection = photoOutput.connection(with: .video), let rotationCoordinator {
            connection.videoRotationAngle = rotationCoordinator.videoRotationAngleForHorizonLevelCapture
        }
        let settings = AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg])
        settings.photoQualityPrioritization = .balanced
        let captureID = settings.uniqueID
        lastZoom = device.map { Double($0.videoZoomFactor * $0.displayVideoZoomFactorMultiplier) }
        return try await withCheckedThrowingContinuation { continuation in
            let delegate = PhotoCaptureDelegate { [weak self] result in
                continuation.resume(with: result)
                Task { await self?.finish(captureID) }
            }
            inFlight[captureID] = delegate
            photoOutput.capturePhoto(with: settings, delegate: delegate)
        }
    }

    private func finish(_ id: Int64) {
        inFlight[id] = nil
    }

    private func configureIfNeeded() throws {
        guard !isConfigured else { return }
        guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back) else {
            throw CameraError.notRunning
        }
        let input = try AVCaptureDeviceInput(device: device)
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        session.sessionPreset = .photo
        guard session.canAddInput(input), session.canAddOutput(photoOutput) else { throw CameraError.notRunning }
        session.addInput(input)
        session.addOutput(photoOutput)
        photoOutput.maxPhotoQualityPrioritization = .balanced
        rotationCoordinator = AVCaptureDevice.RotationCoordinator(device: device, previewLayer: nil)
        let cap = max(1, CGFloat(Self.maxZoom) / device.displayVideoZoomFactorMultiplier)
        if device.videoZoomFactor > cap, (try? device.lockForConfiguration()) != nil {
            device.videoZoomFactor = cap
            device.unlockForConfiguration()
        }
        self.device = device
        isConfigured = true
    }

    private static func authorize() async -> Bool {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: true
        case .notDetermined: await AVCaptureDevice.requestAccess(for: .video)
        default: false
        }
    }
}

private final class PhotoCaptureDelegate: NSObject, AVCapturePhotoCaptureDelegate, Sendable {
    private let completion: @Sendable (Result<Data, any Error>) -> Void

    init(completion: @escaping @Sendable (Result<Data, any Error>) -> Void) {
        self.completion = completion
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: (any Error)?) {
        if let error {
            completion(.failure(error))
        } else if let data = photo.fileDataRepresentation() {
            completion(.success(data))
        } else {
            completion(.failure(CameraService.CameraError.captureFailed))
        }
    }
}

struct PreviewSource: @unchecked Sendable {
    fileprivate let session: AVCaptureSession

    @MainActor
    func connect(_ layer: AVCaptureVideoPreviewLayer) {
        layer.session = session
    }
}
