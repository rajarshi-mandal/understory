import MapKit
import SwiftUI

struct RouteMapView: View {
    let route: PlanResponse.Route
    var groupIndex = 0
    let patches: [String: Patch]
    var fallback: [PatchPoint] = []

    @Environment(AppServices.self) private var services

    private var path: [GeoCoordinate] { route.path.lines.flatMap { $0 } }
    private var color: Color { Palette.route(groupIndex) }

    private var trails: [[GeoCoordinate]] {
        let properties = Set(route.stops.compactMap { stop in
            patches[stop.patchID]?.propertyID ?? fallback.first { $0.id == stop.patchID }?.propertyID
        })
        return services.atlas.trails.filter { !properties.isDisjoint(with: $0.propertyIDs) }.flatMap(\.lines)
    }

    var body: some View {
        Map(initialPosition: initialPosition, interactionModes: []) {
            ForEach(Array(trails.enumerated()), id: \.offset) { _, line in
                MapPolyline(coordinates: line.map(\.clCoordinate))
                    .stroke(Palette.offRoute.opacity(0.7), style: StrokeStyle(lineWidth: 1.5, lineCap: .round, lineJoin: .round))
            }
            MapPolyline(coordinates: path.map(\.clCoordinate))
                .stroke(color, style: StrokeStyle(lineWidth: 4, lineCap: .round, lineJoin: .round))
            if let start = path.first {
                Annotation("Start", coordinate: start.clCoordinate) {
                    Image(systemName: "flag.fill")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(.white)
                        .frame(width: 26, height: 26)
                        .background(color, in: .circle)
                        .overlay(Circle().strokeBorder(.white, lineWidth: 2))
                }
                .annotationTitles(.hidden)
            }
            ForEach(Array(route.stops.enumerated()), id: \.element.patchID) { index, stop in
                if let patch = patches[stop.patchID] {
                    Annotation(patch.species.commonName, coordinate: patch.coordinate.clCoordinate) {
                        StopBadge(number: index + 1, color: color)
                    }
                    .annotationTitles(.hidden)
                } else if let point = fallback.first(where: { $0.id == stop.patchID }) {
                    Annotation(point.species.commonName, coordinate: point.coordinate.clCoordinate) {
                        StopBadge(number: index + 1, color: color)
                    }
                    .annotationTitles(.hidden)
                }
            }
        }
        .mapStyle(.standard(elevation: .flat, pointsOfInterest: .excludingAll))
        .mapControlVisibility(.hidden)
    }

    private var stopCoordinates: [GeoCoordinate] {
        route.stops.compactMap { stop in
            patches[stop.patchID]?.coordinate ?? fallback.first { $0.id == stop.patchID }?.coordinate
        }
    }

    private var initialPosition: MapCameraPosition {
        guard let bounds = GeoBounds(path + stopCoordinates) else { return .automatic }
        return .camera(MapCamera(centerCoordinate: bounds.center.clCoordinate, distance: max(bounds.span * 2.6, 450), heading: 0, pitch: 0))
    }
}

struct StopBadge: View {
    static let width: CGFloat = 28

    let number: Int
    let color: Color

    var body: some View {
        Text("\(number)")
            .font(.data(.footnote, weight: .bold))
            .foregroundStyle(.white)
            .frame(width: Self.width, height: Self.width)
            .background(color, in: .circle)
            .overlay(Circle().strokeBorder(.white, lineWidth: 2))
            .shadow(color: .black.opacity(0.3), radius: 2, y: 1)
    }
}
