import SwiftUI

enum Palette {
    static let paper = Color(hex: 0xF4F1EA)
    static let ink = Color(hex: 0x1B1D1A)
    static let moss = Color(hex: 0x2F5D45)
    static let canopy = Color(hex: 0x16251D)

    static let bittersweet = Color(hex: 0xE8762B)
    static let burningBush = Color(hex: 0xC8102E)
    static let knotweed = Color(hex: 0x8BAF3C)
    static let treeOfHeaven = Color(hex: 0xE3B23C)
    static let treeOfHeavenDeep = Color(hex: 0xA35E1F)
    static let lanternfly = Color(hex: 0xD7263D)
    static let lanternflyBlack = Color(hex: 0x111111)

    static let safe = Color(hex: 0x3FA37A)
    static let inspect = Color(hex: 0xE0B000)
    static let otherInvasive = Color(hex: 0x9A8F7C)

    static let routeHex = ["#1F6FE5", "#D0359B", "#0D9488", "#7C3AED", "#1F2937", "#8A5A2B"]
    private static let routeDark: [UInt32] = [0x6AA8FF, 0xFF7AC8, 0x2DD4BF, 0xB794FF, 0xF1F5F9, 0xD9A066]

    static func route(_ index: Int) -> Color {
        let light = UInt32(routeHex[index % routeHex.count].dropFirst(), radix: 16) ?? 0x1F6FE5
        let dark = routeDark[index % routeDark.count]
        return Color(UIColor { $0.userInterfaceStyle == .dark ? UIColor(Color(hex: dark)) : UIColor(Color(hex: light)) })
    }

    static let offRoute = Color(UIColor { $0.userInterfaceStyle == .dark ? UIColor(Color(hex: 0xF4F1EA)) : UIColor(Color(hex: 0x4A4A46)) })
}

extension Color {
    static let raised = Color(UIColor { $0.userInterfaceStyle == .dark ? UIColor(Color(hex: 0x16251D)) : UIColor(Color(hex: 0xFAF8F3)) })

    static let hairline = Color(UIColor {
        $0.userInterfaceStyle == .dark ? UIColor(red: 236 / 255, green: 232 / 255, blue: 221 / 255, alpha: 0.1)
            : UIColor(red: 27 / 255, green: 29 / 255, blue: 26 / 255, alpha: 0.12)
    })

    init(hex: UInt32) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255
        )
    }
}
