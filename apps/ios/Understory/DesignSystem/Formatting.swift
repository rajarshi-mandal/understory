import Foundation

enum Format {
    static func area(_ squareMeters: Double) -> String {
        squareMeters.formatted(.number.precision(.fractionLength(squareMeters > 0 && squareMeters < 10 ? 1 : 0)))
    }

    static func compactArea(_ squareMeters: Double) -> String {
        let style = FloatingPointFormatStyle<Double>.number.precision(.fractionLength(0...1))
        switch abs(squareMeters) {
        case 1_000_000...: return (squareMeters / 1_000_000).formatted(style) + "M"
        case 10_000...: return (squareMeters / 1_000).formatted(style) + "k"
        default: return area(squareMeters)
        }
    }

    static func roughArea(_ squareMeters: Double) -> String {
        guard squareMeters >= 1000 else { return area(squareMeters < 10 ? squareMeters : squareMeters.rounded()) }
        let unit = pow(10, (log10(squareMeters)).rounded(.down) - 2)
        return ((squareMeters / unit).rounded() * unit).formatted(.number.precision(.fractionLength(0)))
    }

    static func length(_ meters: Double) -> String {
        meters.formatted(.number.precision(.fractionLength(1)))
    }

    static func acres(_ value: Double) -> String {
        value.formatted(.number.precision(.fractionLength(value < 10 ? 1 : 0)))
    }

    static func percent(_ fraction: Double) -> String {
        fraction.formatted(.percent.precision(.fractionLength(0)))
    }

    static func clock(_ start: Date, plus minutes: Int) -> String {
        clock(start.addingTimeInterval(TimeInterval(minutes * 60)))
    }

    static func clock(_ date: Date) -> String {
        clockAm(date).replacingOccurrences(of: " am", with: "").replacingOccurrences(of: " pm", with: "")
    }

    static func clockAm(_ date: Date) -> String {
        date.formatted(.dateTime.hour().minute())
            .replacingOccurrences(of: "\u{202F}", with: " ")
            .replacingOccurrences(of: "AM", with: "am")
            .replacingOccurrences(of: "PM", with: "pm")
    }

    static func dayAndTime(_ date: Date, wide: Bool = false) -> String {
        let day = wide ? date.formatted(.dateTime.weekday(.wide).month(.wide).day())
                       : date.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day())
        return "\(day) at \(clockAm(date))"
    }

    static func duration(minutes: Int) -> String {
        let h = minutes / 60, m = minutes % 60
        return h == 0 ? "\(m) min" : m == 0 ? "\(h) h" : "\(h) h \(m) min"
    }

    static func coordinate(_ c: GeoCoordinate) -> String {
        let lat = abs(c.latitude).formatted(.number.precision(.fractionLength(5)))
        let lon = abs(c.longitude).formatted(.number.precision(.fractionLength(5)))
        return "\(lat)° \(c.latitude >= 0 ? "N" : "S"), \(lon)° \(c.longitude >= 0 ? "E" : "W")"
    }

    static func bearing(_ degrees: Double) -> String {
        let points = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        let normalized = (degrees.truncatingRemainder(dividingBy: 360) + 360).truncatingRemainder(dividingBy: 360)
        return "\(Int(normalized.rounded()))° \(points[Int((normalized + 22.5) / 45) % 8])"
    }
}
