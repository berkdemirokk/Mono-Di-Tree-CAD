using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using TekstilCAD.MachineGateway;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// Plan item 3.8, review follow-up: the machine simulator is hidden from the simple view, so nothing it left behind in the detailed view
// may name it there. The simulator's history is warmed through its real classic button in the detailed view (once completely before
// the switch, once finishing after the switch), the view is switched the way F9 and the switch button do it (ToggleSimpleView), and
// no visible text or automation name of the simple view window may name a hidden tool. Back in the detailed view the readiness notice
// is shown again, unchanged.
internal static partial class SimpleViewVerification
{
    private static void VerifyExperimentalSwitch(List<string> checks)
    {
        var problems = new List<string>();
        foreach (var finishesInSimpleView in new[] { false, true })
        {
            var where = finishesInSimpleView ? "load finishing in the simple view" : "warmed before the switch";
            WithFresh(fresh =>
            {
                fresh.LoadDocument(new TekstilCAD.Core.ProjectDocument());
                var spool = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(ReportPath))!, "simple-view-tmp-machine-queue-" + Guid.NewGuid().ToString("N"));
                using var reached = new ManualResetEventSlim(); using var release = new ManualResetEventSlim(!finishesInSimpleView);
                fresh.MachineQueueFactory = () => { reached.Set(); release.Wait(); return new SimulationQueue(spool); };
                try
                {
                    if (fresh.IsSimpleView) { problems.Add($"{where}: the window did not start in the detailed view"); return; }
                    var message = F<TextBox>(fresh, "machineQueueMessage");
                    var button = fresh.FindClassicControls("Makine simülatörü…").OfType<Button>().SingleOrDefault();
                    if (button is null) { problems.Add($"{where}: no classic simulator button"); return; }
                    button.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
                    PumpUntil(() => reached.IsSet);
                    if (!finishesInSimpleView) PumpUntil(() => !fresh.MachineQueueLoading);
                    Invoke(fresh, "ToggleSimpleView");
                    if (!fresh.IsSimpleView) { problems.Add($"{where}: the switch to the simple view was refused"); return; }
                    if (finishesInSimpleView) { release.Set(); PumpUntil(() => !fresh.MachineQueueLoading); }
                    if (!message.Text.Contains("hazır", StringComparison.Ordinal)) problems.Add($"{where}: the simulator history did not load (\"{message.Text}\")");
                    foreach (var (width, height) in new[] { (1024, 640), (1440, 900) })
                    {
                        Render(fresh, Temp($"experimental-switch-{width}x{height}"), width, height);
                        var root = (FrameworkElement)fresh.Content;
                        foreach (var mention in VisibleHiddenToolMentions(root)) problems.Add($"{where}, simple view {width}x{height}: visible {mention}");
                        if (!VisibleBoundsInRoot(message, root).IsEmpty) problems.Add($"{where}, simple view {width}x{height}: simulator notice visible");
                    }
                    Invoke(fresh, "ToggleSimpleView");
                    if (fresh.IsSimpleView) { problems.Add($"{where}: the switch back to the detailed view was refused"); return; }
                    Render(fresh, Temp("experimental-switch-detailed-1440x900"), 1440, 900);
                    var detailedRoot = (FrameworkElement)fresh.Content;
                    if (message.Visibility != Visibility.Visible || !message.Text.Contains("hazır", StringComparison.Ordinal) || !FullyVisible(message, detailedRoot))
                        problems.Add($"{where}: detailed view notice not back (visibility={message.Visibility}, visible={FullyVisible(message, detailedRoot)}, \"{message.Text}\")");
                }
                finally
                {
                    release.Set();
                    PumpUntil(() => !fresh.MachineQueueLoading);
                    try { if (Directory.Exists(spool)) Directory.Delete(spool, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
                }
            });
        }
        Check(problems.Count == 0,
            "Simulator history warmed in the detailed view leaves nothing naming the hidden tools in the simple view, and its notice is back in the detailed view"
            + (problems.Count == 0 ? "" : " [" + string.Join("; ", problems.Take(6)) + "]"), checks);
    }
}
