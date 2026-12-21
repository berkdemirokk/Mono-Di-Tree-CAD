using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using TekstilCAD.Core.Theme;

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
        var saved = StudioTheme.Current;
        var theme = Find<Button>(window, "Theme");
        var choice = Find<ComboBox>(window, "ResultSize");
        var summaryText = Find<TextBlock>(window, "Summary").Text;
        var preview = Find<Image>(window, "Preview").Source;
        try
        {
            // Cover both application themes and both local themes without generating another job.
            StudioTheme.Use(size == 36 ? ThemePalette.Dark : ThemePalette.Light);
            var light = ObserveGradeWindow(window, checks, size, front, back, directory, false);
            Click(theme);
            try
            {
                var dark = ObserveGradeWindow(window, checks, size, front, back, directory, true);
                return new { size, sourceSha256 = digest, front, back, message, screenshot = light.Path,
                    contrast = new[] { light.Result, dark.Result } };
            }
            finally { Click(theme); }
        }
        finally
        {
            StudioTheme.Use(saved);
            Layout(window, 1200, 800);
            Require(choice.SelectedItem as string == size.ToString() &&
                    Find<TextBlock>(window, "Summary").Text == summaryText &&
                    ReferenceEquals(Find<Image>(window, "Preview").Source, preview),
                "Denetim teması değişince seçili beden veya önizleme değişti.");
        }
    }

    private static (string Path, object Result) ObserveGradeWindow(PhotoMarkerWindow window, JsonElement checks,
        int size, string front, string back, string directory, bool dark)
    {
        var check = checks.EnumerateArray().Single(c => c.GetProperty("id").GetString() == "all-sizes");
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
            var allowance = checks.EnumerateArray().Single(c => c.GetProperty("id").GetString() == "allowance");
            var allowanceRow = labels.Single(panel => panel.Children.OfType<TextBlock>().Any(block =>
                block.Text == allowance.GetProperty("name").GetString()));
            var allowanceText = (TextBlock)stack.Children[stack.Children.IndexOf(allowanceRow) + 1];
            Require(allowance.GetProperty("status").GetString() == "pass" &&
                    allowanceRow.Children.OfType<TextBlock>().Any(t => t.Text == "Geçti") &&
                    allowanceText.Text == allowance.GetProperty("message").GetString(),
                $"EUR {size} kenar payı sonucu kaydedilen ölçümle uyuşmuyor.");
            string suffix = dark ? "-dark" : "";
            scroll.ScrollToVerticalOffset(Math.Max(0, allowanceRow.TranslatePoint(new Point(), stack).Y - 36));
            string allowanceScreenshot = Snapshot(popup, directory, $"series-{size}-allowance{suffix}.png", 630, 730);
            Require(allowanceRow.Visibility == Visibility.Visible && allowanceRow.Opacity > 0 &&
                    allowanceText.Visibility == Visibility.Visible && allowanceText.Opacity > 0 &&
                    allowanceText.ActualHeight > 0 && allowanceText.ActualWidth > 0 &&
                    allowanceRow.TranslatePoint(new Point(), scroll).Y >= 0 &&
                    allowanceText.TranslatePoint(new Point(), scroll).Y + allowanceText.ActualHeight <= scroll.ActualHeight,
                $"EUR {size} kenar payı ölçümü denetim penceresinde görünmüyor.");
            var label = labels.Single(panel => panel.Children.OfType<TextBlock>().Any(block =>
                block.Text == check.GetProperty("name").GetString()));
            var text = (TextBlock)stack.Children[stack.Children.IndexOf(label) + 1];
            Require(label.Children.OfType<TextBlock>().Any(t => t.Text == "Kanıt eksik") &&
                    text.Text == message && message.Contains("2 beden") && message.Contains("4 pens") &&
                    message.Contains($"EUR {size}") && message.Contains($"ön pens ağzı {front} mm") &&
                    message.Contains($"arka {back} mm"),
                $"EUR {size} beden serisi açıklamasında ön ve arka pens ölçüleri veya kapsam eksik.");
            scroll.ScrollToVerticalOffset(Math.Max(0, label.TranslatePoint(new Point(), stack).Y - 36));
            string screenshot = Snapshot(popup, directory, $"series-{size}-darts{suffix}.png", 630, 730);
            Point top = text.TranslatePoint(new Point(), scroll);
            Require(text.Visibility == Visibility.Visible && text.Opacity > 0 && text.ActualWidth > 0 &&
                    text.ActualHeight > 0 && top.Y >= 0 && top.Y + text.ActualHeight <= scroll.ActualHeight,
                $"EUR {size} pens mesajı denetim penceresinde görünür alanda değil.");
            var local = dark ? ThemePalette.Dark : ThemePalette.Light;
            Require(popup.Background is SolidColorBrush brush &&
                    brush.Color == (Color)ColorConverter.ConvertFromString(local.Hex["Background"]),
                $"EUR {size} denetim penceresinde yerel tema uygulanmadı.");
            var headings = checks.EnumerateArray().Select((item, index) =>
                labels[index].Children.OfType<TextBlock>().Single(t => t.Text == item.GetProperty("name").GetString()));
            var results = headings.Prepend(title).Select(t => GradeContrast(popup, t)).ToArray();
            return (screenshot, new { mainDark = StudioTheme.Current == ThemePalette.Dark, localDark = dark,
                screenshot, allowanceScreenshot, allowanceMessage = allowanceText.Text, headings = results });
        }
        finally
        {
            popup.Close();
            Require(window.QualityForVerification is null, "Önceki denetim açık kaldı.");
        }
    }

    private static object GradeContrast(Window popup, TextBlock text)
    {
        // Use resolved WPF values after layout. In particular a ScrollViewer's
        // implicit style can override the foreground inherited from its Window.
        static Color Opaque(Brush? brush) => brush is SolidColorBrush { Opacity: 1, Color.A: 255 } solid
            ? solid.Color : throw new InvalidOperationException("Kontrast için düz, opak renk gerekli.");
        Color background = Opaque(popup.Background);
        for (DependencyObject? node = text; node != null; node = VisualTreeHelper.GetParent(node))
        {
            Require(node is not UIElement element || element.Opacity == 1 && element.Visibility == Visibility.Visible,
                $"Denetim başlığı gizli veya saydam. {text.Text}");
            Brush? layer = node switch
            {
                TextBlock t => t.Background,
                Panel panel => panel.Background,
                Border border => border.Background,
                Control control => control.Background,
                _ => null
            };
            if (layer != null && layer.Opacity != 0 && layer is not SolidColorBrush { Color.A: 0 })
            {
                background = Opaque(layer);
                break;
            }
            if (ReferenceEquals(node, popup.Content)) break;
        }
        static double Linear(byte value)
        {
            double c = value / 255.0;
            return c <= .04045 ? c / 12.92 : Math.Pow((c + .055) / 1.055, 2.4);
        }
        static double Luminance(Color c) => .2126 * Linear(c.R) + .7152 * Linear(c.G) + .0722 * Linear(c.B);
        Color foreground = Opaque(text.Foreground);
        double a = Luminance(foreground), b = Luminance(background);
        double ratio = (Math.Max(a, b) + .05) / (Math.Min(a, b) + .05);
        Require(text.ActualWidth > 0 && text.ActualHeight > 0 && ratio >= 4.5,
            $"Yetersiz kontrast. {text.Text} {foreground} / {background} = {ratio:F3}, en az 4,5 gerekli.");
        return new { name = text.Text, foreground = foreground.ToString(), background = background.ToString(), ratio };
    }
}
