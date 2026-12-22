import Foundation

/// A read-only snapshot of the Windows photo-marker job. Coordinates are already
/// placed on paper, in mm from its top left. Never re-nest, reflect or open
/// other files (in particular the PLT paths) named by the document.
struct PaperMarker: Decodable, Sendable {
    struct Point: Decodable, Equatable, Sendable {
        let x, y: Double

        init(from decoder: Decoder) throws {
            var values = try decoder.unkeyedContainer()
            x = try values.decode(Double.self)
            y = try values.decode(Double.self)
            guard values.isAtEnd, x.isFinite, y.isFinite else { throw Problem.geometry }
        }
    }

    struct Mark: Decodable, Sendable {
        enum PaperStroke: Equatable, Sendable {
            case lettering, guide
        }

        let role: String
        let text: String?
        let path: [Point]
        let plot: Bool?
        let copyScope: String?

        // Match paper_output._marks. An ambiguous left-only mark must never
        // appear on both mirrored pieces as if both should receive it.
        var appearsOnPaper: Bool {
            plot != false && copyScope == nil && role != "left-copy-zip-stop"
        }

        var paperStroke: PaperStroke {
            // The exporter places each glyph stroke on its own paper path.
            guard appearsOnPaper, path.count >= 2, let text, !text.isEmpty, role == text else {
                return .guide
            }
            return .lettering
        }
    }

    struct Piece: Decodable, Sendable {
        let code, name, method, material: String
        let face, cutLabel, wearerSide, pairedUpperBack: String?
        let copyId, sourceId: UUID
        let set, copy, notches: Int
        let mirror: Bool
        let cut, grain, fold: [Point]
        let marks: [Mark]

        var accessibilityMarkText: String {
            var seen = Set<String>()
            var labels = [String]()
            for mark in marks where mark.paperStroke == .lettering {
                if let text = mark.text, seen.insert(text).inserted {
                    labels.append(text)
                }
            }
            return labels.joined(separator: ", ")
        }

        var copiesPerSet: Int {
            switch method {
            case "tam", "kat": return 1
            case "çift", "2": return 2
            case "4": return 4
            default: return 0
            }
        }
    }

    struct Sheet: Decodable, Sendable {
        let material: String
        let face: String?
        let widthMm, lengthMm: Int
        let fold: Bool
        let pieces: [Piece]
    }

    /// These are the Windows results attached to the inspected bytes. Opening
    /// a file on the phone does not run the checks or approve production.
    struct Quality: Decodable, Sendable {
        enum Status: String, Decodable, CaseIterable, Sendable {
            case passed = "pass"
            case blocked
            case failed
            case notRun = "not_run"
        }

        struct Check: Identifiable, Decodable, Sendable {
            struct Evidence: Decodable, Sendable {
                let label: String?

                private enum CodingKeys: String, CodingKey { case label }

                init(from decoder: Decoder) {
                    let fields = try? decoder.container(keyedBy: CodingKeys.self)
                    label = try? fields?.decode(String.self, forKey: .label)
                }
            }

            let id, name, message: String
            let status: Status
            let evidence: Evidence?
        }

        private static let orderedIDs = [
            "design", "body", "fabric-ease", "closure", "seams-notches", "fold",
            "allowance", "all-sizes", "inventory", "labels", "export", "plotter", "fit"
        ]

        let schema: Int
        let productionApproved: Bool
        let checks: [Check]
        private let counts: [String: Int]

        func count(_ status: Status) -> Int {
            checks.filter { $0.status == status }.count
        }

        fileprivate func validate(textIsValid: (String) -> Bool) throws {
            guard schema == 1, !productionApproved,
                  checks.map(\.id) == Self.orderedIDs,
                  !checks.contains(where: { ($0.id == "fit" || $0.id == "plotter") && $0.status == .passed }),
                  checks.allSatisfy({ textIsValid($0.name) && textIsValid($0.message) }),
                  counts.count == Status.allCases.count,
                  Status.allCases.allSatisfy({ counts[$0.rawValue] == count($0) }) else {
                throw Problem.quality
            }
        }
    }

    let schema, size, lengthMm, widthMm, sets, templates, quantity: Int
    let model, status, inputMode: String
    let sourceLength, referenceMatch, photoSha256, component: String?
    let kind, lengthSource, editedCadSha256, sourceMarkerSha256: String?
    private struct OutputFiles: Decodable {
        enum CodingKeys: String, CodingKey { case saved = "saved.tcad" }
        let saved: String?
        init(from decoder: Decoder) {
            let fields = try? decoder.container(keyedBy: CodingKeys.self)
            saved = try? fields?.decode(String.self, forKey: .saved)
        }
    }
    private let files: OutputFiles?
    let productionApproved, physicalFit, deviceSent: Bool
    let physicalFaceVerified: Bool?
    let layouts: [Sheet]
    let quality: Quality?

    var isEdited: Bool { kind == "edited-marker" }
    var filename: String { isEdited ? "edited-marker.json" : "marker.json" }

