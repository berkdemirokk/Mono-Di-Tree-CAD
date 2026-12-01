using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Patterns;

namespace TekstilCAD.Tests.Commands;

/// <summary>The command box speaks Turkish even when the shared contour validation refuses in English.</summary>
public sealed class SeamAllowanceEngineReasonTests
{
    // A symmetric bow tie has zero signed area (refused as "no area"); the asymmetric one crosses itself with a nonzero area.
    [Theory]
    [InlineData(100.0, "alanı yok")]
    [InlineData(40.0, "kesiyor")]
    public void InvalidClosedPieceIsRefusedWithATurkishReasonAndTheWindowButton(double lastY, string expected)
    {
        var bowTie = new PatternPiece { Name = "Kelebek", Closed = true, Points = [new(0, 0), new(100, 100), new(100, 0), new(0, lastY)] };
        var doc = new ProjectDocument { Pieces = [bowTie] };
        var before = doc.Clone();
        var view = new DocumentView(doc, Guid.NewGuid()) { SeamAllowance = PatternTools.Offset };

        var result = CommandPlanner.Plan(CommandParser.Parse("1 cm dikiş payı", new ParserContext(["Kelebek"])), view, Selection.Of(bowTie.Id));

        var refusal = PlannerTestData.Refused(result);
        Assert.DoesNotContain("contour", refusal.Message, StringComparison.OrdinalIgnoreCase);
        Assert.Contains(expected, refusal.Message, StringComparison.Ordinal);
        Assert.Contains(refusal.Buttons, b => b.FillText.StartsWith("dikiş payı penceresi", StringComparison.Ordinal));
        Assert.True(DocumentSession.ContentEquals(before, doc));
    }
}
