using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Core.Guide;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

/// <summary>Headless checks of the real command box inside the simple view: no placeholder, preview, ghost, apply, undo, voice button, fills and chips.</summary>
internal static partial class SimpleViewVerification
{
    private const string BoxCommand = "120 x 80 dikdörtgen";

    private static CommandBarView? InlineBox(MainWindow window) => Descendants<CommandBarView>((FrameworkElement)window.Content).SingleOrDefault();

    private static void VerifyCommandBox(string reportPath, List<string> checks)
    {
        VerifyBoxIsReal(checks);
        VerifyBoxPreviewApplyUndo(reportPath, checks);
        WithFresh(window =>
        {
            window.LoadDocument(new ProjectDocument { Name = "İlk proje" });
            Simple(window, true);
            Render(window, Temp("project-name-command"), 1024, 640);
            var view = InlineBox(window)!;
            view.AutoPreview = false;
            view.SetText("projenin adı Yaz Koleksiyonu olsun");
            view.HandleKey(Key.Enter, ModifierKeys.None);
            Check(view.State == CommandBarState.Preview && window.Document.Name == "İlk proje",
                "Project name stays unchanged until the command is confirmed", checks);
            view.HandleKey(Key.Enter, ModifierKeys.None);
            Check(window.Document.Name == "Yaz Koleksiyonu", "Project rename preserves Turkish capitalization", checks);
            Invoke(window, "Undo");
            Check(window.Document.Name == "İlk proje", "Undo restores the original project name", checks);
        });
        WithFresh(window =>
        {
            var project = new ProjectDocument();
            foreach (var name in new[] { "Ön", "Arka" })
                project.Pieces.Add(new PatternPiece { Name = name, Closed = true,
                    Points = [new(0, 0), new(200, 0), new(200, 300), new(0, 300)] });
            window.LoadDocument(project);
            Simple(window, true);
            Render(window, Temp("measured-marker-command"), 1024, 640);
            var before = window.Document.Clone();
            var view = InlineBox(window)!;
            view.AutoPreview = false;
            view.SetText("150 cm kumaşa iki ön, bir arka yerleştir");
            string? handoffKey=null;
            MeasuredNestingRequest? handedRequest=null;
            window.MeasuredNestingForVerification=request=>handedRequest=request;
            window.HandoffForVerification=(key,run)=> { handoffKey=key;run(); };
            view.HandleKey(Key.Enter, ModifierKeys.None);
            var previewed=view.State == CommandBarState.Preview && view.ShownPlan is not null
                && DocumentSession.ContentEquals(before, window.Document);
            view.HandleKey(Key.Enter, ModifierKeys.None);
            Check(previewed && handoffKey=="Handoff.TextileTools" && handedRequest is not null
                && handedRequest.FabricWidthMm==1500
                && handedRequest.Pieces.SequenceEqual(new[]{new NestingPieceCount("Ön",2),new NestingPieceCount("Arka",1)})
                && DocumentSession.ContentEquals(before, window.Document),
                "Named marker quantities preview from the simple command box without changing the pattern", checks);
        });
        VerifyBoxSeamAllowance(checks);
        VerifyBoxPreviewLeavesWithView(checks);
        VerifyBoxFills(checks);
        VerifyBoxChips(checks);
    }

