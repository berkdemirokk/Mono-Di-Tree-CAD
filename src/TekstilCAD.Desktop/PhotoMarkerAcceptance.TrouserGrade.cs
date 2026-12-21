using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static object CheckTrouserGrade(PhotoMarkerWindow window, JsonElement series, string root,
        int size, string directory)
    {
        string folder = Path.Combine(root, $"EUR-{size}");
        var source = File.ReadAllBytes(Path.Combine(folder, "kalip.json"));
        string digest = Convert.ToHexString(SHA256.HashData(source)).ToLowerInvariant();
        using var pattern = JsonDocument.Parse(source);
        using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        var job = marker.RootElement;
        var checks = job.GetProperty("quality").GetProperty("checks");
        var check = checks.EnumerateArray().Single(c => c.GetProperty("id").GetString() == "all-sizes");
        var evidence = check.GetProperty("evidence");
        var summary = evidence.GetProperty("trouserDartGrade");
        var grade = series.GetProperty("sizeEvidence").GetProperty("trouserDartGrade");
        var row = grade.GetProperty("rows").EnumerateArray().Single(r => r.GetProperty("size").GetInt32() == size);
        var step = grade.GetProperty("steps").EnumerateArray().Single();
        Require(Find<ComboBox>(window, "ResultSize").SelectedItem as string == size.ToString() &&
                pattern.RootElement.GetProperty("units").GetString() == "mm" &&
                pattern.RootElement.GetProperty("size").GetInt32() == size && job.GetProperty("size").GetInt32() == size &&
                job.GetProperty("sources").GetProperty("kalip.json").GetString() == digest &&
                row.GetProperty("sourceSha256").GetString() == digest &&
                summary.GetProperty("sourceSha256").GetString() == digest &&
                summary.GetProperty("size").GetInt32() == size &&
                JsonElement.DeepEquals(summary.GetProperty("darts"), row.GetProperty("darts")),
            $"EUR {size} pensleri seçilen çizime bağlı değil.");
        Require(checks.GetArrayLength() == 13 && check.GetProperty("status").GetString() == "blocked" &&
                evidence.GetProperty("allControlPointsVerified").ValueKind == JsonValueKind.False &&
                grade.GetProperty("rows").GetArrayLength() == 2 && grade.GetProperty("dartCount").GetInt32() == 4 &&
                step.GetProperty("fromSize").GetInt32() == 36 && step.GetProperty("toSize").GetInt32() == 38 &&
                summary.GetProperty("darts").GetArrayLength() == 2 && summary.GetProperty("dartCount").GetInt32() == 4 &&
                summary.GetProperty("stepCount").GetInt32() == 1 &&
                summary.GetProperty("gradeToleranceMm").ValueKind == JsonValueKind.Null &&
                summary.GetProperty("productionApproved").ValueKind == JsonValueKind.False &&
                summary.GetProperty("physicalFitVerified").ValueKind == JsonValueKind.False,
            $"EUR {size} iki bedenin pens sayısı, geçişi veya numune durumu yanlış.");

        string Measure(string code)
        {
            var piece = pattern.RootElement.GetProperty("pieces").EnumerateArray()
                .Single(p => p.GetProperty("id").GetString() == code);
            var mark = piece.GetProperty("marks").EnumerateArray()
                .Single(m => m.GetProperty("role").GetString() == "dart" && m.GetProperty("id").GetString() == "BEL-PENS");
            var points = mark.GetProperty("points");
            var dart = summary.GetProperty("darts").EnumerateArray().Single(d => d.GetProperty("piece").GetString() == code);
            var measured = dart.GetProperty("pointsMm");
            // Mouth widths coincide for these two sizes. Check all three coordinates in the selected local frame.
            for (int i = 0; i < 3; i++)
                for (int axis = 0; axis < 2; axis++)
                    Require(Math.Abs(measured[i][axis].GetDouble() - points[i][axis].GetDouble()) <= 1e-6,
                        $"EUR {size} {code} pens ayağı veya ucu seçili kalıptan farklı.");
            double dx = points[2][0].GetDouble() - points[0][0].GetDouble();
            double dy = points[2][1].GetDouble() - points[0][1].GetDouble();
            double width = Math.Sqrt(dx * dx + dy * dy);
            Require(Math.Abs(width - dart.GetProperty("mouthMm").GetDouble()) <= 1e-6,
                $"EUR {size} {code} pens ağzı kaynakla uyuşmuyor.");
            return width.ToString("0.###", CultureInfo.GetCultureInfo("tr-TR"));
        }

        string front = Measure("M01"), back = Measure("M02");
        string message = check.GetProperty("message").GetString()!;
        Layout(window, 1200, 800);
        var button = Find<Button>(window, "Quality");
        Require(button.Content as string == "13 kontrol" && window.QualityForVerification is null,
            "13 kontrol düğmesi veya denetim penceresinin ilk durumu yanlış.");
        Click(button);
        WaitFor(() => window.QualityForVerification != null || !button.IsEnabled,
            $"EUR {size} denetim penceresi hazırlanmadı.");
        var popup = window.QualityForVerification ?? throw new InvalidOperationException("Denetimler açılamadı.");
        try
        {
            Layout(popup, 630, 730);
            var scroll = (ScrollViewer)popup.Content;
            var stack = (StackPanel)scroll.Content;
            var title = stack.Children.OfType<TextBlock>().First();
            var labels = stack.Children.OfType<DockPanel>().ToArray();
            Require(title.Text.Contains($"EUR {size}") && labels.Length == 13,
                $"EUR {size} denetim başlığı veya satır sayısı yanlış.");
            var label = labels.Single(panel => panel.Children.OfType<TextBlock>().Any(block =>
                block.Text == check.GetProperty("name").GetString()));
            var text = (TextBlock)stack.Children[stack.Children.IndexOf(label) + 1];
            Require(label.Children.OfType<TextBlock>().Any(t => t.Text == "Kanıt eksik") &&
                    text.Text == message && message.Contains("2 beden") && message.Contains("4 pens") &&
                    message.Contains($"EUR {size}") && message.Contains($"ön pens ağzı {front} mm") &&
                    message.Contains($"arka {back} mm"),
                $"EUR {size} beden serisi açıklamasında ön ve arka pens ölçüleri veya kapsam eksik.");
            scroll.ScrollToVerticalOffset(Math.Max(0, label.TranslatePoint(new Point(), stack).Y - 36));
            string screenshot = Snapshot(popup, directory, $"series-{size}-darts.png", 630, 730);
            Point top = text.TranslatePoint(new Point(), scroll);
            Require(text.Visibility == Visibility.Visible && text.Opacity > 0 && text.ActualWidth > 0 &&
                    text.ActualHeight > 0 && top.Y >= 0 && top.Y + text.ActualHeight <= scroll.ActualHeight,
                $"EUR {size} pens mesajı denetim penceresinde görünür alanda değil.");
            return new { size, sourceSha256 = digest, front, back, message = text.Text, screenshot };
        }
        finally
        {
            popup.Close();
            Require(window.QualityForVerification is null, "Önceki denetim açık kaldı.");
        }
    }
}
