using System.Reflection;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Patterns;

namespace TekstilCAD.Tests;

// Stage 3.5 of docs/BITIRME_PLANI.md, written test-first by a different session than the one that implements it.
//
// ASSUMED API (does not exist yet; the implementer matches it):
//
//     public Func<PatternPiece, double, CancellationToken, PatternPiece>? SeamAllowance { get; init; }   // on DocumentView
//
// Core cannot reference TekstilCAD.Patterns (Patterns references Core), so the window injects the offset engine:
//     new DocumentView(doc, epoch) { SeamAllowance = PatternTools.Offset }
// The provider gets the selected piece, the allowance in millimetres and a token, and returns the new piece (or throws
// ArgumentException with a Turkish reason when it refuses the contour). With a provider, "1 cm dikiş payı" plans a Core edit
// (preview, one undo step) that ADDS that piece and leaves the source alone; without one (iPhone, other callers) the plan stays
// the existing hand-off to the Tekstil araçları window.
//
// The property is set through reflection (WithSeamAllowance) only so that this test project still compiles before the API
// exists: until then these tests fail at run time with "DocumentView.SeamAllowance is missing". Once the property exists the
// helper may be replaced with the object initializer above; the assertions must not be weakened.
public class SeamAllowancePlanTests
{
    private static readonly Guid Epoch = new("11111111-2222-3333-4444-555555555555");

    private static readonly string[] UnchangedWords = ["değişmez", "değişmeyecek", "değişmeden", "korun", "aynen kal", "olduğu gibi kal"];

    private sealed class Recorder
    {
        public readonly List<(PatternPiece Piece, double Mm)> Calls = [];
        public Func<PatternPiece, double, CancellationToken, PatternPiece> Wrap(Func<PatternPiece, double, CancellationToken, PatternPiece> inner) =>
            (piece, mm, token) => { Calls.Add((piece.Clone(), mm)); return inner(piece, mm, token); };
    }

    private static DocumentView WithSeamAllowance(DocumentView view, Func<PatternPiece, double, CancellationToken, PatternPiece> provider)
    {
        var property = typeof(DocumentView).GetProperty("SeamAllowance", BindingFlags.Public | BindingFlags.Instance);
        Assert.True(property is not null, "DocumentView.SeamAllowance is missing (assumed API of stage 3.5, see the top of this file).");
        Assert.True(property!.PropertyType.IsAssignableFrom(typeof(Func<PatternPiece, double, CancellationToken, PatternPiece>)),
            $"DocumentView.SeamAllowance has type {property.PropertyType}; expected Func<PatternPiece, double, CancellationToken, PatternPiece>.");
        Assert.True(property.SetMethod is not null, "DocumentView.SeamAllowance needs an init (or set) accessor.");
        property.SetValue(view, provider);
        return view;
    }

    private static PatternPiece Rect(string name, double x, double y, double w, double h) => new()
    {
        Name = name, Closed = true, Points = [new(x, y), new(x + w, y), new(x + w, y + h), new(x, y + h)],
    };

    /// <summary>"Ön beden" 480 x 620 (selected in the tests) and "Kol", both closed, straight-edged and unmarked.</summary>
    private static ProjectDocument Doc() => new() { Pieces = [Rect("Ön beden", 20, 20, 480, 620), Rect("Kol", 600, 20, 200, 300)] };

    private static PlanResult PlanText(string text, DocumentView view, Selection selection) =>
        CommandPlanner.Plan(CommandParser.Parse(text, new ParserContext(view.Document.Pieces.Select(p => p.Name ?? "").ToList())), view, selection);

    private static DocumentView ProvidedView(ProjectDocument doc, Func<PatternPiece, double, CancellationToken, PatternPiece> provider) =>
        WithSeamAllowance(new DocumentView(doc, Epoch) { UndoCount = 3 }, provider);

