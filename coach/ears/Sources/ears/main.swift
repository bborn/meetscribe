// ears <audio-dir>   follow them.wav + me.wav as they grow; print one JSON line per utterance
// ears screen-check  exit 1 if this terminal may not read the screen (and ask for it)
// ears shot <out.jpg> [display]   screenshot without the coach page; prints its thumbnail
// ears look <image>  describe a picture: its text, how much of it is faces, a small thumbnail
import AppKit
import CoreGraphics
import FluidAudio
import Foundation
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers
import Vision

let args = CommandLine.arguments
guard args.count >= 2 else {
  fputs("usage: ears <audio-dir> | ears shot <out.jpg> [display] | ears look <image>\n", stderr)
  exit(1)
}

if args[1] == "screen-check" {
  // Without this grant screencapture still "works" but only returns the wallpaper.
  if CGPreflightScreenCaptureAccess() { exit(0) }
  CGRequestScreenCaptureAccess()
  exit(1)
}

/// A small grayscale copy, cheap enough to compare every second.
func thumbnail(_ image: CGImage) -> String {
  let (width, height) = (128, 72)
  var pixels = [UInt8](repeating: 0, count: width * height)
  pixels.withUnsafeMutableBytes { raw in
    let context = CGContext(
      data: raw.baseAddress, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width,
      space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue)!
    context.interpolationQuality = .medium
    context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
  }
  return Data(pixels).base64EncodedString()
}

/// What the caller needs to decide whether a screenshot is worth keeping.
func describe(_ image: CGImage) throws -> [String: Any] {
  let text = VNRecognizeTextRequest()
  text.recognitionLevel = .accurate
  text.usesLanguageCorrection = true
  let faces = VNDetectFaceRectanglesRequest()
  try VNImageRequestHandler(cgImage: image).perform([text, faces])
  return [
    "text": (text.results ?? []).compactMap { $0.topCandidates(1).first?.string },
    "faces": (faces.results ?? []).reduce(0.0) { $0 + Double($1.boundingBox.width * $1.boundingBox.height) },
    "thumb": thumbnail(image),
  ]
}

func printJSON(_ object: [String: Any]) {
  print(String(decoding: try! JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]), as: UTF8.self))
}

if args[1] == "look" {
  guard let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[2]) as CFURL, nil),
    let image = CGImageSourceCreateImageAtIndex(source, 0, nil)
  else { exit(1) }
  printJSON(try describe(image))
  exit(0)
}

/// True when the coach page is the main thing in front, so there is nothing else to see.
func coachInFront(_ display: SCDisplay) -> Bool {
  let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
  for window in windows as? [[String: Any]] ?? [] {  // front to back
    guard window[kCGWindowLayer as String] as? Int == 0,
      let bounds = window[kCGWindowBounds as String] as? [String: Double]
    else { continue }
    let share = (bounds["Width"] ?? 0) * (bounds["Height"] ?? 0) / Double(display.width * display.height)
    if share < 0.1 { continue }
    return share > 0.5 && (window[kCGWindowName as String] as? String ?? "").contains("Call coach")
  }
  return false
}

func shoot(to path: String, display wanted: Int) async throws {
  let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
  let displays = content.displays.sorted { a, _ in a.displayID == CGMainDisplayID() }
  guard wanted >= 1, wanted <= displays.count else { exit(1) }
  let display = displays[wanted - 1]
  if coachInFront(display) { return printJSON(["skip": true]) }
  // The coach page would otherwise count as a screen change with every new hint.
  let coach = content.windows.filter { ($0.title ?? "").contains("Call coach") }
  let filter = SCContentFilter(display: display, excludingWindows: coach)
  let scale = min(Double(filter.pointPixelScale), 2000 / Double(display.width))
  let config = SCStreamConfiguration()
  config.width = Int(Double(display.width) * scale)
  config.height = Int(Double(display.height) * scale)
  config.showsCursor = false
  let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
  guard
    let out = CGImageDestinationCreateWithURL(
      URL(fileURLWithPath: path) as CFURL, UTType.jpeg.identifier as CFString, 1, nil)
  else { exit(1) }
  CGImageDestinationAddImage(out, image, [kCGImageDestinationLossyCompressionQuality: 0.7] as CFDictionary)
  guard CGImageDestinationFinalize(out) else { exit(1) }
  printJSON(["thumb": thumbnail(image)])
}

