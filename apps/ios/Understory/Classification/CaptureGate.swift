import CoreGraphics
import Foundation
import ImageIO

struct CaptureGate: Codable, Hashable, Sendable {
    var version: Int?
    var maxDigitalZoom: Double
    var minSharpness: Double
    var mainCameraFocal35mm: [String: Double]
    var defaultIPhoneFocal35mm: Double
    var retakeHint: String

    enum CodingKeys: String, CodingKey {
        case version
        case maxDigitalZoom = "max_digital_zoom"
        case minSharpness = "min_sharpness"
        case mainCameraFocal35mm = "main_camera_focal35mm"
        case defaultIPhoneFocal35mm = "default_iphone_focal35mm"
        case retakeHint = "retake_hint"
    }

    init(maxDigitalZoom: Double, minSharpness: Double, mainCameraFocal35mm: [String: Double] = [:],
         defaultIPhoneFocal35mm: Double = 26, retakeHint: String = CaptureGate.fallbackHint) {
        self.maxDigitalZoom = maxDigitalZoom
        self.minSharpness = minSharpness
        self.mainCameraFocal35mm = mainCameraFocal35mm
        self.defaultIPhoneFocal35mm = defaultIPhoneFocal35mm
        self.retakeHint = retakeHint
    }

    init(from decoder: any Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        version = try c.decodeIfPresent(Int.self, forKey: .version)
        maxDigitalZoom = try c.decode(Double.self, forKey: .maxDigitalZoom)
        minSharpness = try c.decode(Double.self, forKey: .minSharpness)
        mainCameraFocal35mm = try c.decodeIfPresent([String: Double].self, forKey: .mainCameraFocal35mm) ?? [:]
        defaultIPhoneFocal35mm = try c.decodeIfPresent(Double.self, forKey: .defaultIPhoneFocal35mm) ?? 26
        retakeHint = Self.displayed(try c.decodeIfPresent(String.self, forKey: .retakeHint) ?? Self.fallbackHint)
    }

    static let fallbackHint = "Retake closer so the plant fills the frame. Hold the phone steady and use 1× or 2×, not digital zoom."

    static func displayed(_ hint: String) -> String {
        hint.replacingOccurrences(of: "1x", with: "1×")
            .replacingOccurrences(of: "2x", with: "2×")
            .replacingOccurrences(of: "the frame: hold", with: "the frame. Hold")
    }

    enum Reason: String, Sendable, Hashable {
        case zoom
        case blur
        case zoomAndBlur = "zoom+blur"
    }

    func reason(for capture: CaptureQuality) -> Reason? {
        let zoomed = (capture.zoom ?? 0) > maxDigitalZoom
        let blurred = capture.sharpness.map { $0 < minSharpness } ?? false
        return switch (zoomed, blurred) {
        case (true, true): .zoomAndBlur
        case (true, false): .zoom
        case (false, true): .blur
        case (false, false): nil
        }
    }

    func zoom(make: String?, model: String?, focal35: Double?, digitalZoomRatio: Double?) -> (value: Double, source: CaptureQuality.ZoomSource)? {
        if let focal35, focal35 != 0, make?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == "apple" {
            let base = mainCameraFocal35mm[model?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""] ?? defaultIPhoneFocal35mm
            return (focal35 / base, .focal35)
        }
        if let digitalZoomRatio, digitalZoomRatio != 0 {
            return (digitalZoomRatio, .digitalZoomRatioLowerBound)
        }
        return nil
    }

    struct Retake: Sendable, Hashable {
        let reason: Reason
        let zoom: Double?
        let hint: String

        private var zoomText: String {
            zoom.map { "\($0.formatted(.number.precision(.fractionLength(1))))×" } ?? "digital"
        }

        var statement: String {
            switch reason {
            case .zoom: "Shot at \(zoomText) zoom: too far to call PULL from this photo."
            case .blur: "Too blurred to call PULL from this photo."
            case .zoomAndBlur: "Zoomed to \(zoomText) and blurred: too unclear to call PULL from this photo."
            }
        }

        var view: NextBestView {
            NextBestView(instruction: reason == .blur ? "Retake it steadier" : "Retake it at 1× or 2×", rationale: hint,
                         symbol: reason == .blur ? "camera.aperture" : "plus.magnifyingglass")
        }
    }
}

struct CaptureQuality: Sendable, Hashable {
    enum ZoomSource: String, Sendable, Hashable {
        case focal35
        case digitalZoomRatioLowerBound = "digital_zoom_ratio_lower_bound"
    }

    var zoom: Double?
    var zoomSource: ZoomSource?
    var sharpness: Double?

    @concurrent
    static func measure(_ data: Data, gate: CaptureGate) async -> CaptureQuality {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return CaptureQuality() }
        let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any] ?? [:]
        let tiff = properties[kCGImagePropertyTIFFDictionary] as? [CFString: Any] ?? [:]
        let exif = properties[kCGImagePropertyExifDictionary] as? [CFString: Any] ?? [:]
        let zoom = gate.zoom(make: tiff[kCGImagePropertyTIFFMake] as? String, model: tiff[kCGImagePropertyTIFFModel] as? String,
                             focal35: (exif[kCGImagePropertyExifFocalLenIn35mmFilm] as? NSNumber)?.doubleValue,
                             digitalZoomRatio: (exif[kCGImagePropertyExifDigitalZoomRatio] as? NSNumber)?.doubleValue)
        return CaptureQuality(zoom: zoom?.value, zoomSource: zoom?.source, sharpness: Sharpness.of(data))
    }
}
