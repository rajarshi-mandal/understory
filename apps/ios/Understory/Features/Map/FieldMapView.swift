import MapKit
import SwiftData
import SwiftUI

struct FieldMapView: View {
    @Environment(AppServices.self) private var services
    @Environment(Router.self) private var router
    @Query(sort: \Patch.observedAt) private var patches: [Patch]
    @State private var position: MapCameraPosition = .automatic
    @State private var focus: MapFocus = .all
    @State private var selectedPatchID: String?
    @State private var usesImagery = false
    @State private var shapes: [PropertyShape] = []

    private var atlas: Atlas { services.atlas }

    private var featured: [ConservationProperty] {
        let shown = shownPatches
        let counts = Dictionary(grouping: shown, by: \.propertyID).mapValues(\.count)
        let ordered = atlas.featured.enumerated()
            .sorted { lhs, rhs in
                let (l, r) = (counts[lhs.element.id] ?? 0, counts[rhs.element.id] ?? 0)
                return l != r ? l > r : lhs.offset < rhs.offset
            }
            .map(\.element)
        let surveyed = ordered.filter { (counts[$0.id] ?? 0) > 0 }
        return surveyed.isEmpty ? ordered : surveyed
    }

    private var shownPatches: [Patch] {
        patches.shown(includingDemo: services.settings.showsDemoPatches)
    }

    var body: some View {
        Map(position: $position, selection: $selectedPatchID) {
            ForEach(shapes) { shape in
                MapPolygon(shape.polygon)
                    .foregroundStyle(Palette.moss.opacity(focus == .property(shape.propertyID) ? 0.24 : 0.12))
                    .stroke(Palette.moss.opacity(usesImagery ? 0.9 : 0.55), lineWidth: focus == .property(shape.propertyID) ? 1.5 : 0.75)
            }
            ForEach(atlas.trails) { trail in
                ForEach(trail.lines.indices, id: \.self) { index in
                    MapPolyline(coordinates: trail.lines[index].map(\.clCoordinate))
                        .stroke(usesImagery ? .white.opacity(0.85) : Palette.ink.opacity(0.5),
                                style: StrokeStyle(lineWidth: 2, lineCap: .round, dash: [5, 4]))
                }
            }
            ForEach(shownPatches) { patch in
                if let boundary = patch.boundary {
                    MapPolygon(coordinates: boundary.map(\.clCoordinate))
                        .foregroundStyle(patch.species.color.opacity(0.35))
                        .stroke(patch.species.color, lineWidth: 1.5)
                }
                Annotation(patch.species.commonName, coordinate: patch.coordinate.clCoordinate, anchor: .center) {
                    PatchMarker(patch: patch, isSelected: patch.id == selectedPatchID)
                }
                .annotationTitles(.hidden)
                .tag(patch.id)
            }
            UserAnnotation()
        }
        .mapStyle(usesImagery
                  ? .hybrid(elevation: .flat, pointsOfInterest: .excludingAll)
                  : .standard(elevation: .realistic, emphasis: .muted, pointsOfInterest: .excludingAll))
        .mapControls {
            MapUserLocationButton()
            MapCompass()
            MapPitchToggle()
            MapScaleView()
        }
        .safeAreaInset(edge: .top) { propertyChips }
        .safeAreaInset(edge: .bottom) { bottomCard }
        .animation(.spring(duration: 0.4, bounce: 0.15), value: selectedPatchID)
        .sensoryFeedback(.selection, trigger: selectedPatchID)
        .onAppear {
            guard shapes.isEmpty else { return }
            shapes = atlas.properties.flatMap { property in
                property.polygons.enumerated().map { PropertyShape(propertyID: property.id, index: $0.offset, polygon: $0.element.mkPolygon) }
            }
            fly(to: .property(featured.first?.id ?? ""), animated: false)
        }
    }

    private var propertyChips: some View {
        ScrollView(.horizontal) {
            GlassEffectContainer(spacing: 8) {
                HStack(spacing: 8) {
                    ForEach(featured) { property in
                        chip(property.name, isSelected: focus == .property(property.id)) { fly(to: .property(property.id)) }
                    }
                    chip("All Lexington", isSelected: focus == .all) { fly(to: .all) }
                    Button(usesImagery ? "Map" : "Satellite", systemImage: usesImagery ? "map" : "globe.americas.fill") {
                        usesImagery.toggle()
                    }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.glass)
                    .buttonBorderShape(.circle)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 6)
            }
        }
        .scrollIndicators(.hidden)
    }

    private func chip(_ title: String, isSelected: Bool, action: @escaping () -> Void) -> some View {
        Button(title, action: action)
            .font(.subheadline.weight(.semibold))
            .glassButtonStyle(prominent: isSelected)
    }

    @ViewBuilder
    private var bottomCard: some View {
        Group {
            if let id = selectedPatchID, let patch = shownPatches.first(where: { $0.id == id }) {
                PatchPeekCard(patch: patch, propertyName: atlas.property(id: patch.propertyID)?.name) {
                    router.tab = .patches
                    router.patchPath = [patch.id]
                } onDismiss: {
                    selectedPatchID = nil
                }
            } else {
                PropertySummaryCard(focus: focus, atlas: atlas, patches: shownPatches)
            }
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
        .transition(.move(edge: .bottom).combined(with: .opacity))
    }

    private func fly(to target: MapFocus, animated: Bool = true) {
        let camera: MapCamera?
        switch target {
        case .all:
            camera = atlas.bounds.map {
                MapCamera(centerCoordinate: $0.center.clCoordinate, distance: $0.span * 1.9, heading: 0, pitch: 0)
            }
        case .property(let id):
            let work = GeoBounds(shownPatches.filter { $0.propertyID == id }.map(\.coordinate))
            camera = (work ?? atlas.property(id: id)?.bounds).map {
                MapCamera(centerCoordinate: $0.center.clCoordinate, distance: min(max($0.size.x * 5.4, $0.size.y * 3.2, 650), 2_400),
                          heading: 0, pitch: 0)
            }
        }
        guard let camera else { return }
        focus = target
        selectedPatchID = nil
        if animated {
            withAnimation(.smooth(duration: 1.4)) { position = .camera(camera) }
        } else {
            position = .camera(camera)
        }
    }
}

enum MapFocus: Hashable {
    case all
    case property(String)
}

private struct PropertyShape: Identifiable {
    let propertyID: String
    let index: Int
    let polygon: MKPolygon
    var id: String { "\(propertyID)#\(index)" }
}

private extension GeoPolygon {
    var mkPolygon: MKPolygon {
        let holes = rings.dropFirst().map { ring in
            MKPolygon(coordinates: ring.map(\.clCoordinate), count: ring.count)
        }
        return MKPolygon(coordinates: outerRing.map(\.clCoordinate), count: outerRing.count, interiorPolygons: holes)
    }
}
