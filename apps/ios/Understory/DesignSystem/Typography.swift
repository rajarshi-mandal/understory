import CoreText
import SwiftUI

extension Font {
    static func display(_ style: Font.TextStyle = .largeTitle, weight: Font.Weight = .semibold) -> Font {
        let size = UIFontMetrics(forTextStyle: style.uiKit).scaledValue(for: defaultSize(style))
        return Font(Fraunces.font(size: size, weight: weight))
    }

    static func data(_ style: Font.TextStyle = .body, weight: Font.Weight = .medium) -> Font {
        .custom("Chivo Mono", size: defaultSize(style), relativeTo: style).weight(weight)
    }

    private static func defaultSize(_ style: Font.TextStyle) -> CGFloat {
        switch style {
        case .largeTitle: 34
        case .title: 28
        case .title2: 22
        case .title3: 20
        case .headline, .body: 17
        case .callout: 16
        case .subheadline: 15
        case .footnote: 13
        case .caption: 12
        case .caption2: 11
        default: 17
        }
    }
}

extension View {
    func displayNavigationTitle(_ title: String) -> some View {
        navigationTitle(title)
            .toolbar {
                ToolbarItem(placement: .largeTitle) {
                    Text(title)
                        .font(.display(.largeTitle, weight: .semibold))
                        .lineLimit(1)
                        .minimumScaleFactor(0.6)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .accessibilityAddTraits(.isHeader)
                }
            }
    }
}

private enum Fraunces {
    static func font(size: CGFloat, weight: Font.Weight) -> CTFont {
        let axes: [NSNumber: CGFloat] = [
            tag("opsz"): min(max(size, 9), 144),
            tag("wght"): value(of: weight),
            tag("SOFT"): 40,
            tag("WONK"): 0,
        ]
        let attributes: [CFString: Any] = [
            kCTFontFamilyNameAttribute: "Fraunces",
            kCTFontVariationAttribute: axes,
            kCTFontFeatureSettingsAttribute: [[kCTFontOpenTypeFeatureTag: "ss01", kCTFontOpenTypeFeatureValue: 1]],
        ]
        return CTFontCreateWithFontDescriptor(CTFontDescriptorCreateWithAttributes(attributes as CFDictionary), size, nil)
    }

    private static func tag(_ name: String) -> NSNumber {
        NSNumber(value: name.utf8.reduce(UInt32(0)) { $0 << 8 | UInt32($1) })
    }

    private static func value(of weight: Font.Weight) -> CGFloat {
        switch weight {
        case .ultraLight: 200
        case .thin: 100
        case .light: 300
        case .medium: 500
        case .semibold: 600
        case .bold: 700
        case .heavy: 800
        case .black: 900
        default: 400
        }
    }
}

private extension Font.TextStyle {
    var uiKit: UIFont.TextStyle {
        switch self {
        case .largeTitle: .largeTitle
        case .title: .title1
        case .title2: .title2
        case .title3: .title3
        case .headline: .headline
        case .subheadline: .subheadline
        case .callout: .callout
        case .footnote: .footnote
        case .caption: .caption1
        case .caption2: .caption2
        default: .body
        }
    }
}
