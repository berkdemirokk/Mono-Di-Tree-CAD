// Foundation test double for the app's Canvas commands. No graphics framework,
// hidden device, or renderer is substituted for an actual iOS pixel test.
import Foundation
#if os(Windows)
import ucrt
#elseif canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

#if !canImport(Darwin)
extension URL {
    func startAccessingSecurityScopedResource() -> Bool { false }
    func stopAccessingSecurityScopedResource() {}
}
#endif

private final class ResourceProbe: NSObject {}

private struct Recorder {
    // Minimal drawing vocabulary consumed by MarkerPaperPreview.canvas.
    // A new unhandled command must break the test, never disappear silently.
    typealias CGFloat = Double
    struct CGPoint { let x, y: Double }
    struct CGRect { let x, y, width, height: Double; var minX: Double { x }; var minY: Double { y } }
    struct Size { let width, height: Double }
    struct Path {
        var points = [[Double]]()
        var closed = false
        init() {}
        init(_ rect: CGRect) {
            points = [[rect.x, rect.y], [rect.x + rect.width, rect.y + rect.height]]
            closed = true
        }
        mutating func move(to p: CGPoint) { points.append([p.x, p.y]) }
        mutating func addLine(to p: CGPoint) { points.append([p.x, p.y]) }
        mutating func closeSubpath() { closed = true }
    }
    enum AppTheme { case line, card, accentSoft, ink, warning, accent }
    enum Shading { case color(AppTheme) }
    struct StrokeStyle {
        enum Cap { case butt, round, square }
        enum Join { case miter, round, bevel }
        let lineWidth: Double
        var lineCap: Cap = .butt
        var lineJoin: Join = .miter
        var dash: [Double] = []
    }
    final class Context {
        var strokes = [[String: Any]]()
        func fill(_ path: Path, with color: Shading) {}
        func clip(to path: Path) {}
        func stroke(_ path: Path, with color: Shading, lineWidth: Double) {
            stroke(path, with: color, style: StrokeStyle(lineWidth: lineWidth))
        }
        func stroke(_ path: Path, with color: Shading, style: StrokeStyle) {
            strokes.append(["points": path.points, "closed": path.closed,
                            "width": style.lineWidth, "dash": style.dash])
        }
    }

    static func commands(_ sheet: PaperMarker.Sheet) -> [[String: Any]] {
        let context = Context()
        let size = Size(width: 361, height: 310)
        func draw() {
            // INSERT_UNMODIFIED_CANVAS_BODY
        }
        draw()
        return context.strokes
    }
}

private func review(_ path: String) throws -> [[String: Any]] {
    let job = try PaperMarker.read(URL(fileURLWithPath: path)).document
    return job.layouts.map { sheet in
        var snapshot: [String: Any] = ["strokes": Recorder.commands(sheet)]
        #if !ORIGINAL_R27
        var marks = [[String: Any]]()
        for piece in sheet.pieces {
            for (index, mark) in piece.marks.enumerated() {
                let kind: String
                switch mark.paperStroke {
                case .lettering: kind = "lettering"
                case .guide: kind = "guide"
                }
                marks.append(["id": piece.copyId.uuidString.lowercased(), "index": index,
                              "role": mark.role, "text": mark.text ?? "", "visible": mark.appearsOnPaper,
                              "stroke": kind])
            }
        }
        snapshot["marks"] = marks
        snapshot["accessibilityValues"] = sheet.pieces.map { piece in
            ["id": piece.copyId.uuidString.lowercased(), "value": ROW_ACCESSIBILITY_VALUE]
        }
        #endif
        return snapshot
    }
}

do {
    let args = Array(CommandLine.arguments.dropFirst())
    if args == ["--resources"] {
        guard let url = Bundle(for: ResourceProbe.self).resourceURL else { exit(2) }
        print(url.path)
    } else {
        let results = try args.map(review)
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: results))
    }
} catch {
    FileHandle.standardError.write(Data((String(describing: error) + "\n").utf8))
    exit(1)
}
