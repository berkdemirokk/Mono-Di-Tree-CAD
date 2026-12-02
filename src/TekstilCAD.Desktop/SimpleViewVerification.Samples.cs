using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Controls;
using System.Windows.Input;
using TekstilCAD.Core;
using TekstilCAD.Core.Guide;
using TekstilCAD.FileFormats;
using TekstilCAD.Patterns;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// Plan item 3.9 (docs/BITIRME_PLANI.md, "Açılıp denenebilecek 2–3 örnek kalıp"): acceptance checks written before the code by a
// different session than the one that implements it. They drive the real main window in the simple view: the side card's start
// card, its buttons (clicked or invoked through UI Automation, the path a screen reader and keyboard use), the inline command box
// (Ctrl+K, typing, Enter) and the real A4 export after its save dialog. Only what a person can see or a screen reader can read is
// used. The Core half (geometry, seam allowance, typed plans) is tests/TekstilCAD.Tests/Guide/SamplePatternTests.cs. Never weaken a
// check to make it pass.
//
// Contract the checks pin:
// - Empty, clean project: the start tasks stay "Ölçü yazarak başla", "Proje aç", "Hazır örneği aç" (VerifyStartTasks).
// - Clicking "Hazır örneği aç" changes nothing in the project and offers three choices in the side card, top to bottom, as buttons
//   named (AutomationProperties.Name) "Hazır örnek: Ön ve arka beden", "Hazır örnek: Düz etek", "Hazır örnek: Kol". Each shows its
//   label ("Ön ve arka beden", "Düz etek", "Kol") as visible text, has a help text, is enabled, focusable, a tab stop, at least
//   48 px high and fully visible at 1024 x 640 and 1440 x 900, without pushing the canvas below the simple view floors. A button
//   named "Örnek seçmekten vazgeç" goes back to the three start tasks and changes nothing.
// - Choosing a sample opens it as a NEW project: project name "İlk kalıp çalışması" / "Düz etek" / "Kol", save state
//   "Henüz kaydedilmedi", no " *" in the window title, no file written or overwritten, undo and redo empty, Sıradaki adım
//   "Örnek açıldı…" (the same guide state as today's sample). Pieces: "Ön beden · örnek" + "Arka beden · örnek" (unchanged
//   points), "Ön etek · örnek" + "Arka etek · örnek" (each 250 x 580 mm), "Kol · örnek" (340 x 600 mm); all closed, valid contours.
// - Every sample piece takes the typed journey: "<ad> seç" selects it, "30 x 25 cm yap" previews then resizes it to 300 x 250 mm in
//   one undo step, "1 cm dikiş payı" previews then adds exactly the PatternTools.Offset(10 mm) piece in one undo step, "a4 pdf yap"
//   goes to the selected-piece A4 save dialog and the export after it writes the PDF. Ctrl+Z brings the sample back exactly.
// - Unsaved work is protected like today's sample: with unsaved work "Hazır örneği aç" is off and says why, no choice is offered,
//   and a choice clicked anyway (even one taken before the work became unsaved) changes nothing and says
//   "Örnek yalnızca boş, yeni bir projede açılır."
// - A new empty project offers the start tasks again, not a leftover choice list.
internal static partial class SimpleViewVerification
{
    private const string SampleTaskName = "Hazır örneği aç";
    private const string SampleBackName = "Örnek seçmekten vazgeç";
    private const string SampleOffReason = "Örnek yalnızca boş, yeni bir projede açılır.";

    private sealed record SamplePieceExpectation(string Name, string Select, double Width, double Height, Point2[]? Points = null);

    private sealed record SampleExpectation(string Choice, string Label, string Project, string File, SamplePieceExpectation[] Pieces);

