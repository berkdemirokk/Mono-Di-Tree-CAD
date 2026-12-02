using TekstilCAD.Core.Commands;
using TekstilCAD.Core.Guide;

namespace TekstilCAD.Tests.Guide;

// Acceptance checks for plan item 3.7 (docs/BITIRME_PLANI.md, "Rehberin devamı: ad ver, dikiş payı, çıktı al"), written before
// the code. The journey continues after the six existing first steps with, in this order: name the piece, give it a seam allowance,
// take an output. These checks are never weakened to make an implementation pass.
//
// ASSUMED API (does not exist yet; the implementation must add exactly this or update these checks with a reviewer):
//   enum FirstStep        { ...existing six (0-5)..., NamePiece = 6, AddSeamAllowance = 7, Export = 8 }
//   enum FirstStepEvent   { ...existing (0-6, Dismissed = 6 keeps its value)..., PieceRenamed, SeamAllowanceAdded, ExportCompleted }
//   FirstStepsTracker.Total == 9; labels "Parçaya ad verin", "Dikiş payı verin", "Çıktı alın";
//   stable stored ids (DoneIds / FromParts / JSON) "name", "seam", "export".
//   GuideSituation.NextFirstStep : FirstStep?  (init; the window fills it from FirstStepsTracker.NextPending).
//   Default null keeps every existing guide answer exactly as it is today.
//
// Existing checks that the implementation must extend (not weaken) once the API exists: GuideRulesTests.Rule_order_is_pinned (new
// ids), GuideRulesTests.Table_has_at_least_sixty_situations_and_touches_every_rule (rows for the new rules) and
// GuideRulesTests.AllSituations (enumerate NextFirstStep so the new rules are reachable).
public sealed class GuideContinuationTests
{
    private const string RenameExample = "adı ön beden olsun";
    private const string SeamExample = "1 cm dikiş payı";
    private const string OutputExample = "a4 pdf yap";

    private static readonly FirstStepEvent[] FirstSix =
    [
        FirstStepEvent.PieceDrawn, FirstStepEvent.SizeChanged, FirstStepEvent.PieceMoved,
        FirstStepEvent.UndoDone, FirstStepEvent.ProjectSaved, FirstStepEvent.ProjectReopened,
    ];

    private static readonly FirstStepEvent[] NewEvents =
    [
        FirstStepEvent.PieceRenamed, FirstStepEvent.SeamAllowanceAdded, FirstStepEvent.ExportCompleted,
    ];

    private static FirstStepsTracker Apply(FirstStepsTracker t, params FirstStepEvent[] events) =>
        events.Aggregate(t, (s, e) => s.Observe(e));

    private static FirstStepsTracker SixDone => Apply(FirstStepsTracker.Fresh, FirstSix);

    // ===================================================================================== checklist (FirstStepsTracker)

    [Fact]
    public void The_list_has_nine_items_the_six_existing_first_in_their_order_then_the_three_new_ones()
    {
        Assert.Equal(9, FirstStepsTracker.Total);
        Assert.Equal(
            [
                "Parça çizin", "Ölçüsünü değiştirin", "Parçayı taşıyın", "Son işlemi geri alın", "Projeyi kaydedin",
                "Kaydettiğiniz dosyayı yeniden açın", "Parçaya ad verin", "Dikiş payı verin", "Çıktı alın",
            ],
            FirstStepsTracker.AllLabels);
        Assert.Equal(6, (int)FirstStep.NamePiece);
        Assert.Equal(7, (int)FirstStep.AddSeamAllowance);
        Assert.Equal(8, (int)FirstStep.Export);
        Assert.Equal(9, Enum.GetValues<FirstStep>().Length);
        Assert.Equal("Parçaya ad verin", FirstStepsTracker.LabelOf(FirstStep.NamePiece));
        Assert.Equal("Dikiş payı verin", FirstStepsTracker.LabelOf(FirstStep.AddSeamAllowance));
        Assert.Equal("Çıktı alın", FirstStepsTracker.LabelOf(FirstStep.Export));
    }