if args[1] == "shot" {
  _ = CGMainDisplayID()  // connects to the window server, which a command line tool has not done yet
  do {
    try await shoot(to: args[2], display: args.count > 3 ? (Int(args[3]) ?? 1) : 1)
  } catch {
    fputs("screenshot failed: \(error.localizedDescription)\n", stderr)
    exit(1)
  }
  exit(0)
}

let rate = 16000
let chunk = VadManager.chunkSize

func emit(_ object: [String: Any]) {
  let data = try! JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
  print(String(decoding: data, as: UTF8.self))
  fflush(stdout)
}

/// Raw int16 samples appended after the 44-byte header, which sccap only fills in on close.
final class Tail {
  let path: String
  var handle: FileHandle?
  var carry = Data()
  var bytesRead = 0
  init(_ path: String) { self.path = path }
  func read(upTo limit: Int) -> [Float] {
    if handle == nil {
      handle = FileHandle(forReadingAtPath: path)
      try? handle?.seek(toOffset: 44)
    }
    // Bounded so a late start catches up in slices instead of one giant read.
    guard let data = try? handle?.read(upToCount: limit), !data.isEmpty else { return [] }
    bytesRead += data.count
    carry.append(data)
    let count = carry.count / 2
    let samples = carry.withUnsafeBytes { raw in
      (0..<count).map { Float(Int16(littleEndian: raw.loadUnaligned(fromByteOffset: $0 * 2, as: Int16.self))) / 32768 }
    }
    carry = Data(carry.dropFirst(count * 2))
    return samples
  }
}

/// Average-then-pick downsampler that keeps its position across calls. Good enough for speech.
struct Downsampler {
  let ratio: Double
  var buffer: [Float] = []
  var position = 0.0
  mutating func push(_ input: [Float]) -> [Float] {
    if ratio == 1 { return input }
    buffer += input
    var out: [Float] = []
    while position + ratio <= Double(buffer.count) {
      let from = Int(position)
      let to = max(from + 1, Int(position + ratio))
      out.append(buffer[from..<to].reduce(0, +) / Float(to - from))
      position += ratio
    }
    let used = Int(position)
    buffer.removeFirst(used)
    position -= Double(used)
    return out
  }
}

struct Track {
  let who: String
  var vad = VadStreamState.initial()
  var pending: [Float] = []  // waiting for a full VAD chunk
  var recent: [Float] = []  // lead-in kept while silent
  var utterance: [Float] = []
  var speaking = false
  var seen = 0  // samples run through VAD
  var start = 0
  var partialAt = 0  // utterance length at the last partial
}

let vadManager = try await VadManager()
let asr = AsrManager(config: .default)
try await asr.loadModels(try await AsrModels.downloadAndLoad(version: .ultra))
let layers = await asr.decoderLayerCount
var config = VadSegmentationConfig.default
config.minSilenceDuration = 0.5

func transcribe(_ samples: [Float]) async throws -> String {
  var audio = samples
  if audio.count < rate * 3 / 2 { audio += [Float](repeating: 0, count: rate * 3 / 2 - audio.count) }
  var state = try TdtDecoderState(decoderLayers: layers)
  return try await asr.transcribe(audio, decoderState: &state).text.trimmingCharacters(in: .whitespacesAndNewlines)
}

func report(_ track: Track, final: Bool) async throws {
  let text = try await transcribe(track.utterance)
  if text.isEmpty { return }
  emit([
    "who": track.who, "text": text, "final": final,
    "start": Double(track.start) / Double(rate), "end": Double(track.seen) / Double(rate),
  ])
}

/// Emit what we have. `speaking` stays true when a long monologue is only being split,
/// because the VAD is still triggered and won't announce a new start.
func finish(_ track: inout Track, stillSpeaking: Bool = false) async throws {
  try await report(track, final: true)
  track.speaking = stillSpeaking
  track.utterance = []
  track.start = track.seen
  track.partialAt = 0
}

func quietest(_ samples: [Float], within: Int) -> Int {
  let window = rate / 10
  let first = max(0, samples.count - within)
  let starts = stride(from: first, to: samples.count - window, by: window / 2)
  func energy(_ at: Int) -> Float { samples[at..<at + window].reduce(0) { $0 + $1 * $1 } }
  return (starts.min { energy($0) < energy($1) } ?? samples.count - window) + window / 2
}