    private static readonly SampleExpectation[] SampleExpectations =
    [
        new("Hazır örnek: Ön ve arka beden", "Ön ve arka beden", "İlk kalıp çalışması", "beden",
        [
            new("Ön beden · örnek", "ön bedeni seç", 210, 470,
                [new(0, 0), new(65, 18), new(105, 0), new(180, 35), new(210, 140), new(190, 200), new(205, 470), new(0, 470)]),
            new("Arka beden · örnek", "arka bedeni seç", 215, 460,
                [new(270, 10), new(350, 20), new(395, 10), new(455, 45), new(485, 145), new(460, 205), new(475, 470), new(270, 470)]),
        ]),
        new("Hazır örnek: Düz etek", "Düz etek", "Düz etek", "etek",
        [
            new("Ön etek · örnek", "ön eteği seç", 250, 580),
            new("Arka etek · örnek", "arka eteği seç", 250, 580),
        ]),
        new("Hazır örnek: Kol", "Kol", "Kol", "kol",
        [
            new("Kol · örnek", "kolu seç", 340, 600),
        ]),
    ];

    private static void VerifySamplePatterns(string reportPath, List<string> checks)
    {
        foreach (var (width, height, floor) in new[] { (1024, 640, Floor1024), (1440, 900, Floor1440) })
            VerifySampleChoices(width, height, floor, checks);
        VerifySampleBack(checks);
        foreach (var sample in SampleExpectations)
        {
            VerifySampleOpens(reportPath, sample, checks);
            VerifySampleJourney(reportPath, sample, checks);
        }
        VerifySampleGuarded(checks);
        VerifySampleChoiceTakenBeforeUnsavedWork(checks);
        VerifySampleChoicesResetWithNewProject(checks);
    }

    // ---------------------------------------------------------------- helpers (own names: other files are owned by other PRs)

    private static FrameworkElement SampleRoot(MainWindow window) => (FrameworkElement)window.Content;

    // A button a person can see right now: in the tree, every ancestor visible, and some of it inside the window after layout.
    private static Button? SampleShownButton(MainWindow window, string name)
    {
        var root = SampleRoot(window);
        return Descendants<Button>(root).FirstOrDefault(b => AutomationProperties.GetName(b) == name && !VisibleBoundsInRoot(b, root).IsEmpty);
    }

    private static List<string> SampleShownChoices(MainWindow window)
        => SampleExpectations.Select(s => s.Choice).Where(name => SampleShownButton(window, name) is not null).ToList();

    private static Button? SampleAnyButton(MainWindow window, string name)
        => Descendants<Button>(SampleRoot(window)).FirstOrDefault(b => AutomationProperties.GetName(b) == name);

    private static void SampleSeed(MainWindow fresh, bool firstLaunch)
    {
        fresh.SetGuideStateForVerification([], FirstStepsTracker.Fresh, firstLaunch);
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
    }

    // Clicks the "Hazır örneği aç" start task like a mouse does, then lays the window out again.
    private static bool SampleOpenChooser(MainWindow fresh, int width, int height, string tag)
    {
        Render(fresh, Temp($"samples-{tag}-before"), width, height);
        var task = fresh.SideCard!.TaskButtons.FirstOrDefault(b => AutomationProperties.GetName(b) == SampleTaskName);
        if (task is null) return false;
        Click(task);
        Render(fresh, Temp($"samples-{tag}-chooser"), width, height);
        return true;
    }

    // Activates a button through UI Automation (Invoke pattern): the path a screen reader or keyboard user takes.
    private static bool SampleInvoke(Button button, Func<bool> done)
    {
        if (UIElementAutomationPeer.CreatePeerForElement(button)?.GetPattern(PatternInterface.Invoke) is not IInvokeProvider invoke) return false;
        try { invoke.Invoke(); }
        catch (ElementNotEnabledException) { return false; }
        try { PumpUntil(done); } catch (TimeoutException) { return false; }
        return true;
    }

    private static string SampleState(MainWindow window)
    {
        var session = F<DocumentSession>(window, "session");
        return $" [project={window.Document.Name} pieces={string.Join(" | ", window.Document.Pieces.Select(p => p.Name))} selected={window.Selected?.Name}"
            + $" saveState={F<TextBlock>(window, "saveState").Text} title={window.Title} undo={session.UndoCount} redo={session.RedoCount}"
            + $" tasks={string.Join(" | ", window.SideCard?.TaskButtons.Select(b => AutomationProperties.GetName(b)) ?? Enumerable.Empty<string>())} choices={string.Join(" | ", SampleShownChoices(window))}"
            + $" next={window.SideCard?.NextStepText} status={F<TextBlock>(window, "status").Text}]";
    }

