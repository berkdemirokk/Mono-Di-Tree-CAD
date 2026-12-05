using TekstilCAD.Core;
using TekstilCAD.Core.Commands;

namespace TekstilCAD.Tests;

// Plan item 3.8, planner half of the implementation: with DocumentView.SimpleView the two tools hidden from the simple view are refused
// with a sentence that says they are experimental and where they are; without it (detailed view, iPhone, other callers) they still
// hand off to their window. The window path is checked by SimpleViewVerification.Experimental.cs.
public sealed class SimpleViewHiddenToolPlanTests
{
    private static readonly Guid Epoch = new("21111111-2222-3333-4444-555555555555");

    private static PlanResult PlanText(string text, bool simpleView)
    {
        var view = new DocumentView(new ProjectDocument(), Epoch) { SimpleView = simpleView };
        return CommandPlanner.Plan(CommandParser.Parse(text, new ParserContext([])), view, Selection.None);
    }

    [Theory]
    [InlineData("makine dosyası hazırla")]
    [InlineData("simülatörü aç")]
    [InlineData("elbise isteği yaz")]
    [InlineData("kalıp isteği hazırla")]
    public void SimpleView_RefusesTheHiddenTools_AndNamesTheDetailedView(string text)
    {
        var result = PlanText(text, simpleView: true);
        Assert.Null(result.Plan);
        Assert.NotNull(result.Refusal);
        Assert.False(result.Refusal!.IsQuestion);
        Assert.Contains("deneysel", result.Refusal.Message, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("Ayrıntılı görünüm", result.Refusal.Message, StringComparison.Ordinal);
        Assert.Contains(result.Refusal.Buttons, b => b.Label == "Ayrıntılı görünüm");
        Assert.False(TurkishText.ContainsForbiddenWord(result.Refusal.Message));
    }

    [Theory]
    [InlineData("makine dosyası hazırla", HandoffTarget.MachineCenter)]
    [InlineData("simülatörü aç", HandoffTarget.MachineCenter)]
    [InlineData("elbise isteği yaz", HandoffTarget.DesignRequest)]
    [InlineData("kalıp isteği hazırla", HandoffTarget.DesignRequest)]
    public void DetailedView_StillHandsOffToTheWindow(string text, HandoffTarget target)
    {
        var result = PlanText(text, simpleView: false);
        Assert.Null(result.Refusal);
        Assert.Equal(PlanKind.Window, result.Plan!.Kind);
        Assert.Equal(target, Assert.IsType<HandoffCommand>(result.Plan.Command).Target);
    }

    [Theory]
    [InlineData("makine dosyası hazırla", false)]
    [InlineData("hakkında", false)]
    [InlineData("hakkında", true)]
    [InlineData("120 x 80 dikdörtgen", false)]
    [InlineData("120 x 80 dikdörtgen", true)]
    public void PlanFromOneView_IsStaleInTheOther(string text, bool previewedInSimpleView)
    {
        // A plan previewed in the detailed view must not run after a switch to the simple view (and vice versa): the view is a stamp fact.
        var document = new ProjectDocument();
        DocumentView View(bool simple) => new(document, Epoch) { SimpleView = simple, UndoCount = 2 };
        var plan = CommandPlanner.Plan(CommandParser.Parse(text, new ParserContext([])), View(previewedInSimpleView), Selection.None).Plan;
        Assert.NotNull(plan);
        Assert.Equal(StampState.Current, plan!.Stamp.Check(View(previewedInSimpleView), Selection.None));
        Assert.NotEqual(StampState.Current, plan.Stamp.Check(View(!previewedInSimpleView), Selection.None));
        Assert.False(plan.Stamp.IsCurrent(View(!previewedInSimpleView), Selection.None));
    }

    [Theory]
    [InlineData("tekstil araçları")]
    [InlineData("dışa aktar")]
    [InlineData("iplik yönü")]
    public void SimpleView_KeepsOtherHandOffs(string text)
    {
        // Experimental but not hidden: the simple view still offers them (with the label on the "Tüm araçlar" page).
        var result = PlanText(text, simpleView: true);
        Assert.True(result.Plan is not null || result.Refusal?.Message.Contains("deneysel", StringComparison.OrdinalIgnoreCase) == false,
            $"“{text}”: {result.Refusal?.Message}");
    }
}
