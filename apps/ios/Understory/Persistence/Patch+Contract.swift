import Foundation

extension Patch {
    var geometry: GeoJSONGeometry {
        if let boundary, let first = boundary.first {
            .polygon([boundary + [first]])
        } else {
            .point(coordinate)
        }
    }

    var dto: PatchDTO {
        PatchDTO(
            geometry: geometry,
            properties: PatchProperties(
                id: id,
                propertyID: propertyID,
                species: species,
                status: status,
                areaM2: areaM2,
                heightM: heightM,
                phenology: Phenology(fruiting: fruiting, coloredLeaves: coloredLeaves),
                observedAt: observedAt,
                photos: sortedPhotos.map(\.dto),
                decision: decision,
                source: source,
                notes: notes,
                forecast: isInForecasts ? forecast : false
            )
        )
    }

    func uploadJSON() throws -> Data {
        try ContractCoding.merge(ContractCoding.encoder().encode(dto), onto: serverJSON)
    }

    convenience init(remote: RemotePatch, isSeed: Bool) {
        let p = remote.dto.properties
        self.init(id: p.id, propertyID: p.propertyID, species: p.species, status: p.status, source: p.source,
                  coordinate: remote.dto.anchor, observedAt: p.observedAt, decision: p.decision, isSeed: isSeed)
        apply(remote)
    }

    func apply(_ remote: RemotePatch) {
        let p = remote.dto.properties
        propertyID = p.propertyID
        species = p.species
        status = p.status
        coordinate = remote.dto.anchor
        boundary = remote.dto.geometry.polygons.first.map { ring in
            let outer = ring.outerRing
            return outer.first == outer.last ? Array(outer.dropLast()) : outer
        }
        areaM2 = p.areaM2
        heightM = p.heightM
        fruiting = p.phenology?.fruiting
        coloredLeaves = p.phenology?.coloredLeaves
        observedAt = p.observedAt
        decision = p.decision
        forecast = p.forecast
        sourceRaw = p.source.rawValue
        notes = p.notes
        serverJSON = remote.raw
        let known = Set(photos.map(\.id))
        for photo in p.photos where !known.contains(photo.id) {
            photos.append(PatchPhoto(id: photo.id, takenAt: photo.takenAt, headingDegrees: photo.headingDegrees, remoteURL: photo.url))
        }
    }
}

extension PatchDTO {
    var anchor: GeoCoordinate {
        switch geometry {
        case .point(let c): c
        default: GeoBounds(geometry.allCoordinates)?.center ?? GeoCoordinate(latitude: 0, longitude: 0)
        }
    }
}

extension PatchPhoto {
    static func uploadPath(for id: String) -> String { "photos/\(id).jpg" }

    var dto: PhotoDTO {
        let url = remoteURL.flatMap { URL(string: $0)?.isWebURL == true ? $0 : nil } ?? Self.uploadPath(for: id)
        return PhotoDTO(id: id, url: url, takenAt: takenAt, headingDegrees: headingDegrees)
    }
}

extension Visit {
    var dto: VisitDTO? {
        guard let patchID = patch?.id else { return nil }
        return VisitDTO(id: id, patchID: patchID, at: at, action: action, effortPersonMinutes: effortPersonMinutes, photoIDs: photoIDs, notes: notes)
    }
}

extension URL {
    var isWebURL: Bool { scheme == "https" || scheme == "http" }
}
