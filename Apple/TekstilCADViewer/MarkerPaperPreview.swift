import SwiftUI

struct MarkerPaperPreview: View {
    let sheet: PaperMarker.Sheet
    @State private var enlarged = false
    private let scaleNotice = "Ekrandaki çizim 1:1 değildir."

    var body: some View {
        let dimensions = "\(sheet.widthMm) × \(sheet.lengthMm) mm"
        let count = "\(sheet.pieces.count) parça"
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(verbatim: sheet.material).font(.headline).accessibilityAddTraits(.isHeader)
                    Text(verbatim: "\(dimensions) · \(count)").font(.subheadline).foregroundStyle(AppTheme.muted)
                }
                Spacer(minLength: 0)
                Button {
                    enlarged.toggle()
                } label: {
                    Image(systemName: enlarged ? "minus.magnifyingglass" : "plus.magnifyingglass")
                        .font(.title3)
                        .frame(width: 44, height: 44)
                        .background(AppTheme.accentSoft, in: Circle())
                }
                .buttonStyle(.plain)
                .foregroundStyle(AppTheme.accent)
                .accessibilityLabel(enlarged ? "Paftayı ekrana sığdır" : "Paftayı büyüt")
            }

            GeometryReader { bounds in
                let size = bounds.size
                if enlarged {
                    // Magnify the paper, not the blank margins around a long roll.
                    let scale = 3 * min((size.width - 16) / CGFloat(sheet.widthMm),
                                        (size.height - 16) / CGFloat(sheet.lengthMm))
                    ScrollView([.horizontal, .vertical]) {
                        canvas.frame(width: max(size.width, CGFloat(sheet.widthMm) * scale + 16),
                                     height: max(size.height, CGFloat(sheet.lengthMm) * scale + 16))
                    }
                } else {
                    canvas.frame(width: size.width, height: size.height)
                }
            }
            .frame(height: 310)
            .background(AppTheme.page, in: RoundedRectangle(cornerRadius: 10))
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .accessibilityElement(children: .ignore)
            .accessibilityAddTraits(.isImage)
            .accessibilityLabel(Text(verbatim: "\(sheet.material), \(count), \(dimensions). \(scaleNotice)"))
            .accessibilityIdentifier("marker-preview")

            Text(legend)
                .font(.caption)
                .foregroundStyle(AppTheme.muted)
                .fixedSize(horizontal: false, vertical: true)
        }
        .appCard()
    }

    private var legend: String {
        var items = [scaleNotice, "Dış çizgi kesim sınırını, ok iplik yönünü gösterir."]
        let visibleMarks = sheet.pieces.lazy.flatMap(\.marks).filter(\.appearsOnPaper)
        if visibleMarks.contains(where: { $0.paperStroke == .lettering }) {
            items.append("Parça içindeki yazılar kesintisiz çizilir.")
        }
        if visibleMarks.contains(where: { $0.paperStroke == .guide }) {
            items.append("Kesikli çizgiler iç işaretlerdir.")
        }
        if sheet.fold { items.append("Soldaki kalın çizgi kumaş katıdır. Bu kenarı kesmeyin.") }
        return items.joined(separator: " ")
    }

    private var canvas: some View {
        Canvas { context, size in
            let width = CGFloat(sheet.widthMm), height = CGFloat(sheet.lengthMm)
            let scale = min((size.width - 16) / width, (size.height - 16) / height)
            guard scale > 0 else { return }
            let paper = CGRect(x: (size.width - width * scale) / 2, y: (size.height - height * scale) / 2,
                               width: width * scale, height: height * scale)
            func position(_ point: PaperMarker.Point) -> CGPoint {
                CGPoint(x: paper.minX + CGFloat(point.x) * scale, y: paper.minY + CGFloat(point.y) * scale)
            }
            func line(_ points: [PaperMarker.Point]) -> Path {
                var path = Path()
                if let first = points.first {
                    path.move(to: position(first))
                    for point in points.dropFirst() { path.addLine(to: position(point)) }
                }
                return path
            }

            context.fill(Path(paper), with: .color(AppTheme.card))
            context.stroke(Path(paper), with: .color(AppTheme.line), lineWidth: 1)
            context.clip(to: Path(paper))
            for piece in sheet.pieces {
                var outline = line(piece.cut)
                outline.closeSubpath()
                context.fill(outline, with: .color(AppTheme.accentSoft))
                context.stroke(outline, with: .color(AppTheme.ink), style: StrokeStyle(lineWidth: 1.3, lineJoin: .round))

                for mark in piece.marks where mark.appearsOnPaper {
                    context.stroke(line(mark.path), with: .color(AppTheme.ink),
                                   style: StrokeStyle(lineWidth: 1, dash: mark.paperStroke == .lettering ? [] : [3, 2]))
                }
                if !piece.fold.isEmpty {
                    context.stroke(line(piece.fold), with: .color(AppTheme.warning), lineWidth: 3)
                }

                let start = position(piece.grain[0]), tip = position(piece.grain[1])
                let arrow = min(CGFloat(7), (tip.y - start.y) / 3)
                var grain = line(piece.grain)
                grain.move(to: CGPoint(x: tip.x - arrow / 2, y: tip.y - arrow))
                grain.addLine(to: tip)
                grain.addLine(to: CGPoint(x: tip.x + arrow / 2, y: tip.y - arrow))
                context.stroke(grain, with: .color(AppTheme.accent), style: StrokeStyle(lineWidth: 1.5, lineJoin: .round))
            }
        }
    }
}