    [Fact]
    public void Fresh_heading_counts_nine()
    {
        Assert.Equal("İlk adımlar 0/9", FirstStepsTracker.Fresh.Heading);
        Assert.Equal(FirstStep.DrawPiece, FirstStepsTracker.Fresh.NextPending);
    }

    [Theory]
    [InlineData(FirstStepEvent.PieceRenamed, FirstStep.NamePiece)]
    [InlineData(FirstStepEvent.SeamAllowanceAdded, FirstStep.AddSeamAllowance)]
    [InlineData(FirstStepEvent.ExportCompleted, FirstStep.Export)]
    public void Each_new_event_ticks_exactly_its_item(FirstStepEvent observed, FirstStep expected)
    {
        var t = FirstStepsTracker.Fresh.Observe(observed);
        Assert.Equal(1, t.DoneCount);
        foreach (var step in Enum.GetValues<FirstStep>())
        {
            Assert.Equal(step == expected, t.IsDone(step));
        }
        Assert.Equal("İlk adımlar 1/9", t.Heading);
        Assert.True(t.IsVisible);
        Assert.False(t.HasTriedEditing);
    }

    [Fact]
    public void Only_the_real_action_ticks_a_new_item()
    {
        // Drawing, resizing, moving, undoing, saving, reopening or hiding never tick name, seam allowance or output.
        var everyOld = Enum.GetValues<FirstStepEvent>().Except(NewEvents).ToArray();
        var t = Apply(FirstStepsTracker.Fresh, everyOld);
        Assert.False(t.IsDone(FirstStep.NamePiece));
        Assert.False(t.IsDone(FirstStep.AddSeamAllowance));
        Assert.False(t.IsDone(FirstStep.Export));
        // And each new event ticks only its own item, even on top of everything else.
        Assert.True(t.Observe(FirstStepEvent.PieceRenamed).IsDone(FirstStep.NamePiece));
        Assert.False(t.Observe(FirstStepEvent.PieceRenamed).IsDone(FirstStep.AddSeamAllowance));
        Assert.False(t.Observe(FirstStepEvent.SeamAllowanceAdded).IsDone(FirstStep.Export));
        Assert.False(t.Observe(FirstStepEvent.ExportCompleted).IsDone(FirstStep.NamePiece));
    }

    [Fact]
    public void After_the_six_existing_steps_the_list_stays_visible_at_six_of_nine_and_naming_is_next()
    {
        var t = SixDone;
        Assert.Equal(6, t.DoneCount);
        Assert.Equal("İlk adımlar 6/9", t.Heading);
        Assert.False(t.IsComplete);
        Assert.True(t.IsVisible);
        Assert.Equal(FirstStep.NamePiece, t.NextPending);
    }

    [Fact]
    public void NextPending_walks_name_then_seam_allowance_then_output_then_nothing()
    {
        var t = SixDone;
        foreach (var (e, next) in new (FirstStepEvent, FirstStep?)[]
        {
            (FirstStepEvent.PieceRenamed, FirstStep.AddSeamAllowance),
            (FirstStepEvent.SeamAllowanceAdded, FirstStep.Export),
            (FirstStepEvent.ExportCompleted, null),
        })
        {
            t = t.Observe(e);
            Assert.Equal(next, t.NextPending);
        }
        Assert.Equal(9, t.DoneCount);
        Assert.True(t.IsComplete);
        Assert.False(t.IsVisible);
        Assert.Equal("İlk adımlar 9/9", t.Heading);
    }

    [Fact]
    public void Six_existing_steps_alone_no_longer_complete_or_hide_the_list()
    {
        Assert.False(SixDone.IsComplete);
        Assert.True(SixDone.IsVisible);
        Assert.True(Apply(SixDone, NewEvents).IsComplete);
    }

