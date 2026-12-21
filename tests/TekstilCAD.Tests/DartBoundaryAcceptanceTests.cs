using System.Text;
using System.Text.Json.Nodes;
using TekstilCAD.Core;
using TekstilCAD.Grading;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Tests;

public sealed class DartBoundaryAcceptanceTests
{
    private static (PatternPiece Piece, int Edge) Recess(bool reversed)
    {
        var piece = new PatternPiece
        {
            Name = "Dar girintili ön beden",
            Points = [new(0, 0), new(100, 0), new(100, 100), new(0, 100),
                      new(0, 44), new(48, 44), new(48, 43), new(0, 43)]
        };
        if (reversed) piece.Points.Reverse();
        return (piece, reversed ? 6 : 0);
    }

    private static ProjectDocument ExistingDart(bool reversed)
    {
        var (piece, edge) = Recess(reversed);
        piece.Darts = [new DartMark { EdgeIndex = edge, StartFraction = .4, EndFraction = .6, DepthMm = 80 }];
        return new ProjectDocument { Pieces = [piece] };
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void CannotAddLegThatLeavesAndReentersContourBetweenSamples(bool reversed)
    {
        var (piece, edge) = Recess(reversed);
        // The left leg crosses a 1 mm recess between the former y=40 and y=45 probes.
        Assert.True(Geometry.PointInPolygon(new Point2(50, 80), piece.Points));
        Assert.False(Geometry.PointInPolygon(new Point2(45.4375, 43.5), piece.Points));
        Assert.ThrowsAny<ArgumentException>(() => DartTools.AddDart(piece, edge, .4, .6, 80));
        Assert.Null(piece.Darts);
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void ExistingDartWithOutsideLegFailsValidation(bool reversed)
        => Assert.Throws<InvalidDataException>(() => ProjectStorage.Validate(ExistingDart(reversed)));

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void ExistingDartWithOutsideLegCannotBeSaved(bool reversed)
        => Assert.Throws<InvalidDataException>(() => ProjectStorage.SerializeProject(ExistingDart(reversed)));

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void PreviouslySavedVersionTenDartWithOutsideLegCannotBeOpened(bool reversed)
    {
        // Start from a readable document so validation on write cannot mask a broken reader.
        var (piece, edge) = Recess(reversed);
        var valid = DartTools.AddDart(piece, edge, .4, .6, 30);
        var json = ProjectStorage.SerializeProject(new ProjectDocument { Pieces = [valid] });
        var root = JsonNode.Parse(json)!;
        Assert.Equal(10, root[0]!.GetValue<int>());
        root[1]!["Pieces"]![0]!["Darts"]![0]!["DepthMm"] = 80;
        var bytes = Encoding.UTF8.GetBytes(root.ToJsonString());
        Assert.Throws<InvalidDataException>(() => ProjectStorage.DeserializeProject(bytes));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void NarrowerDartClearingSameRecessRoundTrips(bool reversed)
    {
        var (piece, edge) = Recess(reversed);
        var marked = DartTools.AddDart(piece, edge, .48, .52, 80);
        var document = new ProjectDocument { Pieces = [marked] };
        ProjectStorage.Validate(document);
        var json = ProjectStorage.SerializeProject(document);
        var reopened = ProjectStorage.DeserializeProject(Encoding.UTF8.GetBytes(json));
        Assert.True(DocumentSession.ContentEquals(document, reopened));
        Assert.Equal(new Point2(50, 80), DartTools.GetLegs(marked, Assert.Single(marked.Darts!)).Apex);
    }
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void GradingRejectsARecessMovedAcrossALeg(bool reversed)
    {
        var (piece, edge) = Recess(reversed);
        var original = DartTools.AddDart(piece, edge, .48, .52, 80);
        var increments = piece.Points.Select(p => new Point2(p.X == 48 ? 1.5 : 0, 0)).ToArray();
        Assert.Throws<InvalidDataException>(() => GradingEngine.Generate(original, increments, 1, "38"));
        Assert.Single(GradingEngine.Generate(original, increments, -1, "34").Darts!);
    }
}
