import XCTest
@testable import TekstilCADViewer

final class MarkerLayoutTests: XCTestCase {
    private func rectangle(_ name: String, x: Double = 0, y: Double = 0,
                          width: Double, height: Double) -> DraftPiece {
        DraftPiece(name: name, closed: true, points: [
            DraftPoint(x: x, y: y), DraftPoint(x: x + width, y: y),
            DraftPoint(x: x + width, y: y + height), DraftPoint(x: x, y: y + height)
        ])
    }

    func testCopiesAreTranslatedWithoutRotationAndOriginalIsUntouched() throws {
        let piece = rectangle("Ön", x: 10, y: 20, width: 40, height: 30)
        let source = DraftProject(name: "Bluz", pieces: [piece])
        let result = try MarkerLayout.arrange(source, widthMM: 110, gapMM: 5,
                                             marginMM: 10, quantities: [piece.id: 3])

        XCTAssertEqual(source.pieces, [piece])
        XCTAssertEqual(result.pieces.count, 3)
        XCTAssertEqual(Set(result.pieces.map(\.id)).count, 3)
        XCTAssertTrue(result.pieces.allSatisfy { $0.points.count == piece.points.count })
        XCTAssertEqual(result.pieces.map(\.minX), [10, 55, 10])
        XCTAssertEqual(result.pieces.map(\.minY), [10, 10, 45])
        XCTAssertEqual(result.pieces.map { $0.maxX - $0.minX }, [40, 40, 40])
        XCTAssertEqual(result.pieces.map { $0.maxY - $0.minY }, [30, 30, 30])
    }

    func testRejectsTooWidePieceAndInvalidNumbers() {
        let piece = rectangle("Ön", width: 80, height: 40)
        let source = DraftProject(name: "Bluz", pieces: [piece])
        XCTAssertThrowsError(try MarkerLayout.arrange(source, widthMM: 90, gapMM: 0,
                                                       marginMM: 6, quantities: [piece.id: 1]))
        XCTAssertThrowsError(try MarkerLayout.arrange(source, widthMM: .infinity, gapMM: 0,
                                                       marginMM: 0, quantities: [piece.id: 1]))
        XCTAssertThrowsError(try MarkerLayout.arrange(source, widthMM: 100, gapMM: -1,
                                                       marginMM: 0, quantities: [piece.id: 1]))
    }

    func testBoundsExpandedCopiesAndTotalPoints() {
        let piece = rectangle("Ön", width: 10, height: 10)
        let source = DraftProject(name: "Bluz", pieces: [piece])
        XCTAssertThrowsError(try MarkerLayout.arrange(source, widthMM: 100, gapMM: 0,
                                                       marginMM: 0, quantities: [piece.id: 251]))
        XCTAssertThrowsError(try MarkerLayout.arrange(source, widthMM: 100, gapMM: 0,
                                                       marginMM: 0, quantities: [piece.id: 5_001]))
    }
}

/// Decode via the same on-disk entry point as Files and the share sheet.
/// Keep the malformed-data matrix out of the UI test process.
final class PaperMarkerQualityTests: XCTestCase {
    private typealias JSON = [String: Any]
    private let ids = ["design", "body", "fabric-ease", "closure", "seams-notches", "fold", "allowance",
                       "all-sizes", "inventory", "labels", "export", "plotter", "fit"]
    private let counts = ["pass": 6, "blocked": 5, "failed": 0, "not_run": 2]

    private var checks: [JSON] {
        let states = ["blocked", "pass", "pass", "blocked", "blocked", "pass", "blocked",
                      "not_run", "pass", "pass", "pass", "blocked", "not_run"]
        return zip(ids, states).map { id, state in
            ["id": id, "name": "Kontrol \(id)", "status": state,
             "message": "Kaynak açıklaması \(id)", "evidence": ["size": 36]]
        }
    }

    private var audit: JSON {
        ["schema": 1, "productionApproved": false, "counts": counts, "checks": checks]
    }