    // The tree holds the real view (one box, one voice button) and nothing of the former stand-in.
    private static void VerifyBoxIsReal(List<string> checks) => WithFresh(fresh =>
    {
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("box-real-1024x640"), 1024, 640);
        var root = (FrameworkElement)fresh.Content;
        var view = InlineBox(fresh);
        var boxes = Descendants<TextBox>(root).Where(b => AutomationProperties.GetName(b) == "Komut kutusu").ToList();
        var stale = Descendants<TextBox>(root).Any(b => AutomationProperties.GetHelpText(b).Contains("henüz bağlı değil", StringComparison.Ordinal));
        Check(view is not null && boxes.Count == 1 && ReferenceEquals(boxes[0], view.Box) && !stale && fresh.CommandBoxView is null,
            "Simple view contains the real command bar view and no placeholder box", checks);

        var voice = Descendants<Button>(root).Where(b => AutomationProperties.GetName(b) == "Sesle yaz").ToList();
        Check(voice.Count == 1 && view is not null && ReferenceEquals(voice[0], view.VoiceButton) && FullyVisible(voice[0], root),
            "Simple view command box has the Sesle yaz button", checks);

        var names = new[] { "Proje aç", "Projeyi kaydet", "Tüm araçlar" };
        var row = names.Select(n => Descendants<Button>(root).FirstOrDefault(b => AutomationProperties.GetName(b) == n)).ToList();
        Check(view is not null && FullyVisible(view.Box, root) && row.All(b => b is not null && FullyVisible(b, root))
            && row.All(b => !BoundsInRoot(b!, root).IntersectsWith(BoundsInRoot(view.Box, root))),
            "Command box, Aç, Kaydet and Tüm araçlar all fit side by side at 1024x640", checks);

        // Ctrl+K focuses the inline box and opens no second one.
        // Focus is moved to the canvas first: entering the simple view already focused the box once.
        Keyboard.Focus(F<CadCanvas>(fresh, "canvas"));
        var movedAway = view is not null && !ReferenceEquals(FocusManager.GetFocusedElement(fresh), view.Box);
        var handled = fresh.HandleCommandBoxShortcut(ModifierKeys.Control, Key.K);
        Check(movedAway && handled && !fresh.IsCommandBoxOpen && fresh.CommandBoxView is null && view is not null
            && (view.Box.IsKeyboardFocused || ReferenceEquals(FocusManager.GetFocusedElement(fresh), view.Box)),
            "Ctrl+K focuses the inline command box in the simple view instead of opening a popup", checks);
    });

    // Typing shows the preview and the ghost without touching the document; the second Enter applies once; undo removes it.
    private static void VerifyBoxPreviewApplyUndo(string reportPath, List<string> checks)
    {
        WithFresh(fresh =>
        {
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            Render(fresh, Temp("box-apply"), 1440, 900);
            var view = InlineBox(fresh)!; view.AutoPreview = false;
            var canvas = F<CadCanvas>(fresh, "canvas"); var session = F<DocumentSession>(fresh, "session");
            var scaleField=typeof(CadCanvas).GetField("scale",PrivateInstance)!;
            var offsetField=typeof(CadCanvas).GetField("offset",PrivateInstance)!;
            var viewScaleBefore=(double)scaleField.GetValue(canvas)!;
            var viewOffsetBefore=(Vector)offsetField.GetValue(canvas)!;
            var before = fresh.Document.Clone(); var undoBefore = session.UndoCount;
            var turkish = System.Globalization.CultureInfo.CurrentCulture.Name == "tr-TR";
            view.SetText(turkish ? "DİKDÖRTGEN 12,5 CM X 8 CM" : BoxCommand);
            view.HandleKey(Key.Enter, ModifierKeys.None);
            var previewed = view.State == CommandBarState.Preview && view.ShownPlan is not null && canvas.Ghost is not null;
            var visiblePreviewPreservesView=!turkish || ((double)scaleField.GetValue(canvas)! == viewScaleBefore && (Vector)offsetField.GetValue(canvas)! == viewOffsetBefore);
            var untouched = DocumentSession.ContentEquals(fresh.Document, before) && session.UndoCount == undoBefore && fresh.Document.Pieces.Count == 0;
            Render(fresh, ReportPng(reportPath, 1440, 900), 1440, 900);
            view.HandleKey(Key.Enter, ModifierKeys.None);
            var applied = fresh.Document.Pieces.Count == 1 && session.UndoCount == undoBefore + 1;
            var viewRestored=(double)scaleField.GetValue(canvas)! == viewScaleBefore && (Vector)offsetField.GetValue(canvas)! == viewOffsetBefore;
            if (applied)
            {
                var bounds = Geometry.Bounds(fresh.Document.Pieces[0].Points);
                Check(bounds.Width == (turkish ? 125 : 1200) && bounds.Height == (turkish ? 80 : 800),
                    $"Command box produced {bounds.Width} x {bounds.Height} mm under {System.Globalization.CultureInfo.CurrentCulture.Name}", checks);
            }
            Invoke(fresh, "Undo");
            var undone = fresh.Document.Pieces.Count == 0 && DocumentSession.ContentEquals(fresh.Document, before);
            Check(previewed && visiblePreviewPreservesView && untouched && applied && viewRestored && undone,
                "Simple view command box previews with a ghost, applies one piece on the second Enter and undo removes it"
                + (previewed && visiblePreviewPreservesView && untouched && applied && viewRestored && undone ? "" : $" [previewed={previewed} visiblePreviewPreservesView={visiblePreviewPreservesView} untouched={untouched} applied={applied} viewRestored={viewRestored} undone={undone}]"), checks);
        });

        // The card that grows past the box never shrinks the canvas below the simple view floors.
        foreach (var (width, height, floor) in new[] { (1024, 640, Floor1024), (1440, 900, Floor1440) })
            WithFresh(fresh =>
            {
                fresh.LoadDocument(new ProjectDocument());
                Simple(fresh, true);
                Render(fresh, Temp($"box-floor-{width}"), width, height);
                var view = InlineBox(fresh)!; view.AutoPreview = false;
                view.SetText(BoxCommand); view.HandleKey(Key.Enter, ModifierKeys.None);
                if (width == 1024) Render(fresh, ReportPng(reportPath, width, height), width, height);
                else Render(fresh, Temp("box-floor-shown"), width, height);
                var canvas = F<CadCanvas>(fresh, "canvas");
                checks.Add($"[measured] simple view canvas height {canvas.ActualHeight:0.#} px with a command preview shown at {width}x{height}");
                CheckFloor(canvas.ActualHeight, floor, $"Canvas keeps at least {floor} px of height in the simple view while the command preview is shown at {width}x{height}", checks);
                var root = (FrameworkElement)fresh.Content;
                Check(FullyVisible(view.ApplyButton, root) && FullyVisible(view.CancelButton, root),
                    $"Preview card with Uygula and Vazgeç stays fully visible at {width}x{height}"
                    + (FullyVisible(view.ApplyButton, root) && FullyVisible(view.CancelButton, root) ? ""
                        : $" [state={view.State} apply={BoundsInRoot(view.ApplyButton, root)}/{VisibleBoundsInRoot(view.ApplyButton, root)} cancel={BoundsInRoot(view.CancelButton, root)}/{VisibleBoundsInRoot(view.CancelButton, root)}]"), checks);

                // The frame and its labels are never hidden by the card, and the card never reaches the tool rail.
                var canvasBox = BoundsInRoot(canvas, root);
                var ghostBox = canvas.GhostScreenBounds() is { } g ? new Rect(canvasBox.X + g.X, canvasBox.Y + g.Y, g.Width, g.Height) : Rect.Empty;
                var card = BoundsInRoot(view.PreviewRow, root); card.Inflate(6, 6);
                var ghostClear = !ghostBox.IsEmpty && !ghostBox.IntersectsWith(card) && canvasBox.Contains(ghostBox);
                var railClear = F<Dictionary<string, Button>>(fresh, "toolButtons").Values.All(tool => !BoundsInRoot(tool, root).IntersectsWith(card));
                Check(ghostClear && railClear, $"Command preview card hides neither the preview frame with its labels nor the tool rail at {width}x{height}"
                    + (ghostClear && railClear ? "" : $" [ghost={ghostBox} card={card} canvas={canvasBox} railClear={railClear}]"), checks);
            });
    }

    // Stage 3.5 (test-first): the simple view's own box turns "1 cm dikiş payı" into a canvas preview and one added piece, not a window.
    // The expected outline is computed independently with the engine the Tekstil araçları window uses.
    private static void VerifyBoxSeamAllowance(List<string> checks) => WithFresh(fresh =>
    {
        var source = new PatternPiece { Name = "Ön beden", Closed = true, Points = [new(20, 20), new(500, 20), new(500, 640), new(20, 640)] };
        fresh.LoadDocument(new ProjectDocument { Pieces = [source] });
        Simple(fresh, true);
        Render(fresh, Temp("box-seam"), 1440, 900);
        fresh.Select(source.Id);
        var view = InlineBox(fresh)!; view.AutoPreview = false;
        string? handed = null;
        fresh.HandoffForVerification = (key, _) => handed = key;
        var session = F<DocumentSession>(fresh, "session"); var canvas = F<CadCanvas>(fresh, "canvas");
        var before = fresh.Document.Clone(); var undoBefore = session.UndoCount;
        var expected = TekstilCAD.Patterns.PatternTools.Offset(before.Pieces[0].Clone(), 10);
        view.SetText("1 cm dikiş payı");
        view.HandleKey(Key.Enter, ModifierKeys.None);
        var previewed = view.State == CommandBarState.Preview && handed is null && view.RowText.Contains("10 mm", StringComparison.Ordinal)
            && canvas.Ghost is { } ghost && ghost.Polygons.Any(p => p.Points.SequenceEqual(expected.Points))
            && DocumentSession.ContentEquals(before, fresh.Document) && session.UndoCount == undoBefore;
        view.HandleKey(Key.Enter, ModifierKeys.None);
        var added = fresh.Document.Pieces.Where(p => p.Id != source.Id).ToList();
        var applied = handed is null && added.Count == 1 && added[0].Points.SequenceEqual(expected.Points) && added[0].Name == expected.Name
            && fresh.Document.Pieces.Single(p => p.Id == source.Id).Points.SequenceEqual(before.Pieces[0].Points)
            && fresh.Selected?.Id == added[0].Id && session.UndoCount == undoBefore + 1;
        Invoke(fresh, "Undo");
        var undone = DocumentSession.ContentEquals(before, fresh.Document) && session.UndoCount == undoBefore;
        Check(previewed && applied && undone,
            "Simple view command box: “1 cm dikiş payı” previews the seam outline on the canvas without a window, the second Enter adds exactly one seam-allowance piece and Undo removes it"
            + (previewed && applied && undone ? "" : $" [previewed={previewed} applied={applied} undone={undone} state={view.State} handoff={handed ?? "none"} row=\"{view.RowText}\"]"), checks);
    });

    // A preview left in the box must not outlive the simple view: the ghost goes when the detailed layout returns.
    private static void VerifyBoxPreviewLeavesWithView(List<string> checks) => WithFresh(fresh =>
    {
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("box-detach"), 1440, 900);
        var view = InlineBox(fresh)!; view.AutoPreview = false;
        view.SetText(BoxCommand); view.HandleKey(Key.Enter, ModifierKeys.None);
        var shown = F<CadCanvas>(fresh, "canvas").Ghost is not null;
        Simple(fresh, false);
        Check(shown && F<CadCanvas>(fresh, "canvas").Ghost is null && fresh.Document.Pieces.Count == 0,
            "Switching to the detailed layout drops the command preview ghost", checks);
    });

    private static string ReportPng(string reportPath, int width, int height)
        => Path.ChangeExtension(reportPath, $".simple-view-command-preview-{width}x{height}.png");

    // An All tools "fill" entry and the side card task put their text into this box and apply nothing.
    private static void VerifyBoxFills(List<string> checks) => WithFresh(fresh =>
    {
        fresh.SetGuideStateForVerification([], FirstStepsTracker.Fresh, true);
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        Render(fresh, Temp("box-fills"), 1440, 900);
        var view = InlineBox(fresh)!; var before = fresh.Document.Clone();
        fresh.OpenAllToolsSheet();
        var fill = SheetRows(fresh).First(r => r.Entry.Kind == CommandCatalogueKind.Fill && r.Row.IsEnabled);
        fill.Row.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
        var fromSheet = view.Box.Text == fill.Entry.Examples[0] && !fresh.IsAllToolsSheetOpen;
        view.SetText("");
        var task = fresh.SideCard!.TaskButtons.Single(b => AutomationProperties.GetName(b) == "Ölçü yazarak başla");
        task.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
        var text = view.Box.Text;
        var fromCard = text.Length > 0 && fresh.CreateCommandBarHost().Preview(text, true).Kind == CommandPreviewKind.Plan;
        Check(fromSheet && fromCard && DocumentSession.ContentEquals(fresh.Document, before),
            "All tools fill entry and the side card start task put their text into the real command box without applying it"
            + (fromSheet && fromCard ? "" : $" [fromSheet={fromSheet} fromCard={fromCard} text={text}]"), checks);
    });

    // Every example chip shown in the simple view (empty project, piece not selected, piece selected) parses to a plan.
    private static void VerifyBoxChips(List<string> checks) => WithFresh(fresh =>
    {
        var host = fresh.CreateCommandBarHost();
        var bad = new List<string>(); var seen = 0;
        // The view only keeps chips the planner accepts, so besides parsing, each state must still offer its expected texts.
        void Scan(string state, params string[] expected)
        {
            Invoke(fresh, "Refresh");
            var texts = InlineBox(fresh)!.ChipButtons.Select(c => (string)c.Tag).ToList();
            seen += texts.Count;
            foreach (var text in texts)
                if (host.Preview(text, true).Kind != CommandPreviewKind.Plan) bad.Add($"{state}: {text}");
            foreach (var want in expected)
                if (!texts.Contains(want)) bad.Add($"{state}: missing {want}");
        }
        fresh.LoadDocument(new ProjectDocument());
        Simple(fresh, true);
        // The empty project shows the start tasks, which hide these chips (checked with the start tasks).
        Scan("empty");
        fresh.LoadDocument(new ProjectDocument { Pieces = [new PatternPiece { Name = "Parça 1", Points = [new(30, 40), new(150, 40), new(150, 120), new(30, 120)] }] });
        Scan("unselected", "parça 1 seç");
        fresh.Select(fresh.Document.Pieces[0].Id);
        Scan("selected", "genişliği 95 yap", "25 sağa taşı", "90 sağa döndür");
        // A valid closed linear polygon can be resized by its boundary box; the planner owns this decision.
        fresh.LoadDocument(new ProjectDocument { Pieces = [new PatternPiece { Name = "Parça 2", Points = [new(0, 0), new(100, 0), new(60, 80)] }] });
        fresh.Select(fresh.Document.Pieces[0].Id);
        Invoke(fresh, "Refresh");
        var polygonResize = InlineBox(fresh)!.ChipButtons.Any(c => (string)c.Tag == "genişliği 95 yap") && InlineBox(fresh)!.ChipButtons.Any(c => (string)c.Tag == "25 sağa taşı");
        Check(seen >= 5 && bad.Count == 0 && polygonResize, "Every example chip in the simple view command box parses to a plan and the planner offers resize for a valid closed polygon"
            + (seen >= 5 && bad.Count == 0 && polygonResize ? "" : $" [{seen} chips; polygonResize={polygonResize}; {string.Join("; ", bad)}]"), checks);
    });
}
