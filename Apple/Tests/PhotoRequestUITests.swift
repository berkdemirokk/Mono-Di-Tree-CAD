import UIKit
import XCTest

/// The simulated document picker supplies only the selected bytes. All fields,
/// validation, conversion and share readiness go through the actual home screen.
final class PhotoRequestUITests: XCTestCase {
    private func launch(image: Data) -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages", "(en)", "-AppleLocale", "en_US",
                                "--ui-test-reset-draft", "--ui-test-photo-request"]
        app.launchEnvironment["TCAD_UI_TEST_PHOTO_REQUEST_IMAGE"] = image.base64EncodedString()
        app.launch()
        tap("Fotoğraf isteği", in: app)
        tap("Fotoğraf seç", in: app)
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

    private func enter(_ text: String, field id: String, in app: XCUIApplication) {
        let field = app.textFields[id]
        XCTAssertTrue(field.waitForExistence(timeout: 5), id)
        if !field.isHittable {
            if field.frame.midY < app.frame.midY { app.swipeDown() } else { app.swipeUp() }
        }
        XCTAssertTrue(field.isHittable, id)
        field.tap()
        let original = field.value as? String ?? ""
        field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: original.count + 2) + text)
        XCTAssertEqual(field.value as? String, text, id)
    }

    func testPhotoAndTwoSizesAreSharedOnlyAfterPreparingTheCurrentInputs() {
        // An in-memory PNG exercises the conversion path, without a private photo or camera.
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        let renderer = UIGraphicsImageRenderer(size: CGSize(width: 96, height: 160), format: format)
        let image = renderer.pngData { context in
            UIColor.white.setFill()
            context.fill(CGRect(x: 0, y: 0, width: 96, height: 160))
            UIColor.darkGray.setFill()
            context.fill(CGRect(x: 16, y: 12, width: 64, height: 136))
        }
        let app = launch(image: image)
        let share = app.buttons["request-share"]
        XCTAssertFalse(share.exists)
        enter("36,38", field: "request-sizes", in: app)
        enter("1080", field: "request-length", in: app)
        enter("1500", field: "request-width", in: app)
        enter("1", field: "request-sets", in: app)
        XCTAssertFalse(share.exists)
        tap("İsteği hazırla", in: app)
        let summary = app.staticTexts["request-summary"]
        XCTAssertTrue(summary.waitForExistence(timeout: 10))
        for value in ["36", "38", "1080 mm", "1500 mm", "1 takım"] {
            XCTAssertTrue(summary.label.contains(value), summary.label)
        }
        XCTAssertTrue(share.waitForExistence(timeout: 5))
        XCTAssertTrue(share.isEnabled)
        let capture = XCTAttachment(screenshot: app.screenshot())
        capture.name = "Windows için fotoğraf isteği"
        capture.lifetime = .keepAlways
        add(capture)
        // Do not tap ShareLink or select a destination in an automated test.
        enter("0", field: "request-sets", in: app)
        for element in [share, summary] {
            let gone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: element)
            XCTAssertEqual(XCTWaiter.wait(for: [gone], timeout: 5), .completed)
        }
    }

    func testInvalidImageLeavesNoShareableRequest() {
        let app = launch(image: Data("not a photograph".utf8))
        let error = app.staticTexts["request-error"]
        XCTAssertTrue(error.waitForExistence(timeout: 10))
        XCTAssertFalse(error.label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        XCTAssertFalse(app.buttons["request-share"].exists)
        XCTAssertFalse(app.staticTexts["request-summary"].exists)
    }
}
