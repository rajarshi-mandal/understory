import CoreImage
import CoreML
import Foundation

actor DepthAnythingEstimator: DepthEstimator {
    static let modelName = "DepthAnythingV2SmallF16"

    enum EstimatorError: LocalizedError {
        case unexpectedOutput

        var errorDescription: String? { "Depth Anything returned an output this build doesn’t understand." }
    }

    private let modelURL: URL
    private var model: MLModel?
    #if targetEnvironment(simulator)
    private var computeUnits = MLComputeUnits.cpuOnly
    #else
    private var computeUnits = MLComputeUnits.all
    #endif
    private var inputSize = (width: 518, height: 392)
    private var input: CVPixelBuffer?
    private let context = CIContext(options: [.cacheIntermediates: false])

    init?(bundle: Bundle = .main) {
        guard let url = bundle.url(forResource: Self.modelName, withExtension: "mlmodelc") else { return nil }
        modelURL = url
    }

    static var isBundled: Bool { Bundle.main.url(forResource: modelName, withExtension: "mlmodelc") != nil }

    func relativeDepth(of image: CIImage) async throws -> RelativeDepthMap {
        try infer(image)
    }

    private func infer(_ image: CIImage) throws -> RelativeDepthMap {
        let map = try predict(image)
        guard map.isFlat, computeUnits != .cpuOnly else { return map }
        computeUnits = .cpuOnly
        model = nil
        return try predict(image)
    }

    private func predict(_ image: CIImage) throws -> RelativeDepthMap {
        let model = try loadedModel()
        let pixels = try inputBuffer()
        let scaled = image
            .transformed(by: CGAffineTransform(translationX: -image.extent.minX, y: -image.extent.minY))
            .transformed(by: CGAffineTransform(scaleX: CGFloat(inputSize.width) / image.extent.width,
                                               y: CGFloat(inputSize.height) / image.extent.height))
        context.render(scaled, to: pixels)
        let output = try model.prediction(from: MLDictionaryFeatureProvider(dictionary: ["image": MLFeatureValue(pixelBuffer: pixels)]))
        guard let depth = output.featureValue(for: "depth")?.imageBufferValue else { throw EstimatorError.unexpectedOutput }
        return try Self.read(depth)
    }

    private func loadedModel() throws -> MLModel {
        if let model { return model }
        let configuration = MLModelConfiguration()
        configuration.computeUnits = computeUnits
        let loaded = try MLModel(contentsOf: modelURL, configuration: configuration)
        if let constraint = loaded.modelDescription.inputDescriptionsByName["image"]?.imageConstraint {
            inputSize = (constraint.pixelsWide, constraint.pixelsHigh)
        }
        model = loaded
        return loaded
    }

    private func inputBuffer() throws -> CVPixelBuffer {
        if let input { return input }
        var buffer: CVPixelBuffer?
        let attributes = [kCVPixelBufferIOSurfacePropertiesKey: [:]] as CFDictionary
        guard CVPixelBufferCreate(nil, inputSize.width, inputSize.height, kCVPixelFormatType_32BGRA, attributes, &buffer) == kCVReturnSuccess,
              let buffer
        else { throw EstimatorError.unexpectedOutput }
        input = buffer
        return buffer
    }

    private static func read(_ buffer: CVPixelBuffer) throws -> RelativeDepthMap {
        guard CVPixelBufferGetPixelFormatType(buffer) == kCVPixelFormatType_OneComponent16Half else { throw EstimatorError.unexpectedOutput }
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        guard let base = CVPixelBufferGetBaseAddress(buffer) else { throw EstimatorError.unexpectedOutput }
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        let stride = CVPixelBufferGetBytesPerRow(buffer)
        var values = [Float](repeating: 0, count: width * height)
        for row in 0..<height {
            let line = base.advanced(by: row * stride).assumingMemoryBound(to: Float16.self)
            for column in 0..<width {
                values[row * width + column] = Float(line[column])
            }
        }
        return RelativeDepthMap(width: width, height: height, values: values)
    }
}

private extension RelativeDepthMap {
    var isFlat: Bool {
        guard let first = values.first else { return true }
        return !values.contains { abs($0 - first) > 1e-4 }
    }
}
