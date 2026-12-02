using System.Text.RegularExpressions;
using static TekstilCAD.Core.Commands.CommandPlannerText;

namespace TekstilCAD.Core.Commands;

// "1 cm dikiş payı" as a box edit (stage 3.5 of docs/BITIRME_PLANI.md). The offset itself is the window's engine, injected through
// DocumentView.SeamAllowance; the plan appends exactly the piece it returns and leaves every existing piece as it is.
internal sealed partial class PlannerContext
{
    /// <summary>
    /// Largest contour the box offsets while planning. The planner runs on the UI thread for every preview, and the engine grows
    /// faster than linearly (measured on Linux, Release: about 6 ms at 64 points, 27 ms at 256, 66 ms at 512, 200 ms at 1024).
    /// Above this the box refuses and offers the Tekstil araçları window, which computes in the background and can be cancelled.
    /// </summary>
    internal const int MaximumSeamPreviewPoints = 256;

    private const string SeamCheckNote = "Dikiş payı deneyseldir; üretimden önce oluşan konturu ve ölçüleri kontrol edin.";

    private PlanResult PlanSeamAllowance(HandoffCommand c, double mm, Func<PatternPiece, double, CancellationToken, PatternPiece> engine)
    {
        if (!TryEditTarget(out var piece, out var refusal)) return refusal;
        var window = SeamWindowButton(mm);
        var name = Quote(piece.Name);
        if (!piece.Closed)
            return Refuse(Custom(Refusals.ExecutionFailed,
                $"Dikiş payı yalnız kapalı parçaya verilir; {name} açık bir çizgi. Önce kapalı bir parça seçin ya da çizin. Hiçbir şey değişmedi."));
        var count = piece.Points?.Count ?? 0;
        if (count > MaximumSeamPreviewPoints)
            return Refuse(Custom(Refusals.TooManyPoints,
                $"{name} parçasında {count} nokta var; komut kutusu dikiş payını en çok {MaximumSeamPreviewPoints} noktalı parçada hesaplar. "
                + "Tekstil araçları penceresinde hesaplayabilirsiniz; orada hesap arka planda yapılır. Hiçbir şey değişmedi.", window));

        // The new piece lands where every typed new piece lands (selected layer when usable, else the default layer).
        var layerId = view.NewPieceLayerId ?? Layer.DefaultId;
        if (LayerTools.Find(Doc, layerId) is not { Visible: true, Locked: false })
            return Refuse(Custom(Refusals.LockedLayer,
                "Yeni parçanın ekleneceği katman gizli ya da kilitli; dikiş payı eklenmedi. Ayrıntılı görünümde bir katmanı görünür ve kilitsiz yapın.",
                new RefusalButton("Ayrıntılı görünüm")));
        if (Doc.Pieces.Count >= PieceOperations.MaximumPieces)
            return Refuse(Condition($"Projede en çok {PieceOperations.MaximumPieces} parça olabilir; dikiş payı eklenmedi. Önce bazı parçaları silin"));

        PatternPiece generated;
        try
        {
            generated = engine(piece.Clone(), mm, CancellationToken.None);
        }
        catch (ArgumentException ex)
        {
            return Refuse(Custom(Refusals.ExecutionFailed,
                $"Dikiş payı eklenmedi: {EngineReason(ex)} Kaynak parça değişmedi. Ayrıntılı açıklama için Tekstil araçları penceresini açabilirsiniz.", window));
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            return Refuse(Custom(Refusals.ExecutionFailed,
                "Dikiş payı hesaplanamadı; kaynak parça değişmedi. Tekstil araçları penceresinde yeniden deneyebilirsiniz.", window));
        }

        // The same sanity checks the window makes before it adds the result: refuse rather than add something unexpected.
        if (generated is null || !generated.Closed || generated.Name is null || generated.Points is not { Count: >= 3 } points || points.Any(p => !p.IsFinite))
            return Refuse(Custom(Refusals.ExecutionFailed, "Dikiş payı hesabı geçerli bir kapalı kontur vermedi; sonuç eklenmedi. Kaynak parça değişmedi.", window));
        if (piece.Grainline is { } sourceGrain)
        {
            if (generated.Grainline is not { } generatedGrain || generatedGrain.Start != sourceGrain.Start || generatedGrain.End != sourceGrain.End || !generatedGrain.NeedsReview)
                return Refuse(Custom(Refusals.ExecutionFailed, "Yeni parçanın iplik yönü beklenen şekilde korunamadı; sonuç eklenmedi. Kaynak parça değişmedi.", window));
        }
        else if (generated.Grainline is not null)
            return Refuse(Custom(Refusals.ExecutionFailed, "Yeni parçada beklenmeyen iplik yönü bulundu; sonuç eklenmedi. Kaynak parça değişmedi.", window));
        if (Doc.Pieces.Sum(p => p.Points?.Count ?? 0) + points.Count > PieceOperations.MaximumTotalPoints)
            return Refuse(Condition($"Projede en çok {PieceOperations.MaximumTotalPoints} nokta olabilir; dikiş payı eklenmedi. Önce bazı parçaları silin"));

        var stamp = PieceStamp.Capture(view, selection, piece.Id, StampScope.Document);
        var edited = Doc.Clone();
        var created = generated.Clone();
        created.LayerId = layerId;
        created.Id = Guid.NewGuid();
        edited.Pieces.Add(created);
        var newId = Reid(edited, created.Id, $"{stamp.ContentDigest}|seam|{Inv(mm)}");

        var caveats = new List<string> { SeamCheckNote };
        if (created.Grainline is not null)
            caveats.Add("Yeni parçanın iplik yönü aynı koordinatlarda korundu; yeni konturla ilişkisini kontrol edin.");
        if (piece.Metadata is not null && created.Metadata is null)
            caveats.Add("Kaynağın rol, beden, malzeme ve adet bilgileri yeni parçaya aktarılmadı; gerekiyorsa Parça bilgileri bölümünde girin.");

        var plan = new Plan(PlanKind.AddSeamAllowance, PlanClass.Geometry, c,
            WithUnitNote($"{name} parçasının çevresine {MmCm(mm)} dikiş payı verilecek; sonuç yeni bir parça olarak eklenir, kaynak parça değişmez."),
            stamp, Doc.Clone(), edited)
        {
            Ghost = Scene(GhostStyle.Preview, [Outline(created)], Array.Empty<GhostLabel>()),
            Caveats = caveats,
            ResultText = $"Dikiş payı parçası eklendi: {QuoteFull(OneLine(created.Name, 120))}. Kaynak parça korundu.",
            ActionName = "Dikiş payı",
            TargetPieceId = piece.Id,
            CreatedPieceId = newId,
            NeedsSelectedPiece = true,
            AddsPiece = true,
        };
        return Of(plan);
    }

