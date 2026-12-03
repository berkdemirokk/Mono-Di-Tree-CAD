using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// Plan item 3.8 (docs/BITIRME_PLANI.md, "Doğrulanmamış araçlara 'Deneysel' etiketi; makine simülatörü ve kalıp isteği basit görünümden
// gizlenir"): acceptance checks written before the code by a different session than the one that implements it. They drive the real
// main window: the simple view's "Tüm araçlar" page (opened, searched, scrolled, rendered at 1024 x 640), its inline command box
// (typing, Enter), and in the detailed view the classic buttons and the Ctrl+K box. Only what a person can see or a screen reader can
// read is used. The Core half (which entries carry the flags, and why) is tests/TekstilCAD.Tests/Commands/ExperimentalToolsTests.cs.
// Never weaken a check to make it pass.
//
// Reading of the plan wording. In today's simple view the machine simulator and the design request are offered in exactly two
// places: the "Tüm araçlar" page (which exists only in the simple view) and the typed command; the side card, the "Deneyin" chips and
// the example list never offered them. So "basit görünümden gizlenir" means: not on that page, not found by its search, nowhere
// visible in the simple view window, and typing them there opens nothing. The detailed view keeps both classic buttons unchanged
// (same content, enabled) and its Ctrl+K box still opens them.
//
// Contract the checks pin:
// - Simple view, "Tüm araçlar": no row for start.design-request or size.machine, also not for the searches "makine", "simülatör",
//   "elbise isteği", "kalıp isteği", "deneme dosyası"; every other catalogue entry still has its row. No visible element of the
//   simple view window (page open, or start card with the example list open) shows "makine simülatörü", "makine dosyası",
//   "kalıp isteği" or "elbise isteği".
// - Every other Experimental entry (size.seam, size.dart, size.grade, size.nest, exchange.export-all, piece.grainline,
//   exchange.grain-review, exchange.notch-review, exchange.selected-notch-review) shows inside its row exactly one TextBlock whose Text
//   is "Deneysel"; the row's automation name starts with the entry title and contains "Deneysel", its help text contains "Deneysel".
//   At 1024 x 640 the label lies inside its row, is not cut (actual size >= desired size) and is fully visible once its row is
//   scrolled into view; the same holds in a search result list ("pastal"). Rows of other entries have no such label, keep the entry
//   title as automation name and say nothing about "Deneysel".
// - Simple view, command box: "makine dosyası hazırla", "simülatörü aç", "elbise isteği yaz", "kalıp isteği hazırla" + Enter give a
//   refusal (CommandBarState.Refusal), not a preview; its row text contains "deneysel" (any case) and "Ayrıntılı görünüm" (where the
//   tool is). A second Enter still opens nothing (no hand-off), the view stays simple and the project is unchanged.
//   Why a refusal and not "opens with a notice": opening would contradict "gizlenir"; a reasoned refusal is the shared rule for what a
//   view does not support, and it tells the user where the tool is.
// - Detailed view (also after a trip to the simple view and back): the classic "Makine simülatörü…" and "Kalıp isteği hazırla…"
//   buttons exist once each, are enabled, sit in the visible command strip and carry "Deneysel" in their tool tip (the only place the
//   hidden tools can show the label); "makine dosyası hazırla" / "elbise isteği yaz" typed into the Ctrl+K box preview and then hand
//   off to OpenMachineCenter / OpenDesignRequest as today.
internal static partial class SimpleViewVerification
{
    private const string ExperimentalLabel = "Deneysel";

    private static readonly string[] SimpleHiddenIds = ["start.design-request", "size.machine"];

    private static readonly string[] ShownExperimentalIds =
    [
        "size.seam", "size.dart", "size.grade", "size.nest", "exchange.export-all",
        "piece.grainline", "exchange.grain-review", "exchange.notch-review", "exchange.selected-notch-review",
    ];

    private static readonly string[] HiddenToolPhrases = ["makine simulatoru", "makine dosyasi", "kalip istegi", "elbise istegi"];

    /// <summary>Reads a catalogue flag of plan item 3.8 by name; false while the property does not exist.</summary>
    private static bool CatalogueFlag(CommandCatalogueEntry entry, string name)
        => typeof(CommandCatalogueEntry).GetProperty(name)?.GetValue(entry) is true;

    /// <summary>How many rows the simple view's "Tüm araçlar" page lists with an empty search: every entry not hidden from the simple view.</summary>
    private static int SimpleSheetEntryCount => CommandCatalogue.Entries.Count(e => !CatalogueFlag(e, "HiddenInSimpleView"));

    private sealed class ExperimentalBoxHost : ICommandBoxHost
    {
        public bool IsOpen { get; private set; }
        public void Open(CommandBarView view) => IsOpen = true;
        public void Close() => IsOpen = false;
    }

