// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ListApp",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
    ],
    targets: [
        .executableTarget(
            name: "ListApp",
            path: "Sources/ListApp"
        ),
    ]
)
