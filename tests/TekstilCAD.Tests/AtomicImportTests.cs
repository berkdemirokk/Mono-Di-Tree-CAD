using TekstilCAD.Core;

namespace TekstilCAD.Tests;

public sealed class AtomicImportTests
{
    private static ProjectDocument Shape(string name) => new()
    {
        Name = name,
        Pieces = [new PatternPiece { Points = [new(0,0),new(10,0),new(0,10)], Closed = true }]
    };

    [Theory]
    [InlineData("validation")]
    [InlineData("capacity")]
    [InlineData("nested")]
    public void RejectedFirstEditPreservesTheWholePreviousSession(string failure)
    {
        var session = new DocumentSession(Shape("old"),maximumPoints:6);
        session.SelectedId = session.Document.Pieces.Single().Id;
        session.Execute(d => d.Name = "before");
        session.Execute(d => d.Name = "after");
        Assert.True(session.Undo());
        Assert.Equal(1,session.UndoCount);
        Assert.Equal(1,session.RedoCount);
        var document = session.Document;
        var id = session.SelectedId;
        var before = Shape("base");
        var after = before.Clone();
        after.Name = "marked";
        if (failure == "capacity")
        {
            after.Pieces.Add(Shape("extra").Pieces.Single());
            after.Pieces[0].Notches = [new NotchMark { VertexIndex=0,Position=new(0,0) }];
        }
        Assert.Throws<InvalidOperationException>(() => session.LoadWithInitialEdit(before,after,d =>
        {
            if (failure=="validation" && d.Name=="marked") throw new InvalidOperationException();
            if (failure=="nested") session.MarkSaved();
        }));
        Assert.Same(document,session.Document);
        Assert.Equal(id,session.SelectedId);
        Assert.Equal(2,session.CommittedEdits);
        Assert.True(session.IsDirty);
        Assert.True(session.Redo());
        Assert.Equal("after",session.Document.Name);
        Assert.True(session.Undo());
        Assert.True(session.Undo());
        Assert.False(session.IsDirty);
    }

    [Fact]
    public void SuccessfulImportStartsNewHistoryAndOwnsBothSnapshots()
    {
        var session = new DocumentSession(Shape("old"), maximumSnapshots:1);
        session.Execute(d=>d.Name="one");
        session.Execute(d=>d.Name="two");
        var losses=session.CapacityDiscardedSnapshots;
        var before=Shape("base");
        var after=before.Clone();
        after.Name="marked";
        var seen=new List<ProjectDocument>();
        session.LoadWithInitialEdit(before,after,seen.Add);
        Assert.Equal(2,seen.Count);
        foreach(var item in seen.Append(before).Append(after)) item.Pieces.Clear();
        Assert.Single(session.Document.Pieces);
        Assert.Equal("marked",session.Document.Name);
        Assert.Null(session.SelectedId);
        Assert.Equal(3,session.CommittedEdits);
        Assert.Equal(losses,session.CapacityDiscardedSnapshots);
        Assert.True(session.Undo());
        Assert.True(session.IsDirty);
        Assert.Single(session.Document.Pieces);
        Assert.Equal("base",session.Document.Name);
        Assert.False(session.Undo());
        Assert.True(session.Redo());
        Assert.Equal("marked",session.Document.Name);
    }
}
