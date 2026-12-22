import CoreTransferable
import SwiftUI
import UniformTypeIdentifiers

extension PaperMarker.Snapshot: Transferable {
    static var transferRepresentation: some TransferRepresentation {
        DataRepresentation(exportedContentType: .json) { (snapshot: Self) in
            snapshot.bytes
        }
        .suggestedFileName { $0.document.filename }
    }
}

/// Keep this route separate from importing editable .tcad projects. A review
/// never archives a draft, writes a local project or offers a device action.
struct MarkerReviewEntry: View {
    @State private var selected: MarkerSelection?

    var body: some View {
        MarkerPicker(replacing: false) { selected = $0 }
            .buttonStyle(.plain)
            .appCard()
            .sheet(item: $selected) { MarkerReviewSheet(initial: $0) }
    }
}

private struct MarkerSelection: Identifiable, Sendable {
    enum Source: Sendable {
        case file(URL)
        case unavailable
        #if DEBUG && targetEnvironment(simulator)
        case fixture(String)
        #endif
    }

    let id = UUID()
    let source: Source

    func read() throws -> PaperMarker.Snapshot {
        switch source {
        case .file(let url): return try PaperMarker.read(url)
        case .unavailable: throw PaperMarker.Problem.file
        #if DEBUG && targetEnvironment(simulator)
        case .fixture(let base64):
            guard let data = Data(base64Encoded: base64) else { throw PaperMarker.Problem.format }
            let url = FileManager.default.temporaryDirectory.appendingPathComponent("\(id).json")
            try data.write(to: url, options: .atomic)
            defer { try? FileManager.default.removeItem(at: url) }
            return try PaperMarker.read(url)
        #endif
        }
    }
}

private struct MarkerPicker: View {
    let replacing: Bool
    let select: (MarkerSelection) -> Void
    @State private var picking = false

    var body: some View {
        Button(action: choose) {
            if replacing {
                Text("Pastal değiştir")
            } else {
                HStack(spacing: 12) {
                    Image(systemName: "square.grid.3x2")
                        .font(.title2)
                        .foregroundStyle(AppTheme.accent)
                        .frame(width: 44, height: 44)
                        .background(AppTheme.accentSoft, in: RoundedRectangle(cornerRadius: 10))
                    VStack(alignment: .leading, spacing: 3) {
                        Text("Pastal").font(.headline)
                        Text("Windows’tan gelen marker.json veya edited-marker.json dosyasını incele.")
                            .font(.subheadline)
                            .foregroundStyle(AppTheme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "folder").foregroundStyle(AppTheme.accent)
                }
                .contentShape(Rectangle())
            }
        }
        .accessibilityLabel(replacing ? "Pastal değiştir" : "Pastal")
        .accessibilityHint("Dosyalar’dan marker.json veya edited-marker.json seçerek kâğıt yerleşimini inceleyin.")
        .fileImporter(isPresented: $picking, allowedContentTypes: [.json]) { result in
            switch result {
            case .success(let url): select(MarkerSelection(source: .file(url)))
            case .failure(let error):
                let reason = error as NSError
                if reason.domain == NSCocoaErrorDomain && reason.code == NSUserCancelledError { return }
                select(MarkerSelection(source: .unavailable))
            }
        }
    }

    private func choose() {
        #if DEBUG && targetEnvironment(simulator)
        if ProcessInfo.processInfo.arguments.contains("--ui-test-marker") {
            let key = replacing ? "TCAD_UI_TEST_MARKER_NEXT" : "TCAD_UI_TEST_MARKER"
            select(MarkerSelection(source: .fixture(ProcessInfo.processInfo.environment[key] ?? "")))
            return
        }
        #endif
        picking = true
    }
}

private struct MarkerReviewSheet: View {
    let initial: MarkerSelection
    @Environment(\.dismiss) private var dismiss
    @State private var replacement: MarkerSelection?

    var body: some View {
        let selection = replacement ?? initial
        NavigationStack {
            // A replacement discards the entire old summary and preview, even
            // while the new file is being read or if a later page is invalid.
            MarkerReader(selection: selection)
                .id(selection.id)
                .navigationTitle("Pastal")
                #if os(iOS)
                .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("Kapat") { dismiss() } }
                    ToolbarItem(placement: .primaryAction) {
                        MarkerPicker(replacing: true) { replacement = $0 }
                    }
                }
        }
        #if os(macOS)
        .frame(minWidth: 460, idealWidth: 660, minHeight: 520, idealHeight: 760)
        #endif
    }
}

private struct MarkerReader: View {
    let selection: MarkerSelection
    @State private var result: Result<PaperMarker.Snapshot, Error>?

