using System.IO;
using System.Reflection;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal static class RegisteredPhotoDefaultsAcceptance
{
    internal static void Check(PhotoMarkerWindow window, string flatPhoto, List<string> checks)
    {
        string? blouse = Environment.GetEnvironmentVariable("SARTORIA_TEST_REFERENCE");
        string? dress = Environment.GetEnvironmentVariable("SARTORIA_TEST_DRESS_PHOTO");
        string? suit = Environment.GetEnvironmentVariable("SARTORIA_TEST_SUIT_PHOTO");
        if (string.IsNullOrWhiteSpace(blouse) || string.IsNullOrWhiteSpace(dress) ||
            string.IsNullOrWhiteSpace(suit)) return;

        window.Dispatcher.VerifyAccess();
        var originals = new[] { blouse, dress, suit, flatPhoto }
            .Select(path => ProjectStorage.CaptureVersion(Path.GetFullPath(path))).ToArray();
        string[] hashes =
        [
            "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a",
            "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5",
            "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a"
        ];
        Require(originals.Take(3).Select(p => p.Sha256).SequenceEqual(hashes, StringComparer.OrdinalIgnoreCase) &&
                originals[3].Sha256 != null && !hashes.Contains(originals[3].Sha256, StringComparer.OrdinalIgnoreCase),
            "Üç farklı kayıtlı fotoğraf ve ayrı bir düz çekim gerekli.");
        var output = Environment.GetEnvironmentVariable("SARTORIA_TEST_OUTPUT") ??
            throw new InvalidOperationException("Pastal doğrulama alanı eksik.");
        var jobs = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
        T Control<T>(string name) where T : FrameworkElement => window.FindName(name) as T ??
            throw new InvalidOperationException($"Fotoğraf kabul denetimi eksik {name}");
        var size = Control<ComboBox>("EurSize");
        var extra = Control<TextBox>("ExtraSizes");
        var length = Control<TextBox>("LengthMm");
        var width = Control<TextBox>("WidthMm");
        var sets = Control<TextBox>("Sets");
        var options = Control<FrameworkElement>("SuitOptions");
        var component = Control<ComboBox>("SuitComponent");
        var target = Control<Button>("DropArea");

        void Select(int fixture, bool drop, string expectedLength)
        {
            string name = fixture switch { 0 => "bluz", 1 => "elbise", 2 => "takım", _ => "düz çekim" };
            string operation = name + (drop ? " / bırakma" : " / dosya seçimi");
            size.SelectedItem = "42";
            extra.Text = "44,46";
            length.Text = "1073";
            width.Text = drop ? "1435" : "1580";
            sets.Text = drop ? "3" : "2";
            Require(size.SelectedItem as string == "42" && extra.Text == "44,46" && length.Text == "1073",
                "Önceki ölçüler sınama için ayarlanamadı.");
            string path = originals[fixture].FullPath;
            if (drop) Drop(window, target, path);
            else window.ImportPhotoFile(path);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Require(Control<TextBox>("PhotoPath").Text == path &&
                    Control<Image>("Photo").Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 },
                $"Kaynak fotoğraf yüklenmedi ({operation}).");
            Require(size.SelectedItem as string == (fixture == 3 ? "42" : "36") &&
                    extra.Text == (fixture == 3 ? "44,46" : "") && length.Text == expectedLength,
                $"Beden, ek beden veya boy yanlış ({operation}).");
            Require(width.Text == (drop ? "1435" : "1580") && sets.Text == (drop ? "3" : "2"),
                $"Kullanılabilir en veya takım sayısı değişti ({operation}).");
            Require(options.Visibility == (fixture == 2 ? Visibility.Visible : Visibility.Collapsed) &&
                    component.SelectedIndex == -1, $"Önceki takım seçimi kaldı ({operation}).");
            Require(Control<ComboBox>("ResultSize").Items.Count == 0 && Control<Image>("Preview").Source == null &&
                    !Control<Button>("OpenTcad").IsEnabled && !Control<Button>("OpenPdf").IsEnabled &&
                    Control<Button>("CancelJob").Visibility != Visibility.Visible &&
                    jobs.SetEquals(Directory.GetFileSystemEntries(output)) &&
                    !Application.Current.Windows.Cast<Window>().Any(item => item.IsVisible),
                $"Fotoğraf seçimi pastal veya görünür pencere açtı ({operation}).");
        }

        // The second action for each design uses the very same file after manual edits.
        // Both the file-dialog callback and the routed drop must handle an unchanged path.
        Select(0, true, "700");
        Select(0, false, "700");
        Select(1, false, "1100");
        Select(1, true, "1100");
        Select(2, false, "");
        component.SelectedIndex = 0;
        Require(length.Text == "620" && width.Text == "1580" && sets.Text == "2", "Ceket seçimi yanlış.");
        Select(2, true, "");
        component.SelectedIndex = 1;
        Require(length.Text == "1120" && width.Text == "1435" && sets.Text == "3", "Pantolon seçimi yanlış.");
        Select(2, false, "");
        Select(3, true, "1073");
        Select(3, false, "1073");
        Require(originals.All(p => ProjectStorage.CaptureVersion(p.FullPath) == p),
            "Fotoğraf varsayılanları özgün dosyayı değiştirdi.");
        checks.Add("registered-photo-defaults-preserve-width-and-sets");
    }

    private static void Drop(PhotoMarkerWindow window, Button target, string path)
    {
        Require(window.AllowDrop && target.IsEnabled, "Fotoğraf bırakma alanı kapalı.");
        // WPF constructs DragEventArgs internally. Route a real FileDrop through the
        // window's PreviewDragOver and PreviewDrop bindings without invoking shell UI.
        var data = new DataObject(DataFormats.FileDrop, new[] { path });
        object[] values = [data, DragDropKeyStates.None, DragDropEffects.Copy, target, new Point(2, 2)];
        var ctor = typeof(DragEventArgs).GetConstructors(BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public)
            .Single(c => c.GetParameters().Length == values.Length);
        DragEventArgs Raise(RoutedEvent routed)
        {
            var args = ctor.GetParameters().Select(p => values.Single(p.ParameterType.IsInstanceOfType)).ToArray();
            var e = (DragEventArgs)ctor.Invoke(args);
            e.RoutedEvent = routed;
            target.RaiseEvent(e);
            return e;
        }
        var over = Raise(DragDrop.PreviewDragOverEvent);
        Require(over.Handled && over.Effects == DragDropEffects.Copy, "Pencere yerel fotoğrafı kabul etmedi.");
        Require(Raise(DragDrop.PreviewDropEvent).Handled, "Fotoğraf bırakma olayı işlenmedi.");
    }

    private static void Require(bool valid, string message)
    {
        if (!valid) throw new InvalidOperationException(message);
    }
}
