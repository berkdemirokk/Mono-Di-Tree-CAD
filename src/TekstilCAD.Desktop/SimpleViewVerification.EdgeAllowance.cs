using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using TekstilCAD.Core;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

internal static partial class SimpleViewVerification
{
    private static void VerifyEdgeAllowanceAction(List<string> checks) => WithFresh(window =>
    {
        Simple(window, false);
        var piece = new PatternPiece { Name = "Cep", Closed = true, Points = [new(0, 0), new(100, 0), new(100, 150), new(0, 150)] };
        window.LoadDocument(new ProjectDocument { Pieces = [piece] });
        window.Select(piece.Id);
        var before = window.Document.Clone();
        var session = F<DocumentSession>(window, "session");
        var history = (session.UndoCount, session.RedoCount);
        var tools = new TextileToolsWindow(window);
        OffsetUnverifiedPreviewWindow? presented = null;
        var previousContext = SynchronizationContext.Current;
        try
        {
            _ = new WindowInteropHelper(tools).EnsureHandle();
            var tabs = Logical<TabControl>((FrameworkElement)tools.Content).Single();
            var contour = tabs.Items.OfType<TabItem>().Single(tab => tab.Header?.ToString()?.Contains("Kontur düzenleme") == true);
            tabs.SelectedItem = contour;
            var panel = (DependencyObject)contour.Content;
            var input = Logical<TextBox>(panel).Single(box => AutomationProperties.GetName(box) == "Kenar payları · mm, noktalı virgülle ayırın");
            var net = Logical<CheckBox>(panel).Single(box => Equals(box.Content, "Seçili konturun düz kenarlı ve dikiş paysız olduğunu kontrol ettim."));
            var action = Logical<Button>(panel).Single(button => Equals(button.Content, "Kenar paylarını önizle…"));
            input.Text = "0;10;20;5";
            net.IsChecked = true;
            tools.PresentEdgeAllowanceForVerification = dialog => presented = dialog;
            SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(tools.Dispatcher));
            Check(action.IsEnabled, "Confirmed per-edge preview is available from the contour tools", checks);
            Click(action);
            PumpUntil(() => action.IsEnabled);
            var dialog = presented ?? throw new InvalidOperationException("Per-edge preview did not reach its presentation window.");
            var content = (FrameworkElement)dialog.Content;
            var edges = Logical<ListBox>(content).Single(list => AutomationProperties.GetName(list) == "Kenar sırası ve dikiş payları");
            var widths = new[] { "0 mm", "10 mm", "20 mm", "5 mm" };
            Check(edges.Items.Count == widths.Length && edges.Items.Cast<object>().Select((item, index) =>
                item.ToString()!.StartsWith((index + 1) + ".", StringComparison.Ordinal) &&
                item.ToString()!.EndsWith(widths[index], StringComparison.Ordinal)).All(matches => matches) &&
                !Logical<Button>(content).Any(button => Equals(button.Content, "Seçili noktaları ölç…")),
                "Per-edge preview labels all edges in source order with their millimetres and presents only relevant controls", checks);
            Render(dialog, System.IO.Path.ChangeExtension(ReportPath, ".per-edge-preview.png"), 960, 640);
            var drawing = Logical<FrameworkElement>((FrameworkElement)dialog.Content).Single(element =>
                AutomationProperties.GetName(element) == "Doğrulanmamış kaynak ve aday kontur görseli");
            drawing.Measure(new Size(400, 400));
            drawing.Arrange(new Rect(0, 0, 400, 400));
            drawing.UpdateLayout();
            var bitmap = new RenderTargetBitmap(400, 400, 96, 96, PixelFormats.Pbgra32);
            bitmap.Render(drawing);
            var strokes = VisualTreeHelper.GetDrawing(drawing)!.Children.OfType<GeometryDrawing>().ToList();
            Rect Bounds(Color color) => strokes.Single(stroke => stroke.Pen?.Brush is SolidColorBrush brush && brush.Color == color).Geometry.Bounds;
            var source = Bounds(Colors.SteelBlue);
            var candidate = Bounds(Colors.DarkOrange);
            var scale = source.Width / 100;
            static bool Near(double actual, double expected) => Math.Abs(actual - expected) < 0.001;
            Check(scale > 0 && Near(source.Height / scale, 150)
                && Near((source.Top - candidate.Top) / scale, 0)
                && Near((candidate.Right - source.Right) / scale, 10)
                && Near((candidate.Bottom - source.Bottom) / scale, 20)
                && Near((source.Left - candidate.Left) / scale, 5),
                "The workshop preview draws its four allowances on the requested edges in millimetres", checks);
            Check(DocumentSession.ContentEquals(before, window.Document)
                && history == (session.UndoCount, session.RedoCount) && window.Selected?.Id == piece.Id,
                "Per-edge preview preserves the document, selected piece and undo/redo history", checks);
        }
        finally
        {
            SynchronizationContext.SetSynchronizationContext(previousContext);
            presented?.Close();
            tools.Close();
        }
    });
}
