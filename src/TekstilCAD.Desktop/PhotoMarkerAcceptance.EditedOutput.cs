using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckEditedOutput(MainWindow studio, PhotoMarkerWindow window, string photo, string jobs, string directory)
    {
        var photoStamp = ProjectStorage.CaptureVersion(photo);
        window.ImportPhotoFile(photo);
        WaitForPhotoPreview(window);
        Find<ComboBox>(window, "EurSize").SelectedItem = "36";
        Find<TextBox>(window, "LengthMm").Text = "1080";
        Find<TextBox>(window, "WidthMm").Text = "1500";
        Find<TextBox>(window, "Sets").Text = "1";
        Click(Find<Button>(window, "Generate"));
        WaitFor(() => Find<Button>(window, "OpenPdf").IsEnabled);
        string original = Directory.EnumerateFiles(jobs, "marker.json", SearchOption.AllDirectories).Single();
        var untouched = Directory.GetFiles(Path.GetDirectoryName(original)!)
            .Select(p => ProjectStorage.CaptureVersion(p)).Append(photoStamp).ToArray();
        var previous = studio.Document;
        Click(Find<Button>(window, "OpenTcad"));
        WaitFor(() => !ReferenceEquals(studio.Document, previous));
        var template = studio.Document.Pieces.First(p => p.Closed);
        int index = Enumerable.Range(1, template.Points.Count-2)
            .First(i => template.Notches?.All(n => Math.Abs(n.VertexIndex-i) > 1) != false);
        var target = template.Points[index] with { X = template.Points[index].X + .5 };
        studio.Commit("Kabul: CUT noktasını taşı", () => template.Points[index] = target);
        string saved = Path.Combine(directory, "duzeltilmis.tcad");
        studio.SaveAsTo(saved, studio.CaptureSaveAsDestination(saved, true), true);
        var shortcut = studio.InputBindings.OfType<KeyBinding>().Single(k =>
            k.Key == Key.P && k.Modifiers == (ModifierKeys.Control | ModifierKeys.Alt));
        void ReturnToMarker()
        {
            ((RoutedCommand)shortcut.Command).Execute(null, studio);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Layout(window, 1200, 800);
        }
        ReturnToMarker();
        var generateEdited = Find<Button>(window, "GenerateEditedMarker");
        Click(generateEdited);
        string[] buttons = ["OpenEditedPdf", "OpenEditedMobile", "OpenEditedTcad", "OpenEditedDxf", "OpenEditedPlt", "OpenEditedFolder"];
        bool Available(string name)
        {
            var button = Find<Button>(window, name);
            if (!button.IsEnabled) return false;
            // The verification window itself is intentionally hidden.
            for (DependencyObject? p = button; p is FrameworkElement element && p != window; p = element.Parent)
                if (element.Visibility != Visibility.Visible || !element.IsEnabled) return false;
            return true;
        }
        WaitFor(() => Available("OpenEditedPdf") || generateEdited.IsEnabled &&
            Directory.EnumerateFiles(jobs, "edited-marker.json", SearchOption.AllDirectories).Any());
        Layout(window, 1200, 800);
        Require(buttons.All(Available) && !Available("OpenPdf") && !Available("OpenPlt") &&
                !string.IsNullOrWhiteSpace(Find<TextBlock>(window, "EditedStatus").Text),
            "Düzeltilmiş çıktılar özgün işten ayrı erişilebilir olmalı.");
        string manifest = Directory.EnumerateFiles(jobs, "edited-marker.json", SearchOption.AllDirectories).Single();
        string folder = Path.GetDirectoryName(manifest)!;
        using var json = JsonDocument.Parse(File.ReadAllBytes(manifest));
        var root = json.RootElement;
        var reopened = ProjectStorage.Load(Path.Combine(folder, "saved.tcad"));
        Require(root.GetProperty("kind").GetString() == "edited-marker" && root.GetProperty("size").GetInt32() == 36 &&
                !root.GetProperty("productionApproved").GetBoolean() &&
                string.Equals(root.GetProperty("sourceMarkerSha256").GetString(), ProjectStorage.CaptureVersion(original).Sha256,
                    StringComparison.OrdinalIgnoreCase) && !FileIdentity.SameExistingFile(original, manifest) &&
                DocumentSession.ContentEquals(studio.Document, reopened) &&
                reopened.Pieces.Single(p => p.Id == template.Id).Points[index] == target,
            "Yeni iş, açık CAD düzeltmesi ve kaynak bedenle eşleşmedi.");
        var files = root.GetProperty("files");
        foreach (var name in new[] { "saved.tcad", "pastal.pdf", "telefon.pdf", "pastal-01.plt", "pastal-01.dxf" })
            Require(string.Equals(files.GetProperty(name).GetString(), ProjectStorage.CaptureVersion(Path.Combine(folder, name)).Sha256,
                StringComparison.OrdinalIgnoreCase), $"Yeni iş dosyası farklı: {name}");
        Require(buttons.All(name => Find<Button>(window, name) is { ActualWidth: > 0, ActualHeight: > 0 })
                && Find<Image>(window, "EditedPreview").Source != null, "Pafta ve eylemler çizilmedi.");
        Snapshot(window, directory, "edited-output.png");
        CheckEditedIntegrity(window, directory);
        var beforeSecondEdit = studio.Document.Clone();
        bool capturedIsLive = ReferenceEquals(template, studio.Document.Pieces.Single(p => p.Id == template.Id));
        bool removed = false;
        // A committed edit replaces the document with a clone. Resolve the live
        // template by its stable CAD ID instead of removing the detached object.
        studio.Commit("Kabul: taslağı tekrar değiştir", () =>
        {
            var current = studio.Document.Pieces.Single(p => p.Id == template.Id);
            removed = studio.Document.Pieces.Remove(current);
        });
        ReturnToMarker();
        var staleButtons = buttons.Where(Available).ToArray();
        var changedSources = untouched.Where(s => !Equals(s, ProjectStorage.CaptureVersion(s.FullPath)))
            .Select(s => Path.GetFileName(s.FullPath)).ToArray();
        bool changed = !DocumentSession.ContentEquals(beforeSecondEdit, studio.Document);
        bool templateGone = studio.Document.Pieces.All(p => p.Id != template.Id);
        bool previewCleared = Find<Image>(window, "EditedPreview").Source == null;
        File.WriteAllBytes(Path.Combine(directory, "edited-invalidation.json"), JsonSerializer.SerializeToUtf8Bytes(new
        {
            capturedIsLive, removed, changed, templateGone, previewCleared, staleButtons, changedSources,
            before = beforeSecondEdit.Pieces.Count, after = studio.Document.Pieces.Count
        }));
        Require(removed && changed && templateGone && studio.Document.Pieces.Count == beforeSecondEdit.Pieces.Count-1,
            "İkinci CAD düzenlemesi açık belgedeki şablonu kaldırmadı.");
        Require(staleButtons.Length == 0 && previewCleared && changedSources.Length == 0,
            $"İkinci CAD düzenlemesi sonrası açık eylemler [{string.Join(", ", staleButtons)}], değişen kaynaklar [{string.Join(", ", changedSources)}].");
    }
}
