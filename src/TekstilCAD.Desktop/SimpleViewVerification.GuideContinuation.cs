using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using TekstilCAD.Core;
using TekstilCAD.Core.Guide;
using TekstilCAD.FileFormats;
using TekstilCAD.Patterns;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// Plan item 3.7 (docs/BITIRME_PLANI.md, "Rehberin devamı: ad ver, dikiş payı, çıktı al"): acceptance checks written before the code.
// They drive the real main window in the simple view: the side card, the inline command box (Ctrl+K, typing, Enter or the red
// confirm button), the real hand-offs, the real Tekstil araçları window and the real export path after its save dialog. Only what a
// person can see is read: the "İlk adımlar n/9" heading, the checklist rows ("Tamamlandı: …" / "Bekliyor: …"), the "Sıradaki adım"
// sentence, the project and the written file. Never weaken a check to make it pass.
//
// Contract the checks pin:
// - The list continues after the six existing items with "Parçaya ad verin", "Dikiş payı verin", "Çıktı alın" (0/9 … 9/9).
// - Name: ticked when the selected piece's name changes by a deliberate edit (typed "adı ön beden olsun" or Parça adı + Konumu ve adı
//   uygula). Undo never unticks it.
// - Seam allowance: ticked when a committed change (not undo/redo) adds a seam-allowance piece, the kind PatternTools.Offset
//   produces (its name carries " · dikiş payı …"), whichever window or command commits it: today the Tekstil araçları seam action,
//   later a typed seam command. A plain new piece does not tick it. Undo never unticks it.
// - Output: ticked only when a selected-piece A4 PDF, selected-piece DXF or project A4 PDF / DXF export finishes writing its file.
//   A save dialog closed with Vazgeç, a declined warning or a failed write does not tick it.
// - "Sıradaki adım" (piece selected, work saved) then says, in order, sentences containing "adı ön beden olsun",
//   "1 cm dikiş payı" and "a4 pdf yap", and typing that text in the box does the step.
// Dialogs cannot open headless: a hand-off is caught by HandoffForVerification (its dialog is "answered" by what the check does
// next), the seam window is built with CreateTextileToolsAt exactly as the hand-off opens it, and the export continues through the
// existing post-dialog entry points (StartSelectedA4ForVerification, StartSelectedDxfForVerification, StartExportAfterPreflight).
internal static partial class SimpleViewVerification
{
    private const string GuideRenameExample = "adı ön beden olsun";
    private const string GuideSeamExample = "1 cm dikiş payı";
    private const string GuideOutputExample = "a4 pdf yap";

    private static readonly string[] GuideNineLabels =
    [
        "Parça çizin", "Ölçüsünü değiştirin", "Parçayı taşıyın", "Son işlemi geri alın", "Projeyi kaydedin",
        "Kaydettiğiniz dosyayı yeniden açın", "Parçaya ad verin", "Dikiş payı verin", "Çıktı alın",
    ];

    // The six existing items done, through ids that exist today (the new ids are not needed to seed this state).
    private static FirstStepsTracker GuideSixDone => FirstStepsTracker.FromParts(["draw", "size", "move", "undo", "save", "reopen"], false);

    private static void VerifyGuideContinuation(string reportPath, List<string> checks)
    {
        VerifyGuideNineItems(checks);
        VerifyGuideJourney(reportPath, checks);
        VerifyGuideRenameField(checks);
        VerifyGuideSeamFromAnyCommand(checks);
        VerifyGuideSeamFromToolsWindow(checks);
        VerifyGuideOutput(reportPath, "selected-dxf", "seçili parçayı dxf yap", "Handoff.ExportSelectedDxf", ".dxf",
            (w, piece, path) => w.StartSelectedDxfForVerification([piece.Id], path, ProjectStorage.CaptureVersion(path)), checks);
        VerifyGuideOutput(reportPath, "project-a4", "projeyi yazdır", "Handoff.ExportProjectA4", ".pdf",
            (w, _, path) => w.StartExportAfterPreflight(w.Document.Clone(), path, 5, ProjectStorage.CaptureVersion(path), _ => true), checks);
        VerifyGuideOutput(reportPath, "project-dxf", "dışa aktar", "Handoff.Export", ".dxf",
            (w, _, path) => w.StartExportAfterPreflight(w.Document.Clone(), path, 1, ProjectStorage.CaptureVersion(path), _ => true), checks);
        VerifyGuideFailedOutput(reportPath, checks);
    }

