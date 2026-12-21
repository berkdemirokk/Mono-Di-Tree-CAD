import CoreGraphics
import CryptoKit
import ImageIO
import UniformTypeIdentifiers
import XCTest
@testable import TekstilCADViewer

final class PhotoRequestTests: XCTestCase {
    private typealias JSON = [String: Any]

    // Make a landscape sensor image with a 90-degree display orientation and
    // private metadata. No camera roll or real location is involved.
    private func photograph() throws -> Data {
        let canvas = try XCTUnwrap(CGContext(data: nil, width: 160, height: 96, bitsPerComponent: 8,
                                            bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue))
        canvas.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
        canvas.fill(CGRect(x: 0, y: 0, width: 160, height: 96))
        canvas.setFillColor(red: 0.2, green: 0.1, blue: 0.3, alpha: 1)
        canvas.fill(CGRect(x: 8, y: 24, width: 128, height: 50))
        let image = try XCTUnwrap(canvas.makeImage())
        let bytes = try XCTUnwrap(CFDataCreateMutable(nil, 0))
        let writer = try XCTUnwrap(CGImageDestinationCreateWithData(bytes, UTType.jpeg.identifier as CFString, 1, nil))
        let metadata: [String: Any] = [
            kCGImagePropertyOrientation as String: 6,
            kCGImagePropertyTIFFDictionary as String: [kCGImagePropertyTIFFArtist as String: "PrivateTestArtist"],
            kCGImagePropertyExifDictionary as String: [
                kCGImagePropertyExifDateTimeOriginal as String: "2000:01:02 03:04:05"
            ],
            kCGImagePropertyGPSDictionary as String: [
                kCGImagePropertyGPSLatitude as String: 1.25,
                kCGImagePropertyGPSLatitudeRef as String: "N",
                kCGImagePropertyGPSLongitude as String: 2.5,
                kCGImagePropertyGPSLongitudeRef as String: "E"
            ]
        ]
        CGImageDestinationAddImage(writer, image, metadata as CFDictionary)
        XCTAssertTrue(CGImageDestinationFinalize(writer))
        let data = Data(bytes: try XCTUnwrap(CFDataGetBytePtr(bytes)), count: CFDataGetLength(bytes))
        let properties = try imageProperties(data)
        XCTAssertEqual(properties[kCGImagePropertyOrientation as String] as? Int, 6)
        XCTAssertNotNil(properties[kCGImagePropertyGPSDictionary as String])
        XCTAssertNotNil(properties[kCGImagePropertyExifDictionary as String])
        XCTAssertNotNil(data.range(of: Data("PrivateTestArtist".utf8)))
        return data
    }

    private func imageProperties(_ data: Data) throws -> JSON {
        let source = try XCTUnwrap(CGImageSourceCreateWithData(data as CFData, nil))
        XCTAssertEqual(CGImageSourceGetCount(source), 1)
        XCTAssertEqual(CGImageSourceGetType(source) as String?, UTType.jpeg.identifier)
        XCTAssertNotNil(CGImageSourceCreateImageAtIndex(source, 0, nil))
        return try XCTUnwrap(CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? JSON)
    }

