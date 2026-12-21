import Foundation
import XCTest
@testable import TekstilCADViewer

final class PaperMarkerFaceTests: XCTestCase {
    private typealias JSON = [String: Any]

    // The registered study has seven templates per material. Only the back
    // skirt is paired. Rectangles stand in for the already placed CUT paths.
    private func sheet(_ prefix: String, material: String, face: String) -> JSON {
        let notches = prefix == "P" ? [17, 3, 8, 11, 6, 3, 3] : [11, 3, 8, 5, 6, 3, 3]
        var pieces: [JSON] = []
        for number in 1...7 {
            let code = "\(prefix)0\(number)"
            let source = UUID().uuidString
            let paired = number == 6
            for copy in 1...(paired ? 2 : 1) {
                let left = copy == 2
                let x = 12 + pieces.count * 180
                var piece: JSON = [
                    "code": code, "name": "Parça \(code)", "material": material, "face": face,
                    "method": paired ? "çift" : "tam", "set": 1, "copy": copy, "mirror": left,
                    "sourceId": source, "copyId": UUID().uuidString, "notches": notches[number - 1],
                    "cutLabel": code, "marks": [], "fold": [],
                    "cut": [[x, 54], [x + 150, 54], [x + 150, 700], [x, 700], [x, 54]],
                    "grain": [[x + 60, 100], [x + 60, 500]]
                ]
                if paired {
                    piece["cutLabel"] = code + (left ? "-L" : "-R")
                    piece["wearerSide"] = left ? "left" : "right"
                    piece["pairedUpperBack"] = prefix + (left ? "03" : "02")
                }
                pieces.append(piece)
            }
        }
        return ["widthMm": 1500, "lengthMm": 842, "material": material, "face": face,
                "fold": false, "pieces": pieces]
    }

    private func read(_ job: JSON) throws -> PaperMarker {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("\(UUID()).json")
        let bytes = try JSONSerialization.data(withJSONObject: job, options: [.sortedKeys])
        try bytes.write(to: url, options: .atomic)
        defer { try? FileManager.default.removeItem(at: url) }
        let snapshot = try PaperMarker.read(url)
        XCTAssertEqual(snapshot.bytes, bytes)
        return snapshot.document
    }

    private func dress(verified: Bool = false,
                       _ edit: (inout JSON, inout [JSON]) -> Void = { _, _ in }) throws -> PaperMarker {
        let shell = sheet("P", material: "Ana kumaş", face: "up")
        var lining = sheet("L", material: "Astar", face: "down")
        var pieces = try XCTUnwrap(lining["pieces"] as? [JSON])
        var job: JSON = [
            "schema": 1, "status": "paper_review", "model": "elbise", "inputMode": "saved",
            "referenceMatch": "exact_sha256", "sourceLength": "registered",
            "photoSha256": "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5",
            "size": 36, "lengthMm": 1100, "widthMm": 1500, "sets": 1, "templates": 14, "quantity": 16,
            "productionApproved": false, "deviceSent": false, "physicalFit": false,
            "physicalFaceVerified": verified
        ]
        edit(&lining, &pieces)
        lining["pieces"] = pieces
        job["layouts"] = [shell, lining]
        return try read(job)
    }

    func testRegisteredDressKeepsPlannedFaceSeparateFromWearerSide() throws {
        let marker = try dress()
        XCTAssertEqual(marker.physicalFaceVerified, false)
        XCTAssertEqual(marker.layouts.map(\.face), ["up", "down"])
        for (page, prefix) in zip(marker.layouts, ["P", "L"]) {
            XCTAssertTrue(page.pieces.allSatisfy { $0.face == page.face })
            let pair = page.pieces.filter { $0.code == prefix + "06" }
            XCTAssertEqual(pair.map(\.cutLabel), [prefix + "06-R", prefix + "06-L"])
            XCTAssertEqual(pair.map(\.wearerSide), ["right", "left"])
            XCTAssertEqual(pair.map(\.mirror), [false, true])
            XCTAssertNil(page.pieces.first?.wearerSide)
        }
    }

    func testRejectsContradictionsEvenOnSecondSheet() {
        XCTAssertThrowsError(try dress(verified: true))
        XCTAssertThrowsError(try dress { page, _ in page["face"] = "up" })
        XCTAssertThrowsError(try dress { _, pieces in pieces[0]["face"] = "up" })
        XCTAssertThrowsError(try dress { _, pieces in pieces[0]["face"] = nil })
        XCTAssertThrowsError(try dress { page, pieces in
            page["face"] = "up"
            for index in pieces.indices { pieces[index]["face"] = "up" }
        })
        // L06 copy 2 remains mirrored. Neither its label nor its side can say right.
        XCTAssertThrowsError(try dress { _, pieces in pieces[6]["cutLabel"] = "L06-R" })
        XCTAssertThrowsError(try dress { _, pieces in pieces[6]["wearerSide"] = "right" })
        XCTAssertThrowsError(try dress { _, pieces in pieces[6]["cutLabel"] = "P06-L" })
    }

    func testExistingSkirtWithoutFaceFieldsRemainsReadableButCannotClaimVerification() throws {
        let piece: JSON = [
            "code": "M01", "name": "Ön", "material": "Dokuma", "method": "tam",
            "sourceId": UUID().uuidString, "copyId": UUID().uuidString, "set": 1, "copy": 1,
            "notches": 0, "mirror": false, "fold": [], "marks": [],
            "cut": [[12, 54], [332, 54], [332, 700], [12, 700], [12, 54]],
            "grain": [[100, 100], [100, 500]]
        ]
        let page: JSON = ["material": "Dokuma", "widthMm": 1500, "lengthMm": 842,
                          "fold": false, "pieces": [piece]]
        var job: JSON = [
            "schema": 1, "status": "paper_review", "model": "duzetek", "inputMode": "generated",
            "size": 36, "lengthMm": 650, "widthMm": 1500, "sets": 1, "templates": 1, "quantity": 1,
            "productionApproved": false, "deviceSent": false, "physicalFit": false, "layouts": [page]
        ]
        let marker = try read(job)
        XCTAssertNil(marker.physicalFaceVerified)
        let first = try XCTUnwrap(marker.layouts.first)
        XCTAssertNil(first.face)
        let front = try XCTUnwrap(first.pieces.first)
        XCTAssertNil(front.face)
        XCTAssertNil(front.cutLabel)
        XCTAssertNil(front.wearerSide)
        job["physicalFaceVerified"] = true
        XCTAssertThrowsError(try read(job))
    }
}