    [Fact]
    public void New_items_tick_in_any_order_and_without_the_earlier_steps_like_the_existing_independent_items()
    {
        // Only "reopen" depends on "save"; the three new items depend on nothing, so an output taken first still counts.
        var independent = FirstSix.Take(5).Concat(NewEvents).ToArray();
        var expected = Apply(FirstStepsTracker.Fresh, independent);
        Assert.Equal(8, expected.DoneCount);
        var rng = new Random(37);
        for (var i = 0; i < 300; i++)
        {
            Assert.Equal(expected, Apply(FirstStepsTracker.Fresh, independent.OrderBy(_ => rng.Next()).ToArray()));
        }
        var outputFirst = FirstStepsTracker.Fresh.Observe(FirstStepEvent.ExportCompleted);
        Assert.True(outputFirst.IsDone(FirstStep.Export));
        Assert.Equal(FirstStep.DrawPiece, outputFirst.NextPending);
    }

    [Fact]
    public void Undoing_after_a_rename_or_seam_allowance_never_unticks_them()
    {
        // Same rule as every existing item: undo is itself a step and a done item never becomes undone.
        var t = Apply(SixDone, FirstStepEvent.PieceRenamed, FirstStepEvent.SeamAllowanceAdded);
        var after = Apply(t, FirstStepEvent.UndoDone, FirstStepEvent.UndoDone, FirstStepEvent.ProjectReopened);
        Assert.True(after.IsDone(FirstStep.NamePiece));
        Assert.True(after.IsDone(FirstStep.AddSeamAllowance));
        Assert.Equal(8, after.DoneCount);
        foreach (var e in Enum.GetValues<FirstStepEvent>())
        {
            Assert.True(after.Observe(e).DoneCount >= after.DoneCount);
        }
    }

    [Fact]
    public void New_events_are_idempotent_and_keep_the_instance()
    {
        foreach (var e in NewEvents)
        {
            var once = SixDone.Observe(e);
            Assert.Same(once, once.Observe(e));
            Assert.Equal(7, once.DoneCount);
        }
    }

    [Fact]
    public void Dismissing_keeps_counting_the_new_items()
    {
        var t = Apply(SixDone, FirstStepEvent.Dismissed, FirstStepEvent.PieceRenamed);
        Assert.True(t.IsDismissed);
        Assert.False(t.IsVisible);
        Assert.True(t.IsDone(FirstStep.NamePiece));
    }

    [Fact]
    public void Stored_ids_for_the_new_items_are_name_seam_export_and_round_trip()
    {
        var all = Apply(FirstStepsTracker.Fresh, [.. FirstSix, .. NewEvents]);
        Assert.Equal(["draw", "size", "move", "undo", "save", "reopen", "name", "seam", "export"], all.DoneIds);
        Assert.Equal(all, FirstStepsTracker.FromParts(all.DoneIds, false));
        Assert.Equal(all, FirstStepsTracker.FromJson(all.ToJson()));
        Assert.True(all.ToJson().Length <= FirstStepsTracker.MaxJsonLength);

        Assert.True(FirstStepsTracker.FromParts(["name"], false).IsDone(FirstStep.NamePiece));
        Assert.True(FirstStepsTracker.FromParts(["seam"], false).IsDone(FirstStep.AddSeamAllowance));
        Assert.True(FirstStepsTracker.FromParts(["export"], false).IsDone(FirstStep.Export));
    }

    [Fact]
    public void Every_reachable_state_of_all_nine_items_round_trips()
    {
        var events = FirstSix.Concat(NewEvents).ToArray();
        var seen = new HashSet<string>();
        for (var subset = 0; subset < 1 << events.Length; subset++)
        {
            for (var dismiss = 0; dismiss < 2; dismiss++)
            {
                var t = FirstStepsTracker.Fresh;
                for (var i = 0; i < events.Length; i++)
                {
                    if ((subset & (1 << i)) != 0)
                    {
                        t = t.Observe(events[i]);
                    }
                }
                if (dismiss == 1)
                {
                    t = t.Observe(FirstStepEvent.Dismissed);
                }
                var json = t.ToJson();
                Assert.True(json.Length <= FirstStepsTracker.MaxJsonLength, json);
                Assert.Equal(t, FirstStepsTracker.FromJson(json));
                Assert.Equal(t, FirstStepsTracker.FromParts(t.DoneIds, t.IsDismissed));
                seen.Add(json);
            }
        }
        // 2^9 subsets applied in list order: "reopen" counts only with "save" (2^9 - 2^7 distinct masks), with and without dismissal.
        Assert.Equal(2 * ((1 << 9) - (1 << 7)), seen.Count);
    }

