import SwiftUI

extension View {
    func glassPanel(cornerRadius: CGFloat = 26, tint: Color? = nil, padding: CGFloat = 16) -> some View {
        self
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .glassEffect(.regular.tint(tint), in: .rect(cornerRadius: cornerRadius))
    }

    func card(tint: Color? = nil, padding: CGFloat = 16) -> some View {
        let shape = RoundedRectangle(cornerRadius: 18, style: .continuous)
        return self
            .padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                shape.fill(Color.raised)
                    .overlay { if let tint { shape.fill(tint) } }
            }
            .overlay { shape.strokeBorder(Color.hairline, lineWidth: 1) }
    }
}

extension View {
    func glassButtonStyle(prominent: Bool) -> some View {
        modifier(GlassProminence(prominent: prominent))
    }
}

private struct GlassProminence: ViewModifier {
    let prominent: Bool

    func body(content: Content) -> some View {
        if prominent {
            content.buttonStyle(.glassProminent)
        } else {
            content.buttonStyle(.glass)
        }
    }
}

struct Eyebrow: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        Text(text)
            .font(.caption2.weight(.semibold))
            .tracking(1.1)
            .textCase(.uppercase)
            .foregroundStyle(.secondary)
    }
}

struct MetricView: View {
    let label: String
    let value: String
    var unit: String? = nil
    var valueFont: Font = .data(.title3, weight: .semibold)
    var spokenValue: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Eyebrow(label)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value)
                    .font(valueFont)
                    .monospacedDigit()
                    .contentTransition(.numericText())
                    .layoutPriority(1)
                if let unit {
                    Text(unit)
                        .font(.data(.footnote))
                        .foregroundStyle(.secondary)
                }
            }
            .lineLimit(1)
            .minimumScaleFactor(0.6)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(label)
        .accessibilityValue([spokenValue ?? value, unit.map(Self.spokenUnit)].compactMap { $0 }.joined(separator: " "))
    }

    private static func spokenUnit(_ unit: String) -> String {
        switch unit {
        case "m²": "square meters"
        case "m": "meters"
        case "km": "kilometers"
        default: unit
        }
    }
}

struct SpeciesSwatch: View {
    let species: Species
    var size: CGFloat = 14
    var showsSymbol = false

    var body: some View {
        SpeciesShape(species: species)
            .fill(species.color)
            .frame(width: size, height: size)
            .overlay {
                if showsSymbol {
                    Image(systemName: species.symbol)
                        .font(.system(size: size * 0.4, weight: .semibold))
                        .foregroundStyle(.white)
                        .offset(y: species.markShape == .triangle ? size * 0.08 : 0)
                }
            }
            .overlay(SpeciesShape(species: species).stroke(.white.opacity(0.85), lineWidth: max(1, size / 12)))
            .accessibilityHidden(true)
    }
}

struct SpeciesShape: Shape {
    let species: Species

    func path(in rect: CGRect) -> Path {
        let unit = min(rect.width, rect.height) / 11.6
        let center = CGPoint(x: rect.midX, y: rect.midY)
        func point(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: center.x + x * unit, y: center.y + y * unit) }
        func polygon(_ corners: [(CGFloat, CGFloat)]) -> Path {
            var path = Path()
            path.addLines(corners.map { point($0.0, $0.1) })
            path.closeSubpath()
            return path
        }
        switch species.markShape {
        case .circle:
            return Path(ellipseIn: CGRect(x: center.x - 5 * unit, y: center.y - 5 * unit, width: 10 * unit, height: 10 * unit))
        case .triangle: return polygon([(0, -5.8), (5.4, 3.6), (-5.4, 3.6)])
        case .diamond: return polygon([(0, -5.8), (5.8, 0), (0, 5.8), (-5.8, 0)])
        case .square: return Path(CGRect(x: center.x - 4.4 * unit, y: center.y - 4.4 * unit, width: 8.8 * unit, height: 8.8 * unit))
        case .hexagon: return polygon([(0, -5.4), (4.7, -2.7), (4.7, 2.7), (0, 5.4), (-4.7, 2.7), (-4.7, -2.7)])
        }
    }
}

struct SpeciesTile: View {
    let species: Species
    var cornerRadius: CGFloat = 12

    var body: some View {
        RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
            .fill(species.gradient)
            .overlay {
                Image(systemName: species.symbol)
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(.white.opacity(0.9))
            }
    }
}

struct StatusPill: View {
    let status: PatchStatus
    var isFilled = false

    var body: some View {
        Text(status.title)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 9)
            .padding(.vertical, 4)
            .foregroundStyle(isFilled ? filledText : status.color.mix(with: .primary, by: 0.25))
            .background(status.color.opacity(isFilled ? 1 : 0.16), in: .capsule)
    }

    private var filledText: Color {
        status == .treated ? Palette.ink : .white
    }
}

struct DemoBadge: View {
    var isFilled = false

    var body: some View {
        Text("Demo")
            .font(.caption2.weight(.bold))
            .textCase(.uppercase)
            .tracking(0.8)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .foregroundStyle(isFilled ? AnyShapeStyle(Palette.ink) : AnyShapeStyle(.secondary))
            .background(isFilled ? AnyShapeStyle(Palette.paper.opacity(0.9)) : AnyShapeStyle(.secondary.opacity(0.14)), in: .capsule)
            .accessibilityLabel("Demo patch")
    }
}

struct StatusBadge: View {
    let status: PatchStatus

    var body: some View {
        Image(systemName: status.symbol)
            .font(.caption.weight(.semibold))
            .foregroundStyle(status.color.mix(with: .primary, by: 0.25))
            .frame(width: 30, height: 30)
            .background(status.color.opacity(0.16), in: .circle)
            .accessibilityLabel(status.title)
    }
}