    var body: some View {
        ScrollView {
            Group {
                switch result {
                case .none:
                    ProgressView("Pastal okunuyor…").padding(.top, 40)
                case .some(.success(let snapshot)):
                    MarkerPages(snapshot: snapshot)
                case .some(.failure(let error)):
                    VStack(alignment: .leading, spacing: 12) {
                        Label("Pastal açılamadı", systemImage: "exclamationmark.triangle")
                            .foregroundStyle(AppTheme.warning)
                            .font(.headline)
                        Text(verbatim: ((error as? PaperMarker.Problem) ?? .file).rawValue)
                            .accessibilityIdentifier("marker-error")
                        Text("Yeni bir dosya seçmek için Pastal değiştir’e dokunun.")
                            .font(.subheadline).foregroundStyle(AppTheme.muted)
                    }
                    .appCard()
                }
            }
            .frame(maxWidth: 680)
            .frame(maxWidth: .infinity)
            .padding()
        }
        .background(AppTheme.page.ignoresSafeArea())
        .task {
            guard result == nil else { return }
            let request = selection
            let loaded = await Task.detached(priority: .userInitiated) {
                Result { try request.read() }
            }.value
            if !Task.isCancelled { result = loaded }
        }
    }
}

private struct MarkerPages: View {
    let snapshot: PaperMarker.Snapshot
    @State private var pageIndex = 0
    @State private var showingChecks = false
    private var document: PaperMarker { snapshot.document }

    private var summary: Text {
        let title = (document.isEdited ? "Düzenlenmiş CAD · " : "") + "\(document.displayName) · EUR \(document.size)"
        let lengthLabel = document.isEdited ? "Sipariş boyu hedefi" : "Ürün boyu"
        let dimensions = "\(lengthLabel) \(document.lengthMm) mm · Kumaş eni \(document.widthMm) mm"
        let inventory = "\(document.templates) şablon · \(document.quantity) parça · \(document.sets) takım"
        return Text(verbatim: title).font(.title2.bold()) +
            Text(verbatim: "\n\(dimensions)\n\(inventory)").font(.subheadline)
    }

    private func pageName(_ index: Int) -> String {
        let material = document.layouts[index].material
        let repeated = document.layouts.indices.contains { $0 != index && document.layouts[$0].material == material }
        return repeated ? "\(material) · \(index + 1)" : material
    }

