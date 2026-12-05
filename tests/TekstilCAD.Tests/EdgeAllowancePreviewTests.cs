using TekstilCAD.Core;
using TekstilCAD.Patterns;

namespace TekstilCAD.Tests;

public sealed class EdgeAllowancePreviewTests
{
    [Fact]
    public void FoldSeamAndHemUseTheirOwnWidthsWithoutChangingSource()
    {
        var piece=new PatternPiece { Points=[new(0,0),new(100,0),new(100,100),new(0,100)] };
        var before=piece.Clone();
        var result=EdgeAllowancePreview.Create(piece,[0,10,20,10]);
        Assert.Equal(new Point2(-10,0),result[0]);Assert.Equal(new Point2(110,0),result[1]);
        Assert.Equal(new Point2(110,120),result[2]);Assert.Equal(new Point2(-10,120),result[3]);
        Assert.Equal(before.Points,piece.Points);
        Assert.Throws<NotSupportedException>(()=>((IList<Point2>)result)[0]=new(0,0));
    }

    [Fact]
    public void ReverseWindingPreservesTheSameGeometricBoundary()
    {
        var piece=new PatternPiece { Points=[new(0,0),new(0,100),new(100,100),new(100,0)] };
        var result=EdgeAllowancePreview.Create(piece,[10,20,10,0]);
        Assert.Equal(new Point2(-10,0),result[0]);Assert.Equal(new Point2(-10,120),result[1]);
        Assert.Equal(new Point2(110,120),result[2]);Assert.Equal(new Point2(110,0),result[3]);
    }

    [Fact]
    public void RejectsWrongWidthsUnsafeTransitionCurvesAndCancelledWork()
    {
        var piece=new PatternPiece { Points=[new(0,0),new(50,0),new(100,0),new(100,100),new(0,100)] };
        Assert.Throws<ArgumentException>(()=>EdgeAllowancePreview.Create(piece,[0,10,20]));
        Assert.Throws<ArgumentOutOfRangeException>(()=>EdgeAllowancePreview.Create(piece,[0,0,-1,0,0]));
        Assert.Throws<ArgumentException>(()=>EdgeAllowancePreview.Create(piece,[0,10,10,10,10]));
        piece.Curves=[];
        Assert.Throws<ArgumentException>(()=>EdgeAllowancePreview.Create(piece,[0,0,0,0,0]));
        piece.Curves=null;piece.Notches=[new NotchMark { VertexIndex=0,Position=new(0,0) }];
        Assert.Throws<ArgumentException>(()=>EdgeAllowancePreview.Create(piece,[0,0,0,0,0]));
        using var cts=new CancellationTokenSource();cts.Cancel();
        Assert.Throws<OperationCanceledException>(()=>EdgeAllowancePreview.Create(piece,[0,0,0,0,0],cts.Token));
    }

    [Fact]
    public void ConcaveContourProducesAClosedValidatedCandidate()
    {
        var piece=new PatternPiece { Points=[new(0,0),new(100,0),new(100,40),new(40,40),new(40,100),new(0,100)] };
        var result=EdgeAllowancePreview.Create(piece,[10,10,10,10,10,10]);
        Assert.Equal(new Point2[] { new(-10,-10),new(110,-10),new(110,50),new(50,50),new(50,110),new(-10,110) },result);
        Geometry.ValidateContour(result);
    }

    [Fact]
    public void ZeroWidthReturnsDetachedSourceEvenWithCollinearVertices()
    {
        var piece=new PatternPiece { Points=[new(0,0),new(50,0),new(100,0),new(100,100),new(0,100),new(0,0)] };
        var result=EdgeAllowancePreview.Create(piece,[0,0,0,0,0]);
        Assert.Equal(piece.Points.Take(5),result);
        piece.Points[0]=new(5,5);Assert.Equal(new Point2(0,0),result[0]);
    }

    [Fact]
    public void SlantedFoldAndFractionalAllowanceUsePerpendicularMillimeters()
    {
        var piece = new PatternPiece { Points = [new(0, 0), new(30, 40), new(-10, 70), new(-40, 30)] };
        var preview = EdgeAllowancePreview.Create(piece, [0, 12.5, 20, 10]);
        Point2[] expected = [new(-6, -8), new(37.5, 50), new(-18.5, 92), new(-62, 34)];
        for (var i = 0; i < expected.Length; i++)
            Assert.InRange(Geometry.Distance(expected[i], preview[i]), 0, 1e-10);
    }

    [Fact]
    public void RefusesDisplayPointsOfACurveDartsAndRecognizedAllowancePieces()
    {
        var piece = new PatternPiece { Points = [new(0, 0), new(100, 0), new(0, 100)] };
        double[] widths = [0, 10, 20];
        piece.Curves = [new CurveSegment.CubicBezier(new(0, 0), new(20, -5), new(80, -5), new(100, 0))];
        Assert.Throws<ArgumentException>(() => EdgeAllowancePreview.Create(piece, widths));
        piece.Curves = null;
        piece.Darts = [new DartMark { EdgeIndex = 0, StartFraction = 0.2, EndFraction = 0.3, DepthMm = 5 }];
        Assert.Throws<ArgumentException>(() => EdgeAllowancePreview.Create(piece, widths));
        piece.Darts = null;
        piece.Name = "Ön · dikiş payı 10 mm";
        Assert.Throws<ArgumentException>(() => EdgeAllowancePreview.Create(piece, widths));
    }

    [Fact]
    public void RefusesRepeatedClosureAndCollapsedConcavePocket()
    {
        var piece = new PatternPiece { Points = [new(0, 0), new(100, 0), new(0, 100), new(0, 0), new(0, 0)] };
        Assert.Throws<ArgumentException>(() => EdgeAllowancePreview.Create(piece, [0, 0, 0, 0]));
        piece.Points = [new(0, 0), new(100, 0), new(100, 100), new(60, 100), new(60, 50), new(40, 50), new(40, 100), new(0, 100)];
        Assert.Throws<ArgumentException>(() => EdgeAllowancePreview.Create(piece, [0, 0, 0, 10, 0, 10, 0, 0]));
    }

    [Fact]
    public void OversizedInputsFailBeforeGeometryIsCopied()
    {
        var piece=new PatternPiece { Points=Enumerable.Repeat(new Point2(0,0),Geometry.MaxValidatedContourVertices+2).ToList() };
        Assert.Throws<ArgumentException>(()=>EdgeAllowancePreview.Create(piece,[]));
    }
}
