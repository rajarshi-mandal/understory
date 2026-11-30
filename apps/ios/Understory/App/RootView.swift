import SwiftUI

struct RootView: View {
    @Environment(Router.self) private var router
    @Environment(AppServices.self) private var services

    var body: some View {
        @Bindable var router = router
        TabView(selection: $router.tab) {
            Tab("Workday", systemImage: "checklist", value: .workday) {
                WorkdayView()
            }
            .badge(services.live.session?.unreadCount ?? 0)
            Tab("Map", systemImage: "map", value: .map) {
                FieldMapView()
            }
            Tab("Scan", systemImage: "camera.viewfinder", value: .scan) {
                ScanView()
            }
            Tab("Patches", systemImage: "leaf", value: .patches) {
                PatchListView()
            }
            Tab("Measure", systemImage: "ruler", value: .measure) {
                MeasureView()
            }
        }
        .tabBarMinimizeBehavior(.onScrollDown)
        .sheet(isPresented: $router.isSettingsPresented) {
            SettingsView()
        }
        .onOpenURL(perform: router.open)
    }
}