    /// <summary>The engine's own sentence on one line, without the framework's "(Parameter '…')" suffix, ending with a full stop.</summary>
    private static string EngineReason(ArgumentException ex)
    {
        var text = ex.Message ?? "";
        if (ex.ParamName is { Length: > 0 } param)
        {
            var suffix = $" (Parameter '{param}')";
            if (text.EndsWith(suffix, StringComparison.Ordinal)) text = text[..^suffix.Length];
        }
        text = OneLine(text, 400);
        if (text.Length == 0) return "hesap bu konturu kabul etmedi.";
        // Contour validation shared with other tools speaks English; the box is the beginner's path, so say it in Turkish.
        if (EnglishContourReasons.TryGetValue(text, out var turkish)) return turkish;
        if (!Regex.IsMatch(text, "[çğıöşüÇĞİÖŞÜ]", RegexOptions.CultureInvariant)) return "parçanın konturu bu hesap için uygun değil.";
        return text.EndsWith('.') || text.EndsWith('…') ? text : text + ".";
    }

    private static readonly Dictionary<string, string> EnglishContourReasons = new(StringComparer.Ordinal)
    {
        ["A closed contour needs at least three distinct vertices."] = "parçada en az üç ayrı köşe olmalı.",
        ["A closed contour contains repeated vertices."] = "parçada üst üste gelen tekrarlı köşeler var.",
        ["A closed contour must have nonzero area."] = "parçanın alanı yok; köşeleri aynı çizgi üzerinde.",
        ["A closed contour must not cross or overlap itself."] = "parçanın kenarları birbirini kesiyor ya da üst üste biniyor.",
    };

    /// <summary>A button that fills "dikiş payı penceresi 10 mm": the hand-off to the Tekstil araçları window on the seam tab with the value.</summary>
    private static RefusalButton SeamWindowButton(double mm)
    {
        var value = N(mm);
        // Three decimals after a comma read as a thousands group ("1,125"); the window then opens without the value.
        var fill = Regex.IsMatch(value, @",\d{3}$", RegexOptions.CultureInvariant) ? "dikiş payı penceresi" : $"dikiş payı penceresi {value} mm";
        return new RefusalButton("Dikiş payı penceresini aç", fill);
    }
}
