import Foundation
#if os(Windows)
import ucrt
#elseif canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#endif

// Corelibs Foundation has no security-scoped file bookmarks. Inputs here are
// ordinary temporary files. PaperMarker.read still performs all read limits,
// decoding, geometry, source catalog, inventory and quality checks itself.
#if !canImport(Darwin)
extension URL {
    func startAccessingSecurityScopedResource() -> Bool { false }
    func stopAccessingSecurityScopedResource() {}
}
#endif

private struct Failure: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

private final class ResourceProbe: NSObject {}

private func points(_ path: [PaperMarker.Point]) -> [[Double]] {
    path.map { [$0.x, $0.y] }
}

// PaperMarker.Mark exposes geometry, role and print selection. The optional
// source "text" field survives in Snapshot.bytes. Report it separately.
private struct StoredTextRecord: Decodable {
    struct Mark: Decodable { let text: String? }
    struct Piece: Decodable { let copyId: UUID; let marks: [Mark] }
    struct Sheet: Decodable { let pieces: [Piece] }
    let layouts: [Sheet]

    func annotations() -> [[String: Any]] {
        var rows = [[String: Any]]()
        for piece in layouts.flatMap(\.pieces) {
            for (index, mark) in piece.marks.enumerated() {
                if let text = mark.text {
                    rows.append(["copyId": piece.copyId.uuidString.lowercased(), "markIndex": index, "text": text])
                }
            }
        }
        return rows
    }
}

private func internalMark(_ mark: PaperMarker.Mark) -> [String: Any] {
    ["role": mark.role, "path": points(mark.path), "plot": mark.plot.map { $0 as Any } ?? NSNull(),
     "copyScope": mark.copyScope ?? "", "appearsOnPaper": mark.appearsOnPaper]
}

private func review(_ url: URL) throws -> [String: Any] {
    let snapshot = try PaperMarker.read(url)
    let job = snapshot.document
    guard snapshot.bytes == (try Data(contentsOf: url)), let quality = job.quality else {
        throw Failure("Missing original bytes or attached quality checks: " + url.lastPathComponent)
    }
    let sheets: [[String: Any]] = job.layouts.map { sheet in
        let pieces: [[String: Any]] = sheet.pieces.map { piece in
            ["code": piece.code, "method": piece.method, "material": piece.material,
             "sourceId": piece.sourceId.uuidString.lowercased(), "copyId": piece.copyId.uuidString.lowercased(),
             "set": piece.set, "copy": piece.copy, "mirror": piece.mirror, "wearerSide": piece.wearerSide ?? "",
             "face": piece.face ?? "", "cutLabel": piece.cutLabel ?? "", "pairedUpperBack": piece.pairedUpperBack ?? "",
             "cut": points(piece.cut), "grain": points(piece.grain), "fold": points(piece.fold),
             "notches": piece.notches, "marks": piece.marks.map(internalMark)]
        }
        return ["material": sheet.material, "face": sheet.face ?? "", "fold": sheet.fold,
                "widthMm": sheet.widthMm, "lengthMm": sheet.lengthMm, "pieces": pieces]
    }
    let retained = try JSONDecoder().decode(StoredTextRecord.self, from: snapshot.bytes)
    return ["retainedMarkTexts": retained.annotations(),
            "model": job.model, "size": job.size, "lengthMm": job.lengthMm, "templates": job.templates,
            "quantity": job.quantity, "sets": job.sets, "widthMm": job.widthMm, "displayName": job.displayName,
            "status": job.status, "productionApproved": job.productionApproved, "physicalFit": job.physicalFit,
            "deviceSent": job.deviceSent, "layouts": sheets, "checks": quality.checks.map {
                ["id": $0.id, "status": $0.status.rawValue, "name": $0.name, "message": $0.message]
            }]
}

private func checkRegisteredChoices(suit: String, blouse: String) throws {
    var choice = RegisteredGarmentChoice()
    func expect(_ garment: RegisteredGarment?, _ stage: String) throws {
        guard choice.selected == garment else { throw Failure("Wrong registered component at " + stage) }
    }
    choice.load(photoSHA256: suit)
    try expect(nil, "first ambiguous photo")
    choice.select(.trousers)
    try expect(.trousers, "explicit trousers")
    choice.load(photoSHA256: suit)
    try expect(.trousers, "same photo")
    choice.select(.jacket)
    try expect(.jacket, "explicit jacket")
    choice.load(photoSHA256: blouse)
    try expect(.blouse, "unique photo")
    choice.load(photoSHA256: suit)
    try expect(nil, "return to ambiguous photo")
    choice.select(.dress)
    try expect(nil, "garment outside candidates")
    choice.select(.jacket)
    choice.load(photoSHA256: String(repeating: "0", count: 64))
    try expect(nil, "unknown photo clears previous choice")
    choice.load(photoSHA256: suit)
    try expect(nil, "new ambiguous selection after unknown photo")
}

private func run() throws {
    let args = Array(CommandLine.arguments.dropFirst())
    if args == ["--resources"] {
        guard let url = Bundle(for: ResourceProbe.self).resourceURL else { throw Failure("Missing resource directory") }
        print(url.path)
        return
    }
    if args.count == 3, args[0] == "--registered-choices" {
        try checkRegisteredChoices(suit: args[1], blouse: args[2])
        print("passed")
        return
    }
    if args.count == 3, args[0] == "--reject" {
        do { _ = try PaperMarker.read(URL(fileURLWithPath: args[2])) }
        catch let problem as PaperMarker.Problem {
            let expected = args[1]
            guard (expected == "inventory" && problem == .inventory) ||
                    (expected == "status" && problem == .status) ||
                    (expected == "geometry" && problem == .geometry) else { throw problem }
            print(expected)
            return
        }
        throw Failure("Corrupted marker was accepted")
    }
    guard !args.isEmpty else { throw Failure("Pass released marker.json file paths") }
    var results = [[String: Any]]()
    for file in args {
        do { results.append(try review(URL(fileURLWithPath: file))) }
        catch { throw Failure(URL(fileURLWithPath: file).lastPathComponent + ": " + String(describing: error)) }
    }
    let data = try JSONSerialization.data(withJSONObject: results)
    FileHandle.standardOutput.write(data)
}

do { try run() }
catch {
    FileHandle.standardError.write(Data((String(describing: error) + "\n").utf8))
    exit(1)
}