    // Ctrl+K, type, Enter. With confirm, an ordinary preview is applied with a second Enter and a dangerous one with the red button.
    // Returns the box state after the first Enter.
    private static CommandBarState SampleType(MainWindow window, string text, bool confirm)
    {
        Keyboard.Focus(F<CadCanvas>(window, "canvas"));
        window.HandleCommandBoxShortcut(ModifierKeys.Control, Key.K);
        var view = InlineBox(window)!; view.AutoPreview = false;
        view.SetText(text);
        view.HandleKey(Key.Enter, ModifierKeys.None);
        var state = view.State;
        if (confirm && state == CommandBarState.Preview) view.HandleKey(Key.Enter, ModifierKeys.None);
        else if (confirm && state == CommandBarState.DangerPreview) GuideClick(view.DangerButton);
        // Refresh only after applying: a window refresh tells the box its context changed, which drops a shown preview on
        // purpose (a stale plan must not apply), so refreshing here would turn the caller's own Enter into a new preview.
        if (confirm) Invoke(window, "Refresh");
        return state;
    }

    private static bool SampleSelectByTyping(MainWindow window, SamplePieceExpectation piece)
    {
        SampleType(window, piece.Select, true);
        return window.Selected?.Name == piece.Name;
    }

    // ---------------------------------------------------------------- the checks

    private static void VerifySampleChoices(int width, int height, double floor, List<string> checks) => WithFresh(fresh =>
    {
        // First launch: the "İlk adımlar" list is shown too, the fullest side card an empty project has.
        SampleSeed(fresh, true);
        var session = F<DocumentSession>(fresh, "session");
        var opened = SampleOpenChooser(fresh, width, height, $"{width}x{height}");
        var root = SampleRoot(fresh);
        var unchanged = fresh.Document.Pieces.Count == 0 && session.UndoCount == 0 && F<TextBlock>(fresh, "saveState").Text == "Henüz kaydedilmedi";

        var problems = new List<string>();
        double previousTop = double.NegativeInfinity;
        foreach (var sample in SampleExpectations)
        {
            var button = SampleShownButton(fresh, sample.Choice);
            if (button is null) { problems.Add($"{sample.Choice}: not shown"); continue; }
            var top = BoundsInRoot(button, root).Top;
            if (top <= previousTop) problems.Add($"{sample.Choice}: not below the previous choice");
            previousTop = top;
            if (!FullyVisible(button, root)) problems.Add($"{sample.Choice}: not fully visible {BoundsInRoot(button, root)} / {VisibleBoundsInRoot(button, root)}");
            if (button.ActualHeight < 48 - .5) problems.Add($"{sample.Choice}: {button.ActualHeight:0.#} px high");
            if (!button.IsEnabled || !button.Focusable || !KeyboardNavigation.GetIsTabStop(button)) problems.Add($"{sample.Choice}: not enabled, focusable and a tab stop");
            if (string.IsNullOrWhiteSpace(AutomationProperties.GetHelpText(button))) problems.Add($"{sample.Choice}: no help text");
            if (!TextsOf(button).Contains(sample.Label)) problems.Add($"{sample.Choice}: visible text does not say \"{sample.Label}\" ({string.Join(" | ", TextsOf(button))})");
        }
        var back = SampleShownButton(fresh, SampleBackName);
        if (back is null || !FullyVisible(back, root) || !back.IsEnabled || !back.Focusable) problems.Add($"{SampleBackName}: not shown, fully visible, enabled and focusable");
        var ok = opened && unchanged && problems.Count == 0;
        Check(ok, $"Sample choices: Hazır örneği aç offers Ön ve arka beden, Düz etek and Kol as accessible buttons, fully visible at {width}x{height}, without changing the project"
            + (ok ? "" : $" [opened={opened} unchanged={unchanged} {string.Join("; ", problems)}]" + SampleState(fresh)), checks);

        var canvas = F<CadCanvas>(fresh, "canvas");
        checks.Add($"[measured] simple view canvas height {canvas.ActualHeight:0.#} px with the sample choices shown at {width}x{height}");
        CheckFloor(canvas.ActualHeight, floor, $"Sample choices: the canvas keeps at least {floor} px of height while the choices are shown at {width}x{height}", checks);
    });