    [Fact]
    public void A_preferences_file_written_before_the_new_items_still_loads_its_six_ticks()
    {
        // ui.json files written by the six-item version must keep their progress (not fall back to a fresh list).
        var old = FirstStepsTracker.FromJson("{\"v\":1,\"done\":[\"draw\",\"size\",\"move\",\"undo\",\"save\",\"reopen\"],\"hidden\":false}");
        Assert.Equal(6, old.DoneCount);
        Assert.Equal(FirstStep.NamePiece, old.NextPending);
        Assert.Equal("İlk adımlar 6/9", old.Heading);
        var oldParts = FirstStepsTracker.FromParts(["draw", "size", "move", "undo", "save", "reopen"], false);
        Assert.Equal(old, oldParts);
    }

    // ===================================================================================== "Sıradaki adım" (GuideRules)

    // The situation right after the six existing steps: the saved file was reopened, nothing is unsaved, a piece is selected.
    private static GuideSituation Ready(FirstStep? next, bool canResize = false) => new()
    {
        PieceCount = 2,
        HasSelectedPiece = true,
        SelectedCanResize = canResize,
        FilePathKnown = true,
        HasUnsavedChanges = false,
        HasTriedEditing = true,
        NextFirstStep = next,
    };

    public static TheoryData<FirstStep, string> Continuation => new()
    {
        { FirstStep.NamePiece, RenameExample },
        { FirstStep.AddSeamAllowance, SeamExample },
        { FirstStep.Export, OutputExample },
    };

    [Theory]
    [MemberData(nameof(Continuation))]
    public void Next_step_suggests_the_typable_example_once_the_earlier_steps_are_done(FirstStep next, string example)
    {
        foreach (var canResize in new[] { false, true })
        {
            var step = GuideRules.NextStep(Ready(next, canResize));
            Assert.Equal(example, step.SuggestedCommand);
            Assert.Contains(example, step.Sentence, StringComparison.Ordinal);
            Assert.EndsWith(".", step.Sentence);
            Assert.NotEqual("selected-saved", step.Id);
        }
    }

    [Fact]
    public void The_three_suggestions_come_in_order_and_are_distinct_rules()
    {
        var steps = new[] { FirstStep.NamePiece, FirstStep.AddSeamAllowance, FirstStep.Export }
            .Select(next => GuideRules.NextStep(Ready(next))).ToArray();
        Assert.Equal([RenameExample, SeamExample, OutputExample], steps.Select(s => s.SuggestedCommand));
        Assert.Equal(3, steps.Select(s => s.Id).Distinct(StringComparer.Ordinal).Count());
        Assert.Equal(3, steps.Select(s => s.Sentence).Distinct(StringComparer.Ordinal).Count());
        // Each one is a documented row of the rule table, so the guide's copy checks cover it.
        foreach (var step in steps)
        {
            var rule = Assert.Single(GuideRules.Rules, r => r.Id == step.Id);
            Assert.Equal(step.Sentence, rule.Sentence);
            Assert.Equal(step.SuggestedCommand, rule.SuggestedCommand);
        }
    }

    [Theory]
    [MemberData(nameof(Continuation))]
    public void Every_suggested_example_is_a_command_the_real_parser_accepts(FirstStep next, string example)
    {
        var step = GuideRules.NextStep(Ready(next));
        var context = new ParserContext(["Parça 1", "Parça 2"]);
        foreach (var typed in new[] { step.SuggestedCommand!, example })
        {
            var parsed = CommandParser.Parse(typed, context);
            Assert.True(parsed.IsCommand, $"'{typed}' was not understood: {parsed}");
            Assert.False(parsed.UnitAssumed, typed);
            switch (next)
            {
                case FirstStep.NamePiece:
                    Assert.Equal("ön beden", Assert.IsType<RenameCommand>(parsed.Command).Name);
                    break;
                case FirstStep.AddSeamAllowance:
                    var seam = Assert.IsType<HandoffCommand>(parsed.Command);
                    Assert.Equal(HandoffTarget.TextileTools, seam.Target);
                    Assert.Equal(2, seam.Tab);
                    Assert.Equal(10d, seam.Value);
                    break;
                case FirstStep.Export:
                    Assert.Equal(HandoffTarget.ExportSelectedA4, Assert.IsType<HandoffCommand>(parsed.Command).Target);
                    break;
            }
        }
    }

