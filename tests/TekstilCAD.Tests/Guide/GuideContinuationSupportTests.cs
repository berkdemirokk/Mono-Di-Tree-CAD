using System.Globalization;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Core.Guide;
using TekstilCAD.Patterns;

namespace TekstilCAD.Tests.Guide;

// Plan item 3.7 support: what the window relies on to tick "Dikiş payı verin" and to offer a rename that is never a no-op.
public sealed class GuideContinuationSupportTests
{
    private static PatternPiece Rect(string name) => new()
    {
        Name = name, Closed = true, Points = [new(0, 0), new(120, 0), new(120, 80), new(0, 80)],
    };

    private static T InCulture<T>(string culture, Func<T> action)
    {
        var (current, ui) = (CultureInfo.CurrentCulture, CultureInfo.CurrentUICulture);
        try
        {
            CultureInfo.CurrentCulture = CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo(culture);
            return action();
        }
        finally { (CultureInfo.CurrentCulture, CultureInfo.CurrentUICulture) = (current, ui); }
    }

    // ------------------------------------------------------------------ seam allowance names

    public static TheoryData<string, double> OffsetCases => new()
    {
        { "tr-TR", 10 }, { "tr-TR", 1.5 }, { "tr-TR", 0 }, { "tr-TR", 0.000001 }, { "tr-TR", 12.345678 },
        { "en-US", 10 }, { "en-US", 2.25 }, { "de-DE", 7.5 }, { "fr-FR", 3.75 }, { "ar-SA", 4.5 }, { "fa-IR", 6.5 },
        { "", 1.5 },
    };

    [Theory]
    [MemberData(nameof(OffsetCases))]
    public void Every_name_the_seam_allowance_tool_writes_is_recognised(string culture, double mm)
    {
        foreach (var source in new[] { "Parça 1", "ön beden · M", "", "Arka beden · dikiş payı 10 mm" })
        {
            var seam = InCulture(culture, () => PatternTools.Offset(Rect(source), mm));
            Assert.StartsWith(source + " · dikiş payı ", seam.Name, StringComparison.Ordinal);
            Assert.True(SeamAllowanceName.IsCreatedByOffset(seam.Name), $"{culture} {mm}: '{seam.Name}'");
        }
    }

    [Theory]
    [InlineData("Parça 1 · dikiş payı 10 mm")]
    [InlineData("Parça 1 · dikiş payı 0 mm")]
    [InlineData("Parça 1 · dikiş payı 1,5 mm")]
    [InlineData("Parça 1 · dikiş payı 1E-06 mm")]
    [InlineData("Parça 1 · dikiş payı istenen 10 mm, hesaplanan 10 mm")]
    [InlineData("Parça 1 · dikiş payı istenen 1,5 mm, hesaplanan 1,500001 mm")]
    [InlineData(" · dikiş payı 10 mm")]
    public void The_tool_s_suffix_forms_are_recognised(string name)
    {
        Assert.True(SeamAllowanceName.IsCreatedByOffset(name));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("Parça 1")]
    [InlineData("Parça 1 · dikiş payı 10 mm kopya")]          // a copy of a seam piece (PieceOperations.Duplicate)
    [InlineData("Parça 1 · dikiş payı 10 mm · M")]            // a graded size of a seam piece
    [InlineData("dikiş payı 10 mm")]                          // typed by a person, no tool separator
    [InlineData("Parça 1 - dikiş payı 10 mm")]
    [InlineData("Parça 1 · dikiş payı 1 cm")]
    [InlineData("Parça 1 · dikiş payı ekle")]
    [InlineData("Parça 1 · dikiş payı")]
    [InlineData("Parça 1 · Dikiş payı 10 mm")]
    [InlineData("Parça 1 · dikiş payı 10 mm ")]
    [InlineData("Parça 1 · dikiş payı istenen 10 mm")]
    [InlineData("Parça 1 · dikiş payı on mm")]
    [InlineData("Parça 1 · dikiş payı 1,,5 mm")]
    public void Copies_sizes_and_lookalikes_are_not_seam_allowances(string? name)
    {
        Assert.False(SeamAllowanceName.IsCreatedByOffset(name));
    }

    [Fact]
    public void A_duplicated_seam_piece_is_not_recognised()
    {
        var seam = PatternTools.Offset(Rect("Parça 1"), 10);
        var document = new ProjectDocument { Pieces = [seam] };
        var copy = PieceOperations.Duplicate(document, seam.Id);
        Assert.True(copy.Succeeded);
        var copied = copy.Document!.Pieces.Single(p => p.Id != seam.Id);
        Assert.EndsWith(" kopya", copied.Name, StringComparison.Ordinal);
        Assert.False(SeamAllowanceName.IsCreatedByOffset(copied.Name));
    }