    private static void VerifySampleBack(List<string> checks) => WithFresh(fresh =>
    {
        SampleSeed(fresh, false);
        var opened = SampleOpenChooser(fresh, 1440, 900, "back");
        var back = SampleShownButton(fresh, SampleBackName);
        if (back is not null) Click(back);
        Render(fresh, Temp("samples-back-after"), 1440, 900);
        var tasks = fresh.SideCard!.TaskButtons.Select(b => AutomationProperties.GetName(b)).ToList();
        var ok = opened && back is not null && fresh.Document.Pieces.Count == 0 && SampleShownChoices(fresh).Count == 0
            && tasks.SequenceEqual(["Ölçü yazarak başla", "Proje aç", SampleTaskName]) && SampleShownButton(fresh, SampleTaskName) is not null;
        Check(ok, "Sample choices: Örnek seçmekten vazgeç goes back to the three start tasks and changes nothing"
            + (ok ? "" : $" [opened={opened} back={back is not null}]" + SampleState(fresh)), checks);
    });

    private static void VerifySampleOpens(string reportPath, SampleExpectation sample, List<string> checks)
    {
        // A saved project in the recent list: opening a sample must neither touch that file nor take its name or path.
        var saved = Path.ChangeExtension(reportPath, $".sample-recent-{sample.File}.tcad");
        WithFresh(fresh =>
        {
            fresh.LoadDocument(new ProjectDocument { Name = "Kayıtlı çalışma", Pieces = [Rectangle("Kayıtlı parça", 10, 10, 100, 60)] });
            Invoke(fresh, "SaveTo", saved);
        });
        var bytes = File.ReadAllBytes(saved);
        var stamp = File.GetLastWriteTimeUtc(saved);
        WithFresh(fresh =>
        {
            fresh.SetGuideStateForVerification([saved], FirstStepsTracker.Fresh, false);
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            var session = F<DocumentSession>(fresh, "session");
            var opened = SampleOpenChooser(fresh, 1440, 900, "open-" + sample.File);
            var choice = SampleShownButton(fresh, sample.Choice);
            var invoked = choice is not null && SampleInvoke(choice, () => fresh.Document.Pieces.Count > 0);
            Render(fresh, Temp("samples-opened-" + sample.File), 1440, 900);

            var names = fresh.Document.Pieces.Select(p => p.Name).ToList();
            var pieces = names.SequenceEqual(sample.Pieces.Select(p => p.Name));
            var shapes = pieces && sample.Pieces.Zip(fresh.Document.Pieces).All(pair =>
            {
                var (want, piece) = pair;
                var b = Geometry.Bounds(piece.Points);
                var valid = true;
                try { Geometry.ValidateContour(piece.Points); } catch (ArgumentException) { valid = false; }
                return piece.Closed && valid && b.MaxX - b.MinX == want.Width && b.MaxY - b.MinY == want.Height
                    && (want.Points is null || piece.Points.SequenceEqual(want.Points));
            });
            var newProject = fresh.Document.Name == sample.Project && F<TextBlock>(fresh, "projectTitle").Text == sample.Project
                && F<TextBlock>(fresh, "saveState").Text == "Henüz kaydedilmedi" && fresh.Title.StartsWith(sample.Project + " — ", StringComparison.Ordinal);
            var cleanHistory = session.UndoCount == 0 && session.RedoCount == 0;
            var fileUntouched = File.ReadAllBytes(saved).SequenceEqual(bytes) && File.GetLastWriteTimeUtc(saved) == stamp
                && fresh.RecentProjectFiles.SequenceEqual([saved]);
            var guide = fresh.SideCard!.NextStepText.StartsWith("Örnek açıldı", StringComparison.Ordinal) && !fresh.SideCard.StartTasksVisible;
            var ok = opened && invoked && pieces && shapes && newProject && cleanHistory && fileUntouched && guide;
            Check(ok, $"Sample {sample.Label}: choosing it opens a new unsaved project named {sample.Project} with {string.Join(" and ", sample.Pieces.Select(p => p.Name))}, valid closed pieces, empty undo history and no file touched"
                + (ok ? "" : $" [opened={opened} invoked={invoked} pieces={pieces} shapes={shapes} newProject={newProject} cleanHistory={cleanHistory} fileUntouched={fileUntouched} guide={guide}]" + SampleState(fresh)), checks);
        });
        if (File.Exists(saved)) File.Delete(saved);
    }