    [Theory]
    [MemberData(nameof(Continuation))]
    public void Nothing_more_urgent_is_pushed_aside(FirstStep next, string example)
    {
        var ready = Ready(next);
        Assert.StartsWith("pending-preview", GuideRules.NextStep(ready with { HasPendingPreview = true }).Id);
        Assert.StartsWith("drawing-", GuideRules.NextStep(ready with { HasPendingDrawing = true, ActiveToolName = "Dikdörtgen" }).Id);
        Assert.Equal("recovery-notice", GuideRules.NextStep(ready with { HasRecoveryNotice = true }).Id);
        Assert.Equal("import-review", GuideRules.NextStep(ready with { HasSelectedPiece = false, ImportedWithWarnings = true }).Id);
        // Unsaved work after editing is still saved first; the continuation comes back once it is saved.
        Assert.Equal("save-changes", GuideRules.NextStep(ready with { HasUnsavedChanges = true }).Id);
        Assert.Equal("save-first-time", GuideRules.NextStep(ready with { HasUnsavedChanges = true, FilePathKnown = false }).Id);
        Assert.Equal("tool-leave", GuideRules.NextStep(ready with { ActiveToolName = "Dikdörtgen" }).Id);
        Assert.Equal("empty-project", GuideRules.NextStep(ready with { PieceCount = 0, IsEmptyProject = true }).Id);
        Assert.Equal(example, GuideRules.NextStep(ready).SuggestedCommand);
    }

    [Theory]
    [MemberData(nameof(Continuation))]
    public void Without_a_selected_piece_the_example_is_not_offered(FirstStep next, string example)
    {
        // All three commands act on the selected piece; filling the box with a command that would be refused sends the person in a
        // circle (the same reason "genişliği 95 yap" waits for a resizable selection). The person is told to pick a piece first.
        var step = GuideRules.NextStep(Ready(next) with { HasSelectedPiece = false });
        Assert.NotEqual(example, step.SuggestedCommand);
        Assert.DoesNotContain(example, step.Sentence, StringComparison.Ordinal);
        Assert.Equal("pick-piece", step.Id);
    }

    [Fact]
    public void Existing_answers_do_not_change_until_the_six_existing_steps_are_done()
    {
        // Every pinned situation of GuideRulesTests keeps its exact rule when the window also reports any of the first six items, or
        // nothing, as the next pending one. (Null is what a situation built without the new property carries.)
        FirstStep?[] earlier = [null, FirstStep.DrawPiece, FirstStep.ChangeSize, FirstStep.MovePiece, FirstStep.Undo, FirstStep.Save, FirstStep.ReopenFile];
        var rows = 0;
        foreach (var row in GuideRulesTests.Situations)
        {
            var situation = (GuideSituation)row[1];
            var expectedId = (string)row[2];
            foreach (var next in earlier)
            {
                var step = GuideRules.NextStep(situation with { NextFirstStep = next });
                Assert.True(expectedId == step.Id, $"{row[0]} with next={next?.ToString() ?? "null"}: expected {expectedId}, got {step.Id}");
            }
            rows++;
        }
        Assert.True(rows >= 60);
        // The state the existing six-step journey ends in keeps today's sentence.
        Assert.Equal("selected-saved", GuideRules.NextStep(Ready(FirstStep.ReopenFile)).Id);
    }

    [Fact]
    public void When_all_nine_are_done_the_guide_goes_back_to_its_ordinary_suggestions()
    {
        Assert.Equal("selected-saved", GuideRules.NextStep(Ready(null)).Id);
        Assert.Equal("selected-saved", GuideRules.NextStep(Ready(null, canResize: true)).Id);
    }

    [Fact]
    public void A_default_situation_reports_no_next_first_step()
    {
        Assert.Null(new GuideSituation().NextFirstStep);
    }
}
