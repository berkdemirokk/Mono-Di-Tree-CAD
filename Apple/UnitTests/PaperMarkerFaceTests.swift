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
        let exported = try XCTUnwrap(JSONSerialization.jsonObject(with: snapshot.bytes) as? JSON)
        XCTAssertEqual(snapshot.document.model, job["model"] as? String)
        XCTAssertEqual(exported["model"] as? String, job["model"] as? String)
        return snapshot.document
    }

    private func dressJob(verified: Bool = false,
                          _ edit: (inout JSON, inout [JSON]) -> Void = { _, _ in }) throws -> JSON {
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
        return job
    }

    private func dress(verified: Bool = false,
                       _ edit: (inout JSON, inout [JSON]) -> Void = { _, _ in }) throws -> PaperMarker {
        try read(dressJob(verified: verified, edit))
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

    private func simpleJob() -> JSON {
        let piece: JSON = [
            "code": "M01", "name": "Ön", "material": "Dokuma", "method": "tam",
            "sourceId": UUID().uuidString, "copyId": UUID().uuidString, "set": 1, "copy": 1,
            "notches": 0, "mirror": false, "fold": [], "marks": [],
            "cut": [[12, 54], [332, 54], [332, 700], [12, 700], [12, 54]],
            "grain": [[100, 100], [100, 500]]
        ]
        let page: JSON = ["material": "Dokuma", "widthMm": 1500, "lengthMm": 842,
                          "fold": false, "pieces": [piece]]
        return [
            "schema": 1, "status": "paper_review", "model": "duzetek", "inputMode": "generated",
            "size": 36, "lengthMm": 650, "widthMm": 1500, "sets": 1, "templates": 1, "quantity": 1,
            "productionApproved": false, "deviceSent": false, "physicalFit": false, "layouts": [page]
        ]
    }

    func testModelDisplayNamesPreserveOriginalIDsAndSnapshotBytes() throws {
        for (id, mode, length, title) in [
            ("bluz", "saved", 700, "Dantel detaylı bluz"),
            ("ceket", "saved", 620, "Dantel kollu ceket"),
            ("pantolon", "saved", 1120, "Kloş pantolon"),
            ("duzetek", "generated", 650, "Düz etek"),
            ("olcupantolon", "generated", 1080, "Ölçülü pantolon")
        ] {
            var job = simpleJob()
            job["model"] = id
            job["inputMode"] = mode
            job["lengthMm"] = length
            let marker = try read(job)
            XCTAssertEqual(marker.displayName, title, id)
        }
        // The registered dress must use its own complete 14-template fixture.
        let registeredDress = try dress()
        XCTAssertEqual(registeredDress.displayName, "Tek omuz drapeli elbise")
    }

    func testExistingSkirtWithoutFaceFieldsRemainsReadableButCannotClaimVerification() throws {
        var job = simpleJob()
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

    // Catalog facts from the four Windows exports listed in geometry-teslim16.json.
    // Every CUT below is a synthetic rectangle. No image or source geometry is embedded.
    private let suitPhoto = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"
    private let blousePhoto = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a"

    private func registeredJob(_ model: String) throws -> JSON {
        if model == "elbise" { return try dressJob() }
        let specs: [(codes: [String], method: String, material: String)]
        let length: Int
        switch model {
        case "bluz":
            length = 700
            specs = [(["B01", "S01"], "çift", "Dokuma"), (["B02"], "tam", "Dokuma"),
                     (["T01"], "4", "Dokuma"), (["C01"], "2", "Dokuma"),
                     (["L01"], "çift", "Dantel"), (["L02"], "tam", "Dantel")]
        case "ceket":
            length = 620
            specs = [(["J01", "J02", "J04", "J05", "J07", "J08"], "çift", "Ana dokuma"),
                     (["J03", "J09"], "kat", "Ana dokuma"), (["J06"], "çift", "Desenli dantel"),
                     (["J10", "J12"], "çift", "İnce dokuma tela"), (["J11"], "kat", "İnce dokuma tela")]
        case "pantolon":
            length = 1120
            specs = [(["T01", "T02"], "çift", "ana kumaş"), (["T03"], "tam", "ana kumaş")]
        default:
            throw NSError(domain: "UnknownTestGarment", code: 1)
        }
        var job = simpleJob()
        job["model"] = model
        job["inputMode"] = "saved"
        job["sourceLength"] = "registered"
        job["referenceMatch"] = "exact_sha256"
        job["photoSha256"] = model == "bluz" ? blousePhoto : suitPhoto
        if model != "bluz" { job["component"] = model }
        job["lengthMm"] = length
        job["widthMm"] = 800
        var pages: [JSON] = []
        for (codes, method, material) in specs {
            let count = ["tam": 1, "kat": 1, "2": 2, "çift": 2, "4": 4][method]!
            for code in codes {
                let sourceID = UUID().uuidString
                for copy in 1...count {
                    let folded = method == "kat"
                    let piece: JSON = [
                        "code": code, "name": code, "method": method, "material": material,
                        "set": 1, "copy": copy, "copyId": UUID().uuidString, "sourceId": sourceID,
                        "mirror": method == "çift" && copy == 2, "notches": 0,
                        "fold": folded ? [[12, 30], [12, 190]] : [], "marks": [],
                        "grain": [[44, 45], [44, 170]],
                        "cut": [[12, 30], [112, 30], [112, 190], [12, 190], [12, 30]]
                    ]
                    pages.append(["material": material, "widthMm": 800, "lengthMm": 200,
                                  "fold": folded, "pieces": [piece]])
                }
            }
        }
        job["quantity"] = pages.count
        job["templates"] = specs.reduce(0) { $0 + $1.codes.count }
        job["layouts"] = pages
        return job
    }

    func testRegisteredInventoryAllowsDifferentLayoutsAndTwoSets() throws {
        for (model, templates, perSet) in [("bluz", 7, 14), ("elbise", 14, 16),
                                           ("ceket", 12, 21), ("pantolon", 3, 5)] {
            var job = try registeredJob(model)
            let firstSet = try XCTUnwrap(job["layouts"] as? [JSON])
            var secondSet: [JSON] = []
            for var sheet in firstSet {
                let first = try XCTUnwrap(sheet["pieces"] as? [JSON])
                sheet["pieces"] = first.reversed().map { piece -> JSON in
                    var next = piece
                    next["copyId"] = UUID().uuidString
                    next["set"] = 2
                    return next
                }
                secondSet.append(sheet)
            }
            job["layouts"] = Array(secondSet.reversed()) + firstSet
            job["sets"] = 2
            job["quantity"] = 2 * perSet
            let doc = try read(job)
            XCTAssertEqual(doc.templates, templates, model)
            XCTAssertEqual(doc.quantity, 2 * perSet, model)
        }
    }

    func testRegisteredSourceCannotSwitchModelSizeModeLengthOrReference() throws {
        for model in ["bluz", "elbise", "ceket", "pantolon"] {
            let original = try registeredJob(model)
            let wrongPhoto = model == "bluz" ? suitPhoto : blousePhoto
            let edits: [(String, Any)] = [
                ("size", 38), ("lengthMm", 790), ("inputMode", "generated"),
                ("photoSha256", wrongPhoto), ("referenceMatch", "unverified"), ("model", "duzetek")
            ]
            for (key, value) in edits {
                var job = original
                job[key] = value
                XCTAssertThrowsError(try read(job), "\(model) / \(key)")
            }
            var missing = original
            missing.removeValue(forKey: "photoSha256")
            XCTAssertThrowsError(try read(missing), model)
        }
        var mixed = try registeredJob("ceket")
        mixed["component"] = "pantolon"
        XCTAssertThrowsError(try read(mixed))
        // Both components share a photograph. Make the whole header consistent
        // with the other branch; the jacket inventory still belongs to the jacket.
        mixed["model"] = "pantolon"
        mixed["lengthMm"] = 1120
        XCTAssertThrowsError(try read(mixed))
    }

    func testRegisteredTemplatesCannotChangeCodeMethodMaterialOrDisappear() throws {
        let original = try registeredJob("pantolon")
        let originalSheets = try XCTUnwrap(original["layouts"] as? [JSON])
        for change in ["code", "method", "material", "duplicate", "missing"] {
            var job = original
            var pages: [JSON] = []
            for var sheet in originalSheets {
                let row = try XCTUnwrap(sheet["pieces"] as? [JSON])
                var p = try XCTUnwrap(row.first)
                if p["code"] as? String == "T01" {
                    switch change {
                    case "code": p["code"] = "T09"
                    case "method":
                        // Same number of copies, still internally consistent.
                        p["method"] = "2"
                        p["mirror"] = false
                    case "material":
                        sheet["material"] = "Dokuma"
                        p["material"] = "Dokuma"
                    case "duplicate": p["code"] = "T02"
                    default: continue
                    }
                    sheet["pieces"] = [p]
                }
                pages.append(sheet)
            }
            if change == "missing" {
                job["templates"] = 2
                job["quantity"] = 3
            }
            job["layouts"] = pages
            XCTAssertThrowsError(try read(job), change)
        }
    }

    func testLegacySourceLabelsRemainReadableAndDressRetainsItsExistingChecks() throws {
        for source in [nil, "örnek"] as [String?] {
            var generic = simpleJob()
            if let source = source { generic["sourceLength"] = source }
            XCTAssertEqual(try read(generic).model, "duzetek")
            var historicalDress = try dressJob()
            historicalDress.removeValue(forKey: "sourceLength")
            if let source = source { historicalDress["sourceLength"] = source }
            historicalDress.removeValue(forKey: "referenceMatch")
            historicalDress.removeValue(forKey: "photoSha256")
            XCTAssertEqual(try read(historicalDress).model, "elbise")
            historicalDress["size"] = 38
            XCTAssertThrowsError(try read(historicalDress))
        }
    }

    func testKnownRegisteredSourceCannotBeDowngradedToLegacy() throws {
        for lengthLabel in [nil, "wrong"] as [String?] {
            var claimed = try registeredJob("bluz")
            claimed.removeValue(forKey: "sourceLength")
            if let lengthLabel = lengthLabel { claimed["sourceLength"] = lengthLabel }
            XCTAssertThrowsError(try read(claimed))
            var knownPhoto = claimed
            knownPhoto.removeValue(forKey: "referenceMatch")
            XCTAssertThrowsError(try read(knownPhoto))
            var exactReference = claimed
            exactReference.removeValue(forKey: "photoSha256")
            XCTAssertThrowsError(try read(exactReference))
        }
    }
}
