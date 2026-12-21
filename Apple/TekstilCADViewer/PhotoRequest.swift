import CoreGraphics
import CoreTransferable
import CryptoKit
import Foundation
import ImageIO
import SwiftUI
import UniformTypeIdentifiers

/// Local, user-initiated handoff. Only the sanitized image and four fields
/// enter the JSON. The selected URL and original bytes never enter ShareLink.
struct PhotoRequest: Sendable, Transferable {
    fileprivate enum Problem: String, Error {
        case file = "Dosyalar’dan okunabilen bir fotoğraf seçin."
        case image = "Tek kareli, en az 64 × 64 piksel bir fotoğraf seçin."
        case large = "Fotoğraf çok büyük. Daha küçük bir kopya seçin."
        case conversion = "Fotoğraf güvenli bir JPEG kopyasına dönüştürülemedi."
        case sizes = "32 ile 62 arasında çift EUR bedenleri virgülle ve tekrarlamadan yazın."
        case length = "Kemer dahil yan boy etekte 560–850 mm, pantolonda 980–1190 mm olmalı."
        case width = "Kumaş eni 300–3200 mm olmalı."
        case sets = "Her beden için 1–10 takım seçin."
    }

    fileprivate struct Picture: Sendable {
        let jpeg: Data
        let width: Int
        let height: Int
    }

    private struct Payload: Encodable {
        struct Photo: Encodable {
            let mediaType = "image/jpeg"
            let sha256: String
            let base64: String
        }

        let schema = 1
        let kind = "photo_request"
        let sizes: [Int]
        let lengthMm, widthMm, sets: Int
        let photo: Photo
    }