    func testOnePortableRequestCarriesTheRotatedJPEGWithoutSourceMetadata() throws {
        let original = try photograph()
        let bytes = try PhotoRequest.make(imageData: original, sizes: [36, 38], lengthMm: 1080,
                                          widthMm: 1500, sets: 1)
        XCTAssertNotNil(String(data: bytes, encoding: .utf8))
        let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: bytes) as? JSON)
        XCTAssertEqual(Set(object.keys), ["schema", "kind", "sizes", "lengthMm", "widthMm", "sets", "photo"])
        XCTAssertEqual(object["schema"] as? Int, 1)
        XCTAssertEqual(object["kind"] as? String, "photo_request")
        XCTAssertEqual(object["sizes"] as? [Int], [36, 38])
        XCTAssertEqual(object["lengthMm"] as? Int, 1080)
        XCTAssertEqual(object["widthMm"] as? Int, 1500)
        XCTAssertEqual(object["sets"] as? Int, 1)
        let photo = try XCTUnwrap(object["photo"] as? JSON)
        XCTAssertEqual(Set(photo.keys), ["mediaType", "sha256", "base64"])
        XCTAssertEqual(photo["mediaType"] as? String, "image/jpeg")
        let base64 = try XCTUnwrap(photo["base64"] as? String)
        let jpeg = try XCTUnwrap(Data(base64Encoded: base64))
        XCTAssertNotEqual(jpeg, original)
        XCTAssertEqual(photo["sha256"] as? String, SHA256.hash(data: jpeg).map { String(format: "%02x", $0) }.joined())
        let properties = try imageProperties(jpeg)
        XCTAssertEqual(properties[kCGImagePropertyPixelWidth as String] as? Int, 96)
        XCTAssertEqual(properties[kCGImagePropertyPixelHeight as String] as? Int, 160)
        XCTAssertNil(properties[kCGImagePropertyGPSDictionary as String])
        XCTAssertNil(properties[kCGImagePropertyExifDictionary as String])
        XCTAssertNil(properties[kCGImagePropertyTIFFDictionary as String])
        XCTAssertNil(jpeg.range(of: Data("Exif\0\0".utf8)))
        XCTAssertNil(jpeg.range(of: Data("PrivateTestArtist".utf8)))
    }

    // Independent Windows contract from RegisteredPhotoRequest.ExpectedLength.
    // No private pictures or file paths are bundled with this test target.
    private let blouse = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a"
    private let dress = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5"
    private let suit = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"

    private struct CatalogItem: Decodable {
        let photoSha256: String
    }

    func testRegisteredRequestSharesOnlyOriginalDigestAndSelectedMeasurements() throws {
        let url = try XCTUnwrap(Bundle.main.url(forResource: "RegisteredMarkers", withExtension: "json"))
        let catalog = try JSONDecoder().decode([String: CatalogItem].self, from: Data(contentsOf: url))
        let cases: [(String, String, String?, Int, Int, Int)] = [
            ("bluz", blouse, nil, 700, 1500, 1),
            ("elbise", dress, nil, 1100, 1500, 2),
            ("ceket", suit, "ceket", 620, 300, 1),
            ("pantolon", suit, "pantolon", 1120, 3200, 10)
        ]
        for (code, digest, component, length, width, sets) in cases {
            XCTAssertEqual(catalog[code]?.photoSha256, digest, code)
            let model = try XCTUnwrap(RegisteredGarment(markerCode: code))
            XCTAssertEqual(model.length, length)
            XCTAssertEqual(model.component, component)
            let bytes = try PhotoRequest.makeRegistered(sourceSha256: digest, sizes: [36], lengthMm: length,
                                                        widthMm: width, sets: sets, component: component)
            let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: bytes) as? JSON)
            var keys: Set<String> = ["schema", "kind", "sizes", "lengthMm", "widthMm", "sets", "sourceSha256"]
            if component != nil { keys.insert("component") }
            XCTAssertEqual(Set(object.keys), keys)
            XCTAssertEqual(object["schema"] as? Int, 1)
            XCTAssertEqual(object["kind"] as? String, "registered_photo_request")
            XCTAssertEqual(object["sizes"] as? [Int], [36])
            XCTAssertEqual(object["lengthMm"] as? Int, length)
            XCTAssertEqual(object["widthMm"] as? Int, width)
            XCTAssertEqual(object["sets"] as? Int, sets)
            XCTAssertEqual(object["component"] as? String, component)
            XCTAssertEqual(object["sourceSha256"] as? String, digest)
        }
    }

    func testRegisteredRequestRejectsCrossedPhotoLengthAndComponent() throws {
        let cases: [(String, Int, String?)] = [
            (blouse, 1100, nil), (dress, 700, nil),
            (blouse, 620, "ceket"), (dress, 1120, "pantolon"),
            (suit, 700, nil), (suit, 1100, nil),
            (suit, 620, nil), (suit, 1120, nil),
            (suit, 620, "pantolon"), (suit, 1120, "ceket"),
            (dress, 1100, "ceket"), (blouse, 700, "pantolon"),
            (String(repeating: "0", count: 64), 1100, nil),
            (String(dress.dropLast()), 1100, nil), (dress.uppercased(), 1100, nil)
        ]
        for (digest, length, component) in cases {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(sourceSha256: digest, sizes: [36],
                                                                 lengthMm: length, widthMm: 1500,
                                                                 sets: 1, component: component),
                                 "Unexpected match for \(digest.prefix(8)) at \(length) mm")
        }
    }

    func testUnregisteredJPEGMayOnlyTravelAsAnOrdinaryRequest() throws {
        let image = try photograph()
        let cases: [(Int, String?)] = [(700, nil), (1100, nil), (620, "ceket"), (1120, "pantolon")]
        for (length, component) in cases {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(imageData: image, sizes: [36], lengthMm: length,
                                                                 widthMm: 1500, sets: 1, component: component))
            // Every one of these lengths is also valid for an ordinary skirt or trouser request.
            let ordinary = try PhotoRequest.make(imageData: image, sizes: [36], lengthMm: length,
                                                 widthMm: 1500, sets: 1)
            let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: ordinary) as? JSON)
            XCTAssertEqual(object["kind"] as? String, "photo_request")
            XCTAssertNil(object["sourceSha256"])
            XCTAssertNil(object["component"])
            XCTAssertNotNil((object["photo"] as? JSON)?["base64"])
        }
    }

    func testRegisteredDigestChangesWhenOnlyOriginalMetadataChanges() throws {
        let original = try photograph()
        var edited = original
        let artist = try XCTUnwrap(edited.range(of: Data("PrivateTestArtist".utf8)))
        edited.replaceSubrange(artist, with: Data("ChangedTestArtist".utf8))
        _ = try imageProperties(edited)
        let before = try PhotoRequest.originalDigest(imageData: original)
        let after = try PhotoRequest.originalDigest(imageData: edited)
        XCTAssertEqual(before, SHA256.hash(data: original).map { String(format: "%02x", $0) }.joined())
        XCTAssertEqual(after, SHA256.hash(data: edited).map { String(format: "%02x", $0) }.joined())
        XCTAssertNotEqual(before, after)
        XCTAssertThrowsError(try PhotoRequest.makeRegistered(imageData: edited, sizes: [36], lengthMm: 700,
                                                             widthMm: 1500, sets: 1))
    }

    func testRegisteredRequestsRejectInvalidImageSizeMeasurementsAndComponent() throws {
        let image = try photograph()
        for badImage in [Data(), Data("invalid".utf8), Data(image.prefix(24))] {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(imageData: badImage, sizes: [36], lengthMm: 700,
                                                                 widthMm: 1500, sets: 1))
        }
        for sizes in [[], [34], [38], [36, 36], [36, 38], [38, 36]] {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(sourceSha256: blouse, sizes: sizes, lengthMm: 700,
                                                                 widthMm: 1500, sets: 1), "Invalid sizes \(sizes)")
        }
        for (length, width, sets) in [(559, 1500, 1), (910, 1500, 1), (1191, 1500, 1),
                                      (700, 299, 1), (700, 3201, 1), (700, 1500, 0), (700, 1500, 11)] {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(sourceSha256: blouse, sizes: [36], lengthMm: length,
                                                                 widthMm: width, sets: sets))
        }
        for component in ["", "takim", "bluz", "elbise", "ceket ", "CEKET", "../ceket"] {
            XCTAssertThrowsError(try PhotoRequest.makeRegistered(sourceSha256: suit, sizes: [36], lengthMm: 620,
                                                                 widthMm: 1500, sets: 1, component: component))
        }
    }

    func testSingleSkirtSizeAndMeasurementLimits() throws {
        let image = try photograph()
        let bytes = try PhotoRequest.make(imageData: image, sizes: [36], lengthMm: 650,
                                          widthMm: 1400, sets: 2)
        let object = try XCTUnwrap(try JSONSerialization.jsonObject(with: bytes) as? JSON)
        XCTAssertEqual(object["sizes"] as? [Int], [36])
        XCTAssertEqual(object["lengthMm"] as? Int, 650)
        XCTAssertEqual(object["widthMm"] as? Int, 1400)
        XCTAssertEqual(object["sets"] as? Int, 2)
        for sizes in [[], [30], [36, 36], [36, 37], [64]] {
            XCTAssertThrowsError(try PhotoRequest.make(imageData: image, sizes: sizes, lengthMm: 650,
                                                       widthMm: 1400, sets: 1), "Invalid sizes \(sizes)")
        }
        for (length, width, sets) in [(559, 1500, 1), (910, 1500, 1), (1191, 1500, 1),
                                      (650, 299, 1), (650, 3201, 1), (650, 1500, 0), (650, 1500, 11)] {
            XCTAssertThrowsError(try PhotoRequest.make(imageData: image, sizes: [36], lengthMm: length,
                                                       widthMm: width, sets: sets))
        }
        XCTAssertThrowsError(try PhotoRequest.make(imageData: Data("invalid".utf8), sizes: [36],
                                                   lengthMm: 650, widthMm: 1500, sets: 1))
    }
}
