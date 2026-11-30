import Foundation
import UserNotifications

@MainActor
final class LiveNotifier: NSObject, UNUserNotificationCenterDelegate {
    var onOpen: (@MainActor () -> Void)?
    private var hasAsked = false
    private let asksPermission: Bool

    init(asksPermission: Bool = true) {
        self.asksPermission = asksPermission
    }

    func install() {
        UNUserNotificationCenter.current().delegate = self
    }

    func requestAuthorization() async {
        guard asksPermission, !hasAsked else { return }
        hasAsked = true
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
    }

    func notify(_ message: WorkdayMessage, from sender: String) {
        let content = UNMutableNotificationContent()
        content.title = sender
        content.body = message.body.isEmpty ? (message.photoID == nil ? "New message" : "Sent a photo") : message.body
        content.sound = .default
        content.threadIdentifier = "workday-\(message.workdayID)"
        let request = UNNotificationRequest(identifier: message.id, content: content, trigger: nil)
        Task { try? await UNUserNotificationCenter.current().add(request) }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async
        -> UNNotificationPresentationOptions
    {
        [.banner, .list, .sound]
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        await MainActor.run { self.onOpen?() }
    }
}