    private let bytes: Data
    fileprivate let summary: String

    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(exportedContentType: .json) { (request: Self) in
            request.bytes
        }
        .suggestedFileName("photo-request.json")
    }

    static func make(imageData: Data, sizes: [Int], lengthMm: Int, widthMm: Int, sets: Int) throws -> Data {
        try PhotoRequest(picture: sanitize(imageData), sizes: sizes, lengthMm: lengthMm,
                         widthMm: widthMm, sets: sets).bytes
    }

    fileprivate init(picture: Picture, sizes: [Int], lengthMm: Int, widthMm: Int, sets: Int) throws {
        guard (1...16).contains(sizes.count), Set(sizes).count == sizes.count,
              sizes.allSatisfy({ (32...62).contains($0) && $0.isMultiple(of: 2) }) else { throw Problem.sizes }
        guard (560...850).contains(lengthMm) || (980...1190).contains(lengthMm) else { throw Problem.length }
        guard (300...3200).contains(widthMm) else { throw Problem.width }
        guard (1...10).contains(sets) else { throw Problem.sets }

        let digest = SHA256.hash(data: picture.jpeg).map { String(format: "%02x", $0) }.joined()
        let image = Payload.Photo(sha256: digest, base64: picture.jpeg.base64EncodedString())
        let request = Payload(sizes: sizes, lengthMm: lengthMm, widthMm: widthMm, sets: sets, photo: image)
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        bytes = try encoder.encode(request)
        let numbers = sizes.map { String($0) }.joined(separator: ", ")
        summary = "EUR \(numbers)\nYan boy \(lengthMm) mm · Kumaş eni \(widthMm) mm\nBeden başına \(sets) takım"
    }

    private static let inputLimit = 36 * 1024 * 1024

    fileprivate static func read(_ url: URL) throws -> Picture {
        guard url.isFileURL else { throw Problem.file }
        let access = url.startAccessingSecurityScopedResource()
        defer { if access { url.stopAccessingSecurityScopedResource() } }
        let info = try url.resourceValues(forKeys: [.isRegularFileKey, .fileSizeKey])
        guard info.isRegularFile == true else { throw Problem.file }
        guard (info.fileSize ?? 0) <= inputLimit else { throw Problem.large }
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        var data = Data()
        while let chunk = try file.read(upToCount: min(256 * 1024, inputLimit + 1 - data.count)),
              !chunk.isEmpty {
            guard chunk.count <= inputLimit - data.count else { throw Problem.large }
            data.append(chunk)
        }
        return try sanitize(data)
    }

    fileprivate static func sanitize(_ input: Data) throws -> Picture {
        guard input.count <= inputLimit else { throw Problem.large }
        let options = [kCGImageSourceShouldCache as String: false] as CFDictionary
        guard let source = CGImageSourceCreateWithData(input as CFData, options),
              CGImageSourceGetCount(source) == 1,
              let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any],
              let width = props[kCGImagePropertyPixelWidth as String] as? Int,
              let height = props[kCGImagePropertyPixelHeight as String] as? Int,
              min(width, height) >= 64 else { throw Problem.image }
        guard width <= 64_000_000 / height else { throw Problem.large }

        // Bake all eight EXIF orientations into the pixels, including mirrors.
        let transform: [String: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways as String: true,
            kCGImageSourceCreateThumbnailWithTransform as String: true,
            kCGImageSourceThumbnailMaxPixelSize as String: min(3072, max(width, height)),
            kCGImageSourceShouldCacheImmediately as String: true
        ]
        guard let raster = CGImageSourceCreateThumbnailAtIndex(source, 0, transform as CFDictionary),
              min(raster.width, raster.height) >= 64,
              let space = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(data: nil, width: raster.width, height: raster.height,
                                      bitsPerComponent: 8, bytesPerRow: 0, space: space,
                                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { throw Problem.image }
        let bounds = CGRect(x: 0, y: 0, width: CGFloat(raster.width), height: CGFloat(raster.height))
        context.setFillColor(red: 1, green: 1, blue: 1, alpha: 1)
        context.fill(bounds)
        context.draw(raster, in: bounds)
        guard let pixels = context.makeImage() else { throw Problem.conversion }
        for quality in [0.91, 0.8, 0.68] {
            let jpeg = try encode(pixels, quality: quality)
            guard jpeg.count <= 8 * 1024 * 1024 else { continue }
            guard let check = CGImageSourceCreateWithData(jpeg as CFData, options),
                  let clean = CGImageSourceCopyPropertiesAtIndex(check, 0, nil) as? [String: Any],
                  clean[kCGImagePropertyPixelWidth as String] as? Int == pixels.width,
                  clean[kCGImagePropertyPixelHeight as String] as? Int == pixels.height,
                  clean[kCGImagePropertyGPSDictionary as String] == nil,
                  clean[kCGImagePropertyExifDictionary as String] == nil,
                  clean[kCGImagePropertyTIFFDictionary as String] == nil else { throw Problem.conversion }
            return Picture(jpeg: jpeg, width: pixels.width, height: pixels.height)
        }
        throw Problem.large
    }

    private static func encode(_ pixels: CGImage, quality: Double) throws -> Data {
        guard let buffer = CFDataCreateMutable(nil, 0),
              let writer = CGImageDestinationCreateWithData(buffer, UTType.jpeg.identifier as CFString, 1, nil)
        else { throw Problem.conversion }
        let options = [kCGImageDestinationLossyCompressionQuality as String: quality]
        CGImageDestinationAddImage(writer, pixels, options as CFDictionary)
        guard CGImageDestinationFinalize(writer), let start = CFDataGetBytePtr(buffer) else {
            throw Problem.conversion
        }
        // Process only our own newly encoded JPEG. Omit optional APP1…APP15
        // and comment segments, including any encoder-generated EXIF or XMP.
        let data = Data(bytes: start, count: CFDataGetLength(buffer))
        guard data.starts(with: [0xff, 0xd8]) else { throw Problem.conversion }
        var clean = Data(data.prefix(2))
        var index = 2
        while index + 4 <= data.count {
            guard data[index] == 0xff else { throw Problem.conversion }
            let marker = data[index + 1]
            if marker == 0xda {
                clean.append(contentsOf: data[index...])
                return clean
            }
            let length = Int(data[index + 2]) * 256 + Int(data[index + 3])
            let end = index + length + 2
            guard length >= 2, end <= data.count else { throw Problem.conversion }
            if !(0xe1...0xef).contains(marker), marker != 0xfe {
                clean.append(contentsOf: data[index..<end])
            }
            index = end
        }
        throw Problem.conversion
    }
}

struct PhotoRequestEntry: View {
    @State private var showingForm = false