    var displayName: String {
        let label = quality?.checks.first {
            $0.id == "design" && ($0.status == .passed || $0.status == .blocked)
        }?.evidence?.label
        switch model {
        case "duzetek":
            if let label, ["Evaze etek", "Düz etek"].contains(label) { return label }
            return "Etek"
        case "olcupantolon":
            if let label, ["Düz paça", "Açılan paça", "Daralan paça"].contains(label) {
                return "Ölçülü pantolon · \(label)"
            }
            return "Ölçülü pantolon"
        case "etek": return "Kloş etek"
        default: return RegisteredGarment(markerCode: model)?.rawValue ?? model
        }
    }

    enum Problem: String, Error {
        case file = "Dosya okunamadı. Dosyalar’dan erişebildiğiniz bir marker.json veya edited-marker.json dosyası seçin."
        case large = "Pastal bu cihazda görüntülenemeyecek kadar büyük. Daha az takımla yeniden oluşturun."
        case format = "Pastal bilgileri eksik veya biçimi desteklenmiyor. Windows’ta oluşturulan marker.json veya edited-marker.json dosyasını seçin."
        case status = "Yalnızca prova, üretim onayı ve makineye gönderim kaydı olmayan kâğıt incelemeleri açılabilir."
        case quality = "Denetim kaydının sürümü, onay durumu, kontrol sırası veya sonuç sayıları geçersiz."
        case inventory = "Paftalardaki şablonlar, takımlar veya kesim adetleri dosya özetiyle uyuşmuyor."
        case geometry = "Paftada açık bir kesim çizgisi, geçersiz işaret veya kâğıt sınırını aşan bir nokta var."
    }

    /// The exact validated bytes travel with the preview. The picked URL may
    /// be replaced, revoked or deleted as soon as the read finishes.
    struct Snapshot: Sendable {
        let document: PaperMarker
        let bytes: Data

        fileprivate init(document: PaperMarker, bytes: Data) {
            self.document = document
            self.bytes = bytes
        }
    }