    private static void VerifyExperimentalTools(string reportPath, List<string> checks)
    {
        VerifyExperimentalHiddenFromSimpleView(checks);
        VerifyExperimentalLabels(reportPath, checks);
        VerifyExperimentalTypedInSimpleView(checks);
        VerifyExperimentalReachableInDetailedView(checks);
    }

    private static string? ShownText(FrameworkElement element) => element switch
    {
        TextBlock block => block.Text,
        ContentControl { Content: string content } => content,
        TextBox box => box.Text,
        _ => null,
    };

    // Visible elements whose text or automation name names one of the hidden tools.
    private static List<string> VisibleHiddenToolMentions(FrameworkElement root)
    {
        var found = new List<string>();
        foreach (var element in Descendants<FrameworkElement>(root))
        {
            var texts = new[] { ShownText(element), AutomationProperties.GetName(element) }.Where(t => !string.IsNullOrWhiteSpace(t)).Select(t => t!);
            foreach (var text in texts)
            {
                var folded = CommandCatalogue.Fold(text);
                if (!HiddenToolPhrases.Any(p => folded.Contains(p, StringComparison.Ordinal))) continue;
                if (VisibleBoundsInRoot(element, root) is { IsEmpty: false } visible && visible.Width > .5 && visible.Height > .5)
                    found.Add($"{element.GetType().Name} \"{text}\"");
                break;
            }
        }
        return found;
    }

    // The two hidden tools are not on the page, not found by its search and not visible anywhere in the simple view; nothing else went.
    private static void VerifyExperimentalHiddenFromSimpleView(List<string> checks)
    {
        var problems = new List<string>();
        WithFresh(fresh =>
        {
            Simple(fresh, true);
            fresh.Select(fresh.Document.Pieces[0].Id);
            if (!fresh.OpenAllToolsSheet()) { problems.Add("the page did not open"); return; }
            Render(fresh, Temp("experimental-hidden-1024x640"), 1024, 640);
            var root = (FrameworkElement)fresh.Content;
            var listed = SheetRows(fresh).Select(r => r.Entry.Id).ToList();
            var leaked = listed.Intersect(SimpleHiddenIds).ToList();
            if (leaked.Count > 0) problems.Add("listed: " + string.Join(",", leaked));
            var missing = CommandCatalogue.Entries.Select(e => e.Id).Except(SimpleHiddenIds).Except(listed).ToList();
            if (missing.Count > 0) problems.Add("other entries missing: " + string.Join(",", missing.Take(6)));
            if (listed.Count != CommandCatalogue.Entries.Length - SimpleHiddenIds.Length) problems.Add($"{listed.Count} rows instead of {CommandCatalogue.Entries.Length - SimpleHiddenIds.Length}");
            var box = Logical<TextBox>(fresh.AllToolsSheetRoot!).Single(t => AutomationProperties.GetName(t) == "Araç ara");
            foreach (var query in new[] { "makine", "simülatör", "elbise isteği", "kalıp isteği", "deneme dosyası" })
            {
                box.Text = query;
                var hits = SheetRows(fresh).Select(r => r.Entry.Id).Intersect(SimpleHiddenIds).ToList();
                if (hits.Count > 0) problems.Add($"search \"{query}\" lists {string.Join(",", hits)}");
            }
            box.Text = "";
            root.Measure(new Size(1024, 640)); root.Arrange(new Rect(0, 0, 1024, 640)); root.UpdateLayout();
            foreach (var mention in VisibleHiddenToolMentions(root)) problems.Add("page open, visible: " + mention);
            fresh.CloseAllToolsSheet();
        });
        WithFresh(fresh =>
        {
            // Empty project: the start card, the chips and the example list are what a beginner sees first.
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            InlineBox(fresh)!.ShowExamples(true);
            Render(fresh, Temp("experimental-start-1024x640"), 1024, 640);
            var root = (FrameworkElement)fresh.Content;
            foreach (var mention in VisibleHiddenToolMentions(root)) problems.Add("start card, visible: " + mention);
            var chips = InlineBox(fresh)!.ChipButtons.Select(c => CommandCatalogue.Fold((string)c.Tag)).Concat(CommandBarView.AllExamples.Select(CommandCatalogue.Fold)).ToList();
            foreach (var chip in chips.Where(c => HiddenToolPhrases.Any(p => c.Contains(p, StringComparison.Ordinal)) || c.Contains("simulator", StringComparison.Ordinal)))
                problems.Add("example offers: " + chip);
            InlineBox(fresh)!.ShowExamples(false);
        });
        Check(problems.Count == 0,
            "Simple view does not offer the machine simulator or the design request: no Tüm araçlar row (also not by search), nothing visible in the window, every other entry still listed"
            + (problems.Count == 0 ? "" : " [" + string.Join("; ", problems.Take(8)) + "]"), checks);
    }