    var body: some View {
        Button {
            showingForm = true
        } label: {
            HStack(spacing: 12) {
                Image(systemName: "photo.on.rectangle")
                    .font(.title2)
                    .foregroundStyle(AppTheme.accent)
                    .frame(width: 44, height: 44)
                    .background(AppTheme.accentSoft, in: RoundedRectangle(cornerRadius: 10))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text("Fotoğraf isteği").font(.headline)
                    Text("Windows için fotoğraf ve ölçüleri hazırla.")
                        .font(.subheadline)
                        .foregroundStyle(AppTheme.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: "chevron.right").foregroundStyle(AppTheme.accent)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .appCard()
        .accessibilityLabel("Fotoğraf isteği")
        .sheet(isPresented: $showingForm) { PhotoRequestForm() }
    }
}

private struct PhotoRequestForm: View {
    private enum Source: Sendable {
        case file(URL)
        #if DEBUG && targetEnvironment(simulator)
        case fixture(Data)
        #endif

        func read() throws -> PhotoRequest.Picture {
            switch self {
            case .file(let url): return try PhotoRequest.read(url)
            #if DEBUG && targetEnvironment(simulator)
            case .fixture(let data): return try PhotoRequest.sanitize(data)
            #endif
            }
        }
    }

    private struct Fields: Equatable, Sendable {
        var sizes = ""
        var length = ""
        var width = ""
        var sets = "1"

        func prepare(_ picture: PhotoRequest.Picture) throws -> PhotoRequest {
            func integer(_ field: String, _ problem: PhotoRequest.Problem) throws -> Int {
                let clean = field.trimmingCharacters(in: .whitespacesAndNewlines)
                guard clean.utf8.count <= 4, clean.allSatisfy({ $0.isASCII && $0.isNumber }),
                      let value = Int(clean) else { throw problem }
                return value
            }
            guard sizes.utf8.count <= 100 else { throw PhotoRequest.Problem.sizes }
            let list = try sizes.split(separator: ",", omittingEmptySubsequences: false)
                .map { try integer(String($0), .sizes) }
            return try PhotoRequest(picture: picture, sizes: list, lengthMm: integer(length, .length),
                                    widthMm: integer(width, .width), sets: integer(sets, .sets))
        }
    }

    @Environment(\.dismiss) private var dismiss
    @FocusState private var focused: String?
    @State private var picking = false
    @State private var busy = false
    @State private var fields = Fields()
    @State private var picture: PhotoRequest.Picture?
    @State private var thumbnail: CGImage?
    @State private var request: PhotoRequest?
    @State private var problem: PhotoRequest.Problem?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    chooseButton
                    measurements
                    if let problem = problem {
                        Text(verbatim: problem.rawValue)
                            .foregroundStyle(AppTheme.danger)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("request-error")
                    }
                    if busy {
                        ProgressView("Hazırlanıyor…")
                    } else if let request = request {
                        sharing(request)
                    } else {
                        Button(action: prepare) {
                            Text("İsteği hazırla").frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.appPrimary)
                        .disabled(picture == nil)
                    }
                    Label("Konum ve kamera bilgileri kaldırılır. Fotoğraf ve ölçüler siz paylaşana kadar bu cihazda kalır.",
                          systemImage: "lock")
                        .font(.footnote)
                        .foregroundStyle(AppTheme.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: 560, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding()
            }
            .scrollDismissesKeyboard(.interactively)
            .background(AppTheme.page.ignoresSafeArea())
            .navigationTitle("Fotoğraf isteği")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Kapat") { dismiss() }
                }
                #if os(iOS)
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Tamam") { focused = nil }
                }
                #endif
            }
            .fileImporter(isPresented: $picking, allowedContentTypes: [.image]) { result in
                switch result {
                case .success(let url): load(.file(url))
                case .failure(let error):
                    let reason = error as NSError
                    if reason.domain == NSCocoaErrorDomain && reason.code == NSUserCancelledError { return }
                    resetImage()
                    problem = .file
                }
            }
            .onChange(of: fields) { _ in
                request = nil
                if picture != nil { problem = nil }
            }
        }
        #if os(macOS)
        .frame(minWidth: 440, idealWidth: 580, minHeight: 540, idealHeight: 760)
        #endif
    }

    private var chooseButton: some View {
        Button(action: choose) {
            HStack(spacing: 14) {
                if let thumbnail = thumbnail {
                    Image(decorative: thumbnail, scale: 1, orientation: .up)
                        .resizable()
                        .scaledToFit()
                        .frame(width: 62, height: 74)
                        .clipShape(RoundedRectangle(cornerRadius: 8))
                } else {
                    Image(systemName: "photo")
                        .font(.title)
                        .frame(width: 62, height: 74)
                        .foregroundStyle(AppTheme.accent)
                        .background(AppTheme.accentSoft, in: RoundedRectangle(cornerRadius: 8))
                }
                VStack(alignment: .leading, spacing: 5) {
                    Text(picture == nil ? "Fotoğraf seç" : "Fotoğrafı değiştir")
                        .font(.headline).foregroundStyle(AppTheme.accent)
                    if let picture = picture {
                        Text(verbatim: "JPEG · \(picture.width) × \(picture.height) piksel")
                    } else {
                        Text("Düz serilmiş tek bir etek veya pantolon seçin.")
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .font(.subheadline)
                .foregroundStyle(AppTheme.muted)
                .fixedSize(horizontal: false, vertical: true)
                Image(systemName: "folder").foregroundStyle(AppTheme.accent)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .appCard()
        .disabled(busy)
        .accessibilityLabel(picture == nil ? "Fotoğraf seç" : "Fotoğrafı değiştir")
        .accessibilityHint("Dosyalar’dan bir ürün fotoğrafı seçin.")
    }

    private func field(_ title: String, _ prompt: String, _ text: Binding<String>, _ id: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(verbatim: title).font(.subheadline.weight(.medium))
            TextField(prompt, text: text)
                .textFieldStyle(.roundedBorder)
                .autocorrectionDisabled()
                #if os(iOS)
                .keyboardType(id == "request-sizes" ? .numbersAndPunctuation : .numberPad)
                #endif
                .focused($focused, equals: id)
                .accessibilityLabel(Text(verbatim: title))
                .accessibilityIdentifier(id)
        }
    }

    private var measurements: some View {
        VStack(alignment: .leading, spacing: 12) {
            field("EUR bedenleri", "36,38", $fields.sizes, "request-sizes")
            Text("32–62 arası çift bedenleri virgülle ayırın.")
                .font(.footnote).foregroundStyle(AppTheme.muted)
            field("Kemer dahil yan boy (mm)", "1080", $fields.length, "request-length")
            Text("Etek 560–850 mm, pantolon 980–1190 mm.")
                .font(.footnote).foregroundStyle(AppTheme.muted)
            HStack(alignment: .top, spacing: 14) {
                field("Kumaş eni (mm)", "1500", $fields.width, "request-width")
                field("Takım sayısı", "1", $fields.sets, "request-sets")
            }
        }
        .appCard()
    }

    private func sharing(_ prepared: PhotoRequest) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(verbatim: prepared.summary)
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("request-summary")
            ShareLink(item: prepared, preview: SharePreview("photo-request.json")) {
                Label("İsteği paylaş", systemImage: "square.and.arrow.up")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.appPrimary)
            .accessibilityIdentifier("request-share")
            Text("Windows’a aktarmak için JSON dosyasını kaydedin veya paylaşın.")
                .font(.footnote).foregroundStyle(AppTheme.muted)
                .fixedSize(horizontal: false, vertical: true)
        }
        .appCard()
    }

    private func choose() {
        focused = nil
        #if DEBUG && targetEnvironment(simulator)
        if ProcessInfo.processInfo.arguments.contains("--ui-test-photo-request") {
            let input = ProcessInfo.processInfo.environment["TCAD_UI_TEST_PHOTO_REQUEST_IMAGE"] ?? ""
            load(.fixture(Data(base64Encoded: input) ?? Data()))
            return
        }
        #endif
        picking = true
    }

    private func resetImage() {
        picture = nil
        thumbnail = nil
        request = nil
        problem = nil
    }

    private func load(_ source: Source) {
        resetImage()
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do {
                let clean = try await Task.detached(priority: .userInitiated) {
                    try source.read()
                }.value
                picture = clean
                if let image = CGImageSourceCreateWithData(clean.jpeg as CFData, nil) {
                    let options: [String: Any] = [
                        kCGImageSourceCreateThumbnailFromImageAlways as String: true,
                        kCGImageSourceThumbnailMaxPixelSize as String: 240
                    ]
                    thumbnail = CGImageSourceCreateThumbnailAtIndex(image, 0, options as CFDictionary)
                }
            } catch {
                problem = (error as? PhotoRequest.Problem) ?? .file
            }
        }
    }

    private func prepare() {
        guard !busy, let image = picture else { return }
        focused = nil
        request = nil
        problem = nil
        let current = fields
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do {
                let prepared = try await Task.detached(priority: .userInitiated) {
                    try current.prepare(image)
                }.value
                if fields == current { request = prepared }
            } catch {
                if fields == current { problem = (error as? PhotoRequest.Problem) ?? .conversion }
            }
        }
    }
}
