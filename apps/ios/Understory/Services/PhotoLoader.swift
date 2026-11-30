import CoreGraphics
import Foundation

actor PhotoLoader {
    static let shared = PhotoLoader()

    struct Source: Sendable, Hashable {
        let id: String
        let jpegData: Data?
        let url: String?
        let server: URL?
    }

    private var cache: [String: CGImage] = [:]
    private var recency: [String] = []
    private let capacity = 60

    func image(for source: Source, maxPixelSize: Int) async -> CGImage? {
        let key = "\(source.id)@\(maxPixelSize)"
        if let cached = cache[key] { return cached }
        guard let data = await data(for: source),
              let image = ImageDecoding.uprightImage(from: data, maxPixelSize: maxPixelSize)
        else { return nil }
        cache[key] = image
        recency.append(key)
        if recency.count > capacity { cache[recency.removeFirst()] = nil }
        return image
    }

    private func data(for source: Source) async -> Data? {
        if let jpeg = source.jpegData { return jpeg }
        guard let path = source.url else { return nil }
        if let url = URL(string: path), url.isWebURL {
            return try? await URLSession.shared.data(from: url).0
        }
        if let bundled = Self.bundledFile(named: path) {
            return try? Data(contentsOf: bundled)
        }
        guard let server = source.server else { return nil }
        return try? await URLSession.shared.data(from: server.appending(path: path)).0
    }

    private static func bundledFile(named path: String) -> URL? {
        let name = ((path as NSString).lastPathComponent.removingPercentEncoding ?? path) as NSString
        return Bundle.main.url(forResource: name.deletingPathExtension, withExtension: name.pathExtension)
    }
}

extension PatchPhoto {
    func loaderSource(server: URL?) -> PhotoLoader.Source {
        PhotoLoader.Source(id: id, jpegData: jpegData, url: remoteURL, server: server)
    }
}
