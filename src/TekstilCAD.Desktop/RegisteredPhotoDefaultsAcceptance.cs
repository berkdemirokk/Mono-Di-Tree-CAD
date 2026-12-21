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
            PhotoMarkerAcceptance.WaitForPhotoPreview(window);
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
        checks.Add("registered-photo-defaults-preserve-width-and-sets");
        CheckChangedSource(window, output, originals[0], originals[1], originals[2], originals[3], checks);
        Require(originals.All(p => ProjectStorage.CaptureVersion(p.FullPath) == p),
            "Fotoğraf varsayılanları özgün dosyayı değiştirdi.");
        checks.Add("registered-photo-suit-copy-change-clears-both-actions");
    }

    private static void CheckChangedSource(PhotoMarkerWindow window, string output,
        ProjectFileVersion blouse, ProjectFileVersion dress, ProjectFileVersion suit,
        ProjectFileVersion flat, List<string> checks)
    {
        var studio = Application.Current.Windows.OfType<MainWindow>().Single(s => s.CurrentPhotoMarker == window);
        Require(studio.PhotoMarkerVerification && !studio.IsVisible && !window.IsVisible,
            "Kaynak değişikliği yalnız gizli kabul penceresinde sınanabilir.");
        var current = studio.Document;
        var before = current.Clone();
        var formerSize = window.EurSize.SelectedItem;
        var formerExtra = window.ExtraSizes.Text;
        var formerLength = window.LengthMm.Text;
        var formerWidth = window.WidthMm.Text;
        var formerSets = window.Sets.Text;
        var jobs = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
        // Ignore application state. Keep every existing job file bound to its original contents.
        HashSet<ProjectFileVersion> ExistingFiles() => Directory.GetDirectories(output)
            .Where(folder => !Path.GetFileName(folder).StartsWith("appdata-", StringComparison.OrdinalIgnoreCase))
            .SelectMany(folder => Directory.EnumerateFiles(folder, "*", SearchOption.AllDirectories))
            .Select(path => ProjectStorage.CaptureVersion(path)).ToHashSet();
        var unchanged = ExistingFiles();
        var parent = Directory.GetParent(Path.GetFullPath(output)) ?? throw new InvalidOperationException();
        var scratch = parent.CreateSubdirectory("photo-swap-" + Guid.NewGuid().ToString("N"));
        string temporary = Path.Combine(scratch.FullName, "sample.png");
        var previousRead = studio.BeforeProjectReadForVerification;
        int reads = 0;
        studio.BeforeProjectReadForVerification = () => Interlocked.Increment(ref reads);
        try
        {
            // Originals are only ever opened for reading. All substitutions are on a private
            // copy beside the jobs directory, never in the catalogue or a generated job.
            File.Copy(blouse.FullPath, temporary, overwrite: false);
            window.WidthMm.Text = "1500";
            window.Sets.Text = "1";
            SelectAgain(blouse, "700");
            ReplaceAndReject(dress, window.OpenReference);
            SelectAgain(dress, "1100");
            ReplaceAndReject(blouse, window.Generate);
            SelectAgain(blouse, "700");
            checks.Add("registered-photo-changed-source-blocks-reference-and-marker");

            // A successful suit lookup creates two separate choices without opening either.
            // The image can change after lookup but before the user chooses a CAD copy.
            ReplaceWith(suit);
            SelectAgain(suit, "");
            Press(window.OpenReference);
            var view = (FrameworkElement)window.Content;
            view.Measure(new Size(1200, 800));
            view.Arrange(new Rect(0, 0, 1200, 800));
            view.UpdateLayout();
            var choices = window.ReferenceActions.Children.OfType<Button>().ToArray();
            Require(window.ReferenceActions.Visibility == Visibility.Visible &&
                    choices.Select(b => b.Content as string).SequenceEqual(new[] { "Ceket aç", "Pantolon aç" }) &&
                    choices.All(b => b.IsEnabled && b.ActualWidth > 0) &&
                    reads == 0 && ReferenceEquals(current, studio.Document) &&
                    TekstilCAD.Core.DocumentSession.ContentEquals(before, studio.Document),
                "Takım aramasında iki ayrı CAD düğmesi sunulmadı veya CAD kendiliğinden açıldı.");
            var added = Directory.GetDirectories(output).Single(folder => !jobs.Contains(folder));
            var afterLookup = ExistingFiles();
            Require(File.Exists(Path.Combine(added, "reference.json")) && jobs.Add(added) &&
                    jobs.SetEquals(Directory.GetFileSystemEntries(output)) &&
                    unchanged.SetEquals(afterLookup.Where(file =>
                        !file.FullPath.StartsWith(added + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))),
                "Takım araması mevcut işleri değiştirdi.");
            unchanged = afterLookup;
            bool shown = false;
            void OnVisibilityChanged(object sender, DependencyPropertyChangedEventArgs e) => shown |= e.NewValue is true;
            window.IsVisibleChanged += OnVisibilityChanged;
            try { ReplaceAndReject(dress, choices[1]); }
            finally { window.IsVisibleChanged -= OnVisibilityChanged; }
            Require(!shown && !window.IsVisible && window.ReferenceActions.Visibility == Visibility.Collapsed &&
                    window.ReferenceActions.Children.Count == 0 && choices.All(button => button.Parent == null),
                "Kaynak değiştiğinde gizli pencere gösterildi veya eski takım düğmeleri kaldı.");

            window.ImportPhotoFile(flat.FullPath);
            PhotoMarkerAcceptance.WaitForPhotoPreview(window);
            window.EurSize.SelectedItem = formerSize;
            window.ExtraSizes.Text = formerExtra;
            window.LengthMm.Text = formerLength;
            window.WidthMm.Text = formerWidth;
            window.Sets.Text = formerSets;
            Require(window.PhotoPath.Text == flat.FullPath && window.Photo.Source is BitmapSource &&
                    window.SuitOptions.Visibility == Visibility.Collapsed && window.SuitComponent.SelectedIndex == -1 &&
                    window.ReferenceActions.Children.Count == 0 && jobs.SetEquals(Directory.GetFileSystemEntries(output)),
                "Takım kontrolünden sonra önceki fotoğraf seçimi geri yüklenemedi.");
        }
        finally
        {
            studio.BeforeProjectReadForVerification = previousRead;
            File.Delete(temporary);
            scratch.Delete();
        }

        void SelectAgain(ProjectFileVersion source, string expectedLength)
        {
            window.ImportPhotoFile(temporary);
            PhotoMarkerAcceptance.WaitForPhotoPreview(window);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Require(ProjectStorage.CaptureVersion(temporary).Sha256 == source.Sha256 &&
                    window.PhotoPath.Text == temporary && window.Photo.Source is BitmapSource &&
                    window.EurSize.SelectedItem as string == "36" && window.ExtraSizes.Text.Length == 0 &&
                    window.LengthMm.Text == expectedLength && window.OpenReference.IsEnabled && window.Generate.IsEnabled,
                $"Aynı yol yeniden seçildiğinde güncel fotoğrafın {expectedLength} mm boyu gelmedi.");
        }

        void ReplaceWith(ProjectFileVersion replacement)
        {
            using (var source = File.OpenRead(replacement.FullPath))
            using (var copy = new FileStream(temporary, FileMode.Truncate, FileAccess.Write, FileShare.None))
                source.CopyTo(copy);
            Require(ProjectStorage.CaptureVersion(temporary).Sha256 == replacement.Sha256,
                "Geçici kopyada beklenen ikinci fotoğraf yok.");
        }

        void Press(Button action)
        {
            Require(action.IsEnabled && action.Visibility == Visibility.Visible && action.ActualWidth > 0,
                $"Gerçek düğme eksik ({action.Content}).");
            action.RaiseEvent(new RoutedEventArgs(Button.ClickEvent, action));
            bool Ready() => window.OpenReference.IsEnabled && window.Generate.IsEnabled && window.ReferenceActions.IsEnabled;
            if (!Ready())
            {
                var frame = new DispatcherFrame();
                var elapsed = System.Diagnostics.Stopwatch.StartNew();
                var timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(30) };
                timer.Tick += (_, _) =>
                {
                    if (Ready() || elapsed.Elapsed >= TimeSpan.FromSeconds(305)) frame.Continue = false;
                };
                timer.Start();
                try { Dispatcher.PushFrame(frame); }
                finally { timer.Stop(); }
            }
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Require(Ready(), $"Fotoğraf eylemi zamanında tamamlanmadı ({action.Content}).");
        }

        void ReplaceAndReject(ProjectFileVersion replacement, Button action)
        {
            ReplaceWith(replacement);
            string previousStatus = window.Status.Text;
            Press(action);
            string message = window.Status.Text;
            Require(window.Status.Visibility == Visibility.Visible && message != previousStatus &&
                    message.Contains("seç", StringComparison.OrdinalIgnoreCase) &&
                    (message.Contains("yeniden", StringComparison.OrdinalIgnoreCase) ||
                     message.Contains("tekrar", StringComparison.OrdinalIgnoreCase)),
                $"Değişen fotoğrafın yeniden seçilmesi istenmedi ({action.Name}). {message}");
            Require(reads == 0 && ReferenceEquals(current, studio.Document) &&
                    TekstilCAD.Core.DocumentSession.ContentEquals(before, studio.Document) &&
                    jobs.SetEquals(Directory.GetFileSystemEntries(output)) && unchanged.SetEquals(ExistingFiles()) &&
                    ProjectStorage.CaptureVersion(temporary).Sha256 == replacement.Sha256 &&
                    !Application.Current.Windows.Cast<Window>().Any(w => w.IsVisible),
                $"Kaynak değişikliği CAD'i veya mevcut işleri etkiledi ({action.Name}).");
            Require(window.CancelJob.Visibility != Visibility.Visible && window.ReferenceActions.Children.Count == 0 &&
                    window.ResultSize.Items.Count == 0 && window.Preview.Source == null &&
                    window.Quality.Visibility != Visibility.Visible && !window.OpenTcad.IsEnabled &&
                    !window.OpenPdf.IsEnabled && !window.OpenMobile.IsEnabled && !window.OpenPlt.IsEnabled &&
                    !window.OpenDxf.IsEnabled && !window.OpenFolder.IsEnabled && !window.Zoom.IsEnabled,
                $"Değişen fotoğrafla sonuç veya kayıtlı kalıp açılabilir durumda ({action.Name}).");
        }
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