    private func readMarker(quality: Any?) throws -> PaperMarker.Snapshot {
        let piece: JSON = [
            "code": "M01", "name": "Ön", "method": "tam", "material": "Dokuma",
            "sourceId": "00000000-0000-5000-8000-000000000001",
            "copyId": "00000000-0000-5000-8000-000000000011",
            "set": 1, "copy": 1, "mirror": false, "notches": 0, "fold": [], "marks": [],
            "cut": [[12, 54], [332, 54], [332, 700], [12, 700], [12, 54]],
            "grain": [[100, 100], [100, 500]]
        ]
        let page: JSON = ["widthMm": 1500, "lengthMm": 842, "material": "Dokuma",
                          "fold": false, "pieces": [piece]]
        var job: JSON = [
            "schema": 1, "size": 36, "lengthMm": 650, "widthMm": 1500, "sets": 1,
            "templates": 1, "quantity": 1, "model": "duzetek", "status": "paper_review",
            "inputMode": "generated", "productionApproved": false, "deviceSent": false,
            "physicalFit": false, "layouts": [page]
        ]
        if let quality = quality { job["quality"] = quality }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("\(UUID()).json")
        let bytes = try JSONSerialization.data(withJSONObject: job, options: [.sortedKeys])
        try bytes.write(to: file, options: .atomic)
        defer { try? FileManager.default.removeItem(at: file) }
        let result = try PaperMarker.read(file)
        XCTAssertEqual(result.bytes, bytes, "Shared bytes must belong to the inspected marker.")
        return result
    }

    func testMissingLegacyQualityDoesNotImplyPassingChecks() throws {
        XCTAssertNil(try readMarker(quality: nil).document.quality)
        XCTAssertNil(try readMarker(quality: NSNull()).document.quality)
        XCTAssertNotNil(try readMarker(quality: audit).document.quality)
    }

    private func assertRejectedPhysicalPass(_ id: String, replacing state: String) throws {
        let original = try readMarker(quality: audit).document
        XCTAssertEqual(original.status, "paper_review")
        XCTAssertFalse(original.physicalFit)
        XCTAssertFalse(original.deviceSent)
        let index = try XCTUnwrap(ids.firstIndex(of: id))
        let quality = try XCTUnwrap(original.quality)
        XCTAssertEqual(quality.checks[index].status.rawValue, state)

        // Reconcile the counts so only the unsupported physical claim differs.
        var rows = checks
        rows[index]["status"] = "pass"
        var tally = counts
        tally[state, default: 0] -= 1
        tally["pass", default: 0] += 1
        var changed = audit
        changed["checks"] = rows
        changed["counts"] = tally
        XCTAssertThrowsError(try readMarker(quality: changed), "Unverified physical result for \(id)")
    }

    func testPaperReviewRejectsFitPassWithoutPhysicalFitEvenWithMatchingCounts() throws {
        try assertRejectedPhysicalPass("fit", replacing: "not_run")
    }

    func testPaperReviewRejectsPlotterPassWithoutDeviceEvidenceEvenWithMatchingCounts() throws {
        try assertRejectedPhysicalPass("plotter", replacing: "blocked")
    }

    func testRejectsMalformedOrApprovedQualityEvenWithAValidTopLevelMarker() {
        for invalid in [JSON(), [JSON](), "pass"] as [Any] {
            XCTAssertThrowsError(try readMarker(quality: invalid))
        }
        for key in ["schema", "productionApproved", "checks", "counts"] {
            var missing = audit
            missing.removeValue(forKey: key)
            XCTAssertThrowsError(try readMarker(quality: missing), "Missing \(key)")
        }
        var approved = audit
        approved["productionApproved"] = true
        XCTAssertThrowsError(try readMarker(quality: approved))
        var unknownVersion = audit
        unknownVersion["schema"] = 2
        XCTAssertThrowsError(try readMarker(quality: unknownVersion))
    }

    func testQualityCountsIncludeEveryStatusAndMustMatchTheActualRows() {
        var missing = counts
        missing.removeValue(forKey: "failed")
        var extra = counts
        extra["unknown"] = 0
        let wrongTotals = ["pass": 7, "blocked": 4, "failed": 0, "not_run": 2]
        for tally in [missing, extra, wrongTotals] {
            var broken = audit
            broken["counts"] = tally
            XCTAssertThrowsError(try readMarker(quality: broken), "Inconsistent tally \(tally)")
        }
    }

    func testEveryQualityRowHasOneKnownIdAValidStatusAndAnExplanation() {
        for (key, value) in [("id", "all-sizes"), ("id", "unknown-check"), ("status", "approved"),
                             ("name", " "), ("message", "")] {
            var rows = checks
            rows[12][key] = value
            var broken = audit
            broken["checks"] = rows
            XCTAssertThrowsError(try readMarker(quality: broken), "Invalid row \(key) = \(value)")
        }
        for count in [0, 12] {
            let rows = Array(checks.prefix(count))
            var partial = audit
            partial["checks"] = rows
            partial["counts"] = count == 0
                ? ["pass": 0, "blocked": 0, "failed": 0, "not_run": 0]
                : ["pass": 6, "blocked": 5, "failed": 0, "not_run": 1]
            XCTAssertThrowsError(try readMarker(quality: partial), "Only \(count) rows")
        }
    }
}
