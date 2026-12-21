import XCTest

/// Windows marker.json -> home -> paper review. Only the document picker is replaced
/// by bytes from the test process. No photo, network request or companion file is needed.
final class MarkerReviewUITests: XCTestCase {
    private typealias JSON = [String: Any]

    // A small synthetic schema-1 job. The two material sheets differ in length,
    // template population and geometry, so changing just the title cannot pass.
    private func marker(openCut: Bool = false, approved: Bool = false, quality: JSON? = nil,
                        model: String = "Elbise", length: Int = 1080) throws -> Data {
        let hash = String(repeating: "a", count: 64)
        let outer = "Ana kumaş"
        let lining = "Astar"
        func piece(_ template: Int, _ name: String, _ copy: Int, _ left: Int) -> JSON {
            let right = left + 320
            let bottom = template == 3 ? 1100 : 1200
            var cut = [[left, 54], [right, 54], [right, bottom], [left, bottom], [left, 54]]
            if copy == 2 { cut.reverse() }
            if openCut && template == 3 && copy == 2 { cut.removeLast() }
            return [
                "code": "M0\(template)", "name": name, "set": 1, "copy": copy,
                "copyId": "00000000-0000-5000-8000-0000000000\(template)\(copy)",
                "sourceId": "00000000-0000-5000-8000-00000000000\(template)",
                "material": template == 3 ? lining : outer, "mirror": copy == 2,
                "method": template == 1 ? "tam" : "çift", "notches": 0,
                "cut": cut, "grain": [[left + 160, 300], [left + 160, 750]],
                "fold": [], "marks": []
            ]
        }
        func layout(_ material: String, _ length: Int, _ index: Int, _ pieces: [JSON]) -> JSON {
            let area = pieces.count * 320 * (length - 142 - 54)
            return [
                "material": material, "widthMm": 1500, "lengthMm": length, "fold": false,
                "pieces": pieces, "usedPercent": 100.0 * Double(area) / Double(1500 * length),
                "plt": "pastal-0\(index).plt", "plotUnitsPerMm": 40, "pltSha256": hash,
                "maxPltMm": 0.01, "maxPdfMm": 0.0001, "paths": pieces.count * 2
            ]
        }
        let layouts = [
            layout(outer, 1342, 1, [
                piece(1, "Ön", 1, 12), piece(2, "Arka", 1, 350), piece(2, "Arka", 2, 690)
            ]),
            layout(lining, 1242, 2, [piece(3, "Astar", 1, 12), piece(3, "Astar", 2, 350)])
        ]
        var job: JSON = [
            "schema": 1, "status": "paper_review", "model": model, "size": 36,
            "lengthMm": length, "widthMm": 1500, "templates": 3, "quantity": 5, "sets": 1,
            "productionApproved": approved, "physicalFit": false, "deviceSent": false,
            "photoSha256": hash, "pdfSha256": hash, "inputMode": "saved", "sourceLength": "örnek",
            "sources": ["kalip.json": hash, "kalip.dxf": hash, "kayit.json": hash, "fotograf.json": hash],
            "layouts": layouts
        ]
        if let quality = quality { job["quality"] = quality }
        return try JSONSerialization.data(withJSONObject: job, options: [.sortedKeys])
    }

    // Match the 13 Windows check identifiers. Include all four distinct outcomes
    // so a failed or unperformed check can never be described as a pass.
    private let auditRows: [(id: String, name: String, state: String, label: String)] = [
        ("design", "Fotoğraf ve tasarım ayrıntıları", "blocked", "Kanıt eksik"),
        ("body", "Onaylı vücut ölçüleri", "pass", "Geçti"),
        ("fabric-ease", "Kumaş ve bolluk", "pass", "Geçti"),
        ("closure", "Kapalı pens ve drape ölçüleri", "blocked", "Kanıt eksik"),
        ("seams-notches", "Karşılıklı dikiş ve çıtlar", "blocked", "Kanıt eksik"),
        ("fold", "Arka orta, pervaz ve kumaş katı", "pass", "Geçti"),
        ("allowance", "Kenar payı tekrarı", "failed", "Hata"),
        ("all-sizes", "Beden serisi", "not_run", "Yapılmadı"),
        ("inventory", "Pastal kopya adedi", "pass", "Geçti"),
        ("labels", "Parça içi yazılar", "pass", "Geçti"),
        ("export", "Dışa aktarılan kesim eğrileri", "pass", "Geçti"),
        ("plotter", "Plotter ölçeği ve profili", "blocked", "Kanıt eksik"),
        ("fit", "Fiziksel prova", "not_run", "Yapılmadı")
    ]