    // Every shown Experimental entry carries a visible, unclipped "Deneysel" label at 1024 x 640, in the grid and in a search list.
    private static void VerifyExperimentalLabels(string reportPath, List<string> checks)
    {
        var problems = new List<string>(); string? rendered = null;
        WithFresh(fresh =>
        {
            Simple(fresh, true);
            fresh.Select(fresh.Document.Pieces[0].Id);
            if (!fresh.OpenAllToolsSheet()) { problems.Add("the page did not open"); return; }
            rendered = Path.ChangeExtension(reportPath, ".all-tools-experimental-1024x640.png");
            Render(fresh, rendered, 1024, 640);
            var root = (FrameworkElement)fresh.Content;

            void Inspect(string where, IEnumerable<string> experimentalIds, bool checkOthers)
            {
                var wanted = experimentalIds.ToHashSet(StringComparer.Ordinal);
                var rows = SheetRows(fresh);
                foreach (var id in wanted.Where(id => rows.All(r => r.Entry.Id != id))) problems.Add($"{where}: no row for {id}");
                foreach (var (entry, row) in rows)
                {
                    var labels = Logical<TextBlock>(row).Where(t => t.Text == ExperimentalLabel).ToList();
                    var name = AutomationProperties.GetName(row); var help = AutomationProperties.GetHelpText(row);
                    if (!wanted.Contains(entry.Id))
                    {
                        if (!checkOthers) continue;
                        if (labels.Count > 0 || name != entry.Title || help.Contains(ExperimentalLabel, StringComparison.OrdinalIgnoreCase))
                            problems.Add($"{where}: {entry.Id} is not experimental but shows the label (name \"{name}\")");
                        continue;
                    }
                    if (labels.Count != 1) { problems.Add($"{where}: {entry.Id} has {labels.Count} \"{ExperimentalLabel}\" labels"); continue; }
                    if (!name.StartsWith(entry.Title, StringComparison.Ordinal) || !name.Contains(ExperimentalLabel, StringComparison.Ordinal))
                        problems.Add($"{where}: {entry.Id} automation name \"{name}\"");
                    if (!help.Contains(ExperimentalLabel, StringComparison.Ordinal)) problems.Add($"{where}: {entry.Id} help text \"{help}\"");
                    var label = labels[0];
                    row.BringIntoView(); root.UpdateLayout(); row.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle); root.UpdateLayout();
                    var inRow = BoundsInRoot(label, row);
                    var inside = inRow.Left >= -.5 && inRow.Top >= -.5 && inRow.Right <= row.ActualWidth + .5 && inRow.Bottom <= row.ActualHeight + .5;
                    var whole = label.ActualWidth + label.Margin.Left + label.Margin.Right >= label.DesiredSize.Width - .5
                        && label.ActualHeight + label.Margin.Top + label.Margin.Bottom >= label.DesiredSize.Height - .5;
                    if (label.Visibility != Visibility.Visible || label.ActualWidth < 1 || !inside || !whole || !FullyVisible(label, root))
                        problems.Add($"{where}: {entry.Id} label cut or hidden (inside={inside}, whole={whole}, visible={FullyVisible(label, root)}, {label.ActualWidth:0.#}x{label.ActualHeight:0.#})");
                }
            }

            Inspect("1024x640 grid", ShownExperimentalIds, checkOthers: true);
            var box = Logical<TextBox>(fresh.AllToolsSheetRoot!).Single(t => AutomationProperties.GetName(t) == "Araç ara");
            box.Text = "pastal";
            root.Measure(new Size(1024, 640)); root.Arrange(new Rect(0, 0, 1024, 640)); root.UpdateLayout();
            if (SheetRows(fresh).All(r => r.Entry.Id != "size.nest")) problems.Add("search \"pastal\" does not list size.nest");
            Inspect("search \"pastal\"", ["size.nest"], checkOthers: false);
            fresh.CloseAllToolsSheet();
        });
        Check(problems.Count == 0 && rendered is not null && File.Exists(rendered) && new FileInfo(rendered).Length > 2000,
            "Tüm araçlar shows a visible, unclipped “Deneysel” label (also in its automation name and help text) on exactly the unverified tools at 1024x640 (.all-tools-experimental-1024x640.png)"
            + (problems.Count == 0 ? "" : " [" + string.Join("; ", problems.Take(8)) + "]"), checks);
    }

    // Typing a hidden tool in the simple view gives a reasoned refusal that says where it is, and opens nothing.
    private static void VerifyExperimentalTypedInSimpleView(List<string> checks)
    {
        var problems = new List<string>();
        WithFresh(fresh =>
        {
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            Render(fresh, Temp("experimental-typed-1024x640"), 1024, 640);
            var view = InlineBox(fresh)!; view.AutoPreview = false;
            string? handed = null;
            fresh.HandoffForVerification = (key, _) => handed ??= key;
            var before = fresh.Document.Clone();
            foreach (var typed in new[] { "makine dosyası hazırla", "simülatörü aç", "elbise isteği yaz", "kalıp isteği hazırla" })
            {
                view.SetText(typed);
                view.HandleKey(Key.Enter, ModifierKeys.None);
                var state = view.State; var row = view.RowText;
                view.HandleKey(Key.Enter, ModifierKeys.None);
                var reasons = new List<string>();
                if (state != CommandBarState.Refusal) reasons.Add("state " + state);
                if (!row.Contains("deneysel", StringComparison.OrdinalIgnoreCase)) reasons.Add("does not say deneysel");
                if (!row.Contains("Ayrıntılı görünüm", StringComparison.Ordinal)) reasons.Add("does not name Ayrıntılı görünüm");
                if (handed is not null) reasons.Add("handed off " + handed);
                if (!fresh.IsSimpleView) reasons.Add("left the simple view");
                if (!DocumentSession.ContentEquals(before, fresh.Document)) reasons.Add("project changed");
                if (reasons.Count > 0) problems.Add($"“{typed}”: {string.Join(", ", reasons)} (row \"{row}\")");
                handed = null;
                view.SetText("");
            }
            fresh.HandoffForVerification = null;
        });
        Check(problems.Count == 0,
            "Simple view command box: typing the machine simulator or the design request opens nothing and answers that it is an experimental tool of the Ayrıntılı görünüm"
            + (problems.Count == 0 ? "" : " [" + string.Join("; ", problems.Take(4)) + "]"), checks);
    }

    // The detailed view keeps both tools: the classic buttons (labelled in their tool tip) and the typed hand-off, also after the simple view.
    private static void VerifyExperimentalReachableInDetailedView(List<string> checks)
    {
        var problems = new List<string>();
        WithFresh(fresh =>
        {
            fresh.LoadDocument(new ProjectDocument());
            Simple(fresh, true);
            Simple(fresh, false);
            Render(fresh, Temp("experimental-detailed-1440x900"), 1440, 900);
            var strip = F<FrameworkElement>(fresh, "commandAreaPanel");
            if (fresh.IsSimpleView || strip.Visibility != Visibility.Visible) problems.Add("detailed view or its command strip is not shown");
            fresh.CommandBoxHostForVerification = () => new ExperimentalBoxHost();
            foreach (var (label, typed, key, method) in new[]
            {
                ("Makine simülatörü…", "makine dosyası hazırla", "Handoff.MachineCenter", "OpenMachineCenter"),
                ("Kalıp isteği hazırla…", "elbise isteği yaz", "Handoff.DesignRequest", "OpenDesignRequest"),
            })
            {
                var buttons = fresh.FindClassicControls(label).OfType<Button>().ToList();
                if (buttons.Count != 1) { problems.Add($"{label}: {buttons.Count} classic buttons"); continue; }
                var button = buttons[0];
                var inStrip = false;
                for (DependencyObject? up = button; up is not null; up = LogicalTreeHelper.GetParent(up)) if (ReferenceEquals(up, strip)) { inStrip = true; break; }
                if (!button.IsEnabled || !inStrip) problems.Add($"{label}: enabled={button.IsEnabled} inStrip={inStrip}");
                if (button.ToolTip is not string tip || !tip.Contains(ExperimentalLabel, StringComparison.Ordinal))
                    problems.Add($"{label}: tool tip without \"{ExperimentalLabel}\" ({button.ToolTip})");
                (string Key, string Method)? handed = null;
                fresh.HandoffForVerification = (k, run) => handed = (k, run.Method.Name);
                var opened = fresh.IsCommandBoxOpen || fresh.HandleCommandBoxShortcut(ModifierKeys.Control, Key.K);
                var view = fresh.CommandBoxView;
                if (!opened || view is null) { problems.Add($"{typed}: Ctrl+K did not open the box"); continue; }
                view.AutoPreview = false;
                view.SetText(typed);
                view.HandleKey(Key.Enter, ModifierKeys.None);
                var previewed = view.State == CommandBarState.Preview;
                view.HandleKey(Key.Enter, ModifierKeys.None);
                if (!previewed || handed != (key, method)) problems.Add($"“{typed}”: previewed={previewed} handed={handed?.Key ?? "none"}/{handed?.Method ?? "-"} row \"{view.RowText}\"");
                fresh.HandoffForVerification = null;
                view.SetText("");
            }
        });
        Check(problems.Count == 0,
            "Detailed view keeps the machine simulator and the design request: classic buttons enabled with “Deneysel” in their tool tip, and the typed commands still open them"
            + (problems.Count == 0 ? "" : " [" + string.Join("; ", problems.Take(6)) + "]"), checks);
    }
}