    var body: some View {
        let sheet = document.layouts[pageIndex]
        VStack(alignment: .leading, spacing: 14) {
            summary
                .lineSpacing(5)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("marker-summary")
            HStack(spacing: 6) {
                Image(systemName: "lock").accessibilityHidden(true)
                Text(document.isEdited ? "Fiziksel prova bekliyor • üretim onayı yok" : "Kâğıt önizlemesi • üretim onayı yok")
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("marker-notice")
                Spacer(minLength: 0)
                ShareLink(item: snapshot, preview: SharePreview(Text(verbatim: document.filename))) {
                    Label("Pastalı paylaş", systemImage: "square.and.arrow.up")
                        .labelStyle(.iconOnly)
                        .font(.title3)
                        .foregroundStyle(AppTheme.accent)
                        .frame(width: 44, height: 44)
                        .background(AppTheme.accentSoft, in: Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Pastalı paylaş")
                .accessibilityHint("İncelediğiniz tüm paftaları \(document.filename) dosyası olarak paylaşır.")
                .accessibilityIdentifier("marker-share")
            }
            .font(.subheadline.weight(.medium))
            .foregroundStyle(AppTheme.warning)
            if let quality = document.quality {
                checksButton(quality)
            } else {
                HStack(spacing: 8) {
                    Image(systemName: "doc.questionmark").accessibilityHidden(true)
                    Text("Kontrol belgesi yok")
                        .accessibilityIdentifier("marker-quality-missing")
                }
                .font(.subheadline)
                .foregroundStyle(AppTheme.muted)
            }
            if document.layouts.count > 1 { materialBar }
            MarkerPaperPreview(sheet: sheet)
                .id(pageIndex)
            pieces(on: sheet)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func checksButton(_ quality: PaperMarker.Quality) -> some View {
        let failures = quality.count(.failed)
        let passed = quality.count(.passed)
        let summary = "\(passed) / \(quality.checks.count) geçti" + (failures > 0 ? " · \(failures) hata" : "")
        return Button {
            showingChecks = true
        } label: {
            HStack(spacing: 10) {
                Image(systemName: "checklist")
                    .font(.title3)
                    .foregroundStyle(AppTheme.accent)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Denetimler").font(.headline).foregroundStyle(AppTheme.ink)
                    Text(verbatim: summary)
                        .font(.subheadline)
                        .foregroundStyle(failures > 0 ? AppTheme.danger : AppTheme.muted)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right").foregroundStyle(AppTheme.accent)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(AppTheme.card, in: RoundedRectangle(cornerRadius: AppTheme.radius))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Denetimler")
        .accessibilityValue(Text(verbatim: summary))
        .sheet(isPresented: $showingChecks) {
            MarkerChecksPanel(quality: quality, size: document.size)
        }
    }

    private var materialBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(spacing: 8) {
                ForEach(document.layouts.indices, id: \.self) { index in
                    let selected = pageIndex == index
                    let title = pageName(index)
                    Button {
                        pageIndex = index
                    } label: {
                        HStack(spacing: 6) {
                            if selected { Image(systemName: "checkmark").font(.footnote.bold()) }
                            Text(verbatim: title).font(.subheadline.weight(.semibold))
                        }
                        .foregroundStyle(selected ? AppTheme.onAccent : AppTheme.accent)
                        .padding(.horizontal, 16)
                        .frame(minHeight: 44)
                        .background(selected ? AppTheme.accent : AppTheme.card, in: Capsule())
                        .overlay(Capsule().strokeBorder(AppTheme.accent.opacity(0.4)))
                        .contentShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(verbatim: title))
                    .accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
        }
    }

    private func pieces(on sheet: PaperMarker.Sheet) -> some View {
        LazyVStack(alignment: .leading, spacing: 12) {
            Text("Paftadaki parçalar").font(.headline).accessibilityAddTraits(.isHeader)
            if let face = sheet.face {
                let direction = face == "up" ? "yukarı" : "aşağı"
                Text(verbatim: "Tek kat numune planı · Kumaşın düzgün yüzü \(direction), kalıp yazısı üstte.")
                    .font(.subheadline).foregroundStyle(AppTheme.muted)
            }
            ForEach(sheet.pieces, id: \.copyId) { piece in
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: "\(piece.cutLabel ?? piece.code) · \(piece.name)").font(.body.weight(.medium))
                    let placement = piece.wearerSide.map { $0 == "right" ? " · Giyenin sağı" : " · Giyenin solu" }
                        ?? (piece.mirror ? " · Aynalı" : sheet.fold ? " · Kumaş katında" : "")
                    Text(verbatim: "\(piece.set). takım · \(piece.copy). kopya\(placement) · \(piece.notches) çıt")
                        .font(.subheadline).foregroundStyle(AppTheme.muted)
                }
                .accessibilityElement(children: .combine)
                .accessibilityValue(Text(verbatim: piece.accessibilityMarkText))
            }
            if sheet.pieces.contains(where: { $0.marks.contains { !$0.appearsOnPaper } }) {
                Text(sheet.pieces.contains(where: { $0.marks.contains { $0.role == "left-copy-zip-stop" } })
                    ? "Kumaşın yüzünü kontrol edin. Fermuar giyenin solundadır. İki kopyaya da işaret basılmadı."
                    : "Kâğıt çıktısına alınmayan işaretler burada da gizlidir.")
                    .foregroundStyle(AppTheme.warning).font(.footnote)
            }
        }
        .appCard()
    }
}

private extension PaperMarker.Quality.Status {
    var title: String {
        switch self {
        case .passed: return "Geçti"
        case .blocked: return "Kanıt eksik"
        case .failed: return "Hata"
        case .notRun: return "Yapılmadı"
        }
    }

    var symbol: String {
        switch self {
        case .passed: return "checkmark.circle.fill"
        case .blocked: return "exclamationmark.triangle.fill"
        case .failed: return "xmark.octagon.fill"
        case .notRun: return "minus.circle"
        }
    }

    var tint: Color {
        switch self {
        case .passed: return AppTheme.accent
        case .blocked: return AppTheme.warning
        case .failed: return AppTheme.danger
        case .notRun: return AppTheme.muted
        }
    }
}

/// A separate sheet keeps the material selection and zoom in the parent view.
private struct MarkerChecksPanel: View {
    let quality: PaperMarker.Quality
    let size: Int
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    totals
                    ForEach(quality.checks) { row in
                        checkRow(row)
                    }
                }
                .frame(maxWidth: 680, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding()
            }
            .background(AppTheme.page.ignoresSafeArea())
            .navigationTitle("Denetimler")
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Kapat") { dismiss() }
                        .accessibilityLabel("Denetimleri kapat")
                }
            }
        }
        #if os(macOS)
        .frame(minWidth: 440, idealWidth: 600, minHeight: 460, idealHeight: 740)
        #endif
    }

    private var totals: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(verbatim: "EUR \(size) · \(quality.checks.count) denetim")
                .font(.title2.bold())
                .accessibilityAddTraits(.isHeader)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 140), alignment: .leading)], spacing: 12) {
                ForEach(PaperMarker.Quality.Status.allCases, id: \.rawValue) { state in
                    Label {
                        Text(verbatim: "\(quality.count(state)) · \(state.title)")
                    } icon: {
                        Image(systemName: state.symbol)
                    }
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(state.tint)
                }
            }
            Text("Sonuçlar Windows’taki pastal kaydından gelir. Üretim onayı yok.")
                .font(.subheadline)
                .foregroundStyle(AppTheme.muted)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func checkRow(_ row: PaperMarker.Quality.Check) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Label(row.status.title, systemImage: row.status.symbol)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(row.status.tint)
            Text(verbatim: row.name)
                .font(.headline)
                .foregroundStyle(AppTheme.ink)
            Text(verbatim: row.message)
                .font(.body)
                .foregroundStyle(AppTheme.muted)
        }
        .fixedSize(horizontal: false, vertical: true)
        .frame(maxWidth: .infinity, alignment: .leading)
        .appCard()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(verbatim: "\(row.name), \(row.status.title), \(row.message)"))
        .accessibilityIdentifier("marker-check-\(row.id)")
    }
}
