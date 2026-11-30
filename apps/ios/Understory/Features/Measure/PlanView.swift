import SwiftUI

struct PlanView: View {
    let walk: BoundaryWalk
    let tint: Color
    var extent: PlanarBounds?
    var insets = EdgeInsets()
    var showsAnnotations = true

    @Environment(\.colorScheme) private var colorScheme

    var body: some View {
        Canvas { context, size in
            let bounds = (extent ?? PlanarBounds(walk.points) ?? PlanarBounds(center: .zero, radius: 8)).padded(by: 2)
            let frame = CGRect(x: insets.leading, y: insets.top,
                               width: size.width - insets.leading - insets.trailing, height: size.height - insets.top - insets.bottom)
            let scale = min(frame.width / bounds.width, frame.height / bounds.height)
            let offset = CGPoint(x: frame.minX + (frame.width - bounds.width * scale) / 2,
                                 y: frame.minY + (frame.height - bounds.height * scale) / 2)
            func screen(_ p: SIMD2<Double>) -> CGPoint {
                CGPoint(x: offset.x + (p.x - bounds.minX) * scale, y: offset.y + (bounds.maxY - p.y) * scale)
            }

            drawGrid(in: &context, size: size, bounds: bounds, scale: scale, screen: screen)

            let points = walk.points.map(screen)
            if walk.isClosed, points.count >= 3 {
                var fill = Path()
                fill.addLines(points)
                fill.closeSubpath()
                context.fill(fill, with: .color(tint.opacity(0.22)))
            }
            var path = Path()
            path.addLines(points)
            if walk.isClosed { path.closeSubpath() }
            context.stroke(path, with: .color(tint), style: StrokeStyle(lineWidth: 2.5, lineCap: .round, lineJoin: .round))
            if !walk.isClosed, walk.canClose, let first = points.first, let last = points.last {
                var closing = Path()
                closing.move(to: last)
                closing.addLine(to: first)
                context.stroke(closing, with: .color(tint.opacity(0.5)), style: StrokeStyle(lineWidth: 1.5, dash: [5, 5]))
            }
            for (index, point) in points.enumerated() {
                let isLast = index == points.count - 1 && !walk.isClosed
                let r: CGFloat = isLast ? 6 : 4
                let dot = Path(ellipseIn: CGRect(x: point.x - r, y: point.y - r, width: r * 2, height: r * 2))
                context.fill(dot, with: .color(tint))
                context.stroke(dot, with: .color(surface), lineWidth: 1.5)
            }
            if showsAnnotations {
                drawNorthArrow(in: &context, at: CGPoint(x: frame.maxX - 26, y: frame.minY + 30))
                drawScaleBar(in: &context, origin: CGPoint(x: frame.minX + 18, y: frame.maxY - 22), scale: scale)
            }
        }
    }

    private var ink: Color { colorScheme == .dark ? Palette.paper : Palette.ink }
    private var surface: Color { colorScheme == .dark ? Palette.canopy : Palette.paper }

    private func drawGrid(in context: inout GraphicsContext, size: CGSize, bounds: PlanarBounds, scale: Double,
                          screen: (SIMD2<Double>) -> CGPoint) {
        let step = scale > 14 ? 1.0 : 5.0
        var minor = Path(), major = Path()
        var x = (bounds.minX / step).rounded(.down) * step
        while x <= bounds.maxX + step {
            let p = screen(SIMD2(x, 0)).x
            let line = Path { $0.move(to: CGPoint(x: p, y: 0)); $0.addLine(to: CGPoint(x: p, y: size.height)) }
            if Int(x.rounded()) % 5 == 0 { major.addPath(line) } else { minor.addPath(line) }
            x += step
        }
        var y = (bounds.minY / step).rounded(.down) * step
        while y <= bounds.maxY + step {
            let p = screen(SIMD2(0, y)).y
            let line = Path { $0.move(to: CGPoint(x: 0, y: p)); $0.addLine(to: CGPoint(x: size.width, y: p)) }
            if Int(y.rounded()) % 5 == 0 { major.addPath(line) } else { minor.addPath(line) }
            y += step
        }
        context.stroke(minor, with: .color(ink.opacity(0.06)), lineWidth: 0.5)
        context.stroke(major, with: .color(ink.opacity(0.13)), lineWidth: 1)
    }

    private func drawNorthArrow(in context: inout GraphicsContext, at point: CGPoint) {
        var arrow = Path()
        arrow.move(to: CGPoint(x: point.x, y: point.y - 12))
        arrow.addLine(to: CGPoint(x: point.x + 6, y: point.y + 6))
        arrow.addLine(to: CGPoint(x: point.x, y: point.y + 2))
        arrow.addLine(to: CGPoint(x: point.x - 6, y: point.y + 6))
        arrow.closeSubpath()
        context.fill(arrow, with: .color(ink.opacity(0.7)))
        context.draw(Text("N").font(.data(.caption2, weight: .bold)).foregroundStyle(ink.opacity(0.7)), at: CGPoint(x: point.x, y: point.y + 16))
    }

    private func drawScaleBar(in context: inout GraphicsContext, origin: CGPoint, scale: Double) {
        let meters = scale > 14 ? 5.0 : 10.0
        let length = meters * scale
        var bar = Path()
        bar.move(to: CGPoint(x: origin.x, y: origin.y - 4))
        bar.addLine(to: origin)
        bar.addLine(to: CGPoint(x: origin.x + length, y: origin.y))
        bar.addLine(to: CGPoint(x: origin.x + length, y: origin.y - 4))
        context.stroke(bar, with: .color(ink.opacity(0.7)), lineWidth: 1.5)
        context.draw(Text("\(Int(meters)) m").font(.data(.caption2)).foregroundStyle(ink.opacity(0.7)),
                     at: CGPoint(x: origin.x + length + 6, y: origin.y - 2), anchor: .leading)
    }
}

struct PlanarBounds: Equatable, Sendable {
    var minX: Double, minY: Double, maxX: Double, maxY: Double

    init?(_ points: [SIMD2<Double>]) {
        guard let first = points.first else { return nil }
        minX = first.x; maxX = first.x; minY = first.y; maxY = first.y
        for p in points.dropFirst() {
            minX = min(minX, p.x); maxX = max(maxX, p.x)
            minY = min(minY, p.y); maxY = max(maxY, p.y)
        }
    }

    init(center: SIMD2<Double>, radius: Double) {
        minX = center.x - radius; maxX = center.x + radius
        minY = center.y - radius; maxY = center.y + radius
    }

    var width: Double { max(maxX - minX, 1) }
    var height: Double { max(maxY - minY, 1) }

    func padded(by margin: Double) -> PlanarBounds {
        var copy = self
        copy.minX -= margin; copy.minY -= margin
        copy.maxX += margin; copy.maxY += margin
        return copy
    }
}