    static func read(_ url: URL) throws -> Snapshot {
        guard url.pathExtension.lowercased() == "json" else { throw Problem.format }
        let access = url.startAccessingSecurityScopedResource()
        defer { if access { url.stopAccessingSecurityScopedResource() } }
        let limit = 16 * 1024 * 1024
        let info = try url.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey])
        guard info.isRegularFile == true else { throw Problem.file }
        guard (info.fileSize ?? 0) <= limit else { throw Problem.large }
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        var bytes = Data()
        while let chunk = try file.read(upToCount: min(256 * 1024, limit + 1 - bytes.count)), !chunk.isEmpty {
            guard chunk.count <= limit - bytes.count else { throw Problem.large }
            bytes.append(chunk)
        }
        let document: Self
        do { document = try JSONDecoder().decode(Self.self, from: bytes) }
        catch let reason as Problem { throw reason }
        catch { throw Problem.format }
        try document.validate()
        return Snapshot(document: document, bytes: bytes)
    }

    /// Validate all pages before exposing even the first. A code can recur
    /// across copies, but it must always refer to one template in this job.
    private func validate() throws {
        guard schema == 1,
              validText(model), (32...62).contains(size), size.isMultiple(of: 2),
              (200...2000).contains(lengthMm), (300...3200).contains(widthMm),
              (1...10).contains(sets), (1...500).contains(templates),
              (templates * sets...templates * sets * 4).contains(quantity),
              !layouts.isEmpty, layouts.count <= quantity else { throw Problem.format }
        guard !productionApproved, !physicalFit, !deviceSent, physicalFaceVerified != true else {
            throw Problem.status
        }
        if isEdited {
            try validateEdit()
        } else {
            guard status == "paper_review" else { throw Problem.status }
            guard inputMode == "saved" || inputMode == "generated", editedCadSha256 == nil,
                  sourceMarkerSha256 == nil, files?.saved == nil, lengthSource != "source_order_target" else { throw Problem.format }
        }
        if model == "elbise" {
            guard inputMode == "saved", size == 36, lengthMm == 1100,
                  physicalFaceVerified == false, templates == 14, quantity == 16 * sets else { throw Problem.inventory }
        }
        try quality?.validate(textIsValid: validText)

        var pointCount = 0
        var copies = Set<UUID>()
        var templatesByID: [UUID: Piece] = [:]
        var slots: [UUID: Set<Int>] = [:]
        for sheet in layouts {
            guard validText(sheet.material), sheet.widthMm == widthMm,
                  (1...4990).contains(sheet.lengthMm), !sheet.pieces.isEmpty,
                  sheet.pieces.count <= quantity - copies.count,
                  !sheet.fold || sheet.pieces.count == 1 else { throw Problem.inventory }
            for piece in sheet.pieces {
                guard validText(piece.code), validText(piece.name), piece.material == sheet.material,
                      piece.notches >= 0, copies.insert(piece.copyId).inserted,
                      (1...sets).contains(piece.set), piece.copy >= 1, piece.copy <= piece.copiesPerSet,
                      piece.mirror == (piece.method == "çift" && piece.copy == 2),
                      sheet.fold == (piece.method == "kat") else { throw Problem.inventory }
                if model == "elbise" {
                    try validateDressPiece(piece, on: sheet)
                } else if sheet.face != nil || piece.face != nil || piece.wearerSide != nil ||
                            piece.cutLabel != nil || piece.pairedUpperBack != nil {
                    throw Problem.inventory
                }
                if let previous = templatesByID[piece.sourceId] {
                    guard previous.code == piece.code, previous.name == piece.name,
                          previous.method == piece.method, previous.material == piece.material else {
                        throw Problem.inventory
                    }
                } else {
                    templatesByID[piece.sourceId] = piece
                }
                let slot = (piece.set - 1) * piece.copiesPerSet + piece.copy
                guard slots[piece.sourceId, default: []].insert(slot).inserted else { throw Problem.inventory }
                try checkGeometry(piece, on: sheet, count: &pointCount)
            }
        }
        guard copies.count == quantity, templatesByID.count == templates,
              Set(templatesByID.values.map(\.code)).count == templates,
              templatesByID.values.allSatisfy({ slots[$0.sourceId]?.count == sets * $0.copiesPerSet }) else {
            throw Problem.inventory
        }
        try RegisteredMarkerCatalog.validate(self)
    }

    private func validateEdit() throws {
        func validDigest(_ text: String?) -> Bool {
            guard let text, text.utf8.count == 64 else { return false }
            return text.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
        }
        guard status == "edited_paper_review", inputMode == "edited-cad", lengthSource == "source_order_target",
              validDigest(editedCadSha256), validDigest(sourceMarkerSha256), files?.saved == editedCadSha256,
              sourceLength == nil, referenceMatch == nil, component == nil, photoSha256 == nil else {
            throw Problem.format
        }
        let methods: [String: String]
        switch model {
        case "duzetek": methods = ["D01": "kat", "D02": "çift", "D03": "tam"]
        case "olcupantolon": methods = ["M01": "çift", "M02": "çift", "M03": "tam"]
        default: throw Problem.inventory
        }
        guard templates == methods.count,
              layouts.allSatisfy({ sheet in sheet.pieces.allSatisfy { methods[$0.code] == $0.method } }) else {
            throw Problem.inventory
        }
        let measured: Set<String> = ["inventory", "labels", "export"]
        guard let quality, quality.checks.allSatisfy({ $0.status != .passed || measured.contains($0.id) }) else {
            throw Problem.quality
        }
    }

    private func validateDressPiece(_ piece: Piece, on sheet: Sheet) throws {
        let outer = sheet.material == "Ana kumaş"
        let prefix = outer ? "P" : "L"
        let codes = (1...7).map { "\(prefix)0\($0)" }
        guard (outer || sheet.material == "Astar"), codes.contains(piece.code),
              sheet.face == (outer ? "up" : "down"), piece.face == sheet.face else { throw Problem.inventory }
        if piece.code == prefix + "06" {
            let left = piece.copy == 2
            guard piece.method == "çift", piece.cutLabel == piece.code + (left ? "-L" : "-R"),
                  piece.wearerSide == (left ? "left" : "right"),
                  piece.pairedUpperBack == prefix + (left ? "03" : "02") else { throw Problem.inventory }
        } else {
            guard piece.method == "tam", piece.cutLabel == piece.code,
                  piece.wearerSide == nil, piece.pairedUpperBack == nil else { throw Problem.inventory }
        }
    }

    private func validText(_ value: String) -> Bool {
        value.utf8.count <= 512 && !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
            value.rangeOfCharacter(from: .controlCharacters) == nil
    }

    private func checkGeometry(_ piece: Piece, on sheet: Sheet, count: inout Int) throws {
        let paths = [piece.cut, piece.grain, piece.fold] + piece.marks.map(\.path)
        for path in paths {
            count += path.count
            guard count <= 250_000 else { throw Problem.large }
            guard path.allSatisfy({ $0.x >= 0 && $0.x <= Double(widthMm) &&
                                    $0.y >= 0 && $0.y <= Double(sheet.lengthMm) }) else { throw Problem.geometry }
        }
        guard piece.cut.count >= 4, piece.cut.first == piece.cut.last,
              piece.grain.count == 2, abs(piece.grain[0].x - piece.grain[1].x) < 0.00001,
              piece.grain[0].y < piece.grain[1].y,
              piece.fold.count == (sheet.fold ? 2 : 0),
              piece.fold.allSatisfy({ abs($0.x - 12) < 0.00001 }),
              piece.marks.allSatisfy({ validText($0.role) && $0.path.count >= 2 &&
                  ($0.copyScope == nil || $0.copyScope == "wearer-left-only") }) else { throw Problem.geometry }
        var twiceArea = 0.0
        for (a, b) in zip(piece.cut, piece.cut.dropFirst()) {
            twiceArea += a.x * b.y - b.x * a.y
        }
        guard abs(twiceArea) > 0 else { throw Problem.geometry }
    }
}
