using TekstilCAD.Core;
using TekstilCAD.Core.Guide;

namespace TekstilCAD.Patterns;

/// <summary>A detached, mitered preview for a straight-edged net contour identified by the operator.</summary>
public static class EdgeAllowancePreview
{
    /// <summary>Width i is measured outwards in millimetres from edge i to i+1, including the closing edge.</summary>
    public static IReadOnlyList<Point2> Create(PatternPiece piece, IReadOnlyList<double> edgeMillimeters, CancellationToken token = default)
    {
        ArgumentNullException.ThrowIfNull(piece);
        ArgumentNullException.ThrowIfNull(edgeMillimeters);
        token.ThrowIfCancellationRequested();
        if (!piece.Closed || piece.Curves is not null || piece.Notches is { Count: > 0 } || piece.Darts is { Count: > 0 })
            throw new ArgumentException("Kapalı, düz kenarlı, çentiksiz ve penssiz bir net kalıp seçin.");
        if (SeamAllowanceName.IsCreatedByOffset(piece.Name))
            throw new ArgumentException("Seçilen parça dikiş payı aracının adını taşıyor. Payı uygulamadan önceki net kalıbı seçin.");
        if (piece.Points is null || piece.Points.Count < 3)
            throw new ArgumentException("Kapalı konturda en az üç farklı nokta gerekir.");

        var count = piece.Points.Count;
        if (piece.Points[0] == piece.Points[^1]) count--;
        if (count > Geometry.MaxValidatedContourVertices)
            throw new ArgumentException($"En çok {Geometry.MaxValidatedContourVertices} kenar önizlenebilir.");
        if (edgeMillimeters.Count != count)
            throw new ArgumentException($"Seçili parça için kapanış kenarı dahil {count} pay değeri girin.");
        var points = piece.Points.Take(count).ToArray();
        if (points[0] == points[^1])
            throw new ArgumentException("Kapanış noktası birden fazla kez tekrarlanıyor.");
        var widths = edgeMillimeters.ToArray();
        if (widths.Any(w => !double.IsFinite(w) || w < 0 || w > 100_000 || w is > 0 and < 0.000001))
            throw new ArgumentOutOfRangeException(nameof(edgeMillimeters), "Her kenara 0 veya 0,000001 ile 100000 mm arasında bir pay girin.");

        ValidateContour(points, "Kaynak", token);
        if (widths.All(w => w == 0)) return Array.AsReadOnly(points);
        var orientation = Math.Sign(Geometry.SignedArea(points, token));
        var directions = new Point2[count];
        var normals = new Point2[count];
        for (var i = 0; i < count; i++)
        {
            token.ThrowIfCancellationRequested();
            var a = points[i];
            var b = points[(i + 1) % count];
            var length = Geometry.Distance(a, b);
            var direction = new Point2((b.X - a.X) / length, (b.Y - a.Y) / length);
            directions[i] = direction;
            normals[i] = new(orientation * direction.Y, -orientation * direction.X);
        }

        var result = new Point2[count];
        for (var i = 0; i < count; i++)
        {
            token.ThrowIfCancellationRequested();
            var previous = (i + count - 1) % count;
            var incoming = directions[previous];
            var outgoing = directions[i];
            // Intersect the two shifted supporting lines relative to their shared vertex.
            var a = normals[previous] * widths[previous];
            var b = normals[i] * widths[i];
            var denominator = Cross(incoming, outgoing);
            if (Math.Abs(denominator) < 1e-12)
            {
                if (denominator != 0 || widths[previous] != widths[i] || Dot(incoming, outgoing) <= 0)
                    throw new ArgumentException($"Köşe {i} için paralel kenarların pay geçişi hesaplanamıyor.");
                result[i] = points[i] + a;
                continue;
            }
            var alongIncoming = Cross(b - a, outgoing) / denominator;
            var alongOutgoing = Cross(b - a, incoming) / denominator;
            var miterLimit = 20 * Math.Max(1, Math.Max(widths[previous], widths[i]));
            if (Math.Max(Math.Abs(alongIncoming), Math.Abs(alongOutgoing)) > miterLimit)
                throw new ArgumentException($"Köşe {i} için pay birleşimi çok uzun.");
            result[i] = points[i] + (a + incoming * alongIncoming);
        }
        ValidateContour(result, "Pay", token);
        if (Math.Sign(Geometry.SignedArea(result, token)) != orientation)
            throw new ArgumentException("Pay konturun yönünü değiştirdi.");
        for (var i = 0; i < count; i++)
        {
            token.ThrowIfCancellationRequested();
            var next = (i + 1) % count;
            if (Dot(result[next] - result[i], directions[i]) <= Geometry.Epsilon)
                throw new ArgumentException($"Pay, {i} numaralı kenarı tersine çevirdi veya yok etti.");
            if (Math.Abs(Dot(result[i] - points[i], normals[i]) - widths[i]) > Geometry.Epsilon ||
                Math.Abs(Dot(result[next] - points[next], normals[i]) - widths[i]) > Geometry.Epsilon)
                throw new ArgumentException($"{i} numaralı kenarın payı bu koordinatlarda hesaplanamıyor.");
        }
        return Array.AsReadOnly(result);
    }

    private static double Cross(Point2 a, Point2 b) => a.X * b.Y - a.Y * b.X;
    private static double Dot(Point2 a, Point2 b) => a.X * b.X + a.Y * b.Y;

    private static void ValidateContour(Point2[] points, string name, CancellationToken token)
    {
        try { Geometry.ValidateContour(points, token); }
        catch (ArgumentException ex)
        {
            throw new ArgumentException($"{name} konturunun noktalarını ve kenar kesişmelerini kontrol edin.", ex);
        }
    }
}