    // ---------------------------------------------------------------- helpers (own names: SideCard.cs is changed by another PR)

    private static PatternPiece GuideRect(string name, double x, double y, double width, double height) => new()
    {
        Name = name, Closed = true, Points = [new(x, y), new(x + width, y), new(x + width, y + height), new(x, y + height)],
    };

    private static void GuideClick(Button button) => button.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));

    private static void GuideDelete(params string[] paths)
    {
        foreach (var path in paths) if (File.Exists(path)) File.Delete(path);
    }

    // The checklist rows as a screen reader reads them, in order.
    private static List<string> GuideRows(MainWindow window) => Descendants<TextBlock>(window.SideCard!.FirstStepsPanel)
        .Select(t => AutomationProperties.GetName(t))
        .Where(n => n.StartsWith("Tamamlandı: ", StringComparison.Ordinal) || n.StartsWith("Bekliyor: ", StringComparison.Ordinal)).ToList();

    private static bool GuideShows(MainWindow window, int done, string row)
        => window.SideCard!.FirstStepsVisible && window.SideCard.StepsHeadingText == $"İlk adımlar {done}/9" && GuideRows(window).Contains(row);

    private static string GuideState(MainWindow window) =>
        $" [heading={window.SideCard?.StepsHeadingText} listVisible={window.SideCard?.FirstStepsVisible} rows={string.Join(" | ", window.SideCard is null ? new List<string>() : GuideRows(window))}"
        + $" next={window.SideCard?.NextStepText} steps={window.FirstSteps} status={F<TextBlock>(window, "status").Text} exportError={window.ExportError}"
        + $" pieces={string.Join(" | ", window.Document.Pieces.Select(p => p.Name))}]";

    // Ctrl+K, type, Enter; an ordinary preview is confirmed with a second Enter, a dangerous one (exports) with the red button.
    private static bool GuideType(MainWindow window, string text)
    {
        Keyboard.Focus(F<CadCanvas>(window, "canvas"));
        var focused = window.HandleCommandBoxShortcut(ModifierKeys.Control, Key.K);
        var view = InlineBox(window)!; view.AutoPreview = false;
        view.SetText(text);
        view.HandleKey(Key.Enter, ModifierKeys.None);
        switch (view.State)
        {
            case CommandBarState.Preview: view.HandleKey(Key.Enter, ModifierKeys.None); return focused;
            case CommandBarState.DangerPreview: GuideClick(view.DangerButton); return focused;
            default: return false;
        }
    }

    // Ctrl+Z in the empty command box: the project's undo.
    private static bool GuideUndo(MainWindow window)
    {
        var view = InlineBox(window)!;
        view.SetText("");
        return view.HandleKey(Key.Z, ModifierKeys.Control);
    }

    private static PatternPiece GuideSeed(MainWindow fresh, string? project)
    {
        fresh.SetGuideStateForVerification([], GuideSixDone, false);
        fresh.LoadDocument(new ProjectDocument { Name = "Rehber devamı", Pieces = [GuideRect("Parça 1", 20, 20, 120, 80), GuideRect("Parça 2", 200, 20, 100, 60)] });
        Simple(fresh, true);
        if (project is not null) Invoke(fresh, "SaveTo", project);
        var piece = fresh.Document.Pieces[0];
        fresh.Select(piece.Id);
        Invoke(fresh, "Refresh");
        return piece;
    }

    private static void GuideSave(MainWindow fresh, string project, Guid select)
    {
        Invoke(fresh, "SaveTo", project);
        fresh.Select(select);
        Invoke(fresh, "Refresh");
    }

    // ---------------------------------------------------------------- the checks

    private static void VerifyGuideNineItems(List<string> checks) => WithFresh(fresh =>
    {
        fresh.SetGuideStateForVerification([], FirstStepsTracker.Fresh, true);
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("guide-nine-items"), 1440, 900);
        var ok = fresh.SideCard!.StepsHeadingText == "İlk adımlar 0/9" && fresh.SideCard.FirstStepsVisible
            && GuideRows(fresh).SequenceEqual(GuideNineLabels.Select(label => "Bekliyor: " + label));
        Check(ok, "Guide continuation: the first steps list reads İlk adımlar 0/9, the six existing items first, then Parçaya ad verin, Dikiş payı verin, Çıktı alın"
            + (ok ? "" : GuideState(fresh)), checks);
    });

    // The person's journey after the six existing steps: name the piece, give it a seam allowance, take an A4 output.
    private static void VerifyGuideJourney(string reportPath, List<string> checks) => WithFresh(fresh =>
    {
        var project = Path.ChangeExtension(reportPath, ".guide-continuation.tcad");
        var pdf = Path.ChangeExtension(reportPath, ".guide-continuation-a4.pdf");
        GuideDelete(project, pdf);
        var source = GuideSeed(fresh, project);
        Render(fresh, Temp("guide-continuation-name"), 1440, 900);
        var card = fresh.SideCard!;
        var offered = GuideShows(fresh, 6, "Bekliyor: Parçaya ad verin") && card.NextStepText.Contains(GuideRenameExample, StringComparison.Ordinal);
        Check(offered, "Guide continuation: after the six first steps the side card shows İlk adımlar 6/9 and Sıradaki adım says to type adı ön beden olsun"
            + (offered ? "" : GuideState(fresh)), checks);

        // 1. Name: typed in the box, then undone with Ctrl+Z.
        var typed = GuideType(fresh, GuideRenameExample);
        Invoke(fresh, "Refresh");
        var renamed = fresh.Document.Pieces.Single(p => p.Id == source.Id).Name == "ön beden";
        var named = typed && renamed && GuideShows(fresh, 7, "Tamamlandı: Parçaya ad verin");
        Check(named, "Guide continuation: typing adı ön beden olsun renames the selected piece and ticks Parçaya ad verin (İlk adımlar 7/9)"
            + (named ? "" : $" [typed={typed} renamed={renamed}]" + GuideState(fresh)), checks);
        var undid = GuideUndo(fresh);
        Invoke(fresh, "Refresh");
        var restored = fresh.Document.Pieces.Single(p => p.Id == source.Id).Name == "Parça 1";
        var kept = undid && restored && GuideShows(fresh, 7, "Tamamlandı: Parçaya ad verin");
        Check(kept, "Guide continuation: undoing the rename brings the old name back and Parçaya ad verin stays ticked"
            + (kept ? "" : $" [undid={undid} restored={restored}]" + GuideState(fresh)), checks);

        // 2. Seam allowance: suggested once the work is saved; typing it previews and Enter adds the seam piece in the box
        //    (stage 3.5), without opening a window. The Tekstil araçları window path is checked in VerifyGuideSeamFromToolsWindow.
        GuideSave(fresh, project, source.Id);
        var seamOffered = card.NextStepText.Contains(GuideSeamExample, StringComparison.Ordinal) && GuideShows(fresh, 7, "Bekliyor: Dikiş payı verin");
        Check(seamOffered, "Guide continuation: once saved, Sıradaki adım says to type 1 cm dikiş payı"
            + (seamOffered ? "" : GuideState(fresh)), checks);
        var before = fresh.Document.Pieces.Count;
        var unticked = GuideShows(fresh, 7, "Bekliyor: Dikiş payı verin");
        string? seamKey = null;
        fresh.HandoffForVerification = (key, _) => seamKey = key;
        var seamTyped = GuideType(fresh, GuideSeamExample);
        fresh.HandoffForVerification = null;
        Invoke(fresh, "Refresh");
        var expectedSeam = PatternTools.Offset(fresh.Document.Pieces.Single(p => p.Id == source.Id), 10);
        var added = fresh.Document.Pieces.Count == before + 1 ? fresh.Document.Pieces[^1] : null;
        var seamAdded = added is not null && added.Name == expectedSeam.Name && added.Points.SequenceEqual(expectedSeam.Points);
        var seamDone = seamTyped && seamKey is null && unticked && seamAdded && GuideShows(fresh, 8, "Tamamlandı: Dikiş payı verin");
        Render(fresh, Temp("guide-continuation-seam"), 1440, 900);
        Check(seamDone, "Guide continuation: typing 1 cm dikiş payı adds the seam piece from the command box and ticks Dikiş payı verin (İlk adımlar 8/9)"
            + (seamDone ? "" : $" [typed={seamTyped} key={seamKey} untickedBefore={unticked} added={seamAdded} last={added?.Name}]" + GuideState(fresh)), checks);
        var seamUndone = GuideUndo(fresh);
        Invoke(fresh, "Refresh");
        var seamKept = seamUndone && fresh.Document.Pieces.Count == before && GuideShows(fresh, 8, "Tamamlandı: Dikiş payı verin");
        Check(seamKept, "Guide continuation: undoing the seam piece keeps Dikiş payı verin ticked"
            + (seamKept ? "" : $" [undid={seamUndone}]" + GuideState(fresh)), checks);

        // 3. Output: suggested once saved; the A4 save dialog closed with Vazgeç and a declined A4 warning do not count, a written file does.
        GuideSave(fresh, project, source.Id);
        var outputOffered = card.NextStepText.Contains(GuideOutputExample, StringComparison.Ordinal) && GuideShows(fresh, 8, "Bekliyor: Çıktı alın");
        Check(outputOffered, "Guide continuation: once saved again, Sıradaki adım says to type a4 pdf yap"
            + (outputOffered ? "" : GuideState(fresh)), checks);
        string? outputKey = null;
        fresh.HandoffForVerification = (key, _) => outputKey = key;   // the save dialog is closed with Vazgeç: the export never starts
        var outputTyped = GuideType(fresh, GuideOutputExample);
        fresh.HandoffForVerification = null;
        Invoke(fresh, "Refresh");
        var cancelled = outputTyped && outputKey == "Handoff.ExportSelectedA4" && !File.Exists(pdf) && GuideShows(fresh, 8, "Bekliyor: Çıktı alın");
        var declined = fresh.StartSelectedA4ForVerification(pdf, ProjectStorage.CaptureVersion(pdf), _ => false);
        Invoke(fresh, "Refresh");
        var notStarted = declined is null && !File.Exists(pdf) && GuideShows(fresh, 8, "Bekliyor: Çıktı alın");
        Check(cancelled && notStarted, "Guide continuation: a cancelled A4 save dialog or a declined A4 warning does not tick Çıktı alın"
            + (cancelled && notStarted ? "" : $" [typed={outputTyped} key={outputKey} cancelled={cancelled} notStarted={notStarted}]" + GuideState(fresh)), checks);
        var export = fresh.StartSelectedA4ForVerification(pdf, ProjectStorage.CaptureVersion(pdf), _ => true);
        if (export is not null) PumpUntil(() => export.IsCompleted);
        Invoke(fresh, "Refresh");
        Render(fresh, Temp("guide-continuation-done"), 1440, 900);
        var written = export is { IsCompletedSuccessfully: true } && fresh.ExportError is null && File.Exists(pdf);
        var finished = written && fresh.FirstSteps.IsComplete && fresh.FirstSteps.Heading == "İlk adımlar 9/9" && !card.FirstStepsVisible;
        Check(finished, "Guide continuation: a written selected-piece A4 PDF ticks Çıktı alın, all nine are done and the finished list hides"
            + (finished ? "" : $" [written={written}]" + GuideState(fresh)), checks);
    });

    // The existing rename path of the detailed layout counts as naming too.
    private static void VerifyGuideRenameField(List<string> checks) => WithFresh(fresh =>
    {
        fresh.SetGuideStateForVerification([], GuideSixDone, false);
        fresh.LoadDocument(new ProjectDocument { Name = "Rehber devamı", Pieces = [GuideRect("Parça 1", 20, 20, 120, 80)] });
        var piece = fresh.Document.Pieces[0];
        fresh.Select(piece.Id);
        Render(fresh, Temp("guide-rename-field"), 1440, 900);
        F<TextBox>(fresh, "name").Text = "Arka beden";
        var apply = Descendants<Button>((FrameworkElement)fresh.Content).First(b => Equals(b.Content, "Konumu ve adı uygula"));
        var clickable = apply.IsEnabled;
        if (clickable) GuideClick(apply);
        var renamed = fresh.Document.Pieces.Single(p => p.Id == piece.Id).Name == "Arka beden";
        Simple(fresh, true);
        Invoke(fresh, "Refresh");
        var ok = clickable && renamed && GuideShows(fresh, 7, "Tamamlandı: Parçaya ad verin");
        Check(ok, "Guide continuation: renaming through Parça adı and Konumu ve adı uygula ticks Parçaya ad verin"
            + (ok ? "" : $" [clickable={clickable} renamed={renamed}]" + GuideState(fresh)), checks);
    });

    // The Tekstil araçları window's own seam action also ticks the step (the window path the box offers for large or unsupported pieces).
    private static void VerifyGuideSeamFromToolsWindow(List<string> checks) => WithFresh(fresh =>
    {
        var source = GuideSeed(fresh, null);
        fresh.Select(source.Id);
        Invoke(fresh, "Refresh");
        var unticked = GuideShows(fresh, 6, "Bekliyor: Dikiş payı verin");
        var before = fresh.Document.Pieces.Count;
        var tools = fresh.CreateTextileToolsAt(1, "10");
        var enabled = false; var toolResult = "";
        try
        {
            var root = (FrameworkElement)tools.Content;
            root.Measure(new Size(900, 700)); root.Arrange(new Rect(0, 0, 900, 700)); root.UpdateLayout();
            var create = Descendants<Button>(root).Single(b => Equals(b.Content, "Dikiş payını ayrı parça oluştur"));
            enabled = create.IsEnabled;
            if (enabled)
            {
                GuideClick(create);
                var busy = typeof(TextileToolsWindow).GetField("offsetBusy", Private)!;
                PumpUntil(() => !(bool)busy.GetValue(tools)!);
            }
            toolResult = ((TextBlock)typeof(TextileToolsWindow).GetField("result", Private)!.GetValue(tools)!).Text;
        }
        finally { tools.Close(); }
        Invoke(fresh, "Refresh");
        var added = fresh.Document.Pieces.Count == before + 1 && SeamAllowanceName.IsCreatedByOffset(fresh.Document.Pieces[^1].Name);
        var ok = unticked && enabled && added && GuideShows(fresh, 7, "Tamamlandı: Dikiş payı verin");
        Check(ok, "Guide continuation: creating the seam piece in the Tekstil araçları window ticks Dikiş payı verin"
            + (ok ? "" : $" [untickedBefore={unticked} enabled={enabled} added={added} tool={toolResult}]" + GuideState(fresh)), checks);
    });

    // Detection is on the document change, not on one window: a seam piece committed by any command counts; a plain piece does not.
    private static void VerifyGuideSeamFromAnyCommand(List<string> checks) => WithFresh(fresh =>
    {
        var source = GuideSeed(fresh, null);
        fresh.ApplyCommand(new CommandEdit("Dikdörtgen çizildi.", "Dikdörtgen", document => document.Pieces.Add(GuideRect("Parça 3", 20, 200, 80, 60)),
            NeedsSelection: false, AddsPiece: true));
        Invoke(fresh, "Refresh");
        var plain = fresh.Document.Pieces.Count == 3 && GuideShows(fresh, 6, "Bekliyor: Dikiş payı verin");
        fresh.Select(source.Id);
        var seam = PatternTools.Offset(fresh.Document.Pieces.Single(p => p.Id == source.Id), 10);
        fresh.ApplyCommand(new CommandEdit("Dikiş payı eklendi.", "Dikiş payı", document => document.Pieces.Add(seam.Clone()), NeedsSelection: true, AddsPiece: true));
        Invoke(fresh, "Refresh");
        var counted = fresh.Document.Pieces.Count == 4 && GuideShows(fresh, 7, "Tamamlandı: Dikiş payı verin");
        Check(plain && counted, "Guide continuation: a seam piece added by any command ticks Dikiş payı verin; a plain new piece does not"
            + (plain && counted ? "" : $" [plain={plain} counted={counted}]" + GuideState(fresh)), checks);
    });

    private static void VerifyGuideOutput(string reportPath, string name, string typed, string expectedKey, string extension,
        Func<MainWindow, PatternPiece, string, Task?> export, List<string> checks) => WithFresh(fresh =>
    {
        var target = Path.ChangeExtension(reportPath, $".guide-output-{name}{extension}");
        GuideDelete(target);
        var piece = GuideSeed(fresh, null);
        string? key = null;
        fresh.HandoffForVerification = (k, _) => key = k;
        var confirmed = GuideType(fresh, typed);
        fresh.HandoffForVerification = null;
        Invoke(fresh, "Refresh");
        // The hand-off alone (its dialog not answered yet) writes nothing and ticks nothing.
        var notYet = GuideShows(fresh, 6, "Bekliyor: Çıktı alın");
        var task = export(fresh, piece, target);
        if (task is not null) PumpUntil(() => task.IsCompleted);
        Invoke(fresh, "Refresh");
        var written = task is { IsCompletedSuccessfully: true } && fresh.ExportError is null && File.Exists(target);
        var ok = confirmed && key == expectedKey && notYet && written && GuideShows(fresh, 7, "Tamamlandı: Çıktı alın");
        Check(ok, $"Guide continuation: a written {name} export, typed as '{typed}', ticks Çıktı alın"
            + (ok ? "" : $" [confirmed={confirmed} key={key} notYet={notYet} written={written}]" + GuideState(fresh)), checks);
    });

    // An export that fails while writing (the destination changed after it was chosen) is not an output.
    private static void VerifyGuideFailedOutput(string reportPath, List<string> checks) => WithFresh(fresh =>
    {
        var target = Path.ChangeExtension(reportPath, ".guide-output-failed.pdf");
        GuideDelete(target);
        GuideSeed(fresh, null);
        var chosen = ProjectStorage.CaptureVersion(target);
        File.WriteAllText(target, "başka bir program bu dosyayı yazdı");
        Task? task = null; string? thrown = null;
        try { task = fresh.StartSelectedA4ForVerification(target, chosen, _ => true); }
        catch (Exception ex) when (ex is InvalidOperationException or IOException) { thrown = ex.Message; }
        if (task is not null) PumpUntil(() => task.IsCompleted);
        Invoke(fresh, "Refresh");
        var failed = thrown is not null || fresh.ExportError is not null;
        var ok = failed && GuideShows(fresh, 6, "Bekliyor: Çıktı alın");
        Check(ok, "Guide continuation: an export that fails to write its file does not tick Çıktı alın"
            + (ok ? "" : $" [failed={failed} thrown={thrown}]" + GuideState(fresh)), checks);
        GuideDelete(target);
    });
}