func feed(_ track: inout Track, _ samples: [Float], live: Bool) async throws {
  track.pending += samples
  while track.pending.count >= chunk {
    let piece = Array(track.pending.prefix(chunk))
    track.pending.removeFirst(chunk)
    let result = try await vadManager.processStreamingChunk(piece, state: track.vad, config: config)
    track.vad = result.state
    track.seen += chunk
    if result.event?.isStart == true && !track.speaking {
      track.speaking = true
      track.utterance = track.recent
      track.start = max(0, track.seen - chunk - track.recent.count)
    }
    if track.speaking {
      track.utterance += piece
      if result.event?.isEnd == true {
        try await finish(&track)
      } else if track.utterance.count > rate * 14 {
        // Split at the quietest moment of the last few seconds, not through a word.
        let cut = quietest(track.utterance, within: rate * 4)
        let rest = Array(track.utterance[cut...])
        let end = track.seen
        track.utterance.removeSubrange(cut...)
        track.seen = end - rest.count
        try await finish(&track, stillSpeaking: true)
        track.seen = end
        track.utterance = rest
      } else if live && track.utterance.count - track.partialAt >= rate {
        track.partialAt = track.utterance.count
        try await report(track, final: false)
      }
    }
    track.recent = Array(piece.suffix(chunk))
  }
}

func size(_ path: String) -> Int {
  max(0, ((try? FileManager.default.attributesOfItem(atPath: path))?[.size] as? Int ?? 0) - 44)
}

let dir = args[1]
let themTail = Tail(dir + "/them.wav")
let meTail = Tail(dir + "/me.wav")
var them = Track(who: "them")
var me = Track(who: "me")
var meRaw: [Float] = []
var downsampler: Downsampler?
var live = false
var idle = 0
var micMark: (size: Int, at: Date)?
let started = Date()
emit(["status": "ready"])

while true {
  // One second of audio per track per pass, so a late start catches both up together.
  let themSamples = themTail.read(upTo: rate * 2)
  let meSamples = meTail.read(upTo: rate * 2 * Int((downsampler?.ratio ?? 3).rounded(.up)))
  try await feed(&them, themSamples, live: live)

  if let ready = downsampler {
    var copy = ready
    let resampled = copy.push(meSamples)
    downsampler = copy
    try await feed(&me, resampled, live: live)
  } else {
    // sccap writes the mic at the device's native rate and only records that rate on close,
    // so time how fast the file grows. A file that isn't growing is compared with them.wav.
    meRaw += meSamples
    let now = size(dir + "/me.wav")
    if micMark == nil && now > 0 { micMark = (now, Date()) }
    if let mark = micMark, Date().timeIntervalSince(mark.at) >= 2 {
      var measured = Double(now - mark.size) / 2 / Date().timeIntervalSince(mark.at)
      if measured < 8000 { measured = Double(now) / Double(max(1, size(dir + "/them.wav"))) * Double(rate) }
      let known: [Double] = [16000, 24000, 32000, 44100, 48000]
      let micRate = known.min { abs($0 - measured) < abs($1 - measured) }!
      var fresh = Downsampler(ratio: micRate / Double(rate))
      emit(["status": "mic", "rate": Int(micRate), "measured": Int(measured)])
      try await feed(&me, fresh.push(meRaw), live: live)
      downsampler = fresh
      meRaw = []
    }
  }

  if !live && downsampler != nil && size(dir + "/them.wav") - themTail.bytesRead < rate {
    live = true
    emit(["status": "live"])
  }

  if themSamples.isEmpty && meSamples.isEmpty {
    // The caller creates `done` after capture has stopped: finish the last sentences and leave.
    if FileManager.default.fileExists(atPath: dir + "/done") {
      if downsampler == nil && !meRaw.isEmpty {  // too short to have measured the mic
        var fresh = Downsampler(ratio: 3)
        try await feed(&me, fresh.push(meRaw), live: false)
      }
      if them.speaking { try await finish(&them) }
      if me.speaking { try await finish(&me) }
      exit(0)
    }
    let micSettled = downsampler != nil || size(dir + "/me.wav") == 0
    if !live && micSettled && (themTail.bytesRead > 0 || Date().timeIntervalSince(started) > 2) {
      live = true
      emit(["status": "live"])
    }
    idle += 1
    // Capture paused or stopped mid-sentence: don't leave the words stuck as a partial.
    if idle == 15 {
      if them.speaking {
        try await finish(&them)
        them.vad = VadStreamState.initial()
      }
      if me.speaking {
        try await finish(&me)
        me.vad = VadStreamState.initial()
      }
    }
    try await Task.sleep(nanoseconds: 100_000_000)
  } else {
    idle = 0
  }
}
