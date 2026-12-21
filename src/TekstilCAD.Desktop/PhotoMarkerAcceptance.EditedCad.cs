using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckEditedCadReturn(MainWindow studio, PhotoMarkerWindow window, string photo, string directory)
    {
        string jobs = Directory.CreateDirectory(Path.Combine(directory, "edited-cad", "jobs")).FullName;
        string? previousOutput = Environment.GetEnvironmentVariable("SARTORIA_TEST_OUTPUT");
        var originalPhoto = ProjectStorage.CaptureVersion(photo);
        var shortcut = studio.InputBindings.OfType<KeyBinding>().Single(k =>
            k.Key == Key.P && k.Modifiers == (ModifierKeys.Control | ModifierKeys.Alt));
        void ReturnToPhoto()
        {
            var cmd = (RoutedCommand)shortcut.Command;
            Require(cmd.CanExecute(null, studio), "Ctrl+Alt+P kullanılamıyor.");
            cmd.Execute(null, studio);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Layout(window, 1200, 800);
        }
        string[] outputs = ["OpenPdf", "OpenPlt", "OpenDxf", "OpenMobile", "OpenPageCad"];
        try
        {
            Environment.SetEnvironmentVariable("SARTORIA_TEST_OUTPUT", jobs);
            window.ImportPhotoFile(photo);
            WaitForPhotoPreview(window);
            Find<ComboBox>(window, "EurSize").SelectedItem = "36";
            Find<TextBox>(window, "ExtraSizes").Clear();
            Find<TextBox>(window, "LengthMm").Text = "1080";
            Find<TextBox>(window, "WidthMm").Text = "1500";
            Find<TextBox>(window, "Sets").Text = "1";
            Click(Find<Button>(window, "Generate"));
            WaitFor(() => Find<Button>(window, "OpenPdf").IsEnabled, "Kabul için ilk pafta üretilmedi.");
            string job = Directory.GetDirectories(jobs).Single();
            var sourceFiles = Directory.GetFiles(job).Select(path => ProjectStorage.CaptureVersion(path)).ToArray();
            Find<ComboBox>(window, "PageChoice").SelectedIndex = 1;
            studio.ConfirmOpenDiscardForVerification = () => (true, false);
            var previous = studio.Document;
            Click(Find<Button>(window, "OpenTcad"));
            WaitFor(() => !ReferenceEquals(previous, studio.Document), "Kalıp CAD kopyası açılmadı.");
            ReturnToPhoto();
            Require(outputs.All(name => Find<Button>(window, name).IsEnabled),
                "Kalıbı yalnızca görüntülemek güncel paftayı iptal etti.");

            var piece = studio.Document.Pieces.First(p => p.Closed);
            Require(piece.Points.Count > 3, "Kabul için kapalı CUT konturu bulunamadı.");
            var before = piece.Points[1];
            var after = before with { X = before.X + 1.0 };
            studio.Commit("CUT noktasını 1 mm taşı", () => piece.Points[1] = after);
            string copy = Path.Combine(directory, "edited-cad", "duzeltilmis.tcad");
            var target = studio.CaptureSaveAsDestination(copy, true);
            Require(target.Sha256 == null, "Kabul kopyası için yeni yol gerekli.");
            studio.SaveAsTo(copy, target, true);
            var saved = ProjectStorage.Load(copy);
            Require(saved.Pieces.Single(p => p.Id == piece.Id).Points[1] == after &&
                    ProjectStorage.Load(Path.Combine(job, "review.tcad")).Pieces.Single(p => p.Id == piece.Id).Points[1] == before,
                "Kopyadaki geometrik düzenleme veya özgün CUT doğrulanamadı.");
            ReturnToPhoto();
            var stale = outputs.Where(name => Find<Button>(window, name).IsEnabled).ToArray();
            Require(stale.Length == 0, "CAD değişip kaydedildiği halde eski çıktı açık: " + string.Join(", ", stale));
            var notice = Find<TextBlock>(window, "CadChangeNotice");
            string warning = notice.Text;
            Require(notice.Visibility == Visibility.Visible && notice.ActualHeight > 0 &&
                    warning.Contains("CAD", StringComparison.OrdinalIgnoreCase) &&
                    warning.Contains("pastal", StringComparison.OrdinalIgnoreCase),
                "Düzenlenmiş CAD ile önceki pastal arasındaki fark kullanıcıya açıklanmadı.");
            Require(Find<Button>(window, "Generate").IsEnabled && Find<Image>(window, "Photo").Source != null &&
                    Find<TextBlock>(window, "GenerateTitle").Text == "Fotoğraftan yeniden hazırla",
                "Fotoğraftan yeni ve ayrı bir işe başlama yolu yok.");
            var existing = Application.Current.Windows.OfType<ProductionNestingWindow>().ToHashSet();
            Click(Find<Button>(window, "OpenCurrentCadNesting"));
            var nesting = Application.Current.Windows.OfType<ProductionNestingWindow>().Single(w => !existing.Contains(w));
            try
            {
                var snapshot = (ProjectDocument?)typeof(ProductionNestingWindow)
                    .GetField("initialSnapshot", BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(nesting);
                Require(!nesting.IsVisible && snapshot != null && DocumentSession.ContentEquals(snapshot, saved),
                    "Adetli pastal hesabına kaydedilmiş güncel CAD geometrisi aktarılmadı.");
            }
            finally { nesting.Close(); }
            Require(DocumentSession.ContentEquals(studio.Document, saved) &&
                    sourceFiles.All(v => Equals(v, ProjectStorage.CaptureVersion(v.FullPath))) &&
                    Equals(originalPhoto, ProjectStorage.CaptureVersion(photo)),
                "Fotoğrafa dönüşte CAD düzenlemesi veya özgün iş dosyaları değişti.");
        }
        finally { Environment.SetEnvironmentVariable("SARTORIA_TEST_OUTPUT", previousOutput); }
    }
}
