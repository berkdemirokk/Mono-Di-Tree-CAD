using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    internal static void WaitForPhotoPreview(PhotoMarkerWindow window)
    {
        window.Dispatcher.VerifyAccess();
        Task task = window.PhotoPreviewTask;
        WaitFor(() => task.IsCompleted, "Seçilen fotoğrafın önizlemesi tamamlanmadı.");
        task.GetAwaiter().GetResult();
        Require(ReferenceEquals(task, window.PhotoPreviewTask),
            "Beklenen fotoğraf okunurken başka bir önizleme başladı.");
    }

    private static object CheckPreviewReplacement(PhotoMarkerWindow window, string directory, string output)
    {
        var digest = typeof(PhotoMarkerWindow).GetField("selectedPhotoDigest", BindingFlags.NonPublic | BindingFlags.Instance)
            ?? throw new InvalidOperationException("Seçilen fotoğrafın özeti bulunamadı.");
        string? SelectedHash() => digest.GetValue(window) as string;
        static string Hash(string path) => Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(path)));
        var beforeJobs = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var folder = Path.Combine(directory, "exif");
        string original = Path.Combine(folder, "test-17.png");
        string? suit = Environment.GetEnvironmentVariable("SARTORIA_TEST_SUIT_PHOTO");
        string superseded = string.IsNullOrWhiteSpace(suit) ? Path.Combine(folder, "test-6.jpg") : Path.GetFullPath(suit);
        string latest = Path.Combine(folder, "test-19.png");
        string expected = Hash(latest);
        window.ImportPhotoFile(original);
        WaitForPhotoPreview(window);
        Require(window.Photo.Source is BitmapSource { PixelWidth: 96, PixelHeight: 160 } &&
                string.Equals(SelectedHash(), Hash(original), StringComparison.OrdinalIgnoreCase),
            "Art arda seçim öncesindeki fotoğraf ve özeti eşleşmedi.");

        Task Begin(string path)
        {
            window.ImportPhotoFile(path);
            Task task = window.PhotoPreviewTask;
            Require(!task.IsCompleted && window.PhotoPath.Text == path && window.Photo.Source == null &&
                    SelectedHash() == null && !window.Generate.IsEnabled && !window.OpenReference.IsEnabled &&
                    !window.OpenTcad.IsEnabled && window.Preview.Source == null,
                "Yeni fotoğraf beklenirken eski önizleme, özet veya eylem kaldı.");
            return task;
        }

        // Both selections occur on the same STA turn. No dispatcher callback from
        // the earlier CLI invocation can run until after the newer selection.
        Task earlier = Begin(superseded);
        Task current = Begin(latest);
        Require(!ReferenceEquals(earlier, current), "Yeni seçim önceki önizleme görevini devraldı.");
        WaitForPhotoPreview(window);
        WaitFor(() => earlier.IsCompleted, "Değiştirilen fotoğrafın arka plan işi kapanmadı.");
        if (!earlier.IsCanceled) earlier.GetAwaiter().GetResult();
        window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
        string? observed = SelectedHash();
        Require(window.PhotoPath.Text == latest && ReferenceEquals(current, window.PhotoPreviewTask) &&
                string.Equals(observed, expected, StringComparison.OrdinalIgnoreCase) && Hash(latest) == expected &&
                window.Photo.Source is BitmapSource { PixelWidth: 160, PixelHeight: 96 } &&
                window.SuitOptions.Visibility == Visibility.Collapsed && window.SuitComponent.SelectedIndex == -1 &&
                window.Generate.IsEnabled && !window.OpenTcad.IsEnabled && window.Preview.Source == null &&
                beforeJobs.SetEquals(Directory.GetFileSystemEntries(output)),
            "Önceki seçim yeni fotoğrafı, özetini veya takım durumunu değiştirdi ya da üretimi başlattı.");
        return new { file = Path.GetFileName(latest), sha256 = observed, previousTaskCompleted = earlier.IsCompleted,
            oldPreviewCleared = true, noJobStarted = true };
    }
}
