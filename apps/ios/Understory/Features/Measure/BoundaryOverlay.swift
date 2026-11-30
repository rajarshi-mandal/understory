import SwiftUI

struct BoundaryOverlay: View {
    let model: MeasureModel
    let tint: Color

    var body: some View {
        Canvas { context, size in
            let corners = model.projectedCorners
            let isClosed = model.walk.isClosed

            if isClosed, corners.allSatisfy({ $0 != nil }), corners.count >= 3 {
                var fill = Path()
                fill.addLines(corners.compactMap { $0 })
                fill.closeSubpath()
                context.fill(fill, with: .color(tint.opacity(0.28)))
            }

            var edges = Path()
            for (a, b) in zip(corners, corners.dropFirst()) {
                if let a, let b { edges.move(to: a); edges.addLine(to: b) }
            }
            if isClosed, let first = corners.first ?? nil, let last = corners.last ?? nil {
                edges.move(to: last); edges.addLine(to: first)
            }
            context.stroke(edges, with: .color(.white), style: StrokeStyle(lineWidth: 5, lineCap: .round, lineJoin: .round))
            context.stroke(edges, with: .color(tint), style: StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))

            if !isClosed, let last = corners.last ?? nil, let reticle = model.reticlePoint {
                var band = Path()
                band.move(to: last)
                band.addLine(to: reticle)
                context.stroke(band, with: .color(.white.opacity(0.9)), style: StrokeStyle(lineWidth: 2, lineCap: .round, dash: [6, 6]))
            }

            for corner in corners.compactMap({ $0 }) {
                let dot = Path(ellipseIn: CGRect(x: corner.x - 7, y: corner.y - 7, width: 14, height: 14))
                context.fill(dot, with: .color(tint))
                context.stroke(dot, with: .color(.white), lineWidth: 2.5)
            }

            drawReticle(in: &context, size: size, found: model.reticlePoint != nil)
        }
        .allowsHitTesting(false)
    }

    private func drawReticle(in context: inout GraphicsContext, size: CGSize, found: Bool) {
        let center = CGPoint(x: size.width / 2, y: size.height / 2)
        let ring = Path(ellipseIn: CGRect(x: center.x - 22, y: center.y - 22, width: 44, height: 44))
        context.stroke(ring, with: .color(.white.opacity(found ? 0.95 : 0.45)), style: StrokeStyle(lineWidth: 2, dash: found ? [] : [4, 5]))
        if found {
            context.fill(Path(ellipseIn: CGRect(x: center.x - 4, y: center.y - 4, width: 8, height: 8)), with: .color(.white))
        }
    }
}
