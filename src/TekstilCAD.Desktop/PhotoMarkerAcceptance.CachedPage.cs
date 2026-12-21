using System.IO;
using System.Reflection;
using System.Text.Json;
using System.Windows.Controls;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckCachedDressPage(MainWindow studio, PhotoMarkerWindow owner,
        string directory, List<string> checks)
    {
        const BindingFlags hidden = BindingFlags.Instance | BindingFlags.NonPublic;
        var windowType = typeof(PhotoMarkerWindow);
        var source = (PhotoMarkerJob?)windowType.GetField("job", hidden)!.GetValue(owner)
            ?? throw new InvalidOperationException("Elbise işi bulunamadı.");
        Require(source.Model == "elbise" && studio.PhotoMarkerVerification, "Gizli elbise kabulü gerekli.");
        var originals = Directory.GetFiles(source.Folder).ToDictionary(p => p, p => ProjectStorage.CaptureVersion(p));
        var folder = Directory.CreateDirectory(Path.Combine(directory, $"cache-test-{Guid.NewGuid():N}")).FullName;
        string CopyPath(string path) => Path.Combine(folder, Path.GetFileName(path));
        foreach (var path in originals.Keys) File.Copy(path, CopyPath(path));

        // Keep the production verifier's digest set and a separate, initially empty page cache.
        var copy = new PhotoMarkerJob
        {
            Folder = folder, Input = source.Input, InputDigest = source.InputDigest,
            ReviewDigest = source.ReviewDigest, PreviewDigest = source.PreviewDigest,
            Digests = source.Digests.ToDictionary(pair => pair.Key, pair => pair.Value),
            Size = source.Size, Model = source.Model, InputMode = source.InputMode,
            Templates = source.Templates, Quantity = source.Quantity, WidthMm = source.WidthMm,
            Files = source.Files.ToDictionary(pair => pair.Key, pair => CopyPath(pair.Value)),
            PlotFiles = source.PlotFiles.Select(CopyPath).ToArray(), LengthsMm = source.LengthsMm,
            PageQuantities = source.PageQuantities, Materials = source.Materials
        };
        const string name = "pafta-kontrol.json";
        string extra = Path.Combine(folder, name);
        using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        string? expected = marker.RootElement.GetProperty("sources").GetProperty(name).GetString();
        Require(string.Equals(ProjectStorage.CaptureVersion(extra).Sha256, expected, StringComparison.OrdinalIgnoreCase),
            "Ek elbise kaynağı denemeden önce doğrulanamadı.");

        // Load one real page once. The button must still recheck its auxiliary inputs on a cache hit.
        var first = copy.ReadPageDrawingAsync(1, CancellationToken.None);
        WaitFor(() => first.IsCompleted, "Elbise paftası önbelleğe alınamadı.");
        var drawing = first.GetAwaiter().GetResult();
        var cached = ProjectStorage.CaptureVersion(drawing.Tcad);
        var window = new PhotoMarkerWindow(studio);
        var previous = studio.Document;
        var oldConfirm = studio.ConfirmOpenDiscardForVerification;
        var oldError = studio.ProjectOpenErrorForVerification;
        int prompts = 0;
        Exception? openError = null;
        try
        {
            studio.ConfirmOpenDiscardForVerification = () => { prompts++; return (false, false); };
            studio.ProjectOpenErrorForVerification = ex => openError = ex;
            Layout(window, 1200, 800);
            windowType.GetField("series", hidden)!.SetValue(window, new[] { copy });
            Find<ComboBox>(window, "ResultSize").ItemsSource = new[] { "36" };
            Find<ComboBox>(window, "ResultSize").SelectedIndex = 0;
            Find<ComboBox>(window, "PageChoice").SelectedIndex = 1;
            Layout(window, 1200, 800);
            var open = Find<Button>(window, "OpenPageCad");
            var status = Find<TextBlock>(window, "Status");
            var pageWork = windowType.GetField("pageWork", hidden)!;
            File.AppendAllText(extra, " ");
            var altered = ProjectStorage.CaptureVersion(extra);
            Require(!string.Equals(altered.Sha256, expected, StringComparison.OrdinalIgnoreCase),
                "Deneme kopyasının özeti değişmedi.");
            Click(open);
            WaitFor(() => pageWork.GetValue(window) == null, "Pafta önbelleği denetimi tamamlanmadı.");
            Require(prompts == 0 && openError == null && ReferenceEquals(studio.Document, previous) &&
                    !window.IsVisible && (status.Text.Contains(name, StringComparison.Ordinal) ||
                                         status.Text.Contains("değişti", StringComparison.Ordinal)),
                "Ek kaynağı değişen önbellek paftası CAD açılışından önce engellenmedi.");
            Require(Equals(cached, ProjectStorage.CaptureVersion(drawing.Tcad)) &&
                    Equals(altered, ProjectStorage.CaptureVersion(extra)) &&
                    originals.All(pair => Equals(pair.Value, ProjectStorage.CaptureVersion(pair.Key))),
                "Denetim kaynak işi, deneme girdisini veya önbellek çizimini değiştirdi.");
            checks.Add("registered-dress-cached-page-rejects-changed-control-source");
        }
        finally
        {
            studio.ConfirmOpenDiscardForVerification = oldConfirm;
            studio.ProjectOpenErrorForVerification = oldError;
            window.Close();
        }
    }
}