    // The typed journey on every piece of the sample, each step undone so the next starts from the sample as opened.
    private static void VerifySampleJourney(string reportPath, SampleExpectation sample, List<string> checks) => WithFresh(fresh =>
    {
        SampleSeed(fresh, false);
        var opened = SampleOpenChooser(fresh, 1440, 900, "journey-" + sample.File);
        var choice = SampleShownButton(fresh, sample.Choice);
        if (choice is not null) Click(choice);
        Render(fresh, Temp("samples-journey-" + sample.File), 1440, 900);
        var loaded = opened && choice is not null && fresh.Document.Pieces.Select(p => p.Name).SequenceEqual(sample.Pieces.Select(p => p.Name));
        Check(loaded, $"Sample {sample.Label}: opens from the start card for the typed journey" + (loaded ? "" : SampleState(fresh)), checks);
        if (!loaded) return;
        var session = F<DocumentSession>(fresh, "session");
        var asOpened = fresh.Document.Clone();

        for (var index = 0; index < sample.Pieces.Length; index++)
        {
            var want = sample.Pieces[index];
            var piece = fresh.Document.Pieces.Single(p => p.Name == want.Name);
            var id = piece.Id;

            // 1. Select by name.
            var selected = SampleSelectByTyping(fresh, want);
            Check(selected, $"Sample {sample.Label}: typing \"{want.Select}\" selects {want.Name}" + (selected ? "" : SampleState(fresh)), checks);

            // 2. "30 x 25 cm yap": preview, apply in one undo step, Ctrl+Z restores the sample exactly.
            var before = fresh.Document.Clone(); var undo = session.UndoCount;
            var state = SampleType(fresh, "30 x 25 cm yap", false);
            var previewed = state == CommandBarState.Preview && DocumentSession.ContentEquals(before, fresh.Document) && session.UndoCount == undo;
            InlineBox(fresh)!.HandleKey(Key.Enter, ModifierKeys.None);
            Invoke(fresh, "Refresh");
            var resized = fresh.Document.Pieces.SingleOrDefault(p => p.Id == id);
            var bounds = resized is null ? default : Geometry.Bounds(resized.Points);
            var applied = resized is not null && resized.Closed && resized.Points.Count == piece.Points.Count
                && Math.Abs(bounds.MaxX - bounds.MinX - 300) < 1e-6 && Math.Abs(bounds.MaxY - bounds.MinY - 250) < 1e-6
                && fresh.Document.Pieces.Count == before.Pieces.Count && session.UndoCount == undo + 1;
            var undone = GuideUndo(fresh) && DocumentSession.ContentEquals(before, fresh.Document);
            Invoke(fresh, "Refresh");
            var resizeOk = previewed && applied && undone;
            Check(resizeOk, $"Sample {sample.Label}: \"30 x 25 cm yap\" previews, resizes {want.Name} to 300 x 250 mm in one undo step and Ctrl+Z restores it"
                + (resizeOk ? "" : $" [state={state} previewed={previewed} applied={applied} bounds={bounds.MaxX - bounds.MinX} x {bounds.MaxY - bounds.MinY} undone={undone} row=\"{InlineBox(fresh)!.RowText}\"]" + SampleState(fresh)), checks);

            // 3. "1 cm dikiş payı": canvas preview without a window, one added seam piece, Ctrl+Z removes it.
            SampleSelectByTyping(fresh, want);
            before = fresh.Document.Clone(); undo = session.UndoCount;
            var expected = PatternTools.Offset(before.Pieces.Single(p => p.Id == id).Clone(), 10);
            string? handed = null;
            fresh.HandoffForVerification = (key, _) => handed = key;
            state = SampleType(fresh, "1 cm dikiş payı", false);
            var seamPreviewed = state == CommandBarState.Preview && handed is null && DocumentSession.ContentEquals(before, fresh.Document) && session.UndoCount == undo;
            InlineBox(fresh)!.HandleKey(Key.Enter, ModifierKeys.None);
            fresh.HandoffForVerification = null;
            Invoke(fresh, "Refresh");
            var added = fresh.Document.Pieces.Where(p => before.Pieces.All(o => o.Id != p.Id)).ToList();
            var seamApplied = handed is null && added.Count == 1 && added[0].Points.SequenceEqual(expected.Points) && added[0].Name == expected.Name
                && fresh.Document.Pieces.Single(p => p.Id == id).Points.SequenceEqual(before.Pieces.Single(p => p.Id == id).Points)
                && session.UndoCount == undo + 1;
            var seamUndone = GuideUndo(fresh) && DocumentSession.ContentEquals(before, fresh.Document);
            Invoke(fresh, "Refresh");
            var seamOk = seamPreviewed && seamApplied && seamUndone;
            Check(seamOk, $"Sample {sample.Label}: \"1 cm dikiş payı\" previews and adds exactly one 10 mm seam piece around {want.Name}; Ctrl+Z removes it"
                + (seamOk ? "" : $" [state={state} handoff={handed ?? "none"} previewed={seamPreviewed} applied={seamApplied} added={added.Count} undone={seamUndone} row=\"{InlineBox(fresh)!.RowText}\"]" + SampleState(fresh)), checks);

            // 4. "a4 pdf yap": the selected-piece A4 save dialog; the export after it writes the file and leaves the project alone.
            SampleSelectByTyping(fresh, want);
            before = fresh.Document.Clone();
            var pdf = Path.ChangeExtension(reportPath, $".sample-{sample.File}-{index + 1}-a4.pdf");
            if (File.Exists(pdf)) File.Delete(pdf);
            handed = null;
            fresh.HandoffForVerification = (key, _) => handed = key;
            SampleType(fresh, "a4 pdf yap", true);
            fresh.HandoffForVerification = null;
            var dialog = handed == "Handoff.ExportSelectedA4" && DocumentSession.ContentEquals(before, fresh.Document) && !File.Exists(pdf);
            var export = dialog ? fresh.StartSelectedA4ForVerification(pdf, ProjectStorage.CaptureVersion(pdf), _ => true) : null;
            if (export is not null) { try { PumpUntil(() => export.IsCompleted); } catch (TimeoutException) { } }
            Invoke(fresh, "Refresh");
            var written = export is { IsCompletedSuccessfully: true } && fresh.ExportError is null && File.Exists(pdf) && new FileInfo(pdf).Length > 0
                && DocumentSession.ContentEquals(before, fresh.Document);
            Check(dialog && written, $"Sample {sample.Label}: \"a4 pdf yap\" with {want.Name} selected goes to the A4 save dialog and the export writes the PDF"
                + (dialog && written ? "" : $" [handoff={handed ?? "none"} dialog={dialog} written={written} error={fresh.ExportError}]" + SampleState(fresh)), checks);
            if (File.Exists(pdf)) File.Delete(pdf);
        }

        var restored = DocumentSession.ContentEquals(asOpened, fresh.Document);
        Check(restored, $"Sample {sample.Label}: after the typed journey and Ctrl+Z the project is the sample as opened" + (restored ? "" : SampleState(fresh)), checks);
    });

