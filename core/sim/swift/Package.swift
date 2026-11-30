// swift-tools-version: 6.0
import PackageDescription

let package = Package(
  name: "UnderstorySim",
  platforms: [.iOS(.v17), .macOS(.v14)],
  products: [
    .library(name: "UnderstorySim", targets: ["UnderstorySim"])
  ],
  targets: [
    .target(
      name: "CUnderstorySim",
      cxxSettings: [
        .unsafeFlags(["-O3"], .when(configuration: .debug))
      ],
      linkerSettings: [.linkedLibrary("z")]
    ),
    .target(
      name: "UnderstorySim",
      dependencies: ["CUnderstorySim"],
      swiftSettings: [
        .interoperabilityMode(.Cxx),
        .unsafeFlags(["-enable-library-evolution"]),
      ]
    ),
  ],
  cxxLanguageStandard: .cxx20
)
