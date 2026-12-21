import Foundation

enum RegisteredGarment: String, CaseIterable, Sendable {
    case blouse = "Dantel detaylı bluz"
    case dress = "Tek omuz drapeli elbise"
    case jacket = "Dantel kollu ceket"
    case trousers = "Kloş pantolon"

    var length: Int {
        switch self {
        case .blouse: return 700
        case .dress: return 1100
        case .jacket: return 620
        case .trousers: return 1120
        }
    }

    var component: String? {
        switch self {
        case .blouse, .dress: return nil
        case .jacket: return "ceket"
        case .trousers: return "pantolon"
        }
    }
    init?(markerCode: String) {
        switch markerCode {
        case "bluz": self = .blouse
        case "elbise": self = .dress
        case "ceket": self = .jacket
        case "pantolon": self = .trousers
        default: return nil
        }
    }
}

/// A suit photo identifies a set of candidates. Its component belongs to this
/// photo only and is selected by the operator when more than one is available.
struct RegisteredGarmentChoice: Equatable, Sendable {
    private(set) var photoSHA256: String?
    private(set) var matches: [RegisteredGarment] = []
    private(set) var selected: RegisteredGarment?

    mutating func load(photoSHA256: String) {
        guard self.photoSHA256 != photoSHA256 else { return }
        self.photoSHA256 = photoSHA256
        matches = RegisteredMarkerCatalog.garments(forPhotoSHA256: photoSHA256)
        selected = matches.count == 1 ? matches.first : nil
    }

    mutating func select(_ garment: RegisteredGarment?) {
        guard let garment, matches.contains(garment) else {
            selected = nil
            return
        }
        selected = garment
    }
}

/// Template codes identify the source pieces; the page order depends on fabric width and sets.
private struct RegisteredMarkerStudy: Decodable {
    struct Piece: Decodable {
        let material: String
        let method: String
    }
    let photoSha256: String
    let pieces: [String: Piece]
}

private final class MarkerResourceAnchor: NSObject {}

enum RegisteredMarkerCatalog {
    private static let studies: [String: RegisteredMarkerStudy]? = {
        let bundle = Bundle(for: MarkerResourceAnchor.self)
        guard let url = bundle.url(forResource: "RegisteredMarkers", withExtension: "json"),
              let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode([String: RegisteredMarkerStudy].self, from: data)
    }()

    static func garments(forPhotoSHA256 digest: String) -> [RegisteredGarment] {
        guard let studies else { return [] }
        let matches = studies.compactMap { entry -> RegisteredGarment? in
            guard entry.value.photoSha256 == digest else { return nil }
            return RegisteredGarment(markerCode: entry.key)
        }
        return RegisteredGarment.allCases.filter { matches.contains($0) }
    }

    static func validate(_ job: PaperMarker) throws {
        guard let studies else { throw PaperMarker.Problem.format }
        let photo = job.photoSha256?.lowercased()
        let registered = job.sourceLength == "registered" || job.referenceMatch == "exact_sha256" ||
            studies.values.contains { $0.photoSha256 == photo }
        guard registered else { return }

        guard let study = studies[job.model], let garment = RegisteredGarment(markerCode: job.model),
              job.sourceLength == "registered", job.referenceMatch == "exact_sha256",
              photo == study.photoSha256, job.inputMode == "saved", job.size == 36,
              job.lengthMm == garment.length, job.component == garment.component,
              job.templates == study.pieces.count else { throw PaperMarker.Problem.inventory }

        // The reader already requires every template code to be unique and every copy slot present.
        for sheet in job.layouts {
            for piece in sheet.pieces {
                guard let expected = study.pieces[piece.code], expected.method == piece.method,
                      expected.material == sheet.material else { throw PaperMarker.Problem.inventory }
            }
        }
    }
}
