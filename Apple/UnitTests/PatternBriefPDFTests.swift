import CoreGraphics
import XCTest
@testable import TekstilCADViewer

final class PatternBriefPDFTests: XCTestCase {
    private func rectangle(width: Double, height: Double) -> DraftProject {
        let piece = DraftPiece(name: "Gövde", closed: true, points: [
            DraftPoint(x: -50, y: -20), DraftPoint(x: width - 50, y: -20),
            DraftPoint(x: width - 50, y: height - 20), DraftPoint(x: -50, y: height - 20)
        ])
        return DraftProject(name: "Ölçek", pieces: [piece])
    }

    func testActualPDFUsesA4PaperAndTilesInsteadOfShrinking() throws {
        let url = try PatternBriefPDF.export(rectangle(width: 380, height: 300))
        defer { try? FileManager.default.removeItem(at: url) }
        let pdf = try XCTUnwrap(CGPDFDocument(url as CFURL))
        XCTAssertEqual(pdf.numberOfPages, 6)
        let page = try XCTUnwrap(pdf.page(at: 1))
        let box = page.getBoxRect(.mediaBox)
        XCTAssertEqual(box.width * 25.4 / 72, 210, accuracy: 0.01)
        XCTAssertEqual(box.height * 25.4 / 72, 297, accuracy: 0.01)
    }

    func testEmptyAndOversizedPatternsAreRefused() {
        XCTAssertThrowsError(try PatternBriefPDF.export(.blank))
        XCTAssertThrowsError(try PatternBriefPDF.export(rectangle(width: 1e12, height: 800)))
    }

    func testSharedAsymmetricPatternPrintsUprightAtFullScaleWith50mmRuler() throws {
        let fixture = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "mobile-asymmetric", withExtension: "tcad"))
        let bytes = try Data(contentsOf: fixture)
        let root = try JSONSerialization.jsonObject(with: bytes)
        let project = try XCTUnwrap(CADSketchImport.loadEditableCopy(from: bytes, jsonRoot: root))
        let url = try PatternBriefPDF.export(project)
        defer { try? FileManager.default.removeItem(at: url) }
        let pdf = try XCTUnwrap(CGPDFDocument(url as CFURL))
        XCTAssertEqual(pdf.numberOfPages, 1)
        let page = try XCTUnwrap(pdf.page(at: 1))
        let box = page.getBoxRect(.mediaBox)
        XCTAssertEqual(box.width * 25.4 / 72, 210, accuracy: 0.01)
        XCTAssertEqual(box.height * 25.4 / 72, 297, accuracy: 0.01)

        func expect(_ actual: [Double], _ expected: [Double], line: UInt = #line) {
            XCTAssertEqual(actual.count, expected.count, "Unexpected ink marks: \(actual)", line: line)
            for (position, reference) in zip(actual, expected) {
                XCTAssertEqual(position, reference, accuracy: 0.25, line: line)
            }
        }
        // Positions on the paper, in mm from the top-left. The short upper edge is
        // 35 mm wide; the full lower section is 140 mm wide and the left edge is 80 mm tall.
        expect(try inkPositions(page, at: 27, horizontal: true, in: 11...154), [12, 47])
        expect(try inkPositions(page, at: 57, horizontal: true, in: 11...154), [12, 152])
        expect(try inkPositions(page, at: 22, horizontal: false, in: 16...99), [17, 97])
        expect(try inkPositions(page, at: 92, horizontal: false, in: 16...99), [37, 97])
        // Sample across the two calibration ticks above their baseline, away from its caption.
        expect(try inkPositions(page, at: 286.25, horizontal: true, in: 8...61), [10, 60])
    }

    /// Rasterize a one-pixel strip of the actual PDF. Its x axis follows the chosen scan
    /// direction, so its byte indices always increase rightwards or down the page.
    private func inkPositions(_ page: CGPDFPage, at mm: CGFloat, horizontal: Bool,
                              in band: ClosedRange<Double>) throws -> [Double] {
        let pixelsPerMM: CGFloat = 8
        let pixelsPerPoint = pixelsPerMM * 25.4 / 72
        let pageBox = page.getBoxRect(.mediaBox)
        let width = Int(((horizontal ? pageBox.width : pageBox.height) * pixelsPerPoint).rounded())
        let transform = horizontal
            ? CGAffineTransform(a: pixelsPerPoint, b: 0, c: 0, d: pixelsPerPoint,
                                tx: 0, ty: 0.5 - pageBox.height * pixelsPerPoint + mm * pixelsPerMM)
            : CGAffineTransform(a: 0, b: pixelsPerPoint, c: -pixelsPerPoint, d: 0,
                                tx: pageBox.height * pixelsPerPoint, ty: 0.5 - mm * pixelsPerMM)
        var samples = [UInt8](repeating: 255, count: width)
        try samples.withUnsafeMutableBytes { (buffer: UnsafeMutableRawBufferPointer) in
            let context = try XCTUnwrap(CGContext(data: buffer.baseAddress, width: width, height: 1,
                bitsPerComponent: 8, bytesPerRow: width, space: CGColorSpaceCreateDeviceGray(),
                bitmapInfo: CGImageAlphaInfo.none.rawValue))
            context.concatenate(transform)
            context.drawPDFPage(page)
            context.flush()
        }
        var centers: [Double] = []
        var start: Int?
        for index in 0...samples.count {
            let mmPosition = (Double(index) + 0.5) / Double(pixelsPerMM)
            if index < samples.count && samples[index] < 160 && band.contains(mmPosition) {
                if start == nil { start = index }
            } else if let first = start {
                centers.append(Double(first + index) / (2 * Double(pixelsPerMM)))
                start = nil
            }
        }
        return centers
    }
}
