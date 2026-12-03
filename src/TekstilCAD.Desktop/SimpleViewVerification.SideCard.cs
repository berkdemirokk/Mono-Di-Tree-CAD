using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Core.Guide;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// PR 8: side card, start tasks, next step, first steps and recent files.
internal static partial class SimpleViewVerification
{
    private static PatternPiece Rectangle(string name, double x, double y, double width, double height) => new()
    {
        Name = name, Points = [new(x, y), new(x + width, y), new(x + width, y + height), new(x, y + height)],
    };

    private static List<string> TextsOf(DependencyObject root) => Descendants<TextBlock>(root).Select(t => t.Text).ToList();

    private static TextBox CommandBox(MainWindow window)
        => Descendants<TextBox>((FrameworkElement)window.Content).Single(box => AutomationProperties.GetName(box) == "Komut kutusu");

    private static void Click(Button button) => button.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));

    private static void VerifySideCard(string reportPath, List<string> checks)
    {
        VerifyStartTasks(checks);
        VerifySampleTask(checks);
        VerifyPieceTiles(checks);
        VerifyPieceTileUnits(checks);
        VerifyFirstStepsTick(reportPath, checks);
        VerifyContinueTask(reportPath, checks);
    }

    private static void VerifyStartTasks(List<string> checks) => WithFresh(fresh =>
    {
        fresh.SetGuideStateForVerification([], FirstStepsTracker.Fresh, true);
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("start-tasks-1440x900"), 1440, 900);
        var root = (FrameworkElement)fresh.Content; var card = fresh.SideCard!;
        var tasks = card.TaskButtons;
        var titles = tasks.Select(button => AutomationProperties.GetName(button)).ToList();
        var enabled = tasks.Select(button => button.IsEnabled).ToList();
        Render(fresh, Temp("start-tasks-1024x640"), 1024, 640);
        // Without a recent file the disabled "Kaldığım yerden devam et" task is not drawn, and the suggestion chips that
        // repeat the start tasks are hidden while the tasks are shown.
        var chipsHidden = !InlineBox(fresh)!.ChipButtons.Any() && !Descendants<TextBlock>(root).Any(t => t.Text == "Deneyin:" && VisibleBoundsInRoot(t, root) is { IsEmpty: false });
        Check(card.StartTasksVisible && titles.SequenceEqual(["Ölçü yazarak başla", "Proje aç", "Hazır örneği aç"])
            && enabled.SequenceEqual([true, true, true]) && card.NextStepText.Length > 10 && chipsHidden
            && card.StepsHeadingText == "İlk adımlar 0/9" && card.FirstStepsVisible && !card.PieceVisible,
            "Empty project shows the three start tasks without the dead continue task and without suggestion chips, and the next step sentence", checks);
        Render(fresh, Temp("start-tasks-1440x900"), 1440, 900);
        Check(tasks.All(button => button.ActualHeight >= 48 - .5 && FullyVisible(button, root)), "Start task buttons are at least 48 px high and fully visible at 1440x900", checks);
    });

    private static void VerifySampleTask(List<string> checks) => WithFresh(fresh =>
    {
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("sample-task"), 1440, 900);
        var example = fresh.SideCard!.TaskButtons.Single(button => AutomationProperties.GetName(button) == "Hazır örneği aç");
        Click(example);
        // Plan item 3.9: "Hazır örneği aç" may first offer a choice of samples; this body sample is the choice "Ön ve arka beden".
        if (fresh.Document.Pieces.Count == 0
            && Descendants<Button>((FrameworkElement)fresh.Content).FirstOrDefault(b => AutomationProperties.GetName(b) == "Hazır örnek: Ön ve arka beden" && b.IsEnabled) is { } body)
            Click(body);
        var loaded = fresh.Document.Pieces.Count == 2 && fresh.Document.Pieces[0].Name.Contains("örnek", StringComparison.Ordinal) && !fresh.SideCard.StartTasksVisible;

        // A project with unsaved work is not touched: the task is off, says why, and a forced click changes nothing.
        fresh.LoadDocument(new ProjectDocument());
        typeof(MainWindow).GetField("dirty", Private)!.SetValue(fresh, true);
        Invoke(fresh, "Refresh");
        Render(fresh, Temp("sample-task-off"), 1440, 900);
        var off = fresh.SideCard!.TaskButtons.Single(button => AutomationProperties.GetName(button) == "Hazır örneği aç");
        var disabled = !off.IsEnabled && TextsOf(off).Contains("Örnek yalnızca boş, yeni bir projede açılır.");
        Click(off);
        var untouched = fresh.Document.Pieces.Count == 0 && F<TextBlock>(fresh, "status").Text.Contains("Örnek yalnızca boş", StringComparison.Ordinal);
        Check(loaded && disabled && untouched, "Sample task loads the example only into a clean empty project"
            + (loaded && disabled && untouched ? "" : $" [loaded={loaded} disabled={disabled} untouched={untouched} pieces={fresh.Document.Pieces.Count} status={F<TextBlock>(fresh, "status").Text}]"), checks);
    });

    private static void VerifyPieceTiles(List<string> checks) => WithFresh(fresh =>
    {
        fresh.LoadDocument(new ProjectDocument { Name = "Deneme", Pieces = [Rectangle("Parça 1", 30, 40, 120, 80)] });
        fresh.Select(fresh.Document.Pieces[0].Id);
        Simple(fresh, true);
        Render(fresh, Temp("piece-card-1440x900"), 1440, 900);
        var root = (FrameworkElement)fresh.Content; var card = fresh.SideCard!;
        var before = fresh.Document.Clone();
        var content = new[] { card.WidthTile, card.HeightTile, card.PositionTile }.Select(tile => string.Join("|", TextsOf(tile))).ToList();
        var texts = content.SequenceEqual(["Genişlik|120 mm", "Yükseklik|80 mm", "Konum|soldan 30 mm, yukarıdan 40 mm"]) && card.PieceNameText == "Parça 1";
        var visible = new[] { card.WidthTile, card.HeightTile, card.PositionTile }.All(tile => FullyVisible(tile, root) && tile.ActualHeight >= 48 - .5);
        Click(card.WidthTile);
        // K4: a bare number in the command box means centimetres, so the tile writes its unit (VerifyPieceTileUnits checks the parse).
        var filled = CommandBox(fresh).Text == "genişliği 120 mm yap";
        var unchanged = DocumentSession.ContentEquals(fresh.Document, before) && !F<TextBlock>(fresh, "saveState").Text.StartsWith("●", StringComparison.Ordinal);
        Check(texts && visible && filled && unchanged && card.PieceVisible && !card.StartTasksVisible, "Side card shows size and position of the selected piece", checks);
    });

    // User step "Ölçü değiştir" (docs/BITIRME_PLANI.md), owner decision K4: a bare number in the command box means centimetres.
    // Clicking the width or height tile of the selected piece must fill a sentence that the real parser reads as a resize command
    // (not the unit question, not a refusal, no assumed unit) back to the size the tile shows, in millimetres.
    // Runs under tr-TR and en-US whatever culture the verification process uses.
    private static void VerifyPieceTileUnits(List<string> checks) => WithFresh(fresh =>
    {
        var originalCulture = CultureInfo.CurrentCulture;
        try
        {
            foreach (var culture in new[] { "tr-TR", "en-US" })
            {
                CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo(culture);
                var plain = TileFillFailures(fresh, 30, 40, 120, 80, "genişliği 120 mm yap", "boyu 80 mm yap", 0);
                Check(plain.Count == 0, $"Size tiles of a 120 x 80 mm piece fill \"genişliği 120 mm yap\" and \"boyu 80 mm yap\", read back as 120 and 80 mm ({culture})"
                    + (plain.Count == 0 ? "" : " [" + string.Join("; ", plain) + "]"), checks);

                // Bare 450 or 1250 would be the "milimetre mi, santimetre mi?" question (R06) instead of a command.
                var large = TileFillFailures(fresh, 30, 40, 450, 1250, "genişliği 450 mm yap", "boyu 1250 mm yap", 0);
                Check(large.Count == 0, $"Size tiles of a 450 x 1250 mm piece fill a resize command, not the unit question ({culture})"
                    + (large.Count == 0 ? "" : " [" + string.Join("; ", large) + "]"), checks);

                // Halves and quarters come back exactly. Float noise from earlier edits (12.3 + 45.6 - 12.3 = 45.60000000000001) and three
                // decimals (80.125, which the parser refuses as "1.500"-style ambiguous) may be rounded, but never by more than 0.01 mm.
                var fractional = TileFillFailures(fresh, 30, 40, 120.5, 87.25, null, null, 0)
                    .Concat(TileFillFailures(fresh, 12.3, 40, 45.6, 80.125, null, null, .01)).ToList();
                Check(fractional.Count == 0, $"Size tiles of fractional pieces fill a resize command that keeps the size (120.5 x 87.25 mm exactly, float noise and three decimals within 0.01 mm) ({culture})"
                    + (fractional.Count == 0 ? "" : " [" + string.Join("; ", fractional) + "]"), checks);
            }
        }
        finally { CultureInfo.CurrentCulture = originalCulture; }
    });

    /// <summary>
    /// Loads one rectangle, selects it in the simple view, clicks its width and height tiles through the side card and parses each
    /// filled sentence with <see cref="CommandParser.Parse"/> using the window's piece names. Returns one line per problem; empty means fine.
    /// </summary>
    private static List<string> TileFillFailures(MainWindow fresh, double x, double y, double width, double height, string? widthText, string? heightText, double tolerance)
    {
        var failures = new List<string>();
        fresh.LoadDocument(new ProjectDocument { Name = "Ölçü", Pieces = [Rectangle("Parça 1", x, y, width, height)] });
        fresh.Select(fresh.Document.Pieces[0].Id);
        Simple(fresh, true);
        Render(fresh, Temp("piece-tile-units"), 1440, 900);
        var card = fresh.SideCard!;
        var before = fresh.Document.Clone();
        var bounds = Geometry.Bounds(fresh.Document.Pieces[0].Points);
        var context = new ParserContext(fresh.Document.Pieces.Select(piece => piece.Name ?? "").ToList());
        foreach (var (tile, label, actual, expectedText, isWidth) in new[]
        {
            (card.WidthTile, "Genişlik", bounds.MaxX - bounds.MinX, widthText, true),
            (card.HeightTile, "Yükseklik", bounds.MaxY - bounds.MinY, heightText, false),
        })
        {
            CommandBox(fresh).Text = "";
            Click(tile);
            var text = CommandBox(fresh).Text;
            var parsed = CommandParser.Parse(text, context);
            var resize = parsed.Command as ResizeCommand;
            var value = isWidth ? resize?.WidthMm : resize?.HeightMm;
            var other = isWidth ? resize?.HeightMm : resize?.WidthMm;
            var sizeKept = value is { } v && (tolerance == 0 ? v == actual : Math.Abs(v - actual) <= tolerance);
            var ok = parsed.Kind == ParseKind.Command && !parsed.UnitAssumed && resize is not null && other is null && sizeKept
                && (expectedText is null || text == expectedText);
            if (!ok)
                failures.Add($"{label} {MeasurementInput.Format(actual)} mm filled \"{text}\" -> {parsed.Kind} {parsed} unitAssumed={parsed.UnitAssumed}");
        }
        if (!DocumentSession.ContentEquals(fresh.Document, before)) failures.Add("clicking a size tile changed the document");
        return failures;
    }

    private static void VerifyFirstStepsTick(string reportPath, List<string> checks) => WithFresh(fresh =>
    {
        var path = Path.ChangeExtension(reportPath, ".simple-view-steps.tcad");
        fresh.SetGuideStateForVerification([], FirstStepsTracker.Fresh, false);
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        fresh.ApplyCommand(new CommandEdit("Dikdörtgen çizildi.", "Dikdörtgen", document => document.Pieces.Add(Rectangle("Parça 1", 20, 20, 120, 80)), NeedsSelection: false, AddsPiece: true));
        var drawn = fresh.FirstSteps.IsDone(FirstStep.DrawPiece) && !fresh.FirstSteps.IsDone(FirstStep.ChangeSize);
        // The executor does not select the new piece yet; the person clicks it, then edits it.
        fresh.Select(fresh.Document.Pieces[0].Id);

        fresh.ApplyCommand(new CommandEdit("Genişlik değişti.", "Ölçü", document => document.Pieces[0].Points = [new(20, 20), new(115, 20), new(115, 100), new(20, 100)]));
        var sized = fresh.FirstSteps.IsDone(FirstStep.ChangeSize) && !fresh.FirstSteps.IsDone(FirstStep.MovePiece);
        fresh.ApplyCommand(new CommandEdit("Parça taşındı.", "Taşıma", document => document.Pieces[0].Points = [new(45, 20), new(140, 20), new(140, 100), new(45, 100)]));
        var moved = fresh.FirstSteps.IsDone(FirstStep.MovePiece) && !fresh.FirstSteps.IsDone(FirstStep.Undo);
        Invoke(fresh, "Undo");
        var undone = fresh.FirstSteps.IsDone(FirstStep.Undo) && !fresh.FirstSteps.IsDone(FirstStep.Save);
        Invoke(fresh, "SaveTo", path);
        Invoke(fresh, "Refresh");
        var saved = fresh.FirstSteps.IsDone(FirstStep.Save) && !fresh.FirstSteps.IsDone(FirstStep.ReopenFile) && fresh.FirstSteps.DoneCount == 5;
        Render(fresh, Temp("first-steps-1440x900"), 1440, 900);
        var heading = fresh.SideCard!.StepsHeadingText == "İlk adımlar 5/9" && fresh.RecentProjectFiles.SequenceEqual([path]);
        var ok = drawn && sized && moved && undone && saved && heading;
        Check(ok, "First steps tick as the project is drawn, resized, moved, undone and saved"
            + (ok ? "" : $" [drawn={drawn} sized={sized} moved={moved} undone={undone} saved={saved} heading={heading} steps={fresh.FirstSteps} heading text={fresh.SideCard!.StepsHeadingText} recent={string.Join(';', fresh.RecentProjectFiles)}]"), checks);
    });

    private static void VerifyContinueTask(string reportPath, List<string> checks)
    {
        var path = Path.ChangeExtension(reportPath, ".simple-view-recent.tcad");
        WithFresh(fresh =>
        {
            fresh.LoadDocument(new ProjectDocument { Name = "Kayıtlı çalışma", Pieces = [Rectangle("Kayıtlı parça", 10, 10, 100, 60)] });
            Invoke(fresh, "SaveTo", path);
        });
        WithFresh(fresh =>
        {
            fresh.SetGuideStateForVerification([path], FirstStepsTracker.Fresh, false);
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            Render(fresh, Temp("continue-task"), 1440, 900);
            var task = fresh.SideCard!.TaskButtons.Single(button => AutomationProperties.GetName(button) == "Kaldığım yerden devam et");
            var named = task.IsEnabled && TextsOf(task).Contains(Path.GetFileName(path));

            // With unsaved work the guarded path asks first; declining leaves the project as it was.
            var asked = false;
            fresh.ConfirmOpenDiscardForVerification = () => { asked = true; return (false, false); };
            typeof(MainWindow).GetField("dirty", Private)!.SetValue(fresh, true);
            Click(task);
            PumpUntil(() => asked || fresh.Document.Pieces.Count > 0);
            var declined = asked && fresh.Document.Pieces.Count == 0;

            fresh.ConfirmOpenDiscardForVerification = () => (true, false);
            Click(task);
            PumpUntil(() => fresh.Document.Pieces.Count > 0);
            var opened = fresh.Document.Pieces.Count == 1 && fresh.Document.Pieces[0].Name == "Kayıtlı parça" && fresh.RecentProjectFiles.SequenceEqual([path]);
            Check(named && declined && opened, "Continue task opens the most recent file through the same guarded path", checks);
        });
    }
}