    [Fact]
    public void Huge_names_are_rejected_quickly()
    {
        Assert.False(SeamAllowanceName.IsCreatedByOffset(new string('1', 100_000) + " · dikiş payı 10 mm"));
        Assert.False(SeamAllowanceName.IsCreatedByOffset(" · dikiş payı " + new string('1', 4000) + "x"));
    }

    // ------------------------------------------------------------------ naming suggestion

    [Theory]
    [InlineData("Parça 1", "adı ön beden olsun", "ön beden")]
    [InlineData("ön beden", "adı arka beden olsun", "arka beden")]
    [InlineData("ÖN BEDEN", "adı arka beden olsun", "arka beden")]
    [InlineData("on  beden", "adı arka beden olsun", "arka beden")]
    public void The_naming_suggestion_is_a_rename_the_parser_accepts_and_never_a_no_op(string current, string expectedCommand, string expectedName)
    {
        var step = GuideRules.NextStep(new GuideSituation
        {
            PieceCount = 2, HasSelectedPiece = true, FilePathKnown = true, HasTriedEditing = true,
            NextFirstStep = FirstStep.NamePiece, SelectedPieceName = current,
        });
        Assert.Equal(expectedCommand, step.SuggestedCommand);
        Assert.Contains(expectedCommand, step.Sentence, StringComparison.Ordinal);
        var parsed = CommandParser.Parse(step.SuggestedCommand!, new ParserContext([current, "Parça 2"]));
        Assert.True(parsed.IsCommand, $"'{step.SuggestedCommand}' was not understood: {parsed}");
        var rename = Assert.IsType<RenameCommand>(parsed.Command);
        Assert.Equal(expectedName, rename.Name);
        Assert.NotEqual(TurkishText.Fold(current).Replace(" ", ""), TurkishText.Fold(rename.Name).Replace(" ", ""));
    }

    [Fact]
    public void Without_a_piece_name_the_naming_suggestion_is_unchanged()
    {
        var situation = new GuideSituation
        {
            PieceCount = 2, HasSelectedPiece = true, FilePathKnown = true, HasTriedEditing = true, NextFirstStep = FirstStep.NamePiece,
        };
        Assert.Null(situation.SelectedPieceName);
        Assert.Equal("continue-name", GuideRules.NextStep(situation).Id);
        Assert.Null(new GuideSituation().SelectedPieceName);
    }

    // ------------------------------------------------------------------ session counters (undo/redo detection)

    [Fact]
    public void Session_counts_commits_undos_and_redos_separately()
    {
        var session = new DocumentSession(new ProjectDocument { Pieces = [Rect("Parça 1")] });
        Assert.Equal((0L, 0L, 0L), (session.CommittedEdits, session.UndoneSteps, session.RedoneSteps));
        Assert.False(session.Execute(_ => { }));
        Assert.Equal(0L, session.CommittedEdits);
        Assert.True(session.Execute(d => d.Pieces[0].Name = "ön beden"));
        Assert.Equal((1L, 0L, 0L), (session.CommittedEdits, session.UndoneSteps, session.RedoneSteps));
        Assert.True(session.Undo());
        Assert.Equal((1L, 1L, 0L), (session.CommittedEdits, session.UndoneSteps, session.RedoneSteps));
        Assert.True(session.Redo());
        Assert.Equal((1L, 1L, 1L), (session.CommittedEdits, session.UndoneSteps, session.RedoneSteps));
        Assert.False(session.Redo());
        Assert.Equal(1L, session.RedoneSteps);
        Assert.Throws<InvalidOperationException>(() => session.Execute(_ => throw new InvalidOperationException()));
        Assert.Equal(1L, session.CommittedEdits);
        session.Load(new ProjectDocument());
        Assert.Equal((1L, 1L, 1L), (session.CommittedEdits, session.UndoneSteps, session.RedoneSteps));
    }

    [Fact]
    public void Redo_at_the_history_cap_is_still_seen_as_a_redo()
    {
        // At capacity the undo count stays the same after a redo, so count deltas cannot tell a redo from a commit.
        var session = new DocumentSession(new ProjectDocument { Pieces = [Rect("Parça 1")] }, maximumSnapshots: 2);
        for (var i = 0; i < 3; i++) Assert.True(session.Execute(d => d.Pieces[0].Name = "Ad " + i));
        Assert.True(session.Undo());
        var (undoCount, commits, redos) = (session.UndoCount, session.CommittedEdits, session.RedoneSteps);
        Assert.True(session.Redo());
        Assert.Equal(commits, session.CommittedEdits);
        Assert.Equal(redos + 1, session.RedoneSteps);
        Assert.True(session.UndoCount >= undoCount);
    }
}
