import CoreImage
import CoreImage.CIFilterBuiltins

enum EdgeTracer {
    @concurrent
    static func outline(of image: CGImage) async -> CGImage? {
        let source = CIImage(cgImage: image)
        let scale = min(1, 480 / max(source.extent.width, source.extent.height))
        let downscale = CIFilter.lanczosScaleTransform()
        downscale.inputImage = source
        downscale.scale = Float(scale)
        guard let small = downscale.outputImage else { return nil }

        let edges = CIFilter.cannyEdgeDetector()
        edges.inputImage = small
        edges.gaussianSigma = 2.6
        edges.thresholdLow = 0.06
        edges.thresholdHigh = 0.16
        edges.hysteresisPasses = 2

        let tint = CIFilter.blendWithMask()
        tint.inputImage = CIImage(color: CIColor(red: 0.88, green: 0.69, blue: 0)).cropped(to: small.extent)
        tint.backgroundImage = CIImage.empty().cropped(to: small.extent)
        tint.maskImage = edges.outputImage?.cropped(to: small.extent)

        guard let output = tint.outputImage else { return nil }
        return CIContext().createCGImage(output, from: small.extent, format: .RGBA8, colorSpace: CGColorSpace(name: CGColorSpace.sRGB))
    }
}
