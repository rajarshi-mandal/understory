import SwiftUI

struct RecordedWalkView: View {
    let model: MeasureModel
    let tint: Color

    var body: some View {
        GeometryReader { proxy in
            let safe = proxy.safeAreaInsets
            PlanView(walk: model.walk, tint: tint, extent: PlanarBounds(BoundaryWalk.sampleCorners),
                     insets: EdgeInsets(top: safe.top + 172, leading: 8, bottom: safe.bottom + 96, trailing: 8))
                .ignoresSafeArea()
        }
        .background(Color.canvas.ignoresSafeArea())
    }
}
