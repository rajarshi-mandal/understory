import Observation
import SwiftData

@MainActor
@Observable
final class AppServices {
    let data: BundledData
    let atlas: Atlas
    let classifier: any SpeciesClassifier
    let classifierNote: String?
    let location: LocationService
    let forecaster = PatchForecaster()
    let settings: AppSettings
    let sync: SyncEngine
    let workday: WorkdayModel
    let live: LiveStore

    init(modelContainer: ModelContainer, data: BundledData = .load()) {
        self.data = data
        self.atlas = Atlas(properties: data.properties, trails: data.trails)
        (classifier, classifierNote) = Classifiers.makeDefault()
        let settings = AppSettings()
        self.settings = settings
        self.sync = SyncEngine(context: modelContainer.mainContext, settings: settings, propertyIDs: data.properties.map(\.id))
        self.workday = WorkdayModel(request: data.samplePlanRequest, plan: data.samplePlan)
        let location = LocationService()
        self.location = location
        self.live = LiveStore(settings: settings, location: location, context: modelContainer.mainContext, sync: sync, data: data)
    }
}
