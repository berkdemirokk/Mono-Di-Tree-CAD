using System.IO;
using System.Globalization;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Threading;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckPlacedCad(MainWindow studio, PhotoMarkerWindow window,
        string folder, int pageNumber, bool cancelFirst = false)
    {
        static Point2 Point(JsonElement p) => new(p[0].GetDouble(), p[1].GetDouble());
        static Point2[] PathPoints(JsonElement p) => p.EnumerateArray().Select(Point).ToArray();
        static bool Same(Point2 a, Point2 b) => Math.Abs(a.X - b.X) < 0.000001 && Math.Abs(a.Y - b.Y) < 0.000001;
        static bool SamePath(IReadOnlyList<Point2> a, IReadOnlyList<Point2> b) =>
            a.Count == b.Count && a.Zip(b).All(pair => Same(pair.First, pair.Second));

        var beforeFiles = Directory.GetFiles(folder).ToDictionary(path => path,
            path => ProjectStorage.CaptureVersion(path));
        using var data = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        var marker = data.RootElement;
        var sheet = marker.GetProperty("layouts")[pageNumber - 1];
        var expected = sheet.GetProperty("pieces").EnumerateArray().ToArray();
        var choice = Find<ComboBox>(window, "PageChoice");
        var open = Find<Button>(window, "OpenPageCad");
        var template = Find<Button>(window, "OpenTcad");
        Require(AutomationProperties.GetAutomationId(open) == "photo-open-page-cad" &&
                AutomationProperties.GetName(open) == "Paftayı CAD’de aç" &&
                AutomationProperties.GetName(template) != AutomationProperties.GetName(open) &&
                open.Visibility == Visibility.Visible && open.ActualWidth > 0 && open.ActualHeight > 0,
            "Pafta CAD eylemi görünür ve şablon eyleminden ayırt edilebilir olmalı.");
        choice.SelectedIndex = 0;
        Require(!open.IsEnabled && template.IsEnabled, "Tümü görünümünde belirli bir pafta seçilmiş sayıldı.");
        choice.SelectedIndex = pageNumber;
        Require(open.IsEnabled, "Seçili pafta CAD'de açılamıyor.");
        var oldConfirm = studio.ConfirmOpenDiscardForVerification;
        var oldError = studio.ProjectOpenErrorForVerification;
        Exception? error = null;
        studio.ProjectOpenErrorForVerification = ex => error = ex;
        try
        {
            if (cancelFirst)
            {
                studio.Commit("Paftayı açmadan önce düzenleme", () => studio.Document.Name = "Korunacak şablon düzenlemesi");
                var original = studio.Document.Clone();
                int prompts = 0;
                studio.ConfirmOpenDiscardForVerification = () => { prompts++; return (false, false); };
                Click(open);
                WaitFor(() => error != null || prompts > 0, "Pafta kaydedilmemiş CAD çalışması için onay istemedi.");
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                WaitFor(() => error != null || open.IsEnabled);
                Require(error == null && prompts == 1 && DocumentSession.ContentEquals(original, studio.Document) &&
                        choice.SelectedIndex == pageNumber, "İptalden sonra düzenlenmiş belge veya seçili pafta kayboldu.");
            }
            studio.ConfirmOpenDiscardForVerification = () => (true, false);
            var previous = studio.Document;
            Click(open);
            WaitFor(() => error != null || !ReferenceEquals(studio.Document, previous), "Pafta editörde açılmadı.");
            if (error != null) throw new InvalidOperationException("Pafta CAD dosyası açılamadı.", error);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            var cuts = studio.Document.Pieces.Where(p => p.Closed && p.Metadata?.Role == "Kesim").ToDictionary(p => p.Id);
            var helpers = studio.Document.Pieces.Where(p => p.Metadata?.Role == "Yardımcı").ToList();
            Require(cuts.Count == expected.Length && cuts.Count + helpers.Count == studio.Document.Pieces.Count,
                "Seçili paftada beklenmeyen kesim parçası veya geometri var.");
            int w = sheet.GetProperty("widthMm").GetInt32();
            int h = sheet.GetProperty("lengthMm").GetInt32();
            // The CAD frame and the full fold axis describe the sheet. The plotter
            // prints the fold arrows, but does not draw either of these CAD guides.
            Consume([new(0, 0), new(w, 0), new(w, h), new(0, h), new(0, 0)]);
            var plot = ReadPagePlot(Path.Combine(folder, $"pastal-{pageNumber:00}.plt"));
            Require(plot.Values.Sum() == sheet.GetProperty("paths").GetInt32(), "PLT yol sayısı farklı.");
            var hiddenMarks = new List<Point2[]>();
            foreach (var piece in expected)
            {
                var id = piece.GetProperty("copyId").GetGuid();
                var sourceCut = PathPoints(piece.GetProperty("cut"));
                var part = cuts[id];
                Require(SamePath(part.Points, sourceCut[..^1]) && part.Metadata?.Quantity == 1 &&
                        part.Metadata.Size == marker.GetProperty("size").GetInt32().ToString() &&
                        part.Metadata.Material == sheet.GetProperty("material").GetString(),
                    $"Pafta kesim kopyasının kimliği, yönlü koordinatları veya bilgileri yanlış: {id}");
                var grain = PathPoints(piece.GetProperty("grain"));
                Require(part.Grainline != null && Same(part.Grainline.Start, grain[0]) &&
                        Same(part.Grainline.End, grain[1]), $"İplik yönü farklı: {id}");
                MatchPlot(part.Points.Append(part.Points[0]));
                MatchPlot([part.Grainline!.Start, part.Grainline.End]);
                var fold = PathPoints(piece.GetProperty("fold"));
                if (fold.Length > 0) Consume(fold);
                foreach (var mark in piece.GetProperty("marks").EnumerateArray())
                {
                    if (mark.TryGetProperty("plot", out var printed) && !printed.GetBoolean() ||
                        mark.TryGetProperty("copyScope", out var scope) && scope.ValueKind != JsonValueKind.Null ||
                        mark.GetProperty("role").GetString() == "left-copy-zip-stop")
                    {
                        hiddenMarks.Add(PathPoints(mark.GetProperty("path")));
                        continue;
                    }
                    var local = Consume(PathPoints(mark.GetProperty("path")));
                    MatchPlot(Stroke(local));
                }
            }
            // Label strokes, arrowheads (including fold arrows), and the rulers
            // must each match an unused, directed stroke in the actual PLT.
            foreach (var helper in helpers)
            {
                var stroke = Stroke(helper).ToArray();
                Require(!hiddenMarks.Any(mark => SamePath(mark, stroke) || SamePath(mark, stroke.Reverse().ToArray())),
                    "Kopya kapsamı dışında basılmaması gereken iç çizgi CAD'e aktarıldı.");
                MatchPlot(stroke);
            }
            Require(plot.Count == 0, "Basılı pafta çizgileri CAD belgesinde eksik.");
            const System.Reflection.BindingFlags flags =
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
            Require(typeof(MainWindow).GetField("filePath", flags)!.GetValue(studio) == null &&
                    typeof(MainWindow).GetField("fileVersion", flags)!.GetValue(studio) == null,
                "Pafta kopyası farklı kaydedilmeli; Ctrl+S kaynak dosyaya yazmamalı.");
            Require(beforeFiles.All(kv => Equals(ProjectStorage.CaptureVersion(kv.Key), kv.Value)),
                "Pafta açılırken özgün iş dosyası değişti.");
            Require(!Application.Current.Windows.Cast<Window>().Any(w => w.IsVisible),
                "Pafta kabulü sırasında görünür bir pencere açıldı.");

            IEnumerable<Point2> Stroke(PatternPiece piece) =>
                piece.Closed ? piece.Points.Append(piece.Points[0]) : piece.Points;

            void MatchPlot(IEnumerable<Point2> points)
            {
                var key = string.Join(";", points.Select(p => FormattableString.Invariant(
                    $"{(long)Math.Round(40 * p.X)},{(long)Math.Round(40 * (h - p.Y))}")));
                Require(plot.TryGetValue(key, out var count), "CAD çizgisi gerçek PLT paftasında yok veya yinelenmiş.");
                if (count == 1) plot.Remove(key);
                else plot[key] = count - 1;
            }

            PatternPiece Consume(Point2[] path)
            {
                int index = helpers.FindIndex(p => SamePath(p.Points, path) ||
                    (p.Closed && path.Length >= 2 && Same(path[0], path[^1]) && SamePath(p.Points, path[..^1])));
                Require(index >= 0, "Gerçek pafta koordinatlarında kat veya iç işaret bulunamadı.");
                var helper = helpers[index];
                helpers.RemoveAt(index);
                return helper;
            }
        }
        finally
        {
            studio.ConfirmOpenDiscardForVerification = oldConfirm;
            studio.ProjectOpenErrorForVerification = oldError;
            choice.SelectedIndex = 0;
        }
    }

    // Read only the absolute PU/PD dialect emitted by these packaged jobs.
    private static Dictionary<string, int> ReadPagePlot(string file)
    {
        var commands = File.ReadAllText(file).Split(';');
        Require(commands.Length >= 7 && commands.Take(3).SequenceEqual(new[] { "IN", "SP1", "PA" }) &&
                commands[^2] == "SP0" && commands[^1] == "", "PLT başlangıcı veya sonu farklı.");
        var strokes = new Dictionary<string, int>(StringComparer.Ordinal);
        var path = new List<string>();
        for (int i = 3; i < commands.Length - 2; ++i)
        {
            var command = commands[i];
            if (command == "PU")
            {
                Require(path.Count >= 2, "Eksik PLT çizgisi.");
                var key = string.Join(";", path);
                strokes[key] = strokes.GetValueOrDefault(key) + 1;
                path.Clear();
                continue;
            }
            Require(command.Length > 2 && command.StartsWith(path.Count == 0 ? "PU" : "PD", StringComparison.Ordinal),
                "PLT kalem hareketi tanınmadı.");
            var xy = command[2..].Split(',');
            Require(xy.Length == 2 && xy.All(v => int.TryParse(v, NumberStyles.None, CultureInfo.InvariantCulture, out _)),
                "Geçersiz PLT koordinatı.");
            path.Add(command[2..]);
        }
        Require(path.Count == 0, "PLT son çizgisini kapatmadı.");
        return strokes;
    }
}