    private func audit(duplicate: Bool = false) -> JSON {
        var checks: [JSON] = auditRows.map { row in
            ["id": row.id, "name": row.name, "status": row.state,
             "message": "Açıklama \(row.id)", "evidence": ["size": 36]]
        }
        if duplicate { checks[12]["id"] = "all-sizes" }
        return ["schema": 1, "productionApproved": false, "checks": checks,
                "counts": ["pass": 6, "blocked": 4, "failed": 1, "not_run": 2]]
    }

    private func launch(_ data: Data, next: Data? = nil) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages", "(en)", "-AppleLocale", "en_US",
                                "--ui-test-reset-draft", "--ui-test-marker"]
        app.launchEnvironment["TCAD_UI_TEST_MARKER"] = data.base64EncodedString()
        if let next = next {
            app.launchEnvironment["TCAD_UI_TEST_MARKER_NEXT"] = next.base64EncodedString()
        }
        app.launch()
        tap("Pastal", in: app)
        return app
    }

    private func tap(_ label: String, in app: XCUIApplication) {
        let button = app.buttons[label]
        XCTAssertTrue(button.waitForExistence(timeout: 15), label)
        for _ in 0..<4 {
            if button.isHittable { break }
            app.swipeUp()
        }
        XCTAssertTrue(button.isHittable, label)
        button.tap()
    }

    private func expectLabel(_ element: XCUIElement, contains values: [String]) {
        let condition = NSCompoundPredicate(andPredicateWithSubpredicates:
            values.map { NSPredicate(format: "label CONTAINS[c] %@", $0) })
        XCTAssertTrue(element.waitForExistence(timeout: 10))
        let ready = XCTNSPredicateExpectation(predicate: condition, object: element)
        XCTAssertEqual(XCTWaiter.wait(for: [ready], timeout: 5), .completed,
                       "Expected \(values), got \(element.label)")
    }

    private func record(_ app: XCUIApplication, _ name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name
        screenshot.lifetime = .keepAlways
        add(screenshot)
    }

    private func expectRejected(_ app: XCUIApplication) {
        let message = app.staticTexts["marker-error"]
        XCTAssertTrue(message.waitForExistence(timeout: 10))
        XCTAssertFalse(message.label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        for id in ["marker-summary", "marker-preview", "marker-share", "marker-quality-missing"] {
            let removed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"),
                                                     object: app.descendants(matching: .any)[id])
            XCTAssertEqual(XCTWaiter.wait(for: [removed], timeout: 5), .completed, "Stale \(id)")
        }
        XCTAssertFalse(app.buttons["Denetimler"].exists)
    }

    func testEditedCADShowsOrderLengthAndAttachedChecks() throws {
        var job = try XCTUnwrap(JSONSerialization.jsonObject(with: marker(model: "olcupantolon")) as? JSON)
        for key in ["sources", "sourceLength", "photoSha256", "pdfSha256"] { job.removeValue(forKey: key) }
        let stamp = String(repeating: "a", count: 64)
        job.merge(["kind": "edited-marker", "inputMode": "edited-cad", "status": "edited_paper_review",
                   "lengthSource": "source_order_target", "sourceMarkerSha256": String(repeating: "b", count: 64),
                   "editedCadSha256": stamp, "files": ["saved.tcad": stamp]]) { _, new in new }
        var sheets = try XCTUnwrap(job["layouts"] as? [JSON])
        for i in sheets.indices {
            var pieces = try XCTUnwrap(sheets[i]["pieces"] as? [JSON])
            for j in pieces.indices {
                // M03 is the full waistband, M01 and M02 each have a mirrored pair.
                let code = pieces[j]["code"] as? String
                if code == "M01" { pieces[j]["code"] = "M03" }
                if code == "M03" { pieces[j]["code"] = "M01" }
            }
            sheets[i]["pieces"] = pieces
        }
        job["layouts"] = sheets
        let checked = ["inventory", "labels", "export"]
        let rows: [JSON] = auditRows.map { ["id": $0.id, "name": $0.name, "message": "CAD kontrolü",
                                            "status": checked.contains($0.id) ? "pass" : "blocked"] }
        job["quality"] = ["schema": 1, "productionApproved": false, "checks": rows,
                          "counts": ["pass": 3, "blocked": 10, "not_run": 0, "failed": 0]] as JSON
        let app = launch(try JSONSerialization.data(withJSONObject: job))
        expectLabel(app.staticTexts["marker-summary"], contains: ["Düzenlenmiş CAD", "EUR 36", "Sipariş boyu hedefi", "1080 mm"])
        expectLabel(app.staticTexts["marker-notice"], contains: ["Fiziksel prova", "üretim onayı yok"])
        tap("Denetimler", in: app)
        XCTAssertTrue(app.descendants(matching: .any)["marker-check-body"].waitForExistence(timeout: 5))
    }

    func testReviewBothMaterialsThenRejectOpenCutWithoutShowingOldMarker() throws {
        let app = launch(try marker(), next: try marker(openCut: true))
        expectLabel(app.staticTexts["marker-summary"], contains: [
            "Elbise", "EUR 36", "1080 mm", "1500 mm", "3 şablon", "5 parça", "1 takım"
        ])
        expectLabel(app.staticTexts["marker-notice"], contains: ["üretim onayı yok"])
        expectLabel(app.staticTexts["marker-quality-missing"], contains: ["Kontrol belgesi yok"])
        XCTAssertFalse(app.buttons["Denetimler"].exists)
        let share = app.buttons["marker-share"]
        XCTAssertTrue(share.waitForExistence(timeout: 5))
        XCTAssertTrue(share.isEnabled)
        let preview = app.descendants(matching: .any)["marker-preview"]
        expectLabel(preview, contains: ["Ana kumaş", "3 parça", "1342 mm"])
        record(app, "Ana kumaş")
        tap("Astar", in: app)
        expectLabel(preview, contains: ["Astar", "2 parça", "1242 mm"])
        record(app, "Astar")
        tap("Ana kumaş", in: app)
        expectLabel(preview, contains: ["Ana kumaş", "3 parça", "1342 mm"])
        tap("Pastal değiştir", in: app)
        expectRejected(app)
        record(app, "Açık kesim çizgisi")
    }

    func testQualityPanelShowsAllOutcomesAndInvalidReplacementClearsTheReport() throws {
        let app = launch(try marker(quality: audit()), next: try marker(quality: audit(duplicate: true)))
        let preview = app.descendants(matching: .any)["marker-preview"]
        expectLabel(preview, contains: ["Ana kumaş"])
        XCTAssertFalse(app.staticTexts["marker-quality-missing"].exists)
        tap("Astar", in: app)
        expectLabel(preview, contains: ["Astar", "2 parça", "1242 mm"])
        tap("Denetimler", in: app)
        let dismiss = app.buttons["Denetimleri kapat"]
        XCTAssertTrue(dismiss.waitForExistence(timeout: 10))
        record(app, "Denetimler")
        for row in auditRows {
            let item = app.descendants(matching: .any)["marker-check-\(row.id)"]
            for _ in 0..<6 {
                if item.exists { break }
                app.swipeUp()
            }
            expectLabel(item, contains: [row.name, row.label, "Açıklama \(row.id)"])
        }
        dismiss.tap()
        expectLabel(preview, contains: ["Astar", "2 parça", "1242 mm"])
        XCTAssertTrue(app.buttons["marker-share"].isEnabled)
        tap("Pastal değiştir", in: app)
        expectRejected(app)
    }

    func testMalformedFirstFileCannotBecomeAReview() {
        expectRejected(launch(Data("{".utf8)))
    }

    func testRegisteredTrouserSummaryAndFitToScreenScaleWarning() throws {
        let app = launch(try marker(model: "pantolon", length: 1120))
        expectLabel(app.staticTexts["marker-summary"], contains: ["Kloş pantolon · EUR 36", "1120 mm"])
        let preview = app.descendants(matching: .any)["marker-preview"]
        expectLabel(preview, contains: ["Ana kumaş", "1342 mm", "1:1 değildir"])
        XCTAssertTrue(app.buttons["marker-share"].isEnabled)
    }

    func testPaperReviewCannotClaimProductionApproval() throws {
        expectRejected(launch(try marker(approved: true)))
    }
}
