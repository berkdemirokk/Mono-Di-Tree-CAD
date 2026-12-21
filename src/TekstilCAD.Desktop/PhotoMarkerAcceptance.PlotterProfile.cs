using System.IO;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static object CheckPlotterProfile(MainWindow studio, PhotoMarkerWindow window,
        string seriesFolder, string directory)
    {
        const BindingFlags instance = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
        var review = typeof(PhotoMarkerWindow).GetMethod("ReviewPlotterProfileAsync", instance, [typeof(string)])
            ?? throw new InvalidOperationException("Seçilen JSON dosyası için profil karşılaştırması bulunamadı.");

        // Exercise the same post-picker async path without a modal dialog or device.
        Task Start(PhotoMarkerWindow target, string path) =>
            review.Invoke(target, [path]) as Task ?? throw new InvalidOperationException("Profil işlemi beklenemiyor.");
        void Finish(Task task)
        {
            WaitFor(() => task.IsCompleted, "Profil karşılaştırması tamamlanmadı.");
            task.GetAwaiter().GetResult();
        }
        string unknown = Path.Combine(directory, "unknown-plotter.json");
        string narrow = Path.Combine(directory, "dar-plotter.json");
        var modified = JsonNode.Parse(File.ReadAllBytes(unknown))!.AsObject();
        var capabilities = modified["capabilities"]!.AsObject();
        capabilities["formats"] = new JsonArray(JsonValue.Create("HPGL"));
        capabilities["unitsPerMillimeter"] = 40;
        capabilities["mediaWidthMm"] = 300;
        capabilities["maximumJobLengthMm"] = 20000;
        File.WriteAllText(narrow, modified.ToJsonString());
        var inputs = new[] { unknown, narrow };
        var before = new Dictionary<string, ProjectFileVersion>();
        foreach (int size in new[] { 36, 38 })
        {
            string folder = Path.Combine(seriesFolder, $"EUR-{size}");
            string marker = Path.Combine(folder, "marker.json");
            using var record = JsonDocument.Parse(File.ReadAllBytes(marker));
            Require(record.RootElement.GetProperty("size").GetInt32() == size &&
                    record.RootElement.GetProperty("deviceSent").ValueKind == JsonValueKind.False &&
                    record.RootElement.GetProperty("productionApproved").ValueKind == JsonValueKind.False,
                "Dijital profil denetimi için cihaz gönderimi olmayan numune gerekli.");
            foreach (var page in record.RootElement.GetProperty("layouts").EnumerateArray())
            {
                string path = Path.Combine(folder, page.GetProperty("plt").GetString()!);
                before.Add(path, ProjectStorage.CaptureVersion(path));
            }
            before.Add(marker, ProjectStorage.CaptureVersion(marker));
        }
        foreach (string path in inputs) before.Add(path, ProjectStorage.CaptureVersion(path));

        var button = Find<Button>(window, "ReviewProfileButton");
        var status = Find<TextBlock>(window, "ProfileStatus");
        var resultSize = Find<ComboBox>(window, "ResultSize");
        Layout(window, 1200, 800);
        Require(button.IsEnabled && button.Visibility == Visibility.Visible && button.ActualWidth > 0 &&
                resultSize.SelectedItem as string == "38", "Seçili EUR 38 için profil seçimi kullanılamıyor.");
        string ReadResult(string profile, string word)
        {
            var running = Start(window, profile);
            bool writeBlocked = false;
            try
            {
                using var writer = File.Open(profile, FileMode.Open, FileAccess.Write, FileShare.ReadWrite);
            }
            catch (IOException ex) when (ex.HResult == unchecked((int)0x80070020)) // ERROR_SHARING_VIOLATION
            {
                writeBlocked = true;
            }
            Finish(running);
            Require(writeBlocked, "Karşılaştırma sürerken seçili profil yazma için açılabildi.");
            // Opening without truncation or writing confirms the profile is editable again.
            using (File.Open(profile, FileMode.Open, FileAccess.Write, FileShare.ReadWrite)) { }
            Layout(window, 1200, 800);
            Require(status.Visibility == Visibility.Visible && status.ActualHeight > 0 &&
                    status.Text.Contains("EUR 38", StringComparison.Ordinal) &&
                    status.Text.Contains(word, StringComparison.OrdinalIgnoreCase),
                $"Seçili bedenin profil sonucu eksik ({word}): {status.Text}");
            return status.Text;
        }
        string unknownText = ReadResult(unknown, "eksik");
        string narrowText = ReadResult(narrow, "uyuşmuyor");
        resultSize.SelectedItem = "36";
        Require(status.Visibility != Visibility.Visible ||
                !status.Text.Contains("EUR 38", StringComparison.Ordinal), "Beden değişiminde eski profil sonucu kaldı.");
        resultSize.SelectedItem = "38";

        // The main driver continues using the same published series. A second hidden
        // view reviews those real jobs while a new photo replaces its selection.
        var jobsField = typeof(PhotoMarkerWindow).GetField("series", instance)
            ?? throw new InvalidOperationException("Kayıtlı beden serisi bulunamadı.");
        var jobs = (PhotoMarkerJob[])jobsField.GetValue(window)!;
        var probe = new PhotoMarkerWindow(studio);
        try
        {
            Layout(probe, 1200, 800);
            probe.ImportPhotoFile(Find<TextBox>(window, "PhotoPath").Text);
            WaitForPhotoPreview(probe);
            jobsField.SetValue(probe, jobs);
            var choice = Find<ComboBox>(probe, "ResultSize");
            choice.ItemsSource = jobs.Select(j => j.Size.ToString()).ToArray();
            choice.SelectedItem = "38";
            Layout(probe, 1200, 800);
            Require(Find<Button>(probe, "ReviewProfileButton").IsEnabled, "İkinci görünümde seri işi seçilmedi.");
            Finish(Start(probe, narrow));
            var probeStatus = Find<TextBlock>(probe, "ProfileStatus");
            Require(probeStatus.Text.Contains("uyuşmuyor", StringComparison.OrdinalIgnoreCase),
                "Fotoğraf değişimi öncesi karşılaştırma sonucu yok.");
            var pending = Start(probe, unknown);
            string replacement = Path.Combine(directory, "exif", "test-0.jpg");
            probe.ImportPhotoFile(replacement);
            WaitForPhotoPreview(probe);
            try { Finish(pending); }
            catch (OperationCanceledException) { /* A changed photo may cancel the original process. */ }
            Require(Find<TextBox>(probe, "PhotoPath").Text == replacement && choice.Items.Count == 0 &&
                    !Find<Button>(probe, "ReviewProfileButton").IsEnabled &&
                    (probeStatus.Visibility != Visibility.Visible ||
                     !probeStatus.Text.Contains("EUR 38", StringComparison.Ordinal)),
                "Eski işin plotter profil sonucu yeni fotoğrafta kullanılabiliyor.");
        }
        finally { probe.Close(); }

        Require(before.All(p => Equals(p.Value, ProjectStorage.CaptureVersion(p.Key))),
            "Karşılaştırma beden kaydı, PLT veya profil girdisini değiştirdi.");
        return new { selectedSize = 38, unknownText, narrowText, protectedFiles = before.Count,
            changedPhotoClearedResult = true };
    }
}
