import CoreGraphics
import CoreLocation
import Foundation
import ImageIO
import Observation
import OSLog
import SwiftData

@MainActor
@Observable
final class ScanModel {
    enum Phase: Equatable {
        case framing, analyzing, result, saved
    }

    struct Shot {
        let jpeg: Data
        let image: CGImage
        let takenAt: Date
        let heading: Double?
        var place: GeoCoordinate? = nil
        let classification: Classification
    }

    private(set) var phase: Phase = .framing
    private(set) var frozenImage: CGImage?
    private(set) var shots: [Shot] = []
    private(set) var hint: NextBestView?
    private(set) var savedPatch: Patch?
    private(set) var errorMessage: String?

    var latest: Shot? { shots.last }
    var isFollowUp: Bool { shots.count > 1 }

    func capture(with camera: FieldCamera, classifier: any SpeciesClassifier, heading: Double?) async {
        guard phase == .framing else { return }
        errorMessage = nil
        do {
            let jpeg = try await camera.capture()
            try await analyze(jpeg, classifier: classifier, takenAt: .now, heading: heading, place: nil, cameraZoom: camera.lastZoom)
        } catch {
            fail(error)
        }
    }

    func analyze(libraryPhoto data: Data, classifier: any SpeciesClassifier) async {
        guard phase == .framing else { return }
        errorMessage = nil
        let metadata = PhotoMetadata(data)
        do {
            try await analyze(data, classifier: classifier, takenAt: metadata.takenAt ?? .now, heading: metadata.heading,
                              place: metadata.coordinate, cameraZoom: nil, imported: true)
        } catch {
            fail(error)
        }
    }

    func failImport() {
        errorMessage = "That photo couldn’t be opened."
    }

    private func analyze(_ data: Data, classifier: any SpeciesClassifier, takenAt: Date, heading: Double?,
                         place: GeoCoordinate?, cameraZoom: Double?, imported: Bool = false) async throws {
        guard let image = await ImageDecoding.decode(data) else { throw CameraService.CameraError.captureFailed }
        frozenImage = image
        phase = .analyzing
        let measuring = classifier.calibration.captureGate.map { gate in
            Task { await CaptureQuality.measure(data, gate: gate) }
        }
        var classification = try await classifier.classify(image)
        if var quality = await measuring?.value {
            Self.crossCheck(quality, cameraZoom: cameraZoom)
            if imported { quality.zoom = nil }
            classification = DecisionPolicy(calibration: classifier.calibration).gated(classification, capture: quality)
        }
        shots.append(Shot(jpeg: data, image: image, takenAt: takenAt, heading: heading, place: place, classification: classification))
        phase = .result
    }

    private func fail(_ error: any Error) {
        errorMessage = error.localizedDescription
        frozenImage = nil
        phase = .framing
    }

    private static func crossCheck(_ quality: CaptureQuality, cameraZoom: Double?) {
        guard let cameraZoom, let zoom = quality.zoom, quality.zoomSource == .focal35,
              abs(zoom - cameraZoom) > 0.1 * cameraZoom
        else { return }
        Logger(subsystem: "com.rajarshimandal.understory", category: "classifier")
            .warning("EXIF zoom \(zoom, format: .fixed(precision: 2))x differs from the camera's \(cameraZoom, format: .fixed(precision: 2))x")
    }

    func retake() {
        if phase == .result { shots.removeLast() }
        frozenImage = nil
        phase = .framing
    }

    func takeFollowUp() {
        guard let classification = latest?.classification else { return }
        hint = classification.retake?.view ?? NextBestView.suggestion(for: classification.decision)
        frozenImage = nil
        phase = .framing
    }

    func save(at location: CLLocation, atlas: Atlas, context: ModelContext, sync: SyncEngine) {
        guard let shot = latest else { return }
        let decision = shot.classification.decision
        let verdict = decision.verdict
        let coordinate = shot.place ?? GeoCoordinate(location.coordinate)
        let patch = Patch(
            propertyID: atlas.property(containing: coordinate)?.id,
            species: decision.label,
            status: verdict == .pull || verdict == .otherInvasive ? .active : .monitoring,
            source: .field,
            coordinate: coordinate,
            observedAt: shot.takenAt,
            decision: decision
        )
        if verdict == .otherInvasive {
            patch.forecast = false
        }
        let photos = shots.map { PatchPhoto(takenAt: $0.takenAt, headingDegrees: $0.heading, jpegData: $0.jpeg) }
        patch.photos = photos
        context.insert(patch)
        context.saveOrLog()
        photos.forEach(sync.queueUpload)
        sync.queueUpsert(of: patch)
        savedPatch = patch
        frozenImage = nil
        phase = .saved
    }

    func startOver() {
        shots = []
        hint = nil
        frozenImage = nil
        savedPatch = nil
        errorMessage = nil
        phase = .framing
    }
}

struct PhotoMetadata: Sendable {
    var coordinate: GeoCoordinate?
    var takenAt: Date?
    var heading: Double?

    init(_ data: Data) {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any]
        else { return }
        if let gps = properties[kCGImagePropertyGPSDictionary] as? [CFString: Any],
           let latitude = (gps[kCGImagePropertyGPSLatitude] as? NSNumber)?.doubleValue,
           let longitude = (gps[kCGImagePropertyGPSLongitude] as? NSNumber)?.doubleValue {
            coordinate = GeoCoordinate(latitude: gps[kCGImagePropertyGPSLatitudeRef] as? String == "S" ? -latitude : latitude,
                                       longitude: gps[kCGImagePropertyGPSLongitudeRef] as? String == "W" ? -longitude : longitude)
            heading = (gps[kCGImagePropertyGPSImgDirection] as? NSNumber)?.doubleValue
        }
        if let exif = properties[kCGImagePropertyExifDictionary] as? [CFString: Any],
           let original = exif[kCGImagePropertyExifDateTimeOriginal] as? String {
            takenAt = Self.date(original, offset: exif[kCGImagePropertyExifOffsetTimeOriginal] as? String)
        }
    }

    static func date(_ text: String, offset: String?) -> Date? {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        if let offset {
            formatter.dateFormat = "yyyy:MM:dd HH:mm:ssxxx"
            return formatter.date(from: text + offset)
        }
        formatter.dateFormat = "yyyy:MM:dd HH:mm:ss"
        return formatter.date(from: text)
    }
}
