// swift-tools-version:5.10
import PackageDescription
let package = Package(
  name: "ears",
  platforms: [.macOS(.v14)],
  dependencies: [.package(url: "https://github.com/FluidInference/FluidAudio.git", exact: "0.18.6")],
  targets: [.executableTarget(name: "ears", dependencies: [.product(name: "FluidAudio", package: "FluidAudio")])]
)