    // Unsaved work in an empty project: "Hazır örneği aç" is off with its reason, no choice appears, a forced click changes nothing.
    private static void VerifySampleGuarded(List<string> checks) => WithFresh(fresh =>
    {
        SampleSeed(fresh, false);
        typeof(MainWindow).GetField("dirty", Private)!.SetValue(fresh, true);
        Invoke(fresh, "Refresh");
        Render(fresh, Temp("samples-guarded"), 1440, 900);
        var task = fresh.SideCard!.TaskButtons.SingleOrDefault(b => AutomationProperties.GetName(b) == SampleTaskName);
        var off = task is not null && !task.IsEnabled && TextsOf(task).Contains(SampleOffReason);
        if (task is not null) Click(task);   // a click that reaches the handler anyway
        Render(fresh, Temp("samples-guarded-clicked"), 1440, 900);
        var noChoices = SampleShownChoices(fresh).All(name => SampleShownButton(fresh, name) is { IsEnabled: false });
        foreach (var sample in SampleExpectations)
            if (SampleAnyButton(fresh, sample.Choice) is { } hidden) Click(hidden);
        var untouched = fresh.Document.Pieces.Count == 0 && F<TextBlock>(fresh, "saveState").Text.StartsWith("●", StringComparison.Ordinal);
        var ok = off && noChoices && untouched;
        Check(ok, "Sample choices: with unsaved work Hazır örneği aç is off with its reason, no sample choice can be used and nothing changes"
            + (ok ? "" : $" [off={off} noChoices={noChoices} untouched={untouched}]" + SampleState(fresh)), checks);
    });

