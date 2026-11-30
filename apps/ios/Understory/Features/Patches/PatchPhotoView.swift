import SwiftUI

struct PatchPhotoView: View {
    let photo: PatchPhoto?
    let species: Species
    var maxPixelSize = 600

    @Environment(AppServices.self) private var services
    @State private var image: CGImage?

    var body: some View {
        SpeciesTile(species: species, cornerRadius: 0)
            .overlay {
                if let image {
                    Image(decorative: image, scale: 1)
                        .resizable()
                        .scaledToFill()
                        .transition(.opacity)
                }
            }
            .clipped()
            .task(id: photo?.id) {
                guard let source = photo?.loaderSource(server: services.settings.serverURL) else {
                    image = nil
                    return
                }
                let loaded = await PhotoLoader.shared.image(for: source, maxPixelSize: maxPixelSize)
                withAnimation(.easeOut(duration: 0.2)) { image = loaded }
            }
            .accessibilityHidden(true)
    }
}

struct BeforeAfterView: View {
    let before: PatchPhoto
    let after: PatchPhoto
    let species: Species

    @State private var split: CGFloat = 0.5

    var body: some View {
        GeometryReader { proxy in
            let x = proxy.size.width * split
            ZStack(alignment: .leading) {
                PatchPhotoView(photo: after, species: species, maxPixelSize: 1400)
                PatchPhotoView(photo: before, species: species, maxPixelSize: 1400)
                    .mask(alignment: .leading) {
                        Rectangle().frame(width: x)
                    }
                Rectangle()
                    .fill(.white)
                    .frame(width: 2)
                    .shadow(color: .black.opacity(0.4), radius: 3)
                    .offset(x: x - 1)
                Image(systemName: "arrow.left.and.right")
                    .font(.footnote.weight(.bold))
                    .frame(width: 36, height: 36)
                    .glassEffect(.regular.interactive(), in: .circle)
                    .offset(x: x - 18)
            }
            .overlay(alignment: .topLeading) { stamp("Before", before.takenAt) }
            .overlay(alignment: .topTrailing) { stamp("After", after.takenAt) }
            .contentShape(.rect)
            .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                split = min(max(value.location.x / proxy.size.width, 0.02), 0.98)
            })
        }
        .accessibilityElement()
        .accessibilityLabel("Before and after photos")
        .accessibilityAdjustableAction { direction in
            split = min(max(split + (direction == .increment ? 0.1 : -0.1), 0.02), 0.98)
        }
    }

    private func stamp(_ title: String, _ date: Date) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(title).font(.caption2.weight(.bold)).textCase(.uppercase)
            Text(date.formatted(date: .abbreviated, time: .omitted)).font(.data(.caption2))
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .glassEffect(.regular, in: .rect(cornerRadius: 12))
        .padding(10)
    }
}