    [Theory]
    [InlineData("1 cm dikiş payı")]
    [InlineData("dikiş payı 10 mm")]
    public void WithAProviderTheSeamCommandPlansOneCoreEditThatAddsTheOffsetPiece(string text)
    {
        var doc = Doc();
        var snapshot = doc.Clone();
        var source = snapshot.Pieces[0];
        var recorder = new Recorder();
        var view = ProvidedView(doc, recorder.Wrap(PatternTools.Offset));

        var result = PlanText(text, view, Selection.Of(source.Id));

        Assert.True(result.IsPlan, result.Refusal?.Code + ": " + result.Refusal?.Message);
        var plan = result.Plan!;
        Assert.NotEqual(PlanKind.Window, plan.Kind);
        Assert.Equal(PlanClass.Geometry, plan.Class);
        Assert.True(plan.AppliesInCore);
        Assert.True(plan.IsProjectEdit);
        Assert.False(plan.RequiresConfirmation);
        Assert.True(plan.AddsPiece);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc), "Planning must not change the live document.");

        // The provider was asked once for exactly 10 mm on the selected piece as it is.
        var call = Assert.Single(recorder.Calls);
        Assert.Equal(10, call.Mm);
        Assert.Equal(source.Id, call.Piece.Id);
        Assert.Equal(source.Points, call.Piece.Points);

        // The preview states the amount and that the source stays.
        Assert.Contains("10 mm", plan.Preview, StringComparison.Ordinal);
        Assert.Contains("Ön beden", plan.Preview, StringComparison.Ordinal);
        Assert.True(UnchangedWords.Any(w => plan.Preview.Contains(w, StringComparison.Ordinal)), "Preview must say the source piece stays unchanged: " + plan.Preview);

        // The edited document: the source and the other piece bit-identical, plus exactly the engine's piece.
        var expected = PatternTools.Offset(source.Clone(), 10);
        var edited = plan.EditedDocument();
        Assert.NotNull(edited);
        Assert.Equal(snapshot.Pieces.Count + 1, edited!.Pieces.Count);
        Assert.NotNull(plan.CreatedPieceId);
        var created = edited.Pieces.Single(p => p.Id == plan.CreatedPieceId);
        Assert.DoesNotContain(snapshot.Pieces, p => p.Id == created.Id);
        Assert.True(created.Closed);
        Assert.Equal(expected.Points, created.Points);
        Assert.Equal(expected.Name, created.Name);
        Assert.StartsWith("Ön beden · dikiş payı", created.Name, StringComparison.Ordinal);
        var rest = edited.Clone();
        rest.Pieces.RemoveAll(p => p.Id == created.Id);
        Assert.True(DocumentSession.ContentEquals(snapshot, rest), "Every existing piece must stay bit-identical.");

        // The dashed canvas frame draws exactly the outline that will be added.
        Assert.Contains(plan.Ghost.Polygons, p => p.Closed && p.Points.SequenceEqual(expected.Points));

        // Applying writes exactly the edited document, once; a second application on the changed document is refused.
        var target = snapshot.Clone();
        plan.Apply(target);
        Assert.True(DocumentSession.ContentEquals(edited, target));
        Assert.ThrowsAny<InvalidOperationException>(() => plan.Apply(target));
        Assert.True(DocumentSession.ContentEquals(edited, target));
    }

    [Fact]
    public void WithAFakeProviderThePlanAddsExactlyWhatTheProviderReturned()
    {
        var doc = Doc();
        var snapshot = doc.Clone();
        var fake = new PatternPiece { Name = "Ön beden · dikiş payı 10 mm (sahte)", Closed = true, Points = [new(10, 10), new(510, 10), new(510, 650), new(10, 650)] };
        var view = ProvidedView(doc, (_, _, _) => fake.Clone());

        var plan = PlannerTestData.Ok(PlanText("1 cm dikiş payı", view, Selection.Of(snapshot.Pieces[0].Id)));

        var edited = plan.EditedDocument()!;
        var created = edited.Pieces.Single(p => p.Id == plan.CreatedPieceId);
        Assert.Equal(fake.Points, created.Points);
        Assert.Equal(fake.Name, created.Name);
        var rest = edited.Clone();
        rest.Pieces.RemoveAll(p => p.Id == created.Id);
        Assert.True(DocumentSession.ContentEquals(snapshot, rest));
    }

    [Fact]
    public void WithoutAProviderTheSeamCommandStaysTheWindowHandoff()
    {
        var doc = Doc();
        var view = new DocumentView(doc, Epoch) { UndoCount = 3 };

        var plan = PlannerTestData.Ok(PlanText("1 cm dikiş payı", view, Selection.Of(doc.Pieces[0].Id)));

        Assert.Equal(PlanKind.Window, plan.Kind);
        Assert.False(plan.AppliesInCore);
        Assert.Null(plan.EditedDocument());
        var hand = Assert.IsType<HandoffCommand>(plan.Command);
        Assert.Equal(HandoffTarget.TextileTools, hand.Target);
        Assert.Equal(2, hand.Tab);
        Assert.Equal(10, hand.Value);
    }

    [Fact]
    public void WithAProviderOtherCommandsAreUnaffected()
    {
        var doc = Doc();
        var recorder = new Recorder();
        var view = ProvidedView(doc, recorder.Wrap(PatternTools.Offset));

        var plan = PlannerTestData.Ok(PlanText("25 sağa taşı", view, Selection.Of(doc.Pieces[0].Id)));

        Assert.Equal(PlanKind.MovePiece, plan.Kind);
        Assert.Empty(recorder.Calls);
    }

    [Fact]
    public void WithoutASelectionTheSeamCommandIsRefusedAndTheProviderIsNotCalled()
    {
        var doc = Doc();
        var snapshot = doc.Clone();
        var recorder = new Recorder();
        var view = ProvidedView(doc, recorder.Wrap(PatternTools.Offset));

        var refusal = PlannerTestData.Refused(PlanText("1 cm dikiş payı", view, Selection.None));

        Assert.Equal(Refusals.NoSelection, refusal.Code);
        Assert.Empty(recorder.Calls);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc));
    }

    [Fact]
    public void AnOpenPieceIsRefusedWithATurkishReason()
    {
        var line = new PatternPiece { Name = "Çizgi", Closed = false, Points = [new(20, 20), new(170, 20)] };
        var doc = new ProjectDocument { Pieces = [line] };
        var snapshot = doc.Clone();
        var view = ProvidedView(doc, PatternTools.Offset);

        var refusal = PlannerTestData.Refused(PlanText("1 cm dikiş payı", view, Selection.Of(line.Id)));

        Assert.True(refusal.Message.Contains("kapalı", StringComparison.Ordinal) || refusal.Message.Contains("açık", StringComparison.Ordinal), refusal.Message);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc));
    }

    [Fact]
    public void APieceOnALockedLayerIsRefusedAndTheProviderIsNotCalled()
    {
        var doc = Doc();
        var locked = new Layer { Name = "Kilitli", Locked = true };
        PieceOperationTestData.WithLayers(doc, locked);
        doc.Pieces[0].LayerId = locked.Id;
        var snapshot = doc.Clone();
        var recorder = new Recorder();
        var view = ProvidedView(doc, recorder.Wrap(PatternTools.Offset));

        var refusal = PlannerTestData.Refused(PlanText("1 cm dikiş payı", view, Selection.Of(doc.Pieces[0].Id)));

        Assert.Equal(Refusals.LockedLayer, refusal.Code);
        Assert.Empty(recorder.Calls);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc));
    }

    [Fact]
    public void AnEngineRefusalShowsItsReasonAndOffersTheTextileToolsWindow()
    {
        const string reason = "Sahte motor: dar köşe dikiş payı sınırında kesilir; işlem uygulanmadı.";
        var doc = Doc();
        var snapshot = doc.Clone();
        var view = ProvidedView(doc, (_, _, _) => throw new ArgumentException(reason));

        var refusal = PlannerTestData.Refused(PlanText("1 cm dikiş payı", view, Selection.Of(doc.Pieces[0].Id)));

        Assert.Contains(reason, refusal.Message, StringComparison.Ordinal);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc));
        AssertOffersTextileTools(refusal, view, Selection.Of(doc.Pieces[0].Id));
    }

    [Fact]
    public void TheRealEngineRefusalOfASharpCornerIsPassedOn()
    {
        var sharp = new PatternPiece { Name = "Sivri", Closed = true, Points = [new(20, 20), new(520, 20), new(20, 120)] };
        var engine = Assert.ThrowsAny<ArgumentException>(() => PatternTools.Offset(sharp.Clone(), 10));
        var doc = new ProjectDocument { Pieces = [sharp] };
        var snapshot = doc.Clone();
        var view = ProvidedView(doc, PatternTools.Offset);

        var refusal = PlannerTestData.Refused(PlanText("1 cm dikiş payı", view, Selection.Of(sharp.Id)));

        Assert.Contains(engine.Message, refusal.Message, StringComparison.Ordinal);
        Assert.True(DocumentSession.ContentEquals(snapshot, doc));
        AssertOffersTextileTools(refusal, view, Selection.Of(sharp.Id));
    }

    /// <summary>One of the refusal's buttons, typed into the box with the same view, plans the Tekstil araçları window on the seam tab.</summary>
    private static void AssertOffersTextileTools(Refusal refusal, DocumentView view, Selection selection)
    {
        Assert.NotEmpty(refusal.Buttons);
        var opens = refusal.Buttons.Any(button =>
        {
            var result = PlanText(button.FillText, view, selection);
            return result.Plan is { Kind: PlanKind.Window, Command: HandoffCommand { Target: HandoffTarget.TextileTools, Tab: 2 } };
        });
        Assert.True(opens, "No refusal button opens the Tekstil araçları window on the seam tab: " + string.Join(" | ", refusal.Buttons.Select(b => b.FillText)));
    }
}
