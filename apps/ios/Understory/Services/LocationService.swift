import CoreLocation
import Observation

@MainActor
@Observable
final class LocationService {
    enum Access: Equatable {
        case undetermined, granted, denied
    }

    private(set) var location: CLLocation?
    private(set) var access: Access = .undetermined
    private(set) var heading: Double?

    private var session: CLServiceSession?
    private var updates: Task<Void, Never>?
    private let compass = CLLocationManager()
    private var compassDelegate: HeadingDelegate?

    var coordinate: GeoCoordinate? { location.map { GeoCoordinate($0.coordinate) } }

    var accuracy: Double? { location.map(\.horizontalAccuracy).flatMap { $0 >= 0 ? $0 : nil } }

    func start() {
        guard updates == nil else { return }
        session = CLServiceSession(authorization: .whenInUse)
        updates = Task { [weak self] in
            do {
                for try await update in CLLocationUpdate.liveUpdates(.fitness) {
                    guard let self, !Task.isCancelled else { return }
                    if update.authorizationDenied || update.authorizationDeniedGlobally || update.authorizationRestricted {
                        access = .denied
                    } else if let location = update.location {
                        access = .granted
                        self.location = location
                    }
                }
            } catch {
            }
        }
        if CLLocationManager.headingAvailable() {
            let delegate = HeadingDelegate { [weak self] degrees in self?.heading = degrees }
            compassDelegate = delegate
            compass.delegate = delegate
            compass.headingFilter = 2
            compass.startUpdatingHeading()
        }
    }

    func stop() {
        updates?.cancel()
        updates = nil
        session?.invalidate()
        session = nil
        compass.stopUpdatingHeading()
    }
}

func headingTurn(from current: Double, to target: Double) -> Double {
    let difference = (target - current).truncatingRemainder(dividingBy: 360)
    return difference > 180 ? difference - 360 : difference < -180 ? difference + 360 : difference
}

private final class HeadingDelegate: NSObject, CLLocationManagerDelegate {
    private let onHeading: @MainActor @Sendable (Double) -> Void

    init(onHeading: @escaping @MainActor @Sendable (Double) -> Void) {
        self.onHeading = onHeading
    }

    nonisolated func locationManager(_ manager: CLLocationManager, didUpdateHeading newHeading: CLHeading) {
        guard newHeading.headingAccuracy >= 0 else { return }
        let degrees = newHeading.trueHeading >= 0 ? newHeading.trueHeading : newHeading.magneticHeading
        let handler = onHeading
        MainActor.assumeIsolated { handler(degrees) }
    }
}
