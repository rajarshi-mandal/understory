import CoreGraphics
import Foundation

struct SampleShot: Identifiable, Hashable, Sendable {
    let id: String
    let title: String

    static let all: [SampleShot] = [
        SampleShot(id: "knotweed-stand", title: "Knotweed"),
        SampleShot(id: "red-leaves", title: "Red leaves"),
        SampleShot(id: "orange-berries", title: "Orange berries"),
        SampleShot(id: "five-leaflets", title: "Five leaflets"),
        SampleShot(id: "red-berries", title: "Red berries"),
    ]

    static let groundLevel = SampleShot(id: "knotweed-shoots", title: "Shoots")

    func url(bundle: Bundle = .main) -> URL? {
        bundle.url(forResource: id, withExtension: "jpg")
    }

    func loadData(bundle: Bundle = .main) -> Data? {
        url(bundle: bundle).flatMap { try? Data(contentsOf: $0) }
    }

    func loadImage(bundle: Bundle = .main) -> CGImage? {
        loadData(bundle: bundle).flatMap { ImageDecoding.uprightImage(from: $0) }
    }

    @concurrent
    func decodedImage(maxPixelSize: Int = 2048) async -> CGImage? {
        loadData().flatMap { ImageDecoding.uprightImage(from: $0, maxPixelSize: maxPixelSize) }
    }
}
