using System.IO;
using System.Text.Json;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckCircleSeries(MainWindow studio, PhotoMarkerWindow window, string photo,
        string output, string directory, List<string> checks, Dictionary<string, object> report)
    {
        const string digest = "31cbc7bac108ade9c4d9c7bbb2823db93bdda4afba50c2d32bf592daaeafe1d2";
        Require(string.Equals(ProjectStorage.CaptureVersion(photo).Sha256, digest, StringComparison.OrdinalIgnoreCase),
            "2005 kloş etek fotoğrafı bekleniyordu.");
        window.ImportPhotoFile(photo);
        WaitForPhotoPreview(window);
        Find<ComboBox>(window, "EurSize").SelectedItem = "36";
        Find<TextBox>(window, "ExtraSizes").Text = "38";
        Find<TextBox>(window, "LengthMm").Text = "680";
        Find<TextBox>(window, "WidthMm").Text = "1500";
        Find<TextBox>(window, "Sets").Text = "1";
        Require(Find<Image>(window, "Photo").Source is BitmapSource &&
                !Find<Button>(window, "OpenTcad").IsEnabled, "Kloş etek fotoğrafı seçilemedi.");
        var generate = Find<Button>(window, "Generate");
        var status = Find<TextBlock>(window, "Status");
        string previous = status.Text;
        Click(generate);
        WaitFor(() => generate.IsEnabled && status.Text != previous);
        var selector = Find<ComboBox>(window, "ResultSize");
        Require(selector.Items.Cast<string>().SequenceEqual(new[] { "36", "38" }),
            $"Kloş etek 36/38 serisi kullanılamıyor: {status.Text}");
        string manifest = Directory.GetFiles(output, "series.json", SearchOption.AllDirectories).Single();
        string series = Path.GetDirectoryName(manifest)!;
        report["seriesFolder"] = series;
        checks.Add("circle-photo-generate-series");
        double previousLength = 0;

        foreach (int size in new[] { 36, 38 })
        {
            selector.SelectedItem = size.ToString();
            Layout(window, 1200, 800);
            string folder = Path.Combine(series, $"EUR-{size}");
            using var data = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
            var job = data.RootElement;
            using var study = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "fotograf.json")));
            var decision = study.RootElement.GetProperty("decision");
            double arc = decision.GetProperty("inputs").GetProperty("arcDeg").GetDouble();
            var summary = Find<TextBlock>(window, "Summary");
            string description = summary.Text + " " + status.Text;
            Require(decision.GetProperty("size").GetInt32() == size && arc == 142 &&
                    description.Contains("Kloş etek", StringComparison.OrdinalIgnoreCase) &&
                    System.Text.RegularExpressions.Regex.IsMatch(description, @"\b142\s*°") &&
                    description.Contains("fotoğraf", StringComparison.OrdinalIgnoreCase) &&
                    description.Contains("öner", StringComparison.OrdinalIgnoreCase),
                $"EUR {size} kloş etek için fotoğraftan önerilen {arc}° açı görünmüyor: {description}");
            Require(job.GetProperty("model").GetString() == "etek" && job.GetProperty("size").GetInt32() == size &&
                    job.GetProperty("photoSha256").GetString() == digest && job.GetProperty("lengthMm").GetInt32() == 680 &&
                    job.GetProperty("templates").GetInt32() == 3 && job.GetProperty("quantity").GetInt32() == 4 &&
                    new[] { "deviceSent", "productionApproved", "physicalFit" }.All(k => job.GetProperty(k).ValueKind == JsonValueKind.False) &&
                    Find<TextBlock>(window, "Summary").Text.Contains($"EUR {size}") &&
                    Find<Image>(window, "Preview").Source is BitmapSource, "Seçili etek paftası kaynağıyla eşleşmedi.");
            var layouts = job.GetProperty("layouts").EnumerateArray().ToArray();
            var pieces = layouts.SelectMany(p => p.GetProperty("pieces").EnumerateArray()).ToArray();
            Require(pieces.Select(p => p.GetProperty("code").GetString()).Order()
                         .SequenceEqual(new[] { "E01", "E02", "E02", "E03" }) &&
                    layouts.Count(p => p.GetProperty("fold").GetBoolean()) == 1 &&
                    layouts.Single(p => p.GetProperty("fold").GetBoolean()).GetProperty("pieces").EnumerateArray()
                         .Single().GetProperty("code").GetString() == "E01", "Etek kesim adetleri veya ön kumaş katı yanlış.");
            CheckCircleQuality(window, job.GetProperty("quality").GetProperty("checks"), size);
            report[$"screenshot{size}"] = Snapshot(window, directory, $"circle-{size}.png");
            report[$"phoneSha256_{size}"] = CheckMobilePdf(folder);

            string original = Path.Combine(folder, "review.tcad");
            var source = ProjectStorage.CaptureVersion(original);
            var before = studio.Document;
            Exception? openError = null;
            studio.ProjectOpenErrorForVerification = e => openError = e;
            studio.ConfirmOpenDiscardForVerification = () => (true, false);
            Click(Find<Button>(window, "OpenTcad"));
            WaitFor(() => openError != null || !ReferenceEquals(before, studio.Document));
            if (openError != null) throw new InvalidOperationException($"EUR {size} kalıbı CAD'de açılamadı.", openError);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Require(DocumentSession.ContentEquals(studio.Document, ProjectStorage.Load(original)), "Seçili bedenin kaynak CAD kopyası farklı.");
            var front = studio.Document.Pieces.Single(p => p.Name == "E01 · NET");
            var netLength = front.Points.Zip(front.Points.Skip(1)).Sum(pair =>
                Math.Sqrt(Math.Pow(pair.First.X - pair.Second.X, 2) + Math.Pow(pair.First.Y - pair.Second.Y, 2)));
            Require(double.IsFinite(netLength) && netLength > 0 && (size == 36 || Math.Abs(netLength - previousLength) > 0.001),
                "Kloş etek ön NET çizgisi iki bedende aynı kaldı.");
            previousLength = netLength;
            for (int page = 1; page <= layouts.Length; page++)
            {
                Layout(window, 1200, 800);
                CheckPlacedCad(studio, window, folder, page);
            }
            Require(Equals(source, ProjectStorage.CaptureVersion(original)), "Yerleşim açılırken kaynak kalıp değişti.");
            checks.Add($"circle-quality-and-cad-{size}");
        }
    }

    private static void CheckCircleQuality(PhotoMarkerWindow window, JsonElement items, int size)
    {
        var rows = items.EnumerateArray().ToArray();
        Require(rows.Length == 13 && rows.Select(r => r.GetProperty("id").GetString()).Distinct().Count() == 13 &&
                rows.All(r => r.GetProperty("status").GetString() is "pass" or "blocked" or "not_run") &&
                rows.Single(r => r.GetProperty("id").GetString() == "fit").GetProperty("status").GetString() != "pass",
            "Kloş etek numunesinin 13 kontrol kaydı eksik veya geçersiz.");
        var button = Find<Button>(window, "Quality");
        Require(button.Content as string == "13 kontrol", "Kloş eteğin denetim düğmesi eksik.");
        Click(button);
        WaitFor(() => window.QualityForVerification != null || !button.IsEnabled);
        var popup = window.QualityForVerification ?? throw new InvalidOperationException("Kloş etek denetimi açılamadı.");
        try
        {
            Layout(popup, 630, 730);
            var stack = (StackPanel)((ScrollViewer)popup.Content).Content;
            var panels = stack.Children.OfType<DockPanel>().ToArray();
            Require(stack.Children.OfType<TextBlock>().First().Text.Contains($"EUR {size}") && panels.Length == 13 &&
                    panels.Zip(rows).All(pair => pair.First.Children.OfType<TextBlock>().Any(text =>
                        text.Text == pair.Second.GetProperty("name").GetString()) &&
                        ((TextBlock)stack.Children[stack.Children.IndexOf(pair.First) + 1]).Text ==
                        pair.Second.GetProperty("message").GetString()), "Denetim penceresi seçili bedeni yansıtmıyor.");
        }
        finally { popup.Close(); }
    }
}
