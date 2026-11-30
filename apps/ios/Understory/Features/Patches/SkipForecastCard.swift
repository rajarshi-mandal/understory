import OSLog
import SwiftUI

struct SkipForecastCard: View {
    let request: SkipForecastRequest
    @Environment(AppServices.self) private var services
    @State private var state = LoadState.running

    private enum LoadState {
        case running
        case ready(SkipForecast, RiskMap.Pair)
        case unavailable(String)
    }

    private static let log = Logger(subsystem: "com.rajarshimandal.understory", category: "forecast")

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("What if we skip this patch?")
                .font(.display(.headline))
            switch state {
            case .running:
                HStack(spacing: 10) {
                    ProgressView()
                    Text("Simulating futures with and without it…")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, minHeight: 120)
            case .ready(let forecast, let maps):
                ForecastResult(forecast: forecast, maps: maps)
            case .unavailable(let message):
                Text(message)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
        .card()
        .task(id: request) { await run() }
    }

    private func run() async {
        do {
            let forecast = try await services.forecaster.forecast(request)
            let maps = await Self.draw(forecast)
            Self.log.info("Skip forecast for \(request.patchID, privacy: .public): \(forecast.elapsed, privacy: .public)")
            withAnimation(.smooth) { state = .ready(forecast, maps) }
        } catch let unavailable as PatchForecaster.Unavailable {
            state = .unavailable(unavailable.errorDescription ?? "")
        } catch {
            Self.log.error("Skip forecast failed: \(error.localizedDescription, privacy: .public)")
            state = .unavailable("This forecast couldn’t run here. Try again in a moment.")
        }
    }

    @concurrent
    private static func draw(_ forecast: SkipForecast) async -> RiskMap.Pair {
        RiskMap.pair(for: forecast)
    }
}

private struct ForecastResult: View {
    let forecast: SkipForecast
    let maps: RiskMap.Pair

    private var year: Int {
        Calendar.current.component(.year, from: .now) + forecast.horizonYears
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Text("+\(Format.roughArea(max(0, forecast.preventedM2)))")
                        .font(.data(.title, weight: .semibold))
                        .foregroundStyle(Palette.lanternfly)
                    Text("m²")
                        .font(.data(.subheadline))
                        .foregroundStyle(.secondary)
                }
                Text("more invaded ground by \(year.formatted(.number.grouping(.never))) than if it’s cleared this fall.")
                    .font(.subheadline)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack(alignment: .top, spacing: 12) {
                Scenario(title: "Skipped", image: maps.skip, maps: maps, outcome: forecast.skip)
                Scenario(title: "Cleared this fall", image: maps.remove, maps: maps, outcome: forecast.remove)
            }
            Legend(widthM: maps.widthM)
            if forecast.regrowsAfterRemoval, let resprout = forecast.resproutProbability {
                Label("Cut plants resprout \(Format.percent(resprout)) of the time, so plan repeat visits.",
                      systemImage: "arrow.trianglehead.2.clockwise")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        }
    }
}

private struct Scenario: View {
    let title: String
    let image: CGImage?
    let maps: RiskMap.Pair
    let outcome: SkipForecast.Outcome

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Group {
                if let image {
                    Image(decorative: image, scale: 1)
                        .resizable()
                        .interpolation(.medium)
                } else {
                    Palette.canopy
                }
            }
            .aspectRatio(maps.aspectRatio, contentMode: .fit)
            .overlay {
                GeometryReader { proxy in
                    Circle()
                        .strokeBorder(.white, lineWidth: 1.5)
                        .frame(width: 12, height: 12)
                        .position(x: maps.patch.x * proxy.size.width, y: maps.patch.y * proxy.size.height)
                }
            }
            .clipShape(.rect(cornerRadius: 14))
            MetricView(label: title, value: Format.roughArea(outcome.expectedM2), unit: "m²")
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(title): \(Format.roughArea(outcome.expectedM2)) square meters invaded")
    }
}

private struct Legend: View {
    let widthM: Double

    var body: some View {
        HStack(spacing: 12) {
            key(Palette.bittersweet, "Likely invaded")
            key(Color(red: 0x9B / 255, green: 0xE6 / 255, blue: 0xBF / 255), "Saved by removal")
            Spacer(minLength: 0)
            Text("\(widthM.formatted(.number.precision(.fractionLength(0)))) m across")
        }
        .font(.caption2)
        .foregroundStyle(.secondary)
        .accessibilityElement(children: .combine)
    }

    private func key(_ color: Color, _ title: String) -> some View {
        HStack(spacing: 4) {
            Circle().fill(color).frame(width: 7, height: 7)
            Text(title)
        }
    }
}