    // A choice taken while the project was clean must re-check when clicked after the work became unsaved (like LoadExample does).
    private static void VerifySampleChoiceTakenBeforeUnsavedWork(List<string> checks) => WithFresh(fresh =>
    {
        SampleSeed(fresh, false);
        var opened = SampleOpenChooser(fresh, 1440, 900, "stale");
        var taken = SampleExpectations.Select(s => SampleShownButton(fresh, s.Choice)).ToList();
        typeof(MainWindow).GetField("dirty", Private)!.SetValue(fresh, true);
        Invoke(fresh, "Refresh");
        Render(fresh, Temp("samples-stale-dirty"), 1440, 900);
        var stillUsable = SampleShownChoices(fresh).Where(name => SampleShownButton(fresh, name) is { IsEnabled: true }).ToList();
        foreach (var button in taken) if (button is not null) Click(button);
        Invoke(fresh, "Refresh");
        var status = F<TextBlock>(fresh, "status").Text;
        var untouched = fresh.Document.Pieces.Count == 0 && status.Contains(SampleOffReason.TrimEnd('.'), StringComparison.Ordinal);
        var ok = opened && taken.All(b => b is not null) && stillUsable.Count == 0 && untouched;
        Check(ok, "Sample choices: a choice clicked after the work became unsaved changes nothing and says Örnek yalnızca boş, yeni bir projede açılır"
            + (ok ? "" : $" [opened={opened} taken={taken.Count(b => b is not null)} stillUsable={string.Join(" | ", stillUsable)} untouched={untouched}]" + SampleState(fresh)), checks);
    });

    private static void VerifySampleChoicesResetWithNewProject(List<string> checks) => WithFresh(fresh =>
    {
        SampleSeed(fresh, false);
        var opened = SampleOpenChooser(fresh, 1440, 900, "reset");
        var choice = SampleShownButton(fresh, SampleExpectations[2].Choice);
        if (choice is not null) Click(choice);
        var loaded = fresh.Document.Pieces.Count == SampleExpectations[2].Pieces.Length;
        fresh.LoadDocument(new ProjectDocument());
        Invoke(fresh, "Refresh");
        Render(fresh, Temp("samples-reset"), 1440, 900);
        var tasks = fresh.SideCard!.TaskButtons.Select(b => AutomationProperties.GetName(b)).ToList();
        var reset = tasks.SequenceEqual(["Ölçü yazarak başla", "Proje aç", SampleTaskName]) && SampleShownChoices(fresh).Count == 0;
        var again = SampleOpenChooser(fresh, 1440, 900, "reset-again")
            && SampleExpectations.All(s => SampleShownButton(fresh, s.Choice) is { IsEnabled: true }) && fresh.Document.Pieces.Count == 0;
        var ok = opened && loaded && reset && again;
        Check(ok, "Sample choices: a new empty project shows the start tasks again and Hazır örneği aç offers all three samples again"
            + (ok ? "" : $" [opened={opened} loaded={loaded} reset={reset} again={again}]" + SampleState(fresh)), checks);
    });
}
