using System.IO;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

// Exercise the actual studio entry, its window and the packaged CLI on the startup STA.
// Only Show is suppressed. The TCAD action stays inside the studio.
internal static partial class PhotoMarkerAcceptance
{
    public static int Run(string reportPath)
    {
        string destination = Path.GetFullPath(reportPath);
        ProjectStorage.EnsureWritableDestination(destination);
        string directory = Path.GetDirectoryName(destination)!;
        Directory.CreateDirectory(directory);
        var checks = new List<string>();
        var report = new Dictionary<string, object>
        {
            ["ok"] = false, ["productionApproved"] = false, ["checks"] = checks
        };
        MainWindow? studio = null;
        PhotoMarkerWindow? window = null;
        TextBlock? status = null;
        try
        {
            string? photo = Environment.GetEnvironmentVariable("SARTORIA_TEST_PHOTO");
            string? output = Environment.GetEnvironmentVariable("SARTORIA_TEST_OUTPUT");
            Require(File.Exists(photo), "SARTORIA_TEST_PHOTO geçerli bir fotoğraf olmalı.");
            Require(!string.IsNullOrWhiteSpace(output), "SARTORIA_TEST_OUTPUT eksik.");
            output = Path.GetFullPath(output!);
            ProjectStorage.EnsureWritableDestination(output);
            Directory.CreateDirectory(output);
            AppPaths.UseVerificationDirectory(Directory.CreateDirectory(
                Path.Combine(output, "appdata-" + Guid.NewGuid().ToString("N"))).FullName);
            CheckProjectDirectoryFallback();
            checks.Add("project-directory-local-fallback");
            var oldJobs = Directory.GetDirectories(output).ToHashSet(StringComparer.OrdinalIgnoreCase);

            studio = new MainWindow { PhotoMarkerVerification = true };
            DesktopVerification.StopTimer(studio);
            _ = new WindowInteropHelper(studio).EnsureHandle();
            studio.LoadDocument(new TekstilCAD.Core.ProjectDocument());
            Layout(studio, 1440, 900);
            if (Environment.GetEnvironmentVariable("SARTORIA_TEST_EDITED_OUTPUT_ONLY") == "1")
            {
                Click(Find<Button>(studio, "PhotoMarkerEntry"));
                window = studio.CurrentPhotoMarker ?? throw new InvalidOperationException("Pastal ekranı açılmadı.");
                _ = new WindowInteropHelper(window).EnsureHandle();
                Layout(window, 1200, 800);
                status = Find<TextBlock>(window, "Status");
                CheckEditedOutput(studio, window, photo!, output, directory);
                checks.Add("edited-cad-generates-separate-output");
                checks.Add("edited-reject-rebound-manifest");
                checks.Add("edited-recheck-selected-plt");
                report["ok"] = true;
                return 0;
            }
            if (Environment.GetEnvironmentVariable("SARTORIA_TEST_EDITED_CAD_ONLY") == "1")
            {
                Click(Find<Button>(studio, "PhotoMarkerEntry"));
                window = studio.CurrentPhotoMarker ?? throw new InvalidOperationException("Pastal ekranı açılmadı.");
                _ = new WindowInteropHelper(window).EnsureHandle();
                Layout(window, 1200, 800);
                CheckEditedCadReturn(studio, window, photo!, directory);
                checks.Add("edited-saved-cad-blocks-original-marker");
                report["ok"] = true;
                return 0;
            }
            if (Environment.GetEnvironmentVariable("SARTORIA_TEST_CIRCLE_ONLY") == "1")
            {
                Click(Find<Button>(studio, "PhotoMarkerEntry"));
                window = studio.CurrentPhotoMarker ?? throw new InvalidOperationException("Kloş etek için pastal ekranı açılmadı.");
                _ = new WindowInteropHelper(window).EnsureHandle();
                Layout(window, 1200, 800);
                status = Find<TextBlock>(window, "Status");
                CheckCircleSeries(studio, window, photo!, output, directory, checks, report);
                report["ok"] = true;
                return 0;
            }
            if (File.Exists(Path.Combine(AppContext.BaseDirectory, "Sartoria", "runtime", "workspace.txt")))
            {
                // Exercise the packaged route through the same command as the entry button.
                // The normal startup path itself is intentionally never shown in verification.
                Require(MainWindow.WantsPhotoMarkerOnStartup(Array.Empty<string>()) &&
                        !MainWindow.WantsPhotoMarkerOnStartup(new[] { "--verify" }) &&
                        !MainWindow.WantsPhotoMarkerOnStartup(new[] { "--verify-photo-marker", destination }),
                    "Paketin normal açılış ve denetim yönlendirmesi hatalı.");
                studio.OpenPhotoMarker();
                var startup = studio.CurrentPhotoMarker ?? throw new InvalidOperationException("Paketin fotoğraf komutu çalışmadı.");
                _ = new WindowInteropHelper(startup).EnsureHandle();
                Layout(startup, 1200, 800);
                Require(Find<TextBox>(startup, "PhotoPath").Text.Length == 0 &&
                        Find<Button>(startup, "Generate").Visibility == Visibility.Visible,
                    "Paketin ilk ekranında boş fotoğraf girişi ve pastal düğmesi bekleniyordu.");
                startup.Close();
                checks.Add("packaged-photo-default-startup");
            }
            Require(studio.CurrentPhotoMarker == null, "Girişten önce pastal penceresi oluşturuldu.");
            Click(Find<Button>(studio, "PhotoMarkerEntry"));
            window = studio.CurrentPhotoMarker ?? throw new InvalidOperationException("Ana pencere fotoğraf aracını açmadı.");
            _ = new WindowInteropHelper(window).EnsureHandle();
            Layout(window, 1200, 800);
            checks.Add("studio-photo-marker-entry");

            var input = Find<TextBox>(window, "PhotoPath");
            var sizes = Find<ComboBox>(window, "EurSize");
            var extra = Find<TextBox>(window, "ExtraSizes");
            var resultSize = Find<ComboBox>(window, "ResultSize");
            var length = Find<TextBox>(window, "LengthMm");
            var width = Find<TextBox>(window, "WidthMm");
            var sets = Find<TextBox>(window, "Sets");
            var generate = Find<Button>(window, "Generate");
            status = Find<TextBlock>(window, "Status");
            var summary = Find<TextBlock>(window, "Summary");
            var preview = Find<Image>(window, "Preview");
            var actions = new[] { "OpenPdf", "OpenMobile", "OpenPlt", "OpenDxf", "OpenTcad", "OpenFolder" }
                .Select(name => Find<Button>(window, name)).ToArray();
            void CheckActions(bool enabled)
            {
                foreach (var button in actions)
                    Require(button.IsEnabled == enabled, $"Dosya eyleminin durumu yanlış {button.Name}");
                var page = Find<Button>(window, "OpenPageCad");
                var pageIndex = Find<ComboBox>(window, "PageChoice").SelectedIndex;
                Require(page.IsEnabled == (enabled && pageIndex > 0),
                    "Pafta CAD eylemi yalnız tamamlanmış seçili paftada kullanılmalı.");
                if (!enabled)
                {
                    Require(preview.Source == null, "Eski pastal önizlemesi kaldı.");
                    Require(!Find<Button>(window, "ReviewProfileButton").IsEnabled,
                        "Pastal sonucu olmadan plotter profili seçilebiliyor.");
                }
            }
            void CheckPdfLabels()
            {
                var mobile = actions.Single(button => button.Name == "OpenMobile");
                var paper = actions.Single(button => button.Name == "OpenPdf");
                static string Label(Button button) => button.Content as string ?? string.Join(" ",
                    DesktopVerification.Descendants<TextBlock>(button).Select(text => text.Text));
                static bool PhoneLabel(string label) => Regex.IsMatch(label, "telefon|mobil|iphone",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                Require(mobile.Tag as string == "mobile" && mobile.Visibility == Visibility.Visible &&
                        mobile.ActualWidth > 0 && mobile.ActualHeight > 0 && PhoneLabel(Label(mobile)) &&
                        PhoneLabel(AutomationProperties.GetName(mobile)), "Telefon PDF düğmesi veya erişilebilir adı eksik.");
                Require(paper.Tag as string == "pdf" && Label(paper).Contains("PDF", StringComparison.OrdinalIgnoreCase) &&
                        AutomationProperties.GetName(paper).Contains("PDF", StringComparison.OrdinalIgnoreCase) &&
                        $"{Label(paper)} {paper.ToolTip} {AutomationProperties.GetName(paper)}".Contains("1:1"),
                    "Gerçek ölçekteki PDF seçeneği açıkça belirtilmeli.");
            }
            object Fields() => new { photo = input.Text, size = sizes.SelectedItem?.ToString(),
                lengthMm = length.Text, widthMm = width.Text, sets = sets.Text, generate = generate.IsEnabled };
            void Generate()
            {
                string previous = status.Text;
                Click(generate);
                WaitFor(() => generate.IsEnabled && status.Text != previous);
                Require(!string.IsNullOrWhiteSpace(status.Text), "Sonuç iletisi eksik.");
            }

            CheckActions(false);
            Require(string.IsNullOrWhiteSpace(extra.Text), "Başlangıçta ek beden seçili.");
            Require(input.Text.Length == 0, "Başlangıçta eski fotoğraf var.");
            report["emptyFields"] = Fields();
            report["emptyScreenshot"] = Snapshot(window, directory, "empty.png");
            var orientationChecks = new List<object>();
            report["exifPreview"] = orientationChecks;
            CheckPhotoOrientation(window, directory, orientationChecks);
            checks.Add("photo-preview-exif-orientation-and-original-digest");
            var pngChecks = new List<object>();
            report["pngExifPreview"] = pngChecks;
            CheckPhotoOrientation(window, directory, pngChecks, png: true);
            checks.Add("photo-preview-png-exif-orientation-and-original-digest");
            report["previewReplacement"] = CheckPreviewReplacement(window, directory, output);
            CheckActions(false);
            checks.Add("pending-photo-replaced-no-stale-preview-or-digest");
            input.Text = Path.GetFullPath(photo!);
            WaitForPhotoPreview(window);
            sizes.SelectedItem = "36";
            Require(sizes.SelectedItem as string == "36", "EUR 36 listede yok.");
            length.Text = "1080";
            width.Text = "1500";
            sets.Text = "1";
            checks.Add("photo-size-length-width-sets");
            Generate();
            report["status"] = status.Text;
            report["summary"] = summary.Text;
            report["resultFields"] = Fields();
            foreach (string expected in new[] { "EUR 36", "3 şablon", "5 parça", "1 takım" })
                Require(Regex.IsMatch(summary.Text, @"\b" + Regex.Escape(expected) + @"\b"),
                    $"Sonuç özetinde eksik bilgi {expected}");
            CheckActions(true);
            Require(preview.Source is { Width: > 1, Height: > 1 }, "Pastal önizlemesi eksik.");
            var jobs = Directory.GetDirectories(output).Where(path => !oldJobs.Contains(path)).ToArray();
            Require(jobs.Length == 1, $"Bir yeni iş klasörü bekleniyordu, bulunan {jobs.Length}.");
            report["folder"] = jobs[0];
            report["mobileSha256"] = CheckMobilePdf(jobs[0]);
            foreach (string extension in new[] { "pdf", "plt", "tcad", "dxf" })
                Require(Directory.EnumerateFiles(jobs[0], "*." + extension, SearchOption.AllDirectories)
                    .Any(path => new FileInfo(path).Length > 0), $"Dosya eksik veya boş {extension}");
            report["screenshot"] = Snapshot(window, directory, "accept.png");
            PhotoPageAcceptance.Check(window, jobs[0], directory, checks);
            CheckPdfLabels();
            var theme = Find<Button>(window, "Theme");
            var lightText = window.FindResource("Studio.Text").ToString();
            Click(theme);
            report["darkScreenshot"] = Snapshot(window, directory, "dark.png");
            Require(window.FindResource("Studio.Text").ToString() != lightText && summary.Text == (string)report["summary"],
                "Koyu tema açılmadı veya sonuç özeti değişti.");
            CheckActions(true);
            CheckPdfLabels();
            Click(theme);
            report["compactScreenshot"] = Snapshot(window, directory, "compact.png", 960, 650);
            Require(window.FindResource("Studio.Text").ToString() == lightText && summary.Text == (string)report["summary"],
                "Açık temaya dönülmedi veya sonuç özeti değişti.");
            CheckActions(true);
            CheckPdfLabels();
            checks.Add("mobile-proof-and-full-scale-labels-in-both-themes");
            checks.Add("new-job-preview-export-actions");

            Require(studio.Document.Pieces.Count == 0, "Açma öncesinde CAD projesi boş değildi.");
            bool markerClosed = false;
            window.Closed += (_, _) => markerClosed = true;
            Guid[] OpenReview(string folder, int size, bool cancelFirst = false, string model = "olcupantolon")
            {
                int reads = 0;
                Exception? openError = null;
                var open = actions.Single(action => action.Name == "OpenTcad");
                string original = Path.Combine(folder, "review.tcad");
                var originalVersion = ProjectStorage.CaptureVersion(original);
                var selected = resultSize.SelectedItem;
                var availableSizes = resultSize.Items.Cast<object>().ToArray();
                var oldPreview = preview.Source;
                string oldSummary = summary.Text;
                studio.BeforeProjectReadForVerification = () => Interlocked.Increment(ref reads);
                studio.ProjectOpenErrorForVerification = error => openError = error;
                if (cancelFirst)
                {
                    studio.Commit("Kaydedilmemiş proje", () => studio.Document.Name = $"Deneme EUR {size}");
                    var before = studio.Document.Clone();
                    int prompts = 0;
                    studio.ConfirmOpenDiscardForVerification = () => { prompts++; return (false, false); };
                    Click(open);
                    WaitFor(() => openError != null || prompts > 0, "Kaydedilmemiş çalışma için onay istenmedi.");
                    window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                    Require(openError == null && reads == 1 && prompts == 1 &&
                            TekstilCAD.Core.DocumentSession.ContentEquals(before, studio.Document),
                        "Açma iptal edildiğinde düzenlenmiş CAD çalışması korunmadı.");
                    Require(!markerClosed && studio.CurrentPhotoMarker == window &&
                            Application.Current.Windows.Cast<Window>().Contains(window) &&
                            !studio.IsVisible && !window.IsVisible &&
                            Equals(resultSize.SelectedItem, selected) && summary.Text == oldSummary &&
                            ReferenceEquals(preview.Source, oldPreview),
                        "Açma iptal edildiğinde pencere veya seçili pastal kayboldu.");
                    CheckActions(true);
                    Require(Equals(ProjectStorage.CaptureVersion(original), originalVersion),
                        "Açma iptal edildiğinde özgün inceleme dosyası değişti.");
                    checks.Add($"cancel-tcad-preserves-document-and-marker-{size}");
                    reads = 0;
                }
                studio.ConfirmOpenDiscardForVerification = () => (true, false);
                var previous = studio.Document;
                Click(open);
                WaitFor(() => openError != null || !ReferenceEquals(studio.Document, previous), "TCAD projesi açılmadı.");
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                if (openError != null) throw new InvalidOperationException("TCAD dosyası okunamadı.", openError);
                Require(reads == 1, "CAD içinde tek dosya açılışı bekleniyordu.");
                using var review = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "review.json")));
                Require(review.RootElement.GetProperty("size").GetInt32() == size, "İnceleme bedenle uyuşmuyor.");
                var rows = review.RootElement.GetProperty("pieces").EnumerateArray().ToArray();
                var cut = rows.Select(row => row.GetProperty("tcadId").GetGuid()).ToArray();
                var helpers = rows.SelectMany(row => row.GetProperty("helperIds").EnumerateArray())
                    .Select(id => id.GetGuid()).ToArray();
                var pieces = studio.Document.Pieces;
                var inventory = model switch
                {
                    "olcupantolon" => (3, 14),
                    "bluz" => (7, 10),
                    "elbise" => (14, 78),
                    "ceket" => (12, 25),
                    "pantolon" => (3, 16),
                    _ => throw new InvalidOperationException("Bilinmeyen kabul modeli.")
                };
                Require(review.RootElement.GetProperty("model").GetString() == model &&
                        (cut.Length, helpers.Length) == inventory &&
                        cut.Concat(helpers).Distinct().Count() == cut.Length + helpers.Length,
                    "İnceleme kaydındaki kesim ve yardımcı çizgi sayıları örnekle uyuşmuyor.");
                Require(pieces.Where(p => p.Closed).Select(p => p.Id).Order().SequenceEqual(cut.Order()),
                    "Kapalı CAD parçaları kesim kimlikleriyle eşleşmiyor.");
                Require(pieces.Where(p => !p.Closed).Select(p => p.Id).Order().SequenceEqual(helpers.Order()),
                    "Açık CAD çizgileri yardımcı kimliklerle eşleşmiyor.");
                var saved = ProjectStorage.Load(original);
                Require(TekstilCAD.Core.DocumentSession.ContentEquals(studio.Document, saved) &&
                        saved.Pieces.Select(p => p.Id).SequenceEqual(pieces.Select(p => p.Id)),
                    "CAD içeriği yeni işin TCAD dosyasıyla eşleşmiyor.");
                // Ctrl+S delegates to Save(), which chooses Save As for a null filePath.
                // Inspect its real binding without opening a native dialog or writing the source.
                const System.Reflection.BindingFlags fields =
                    System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
                string? targetPath = (string?)typeof(MainWindow).GetField("filePath", fields)!.GetValue(studio);
                var version = (ProjectFileVersion?)typeof(MainWindow).GetField("fileVersion", fields)!.GetValue(studio);
                Require(targetPath == null ? version == null :
                        File.Exists(targetPath) && !FileIdentity.SameExistingFile(original, targetPath) &&
                        Equals(ProjectStorage.CaptureVersion(targetPath), version),
                    "Ctrl+S özgün review.tcad dosyasını hedefliyor veya kayıt bağı geçersiz.");
                Require(Equals(ProjectStorage.CaptureVersion(original), originalVersion),
                    "CAD açılışı özgün inceleme dosyasını değiştirdi.");
                checks.Add($"ctrl-s-protects-review-{size}");
                Require(!markerClosed && studio.CurrentPhotoMarker == window && !studio.IsVisible && !window.IsVisible,
                    "Doğrulamada CAD ve fotoğraf pencereleri gizli kalmalı.");
                // Merely opening the editable copy must preserve the result.
                var openedDocument = studio.Document;
                Click(Find<Button>(studio, "PhotoMarkerEntry"));
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                Require(!markerClosed && ReferenceEquals(studio.CurrentPhotoMarker, window) &&
                        ReferenceEquals(studio.Document, openedDocument) && reads == 1 &&
                        !Application.Current.Windows.Cast<Window>().Any(item => item.IsVisible),
                    "Pastala dönüşte çalışma değişti, pencere yenilendi veya doğrulama görünür oldu.");
                Require(resultSize.Items.Cast<object>().SequenceEqual(availableSizes) &&
                        Equals(resultSize.SelectedItem, selected) && selected?.ToString() == size.ToString() &&
                        summary.Text == oldSummary && oldPreview != null && ReferenceEquals(preview.Source, oldPreview),
                    $"CAD’den dönüşte EUR {size} seçimi veya hazır pastal korunmadı.");
                CheckActions(true);
                checks.Add($"reenter-{(availableSizes.Length > 1 ? "series" : "marker")}-after-cad-{size}");
                return pieces.Select(p => p.Id).ToArray();
            }
            report["loadedPieceIds"] = OpenReview(jobs[0], 36, cancelFirst: true);
            checks.Add("open-generated-tcad-in-studio");

            CheckPlacedCad(studio, window, jobs[0], 1, cancelFirst: true);
            var retainedPage = studio.Document.Clone();
            checks.Add("page-cad-cancel-and-open-mirrored-trousers");
            sets.Text = "2";
            CheckActions(false);
            Require(TekstilCAD.Core.DocumentSession.ContentEquals(retainedPage, studio.Document),
                "Pastal girdisi değiştiğinde açık pafta CAD belgesi değişti.");
            checks.Add("changed-input-disables-page-cad-preserves-document");
            Require(summary.Text != (string)report["summary"], "Eski adetler ekranda kaldı.");
            checks.Add("changed-input-clears-result");
            length.Clear();
            if (generate.IsEnabled)
            {
                string before = status.Text;
                Click(generate);
                Require(generate.IsEnabled && status.Text != before && !string.IsNullOrWhiteSpace(status.Text),
                    "Boş boyla üretim başlatıldı veya eksik ölçü bildirilmedi.");
            }
            CheckActions(false);
            report["missingLengthStatus"] = status.Text;
            checks.Add("empty-length-not-reused");
            var beforeSeries = Directory.GetDirectories(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
            // Use the picker/drop import path. Only the Generate click below may start the series.
            string requestPath = Path.Combine(AppPaths.DataDirectory, "photo-request.json");
            byte[] phoneBytes = File.ReadAllBytes(photo!);
            string phoneDigest = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(phoneBytes))
                .ToLowerInvariant();
            var phoneImage = Find<Image>(window, "Photo");
            var phonePayload = new Dictionary<string, object>
            {
                ["mediaType"] = "image/jpeg", ["sha256"] = phoneDigest, ["base64"] = Convert.ToBase64String(phoneBytes)
            };
            var phoneRequest = new Dictionary<string, object>
            {
                ["schema"] = 1, ["kind"] = "photo_request", ["sizes"] = new[] { 36, 38 },
                ["lengthMm"] = 1080, ["widthMm"] = 1500, ["sets"] = 1, ["photo"] = phonePayload
            };
            void ImportPhoneFile(string path)
            {
                window.ImportPhotoFile(path);
                WaitForPhotoPreview(window);
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                CheckActions(false);
                Require(resultSize.Items.Count == 0 && !Find<Button>(window, "Zoom").IsEnabled &&
                        Find<Button>(window, "CancelJob").Visibility != Visibility.Visible &&
                        beforeSeries.SetEquals(Directory.GetDirectories(output)),
                    "Dosya açılırken önceki sonuç kaldı veya kullanıcı onayı olmadan üretim başladı.");
            }
            void RejectPhoneFile(string reason, Dictionary<string, object>? invalid)
            {
                input.Text = Path.GetFullPath(photo!);
                WaitForPhotoPreview(window);
                Require(phoneImage.Source != null, "Ret kontrolünden önce örnek fotoğraf yüklenemedi.");
                if (invalid != null) File.WriteAllBytes(requestPath, JsonSerializer.SerializeToUtf8Bytes(invalid));
                ImportPhoneFile(invalid == null ? Path.Combine(jobs[0], "marker.json") : requestPath);
                Require(input.Text.Length == 0 && phoneImage.Source == null && !string.IsNullOrWhiteSpace(status.Text),
                    $"Geçersiz iPhone isteği temizlenmedi ({reason}).");
                checks.Add($"phone-request-reject-{reason}");
            }
            string CurrentPhoneCopy(string expectedWidth = "1500")
            {
                string copy = Path.GetFullPath(input.Text);
                Require(phoneImage.Source != null && sizes.SelectedItem as string == "36" && extra.Text == "38" &&
                        length.Text == "1080" && width.Text == expectedWidth && sets.Text == "1" && generate.IsEnabled,
                    "Geçerli iPhone isteği üretim için hazırlanmadı.");
                Require(copy.StartsWith(Path.TrimEndingDirectorySeparator(AppPaths.DataDirectory) + Path.DirectorySeparatorChar,
                            StringComparison.OrdinalIgnoreCase) && File.Exists(copy) &&
                        !FileIdentity.SameExistingFile(copy, photo!) && File.ReadAllBytes(copy).AsSpan().SequenceEqual(phoneBytes),
                    "iPhone fotoğrafı doğrulama dizininde bağımsız bir kopya olarak bulunamadı.");
                ProjectStorage.EnsureWritableDestination(copy);
                return copy;
            }
            try
            {
                RejectPhoneFile("sha256", new(phoneRequest)
                    { ["photo"] = new Dictionary<string, object>(phonePayload) { ["sha256"] = new string('0', 64) } });
                RejectPhoneFile("sets", new(phoneRequest) { ["sets"] = 0 });
                RejectPhoneFile("numeric-string", new(phoneRequest) { ["widthMm"] = "1500" });
                RejectPhoneFile("command", new(phoneRequest) { ["command"] = "unexpected" });
                RejectPhoneFile("path", new(phoneRequest)
                    { ["photo"] = new Dictionary<string, object>(phonePayload) { ["path"] = "unexpected.jpg" } });
                RejectPhoneFile("marker", null);

                sizes.SelectedItem = "40";
                extra.Text = "42";
                length.Text = "650";
                width.Text = "1200";
                sets.Text = "2";
                File.WriteAllBytes(requestPath, JsonSerializer.SerializeToUtf8Bytes(phoneRequest));
                ImportPhoneFile(requestPath);
                string locked = CurrentPhoneCopy();
                string intermediate;
                using (File.Open(locked, FileMode.Open, FileAccess.Read, FileShare.Read))
                {
                    File.WriteAllBytes(requestPath, JsonSerializer.SerializeToUtf8Bytes(
                        new Dictionary<string, object>(phoneRequest) { ["widthMm"] = 1400 }));
                    ImportPhoneFile(requestPath);
                    intermediate = input.Text;
                    Require(intermediate.Length == 0 ? phoneImage.Source == null :
                            !FileIdentity.SameExistingFile(locked, CurrentPhoneCopy("1400")),
                        "İkinci istek kilitli eski fotoğrafla devam etti.");
                }
                File.WriteAllBytes(requestPath, JsonSerializer.SerializeToUtf8Bytes(phoneRequest));
                ImportPhoneFile(requestPath);
                string replaced = CurrentPhoneCopy();
                Require(!File.Exists(locked) && !File.Exists(intermediate),
                    "Kilit kalkıp istek yeniden açıldığında eski geçici fotoğraf temizlenmedi.");
                checks.Add("phone-request-retries-locked-copy-cleanup");

                // A JPEG comment changes the digest while preserving all image data.
                // Decode the replacement so a broken-image rejection cannot pass this check.
                byte[] replacement = [0xff, 0xd8, 0xff, 0xfe, 0x00, 0x03, 0x41, .. phoneBytes[2..]];
                using (var data = new MemoryStream(replacement, writable: false))
                {
                    var decoded = new JpegBitmapDecoder(data, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
                    Require(decoded.Frames.Count == 1 && decoded.Frames[0] is { PixelWidth: >= 64, PixelHeight: >= 64 } &&
                            !string.Equals(Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(replacement)),
                                phoneDigest, StringComparison.OrdinalIgnoreCase),
                        "Değiştirme örneği farklı ve okunabilir bir JPEG olmalı.");
                }
                File.WriteAllBytes(replaced, replacement);
                var beforeMismatch = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                string beforeMessage = status.Text;
                Click(generate);
                WaitFor(() => status.Text != beforeMessage && Find<Button>(window, "CancelJob").Visibility != Visibility.Visible,
                    "Değiştirilen geçici fotoğraf için işlem sonuçlanmadı.");
                CheckActions(false);
                Require(!string.IsNullOrWhiteSpace(status.Text) && resultSize.Items.Count == 0 &&
                        beforeMismatch.SetEquals(Directory.GetFileSystemEntries(output)),
                    "İstekle eşleşmeyen geçici JPEG için sonuç veya çalışma klasörü üretildi.");
                checks.Add("phone-request-replaced-jpeg-no-output");
                ImportPhoneFile(requestPath);
                Require(!File.Exists(replaced), "Değiştirilen geçici kopya yeniden açılışta temizlenmedi.");
            }
            finally { File.Delete(requestPath); }
            Require(phoneImage.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                    File.Exists(input.Text) && File.ReadAllBytes(input.Text).AsSpan().SequenceEqual(phoneBytes),
                "iPhone isteğindeki fotoğraf veya önizleme eksik ya da fotoğraf baytları değişti.");
            Require(sizes.SelectedItem as string == "36" && extra.Text == "38" && length.Text == "1080" &&
                    width.Text == "1500" && sets.Text == "1" && generate.IsEnabled && generate.Visibility == Visibility.Visible,
                "iPhone isteğinin bedenleri, boyu, eni ve takım adedi üretim öncesinde doldurulmadı.");
            checks.Add("phone-request-fills-fields-without-generating");
            Generate();
            var series = Directory.GetDirectories(output).Where(path => !beforeSeries.Contains(path)).ToArray();
            Require(series.Length == 1, "Yeni seri tek klasörde olmalı.");
            report["seriesFolder"] = series[0];
            using var manifest = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(series[0], "series.json")));
            Require(manifest.RootElement.GetProperty("sizes").EnumerateArray().Select(n => n.GetInt32())
                    .SequenceEqual(new[] { 36, 38 }) &&
                    manifest.RootElement.GetProperty("productionApproved").ValueKind == JsonValueKind.False,
                "Seri dosyasında beklenen bedenler veya numune durumu eksik.");
            Require(resultSize.IsEnabled && resultSize.Visibility == Visibility.Visible &&
                    resultSize.Items.Cast<object>().SequenceEqual(new object[] { "36", "38" }) &&
                    resultSize.SelectedItem as string == "36", "Seri sonuçlarında 36 ve 38 seçilebilir olmalı.");
            string CheckSize(int size)
            {
                CheckActions(true);
                Require(resultSize.SelectedItem as string == size.ToString() &&
                        Regex.IsMatch(summary.Text, $@"\bEUR {size}\b"), "Özet seçilen bedene geçmedi.");
                var folder = Path.Combine(series[0], $"EUR-{size}");
                using var marker = JsonDocument.Parse(File.ReadAllText(Path.Combine(folder, "marker.json")));
                Require(string.Equals(marker.RootElement.GetProperty("photoSha256").GetString(), phoneDigest,
                        StringComparison.OrdinalIgnoreCase), $"EUR {size} işi iPhone fotoğrafından üretilmedi.");
                report[$"series{size}MobileSha256"] = CheckMobilePdf(folder);
                using var pattern = JsonDocument.Parse(File.ReadAllText(Path.Combine(folder, "kalip.json")));
                var body = pattern.RootElement.GetProperty("body");
                var target = size == 36 ? (84, 68, 92) : (88, 72, 96);
                Require(pattern.RootElement.GetProperty("size").GetInt32() == size &&
                        body.GetProperty("eur").GetInt32() == size &&
                        (body.GetProperty("bustCm").GetDouble(), body.GetProperty("waistCm").GetDouble(),
                         body.GetProperty("hipCm").GetDouble()) == target,
                    $"EUR {size} vücut satırı uyuşmuyor.");
                var image = preview.Source as BitmapSource ?? throw new InvalidOperationException("Seri önizlemesi eksik.");
                int stride = (image.PixelWidth * image.Format.BitsPerPixel + 7) / 8;
                var pixels = new byte[checked(stride * image.PixelHeight)];
                image.CopyPixels(pixels, stride, 0);
                return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(pixels));
            }
            string first = CheckSize(36);
            report["series36DartGrade"] = CheckTrouserGrade(window, manifest.RootElement, series[0], 36, directory);
            resultSize.SelectedItem = "38";
            Require(CheckSize(38) != first, "38 seçildiğinde 36 pastalı ekranda kaldı.");
            report["series38DartGrade"] = CheckTrouserGrade(window, manifest.RootElement, series[0], 38, directory);
            checks.Add("selected-size-trouser-darts-in-13-checks");
            report["plotterProfileReview"] = CheckPlotterProfile(studio, window, series[0], directory);
            checks.Add("selected-size-read-only-plotter-profile-and-stale-photo");
            report["seriesScreenshot"] = Snapshot(window, directory, "series-38.png");
            report["series38PieceIds"] = OpenReview(Path.Combine(series[0], "EUR-38"), 38, cancelFirst: true);
            CheckPlacedCad(studio, window, Path.Combine(series[0], "EUR-38"), 2);
            checks.Add("page-cad-second-sheet-selected-size-38");
            resultSize.SelectedItem = "36";
            Require(CheckSize(36) == first, "36 seçildiğinde ilk pastala dönülmedi.");
            report["series36PieceIds"] = OpenReview(Path.Combine(series[0], "EUR-36"), 36);
            checks.Add("series-select-preview-and-open-each-size");

            // The other size is a valid, internally consistent TCAD + review pair.
            // It must not replace the size selected when the series was created.
            studio.Commit("Korunacak düzenleme", () => studio.Document.Name = "EUR 36 düzenlemesi");
            var current = studio.Document;
            var edited = current.Clone();
            int discardPrompts = 0;
            studio.BeforeProjectReadForVerification = null;
            studio.ConfirmOpenDiscardForVerification = () => { discardPrompts++; return (false, false); };
            studio.ProjectOpenErrorForVerification = error => report["replacedFileError"] = error.Message;
            string active = Path.Combine(series[0], "EUR-36");
            string other = Path.Combine(series[0], "EUR-38");
            string tcad = Path.Combine(active, "review.tcad"), metadata = Path.Combine(active, "review.json");
            ProjectStorage.EnsureWritableDestination(tcad);
            ProjectStorage.EnsureWritableDestination(metadata);
            var initialFiles = Directory.EnumerateFiles(series[0], "*", SearchOption.AllDirectories)
                .Select(path => ProjectStorage.CaptureVersion(path)).ToHashSet();
            byte[] originalCad = File.ReadAllBytes(tcad), originalMetadata = File.ReadAllBytes(metadata);
            var cadTime = File.GetLastWriteTimeUtc(tcad);
            var metadataTime = File.GetLastWriteTimeUtc(metadata);
            byte[] otherCad = File.ReadAllBytes(Path.Combine(other, "review.tcad"));
            byte[] otherMetadata = File.ReadAllBytes(Path.Combine(other, "review.json"));
            Require(!originalCad.SequenceEqual(otherCad) && !originalMetadata.SequenceEqual(otherMetadata),
                "Dosya değişimi sınaması için iki farklı beden gerekli.");
            try
            {
                File.WriteAllBytes(tcad, otherCad);
                File.WriteAllBytes(metadata, otherMetadata);
                string oldStatus = status.Text;
                Click(actions.Single(action => action.Name == "OpenTcad"));
                WaitFor(() => discardPrompts != 0 || !ReferenceEquals(current, studio.Document) ||
                    (preview.Source == null && status.Text != oldStatus),
                    "Farklı bedenin dosyalarıyla açma girişimi reddedilmedi.");
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                Require(discardPrompts == 0 && ReferenceEquals(current, studio.Document) &&
                        TekstilCAD.Core.DocumentSession.ContentEquals(edited, studio.Document),
                    "Yanlış beden CAD çalışmasını etkiledi veya gereksiz kaydetme onayı açtı.");
                CheckActions(false);
                Require(!markerClosed && studio.CurrentPhotoMarker == window && !window.IsVisible && !studio.IsVisible &&
                        resultSize.Items.Count == 0 && !summary.Text.Contains("EUR 36") &&
                        !Find<Button>(window, "Zoom").IsEnabled &&
                        Find<Button>(window, "Quality").Visibility != Visibility.Visible &&
                        !string.IsNullOrWhiteSpace(status.Text),
                    "Bütünlüğü bozulmuş seri ekranda kullanılabilir kaldı.");
                Require(File.ReadAllBytes(tcad).SequenceEqual(otherCad) &&
                        File.ReadAllBytes(metadata).SequenceEqual(otherMetadata),
                    "Engellenen açma işlemi inceleme dosyalarına yazdı.");
                report["replacedSizeStatus"] = status.Text;
            }
            finally
            {
                try { File.WriteAllBytes(tcad, originalCad); File.SetLastWriteTimeUtc(tcad, cadTime); }
                finally { File.WriteAllBytes(metadata, originalMetadata); File.SetLastWriteTimeUtc(metadata, metadataTime); }
            }
            Require(initialFiles.SetEquals(Directory.EnumerateFiles(series[0], "*", SearchOption.AllDirectories)
                    .Select(path => ProjectStorage.CaptureVersion(path))),
                "Sınama sonrası seri dosyaları özgün kayıtla eşleşmiyor.");
            checks.Add("replaced-series-review-blocked-originals-restored");
            extra.Text = "37";
            CheckActions(false);
            Require(resultSize.Items.Count == 0 && !summary.Text.Contains("EUR 36"),
                "Ek beden değiştiğinde eski seri kaldı.");
            var beforeBadSize = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
            if (generate.IsEnabled) Generate();
            CheckActions(false);
            Require(beforeBadSize.SetEquals(Directory.GetFileSystemEntries(output)) && resultSize.Items.Count == 0,
                "Geçersiz ek beden için çıktı oluşturuldu.");
            report["invalidSizeStatus"] = status.Text;
            checks.Add("series-invalid-extra-no-output");
            extra.Clear();
            input.Clear();
            WaitForPhotoPreview(window);
            CheckActions(false);
            checks.Add("missing-photo-no-stale-actions");

            string brokenPhoto = Path.Combine(output, Guid.NewGuid().ToString("N") + ".png");
            File.WriteAllText(brokenPhoto, "invalid image");
            try
            {
                input.Text = brokenPhoto;
                WaitForPhotoPreview(window);
                Require(phoneImage.Source == null && !string.IsNullOrWhiteSpace(status.Text),
                    "Bozuk dosyanın önizlemesinde eski fotoğraf kaldı veya hata görünmüyor.");
                Generate();
                CheckActions(false);
                Require(status.Text != (string)report["status"] && summary.Text != (string)report["summary"],
                    "Geçersiz fotoğraf için başarılı sonuç gösterildi.");
                report["invalidInputStatus"] = status.Text;
                report["errorFields"] = Fields();
                report["errorScreenshot"] = Snapshot(window, directory, "error.png");
                checks.Add("failed-job-no-stale-actions");
            }
            finally { File.Delete(brokenPhoto); }

            string? reference = Environment.GetEnvironmentVariable("SARTORIA_TEST_REFERENCE");
            if (!string.IsNullOrWhiteSpace(reference))
            {
                Require(File.Exists(reference), "SARTORIA_TEST_REFERENCE özgün bluz fotoğrafı olmalı.");
                var existing = Directory.GetDirectories(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                var beforePhoto = ProjectStorage.CaptureVersion(reference);
                var previous = studio.Document;
                Exception? openError = null;
                int reads = 0;
                studio.BeforeProjectReadForVerification = () => Interlocked.Increment(ref reads);
                studio.ProjectOpenErrorForVerification = error => openError = error;
                studio.ConfirmOpenDiscardForVerification = () => (true, false);

                void CheckNoPastal()
                {
                    CheckActions(false);
                    Require(resultSize.Items.Count == 0 && !Find<Button>(window, "Zoom").IsEnabled &&
                            Find<Button>(window, "Quality").Visibility != Visibility.Visible,
                        "Kayıtlı bluz açıkken önceki pastal seçilebilir durumda.");
                }

                window.ImportPhotoFile(Path.GetFullPath(reference));
                WaitForPhotoPreview(window);
                sizes.SelectedItem = "36";
                Layout(window, 1200, 800);
                CheckNoPastal();
                var button = Find<Button>(window, "OpenReference");
                var caption = button.Content as string ?? string.Join(" ",
                    DesktopVerification.Descendants<TextBlock>(button).Select(text => text.Text));
                Require(caption.Contains("Kayıtlı kalıp", StringComparison.Ordinal) &&
                        AutomationProperties.GetName(button) == "Kayıtlı kalıbı CAD’de aç",
                    "Kayıtlı kalıp düğmesinin etiketi veya erişilebilir adı eksik.");
                Click(button);
                WaitFor(() => openError != null || !ReferenceEquals(studio.Document, previous),
                    "Kayıtlı bluz fotoğrafının kalıbı CAD’e aktarılmadı.");
                window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
                if (openError != null) throw new InvalidOperationException("Bluz kalıbı açılamadı.", openError);
                Require(reads == 1 && !markerClosed && studio.CurrentPhotoMarker == window &&
                        !Application.Current.Windows.Cast<Window>().Any(item => item.IsVisible),
                    "Kayıtlı kalıp tek bir gizli CAD açılışıyla yüklenmedi.");
                CheckNoPastal();
                var added = Directory.GetDirectories(output).Where(path => !existing.Contains(path)).ToArray();
                Require(added.Length == 1, "Kayıtlı bluz için tek bir yeni çalışma klasörü bekleniyordu.");
                CheckBlouseCopy(studio, added[0], beforePhoto);
                Require(Equals(beforePhoto, ProjectStorage.CaptureVersion(reference)), "Özgün bluz fotoğrafı değişti.");
                report["referenceFolder"] = added[0];
                report["referenceStatus"] = status.Text;
                checks.Add("registered-blouse-opens-editable-cut-and-net");

                // Keep the registered CAD shortcut above independent from the ordinary
                // "Pastal hazırla" path. This click must create a separate full paper job.
                var beforeBlouse = Directory.GetDirectories(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                length.Text = "700";
                width.Text = "1500";
                sets.Text = "1";
                extra.Clear();
                CheckNoPastal();
                Require(input.Text == Path.GetFullPath(reference) && sizes.SelectedItem as string == "36" &&
                        generate.IsEnabled && generate.Visibility == Visibility.Visible, "Bluzun normal üretim girişi eksik.");
                Generate();
                CheckActions(true);
                var blouseFolder = Directory.GetDirectories(output).Single(path => !beforeBlouse.Contains(path));
                report["blouseFolder"] = blouseFolder;
                report["blouseMobileSha256"] = CheckMobilePdf(blouseFolder);
                report["blouseScreenshot"] = Snapshot(window, directory, "blouse.png");
                Require(preview.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                        resultSize.Items.Count == 1 && resultSize.SelectedItem as string == "36" &&
                        summary.Text.Contains("EUR 36") && summary.Text.Contains("7 şablon") &&
                        summary.Text.Contains("14 parça") && Find<Button>(window, "Quality") is
                            { Visibility: Visibility.Visible, IsEnabled: true },
                    "Bluzun önizlemesi, kesim özeti veya kontrol düğmesi eksik.");
                CheckBlouseMarker(blouseFolder, beforePhoto);
                checks.Add("registered-blouse-generate-two-materials-and-13-checks");
                var blousePages = new List<string>();
                PhotoPageAcceptance.Check(window, blouseFolder,
                    Directory.CreateDirectory(Path.Combine(directory, "blouse-pages")).FullName, blousePages);
                checks.AddRange(blousePages.Select(step => "blouse-" + step));
                report["blousePieceIds"] = OpenReview(blouseFolder, 36, model: "bluz");
                Require(studio.Document.Pieces.Where(p => p.Closed).Sum(p => p.Metadata?.Quantity ?? 0) == 14 &&
                        studio.Document.Pieces.Count(p => !p.Closed && p.Name.EndsWith(" · NET", StringComparison.Ordinal)) == 7,
                    "Pastaldan açılan bluzda 14 kesim veya 7 NET hattı eksik.");
                checks.Add("registered-blouse-marker-opens-in-cad");

                var completed = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                var blouseDocument = studio.Document.Clone();
                void RejectBlouse(string reason)
                {
                    CheckNoPastal();
                    Require(!summary.Text.Contains("14 parça"), "Geçersiz bluz ölçüsünde eski özet kaldı.");
                    if (generate.IsEnabled) Generate();
                    CheckNoPastal();
                    Require(completed.SetEquals(Directory.GetFileSystemEntries(output)) &&
                            TekstilCAD.Core.DocumentSession.ContentEquals(blouseDocument, studio.Document) &&
                            !string.IsNullOrWhiteSpace(status.Text),
                        "Geçersiz bluz ölçüsü çalışma üretti veya açık CAD çalışmasını değiştirdi.");
                    checks.Add($"registered-blouse-reject-{reason}");
                }
                length.Text = "710";
                RejectBlouse("length");
                length.Text = "700";
                sizes.SelectedItem = "38";
                RejectBlouse("size");
                Require(Equals(beforePhoto, ProjectStorage.CaptureVersion(reference)), "Bluz fotoğrafı üretimde değişti.");
            }
            string? dressPhoto = Environment.GetEnvironmentVariable("SARTORIA_TEST_DRESS_PHOTO");
            if (!string.IsNullOrWhiteSpace(dressPhoto))
            {
                var source = Path.GetFullPath(dressPhoto);
                var beforePhoto = ProjectStorage.CaptureVersion(source);
                Require(string.Equals(beforePhoto.Sha256,
                    "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5",
                    StringComparison.OrdinalIgnoreCase), "Kayıtlı tek omuz elbise fotoğrafı gerekli.");
                var beforeDress = Directory.GetDirectories(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                window.ImportPhotoFile(source);
                WaitForPhotoPreview(window);
                sizes.SelectedItem = "36";
                extra.Clear();
                length.Text = "1100";
                width.Text = "1500";
                sets.Text = "1";
                Layout(window, 1200, 800);
                CheckActions(false);
                Require(input.Text == source && phoneImage.Source is BitmapSource &&
                        sizes.SelectedItem as string == "36" && generate.IsEnabled && resultSize.Items.Count == 0 &&
                        beforeDress.SetEquals(Directory.GetDirectories(output)), "Elbise normal girişten yüklenemedi.");
                Generate();
                CheckActions(true);
                var folder = Directory.GetDirectories(output).Single(path => !beforeDress.Contains(path));
                report["dressFolder"] = folder;
                report["dressMobileSha256"] = CheckMobilePdf(folder);
                report["dressScreenshot"] = Snapshot(window, directory, "dress.png");
                Require(preview.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                        resultSize.Items.Count == 1 && resultSize.SelectedItem as string == "36" &&
                        summary.Text.Contains("EUR 36") && summary.Text.Contains("14 şablon") &&
                        summary.Text.Contains("16 parça") && Find<Button>(window, "Quality") is
                            { Visibility: Visibility.Visible, IsEnabled: true },
                    "Elbise önizlemesi, kesim özeti veya kontrol düğmesi eksik.");
                CheckDressMarker(folder, beforePhoto);
                checks.Add("registered-dress-generate-two-materials-and-13-checks");
                var pages = new List<string>();
                PhotoPageAcceptance.Check(window, folder,
                    Directory.CreateDirectory(Path.Combine(directory, "dress-pages")).FullName, pages);
                checks.AddRange(pages.Select(step => "dress-" + step));
                report["dressPieceIds"] = OpenReview(folder, 36, model: "elbise");
                var cuts = studio.Document.Pieces.Where(p => p.Closed).ToArray();
                Require(cuts.Sum(p => p.Metadata?.Quantity ?? 0) == 16 &&
                        cuts.Sum(p => p.Notches?.Count ?? 0) == 90 &&
                        studio.Document.Pieces.Count(p => !p.Closed && p.Name.EndsWith(" · NET", StringComparison.Ordinal)) == 14,
                    "Elbise CAD kopyasında 16 kesim, 90 şablon çıtı veya 14 NET hattı eksik.");
                Require(Equals(beforePhoto, ProjectStorage.CaptureVersion(source)), "Elbise fotoğrafı üretimde değişti.");
                checks.Add("registered-dress-marker-opens-in-cad");
                CheckCachedDressPage(studio, window, directory, checks);
            }
            string? suitPhoto = Environment.GetEnvironmentVariable("SARTORIA_TEST_SUIT_PHOTO");
            if (!string.IsNullOrWhiteSpace(suitPhoto))
            {
                var source = Path.GetFullPath(suitPhoto);
                var beforePhoto = ProjectStorage.CaptureVersion(source);
                Require(string.Equals(beforePhoto.Sha256,
                    "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a",
                    StringComparison.OrdinalIgnoreCase), "Kayıtlı dantel kollu takım fotoğrafı gerekli.");
                var options = Find<FrameworkElement>(window, "SuitOptions");
                var component = Find<ComboBox>(window, "SuitComponent");
                var choice = Find<ComboBox>(window, "PageChoice");
                var quality = Find<Button>(window, "Quality");
                Require(options.Visibility == Visibility.Collapsed, "Takım seçimi başka fotoğrafta görünüyor.");
                var completed = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
                var protectedFiles = new List<ProjectFileVersion>();
                window.ImportPhotoFile(source);
                WaitForPhotoPreview(window);
                sizes.SelectedItem = "36";
                extra.Clear();
                width.Text = "1500";
                sets.Text = "1";
                Layout(window, 1200, 800);
                Require(input.Text == source && phoneImage.Source is BitmapSource &&
                        options.Visibility == Visibility.Visible && component.IsEnabled && component.ActualWidth > 0 &&
                        component.SelectedIndex == -1 && component.Items.Cast<object>()
                            .Select(i => (i is ComboBoxItem item ? item.Content : i)?.ToString())
                            .SequenceEqual(new[] { "Ceket", "Pantolon" }),
                    "Takım fotoğrafı iki bileşenden birini açıkça seçmeyi gerektirmeli.");

                void NoSuitResult()
                {
                    CheckActions(false);
                    Require(resultSize.Items.Count == 0 && choice.Visibility != Visibility.Visible &&
                            quality.Visibility != Visibility.Visible && !Find<Button>(window, "Zoom").IsEnabled &&
                            !summary.Text.Contains("21 parça") && !summary.Text.Contains("5 parça") &&
                            completed.SetEquals(Directory.GetFileSystemEntries(output)),
                        "Takım seçimi değişince eski pastal kaldı veya kendiliğinden yeni iş açıldı.");
                }
                void RejectSuit(string reason)
                {
                    NoSuitResult();
                    var original = studio.Document.Clone();
                    if (generate.IsEnabled) Generate();
                    NoSuitResult();
                    Require(!string.IsNullOrWhiteSpace(status.Text) &&
                            TekstilCAD.Core.DocumentSession.ContentEquals(original, studio.Document),
                        "Geçersiz takım girdisi açık CAD dosyasını değiştirdi veya açıklamasız reddedildi.");
                    checks.Add($"suit-reject-{reason}");
                }
                // A matching length alone must never choose a component, nor can changing
                // the length silently change the selected garment.
                length.Text = "620";
                RejectSuit("missing-component");
                Require(component.SelectedIndex == -1, "Boydan otomatik ceket seçildi.");
                void SuitJob(int index, string model, int mm, int templates, int quantity, int notches)
                {
                    component.SelectedIndex = index;
                    Layout(window, 1200, 800);
                    NoSuitResult();
                    Require(length.Text == mm.ToString() && input.Text == source && sizes.SelectedItem as string == "36",
                        $"{model} seçimine kayıtlı boy bağlanmadı.");
                    length.Text = index == 0 ? "1120" : "620";
                    RejectSuit($"{model}-length");
                    Require(component.SelectedIndex == index, "Boy değişikliği takım seçimini değiştirdi.");
                    length.Text = mm.ToString();
                    Generate();
                    CheckActions(true);
                    var folder = Directory.GetDirectories(output).Single(path => !completed.Contains(path));
                    completed.Add(folder);
                    report[model + "Folder"] = folder;
                    report[model + "MobileSha256"] = CheckMobilePdf(folder);
                    report[model + "Screenshot"] = Snapshot(window, directory, model + ".png");
                    Require(component.SelectedIndex == index && length.Text == mm.ToString() &&
                            preview.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                            resultSize.Items.Count == 1 && resultSize.SelectedItem as string == "36" &&
                            summary.Text.Contains("EUR 36") && summary.Text.Contains($"{templates} şablon") &&
                            summary.Text.Contains($"{quantity} parça") && quality is { Visibility: Visibility.Visible, IsEnabled: true },
                        $"{model} pastal özeti, önizlemesi veya kontrol düğmesi yanlış.");
                    using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
                    var job = marker.RootElement;
                    Require(job.GetProperty("model").GetString() == model && job.GetProperty("component").GetString() == model &&
                            job.GetProperty("lengthMm").GetInt32() == mm && job.GetProperty("widthMm").GetInt32() == 1500 &&
                            job.GetProperty("sets").GetInt32() == 1 && job.GetProperty("size").GetInt32() == 36 &&
                            job.GetProperty("templates").GetInt32() == templates && job.GetProperty("quantity").GetInt32() == quantity &&
                            job.GetProperty("status").GetString() == "paper_review" &&
                            !job.GetProperty("productionApproved").GetBoolean() && !job.GetProperty("deviceSent").GetBoolean() &&
                            !job.GetProperty("physicalFit").GetBoolean() &&
                            string.Equals(job.GetProperty("photoSha256").GetString(), beforePhoto.Sha256, StringComparison.OrdinalIgnoreCase),
                        $"{model} pastalı başka fotoğrafa, bileşene veya ölçüye ait.");
                    CheckRegisteredPaper(folder, job);
                    var pageDirectory = Directory.CreateDirectory(Path.Combine(directory, model + "-pages")).FullName;
                    if (model == "ceket")
                    {
                        var pages = new List<string>();
                        PhotoPageAcceptance.Check(window, folder, pageDirectory, pages);
                        checks.AddRange(pages.Select(step => model + "-" + step));
                        var sheets = job.GetProperty("layouts").EnumerateArray().ToArray();
                        int foldedPage = Array.FindIndex(sheets, sheet => sheet.GetProperty("fold").GetBoolean()) + 1;
                        Require(foldedPage > 0, "Ceket kabulünde kumaş katı olan pafta bekleniyordu.");
                        CheckPlacedCad(studio, window, folder, foldedPage);
                        checks.Add("page-cad-selected-jacket-fold");
                    }
                    else
                    {
                        // The trouser reference has just one fabric, unlike the jacket.
                        var layouts = job.GetProperty("layouts").EnumerateArray().ToArray();
                        Require(layouts.Length > 0 && choice.Items.Count == layouts.Length + 1 && choice.SelectedIndex == 0 &&
                                choice.Visibility == Visibility.Visible && choice.IsEnabled, "Pantolon pafta listesi eksik.");
                        for (int i = 1; i <= layouts.Length; i++)
                        {
                            choice.SelectedIndex = i;
                            Snapshot(window, pageDirectory, $"page-{i:00}.png");
                            Require(choice.SelectedIndex == i && choice.SelectedItem?.ToString()?.Contains("ana kumaş") == true &&
                                    preview.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 },
                                "Pantolon kumaş paftası açılmadı.");
                        }
                        choice.SelectedIndex = 0;
                    }
                    report[model + "PieceIds"] = OpenReview(folder, 36, model: model);
                    var cuts = studio.Document.Pieces.Where(p => p.Closed).ToArray();
                    Require(cuts.Sum(p => p.Metadata?.Quantity ?? 0) == quantity &&
                            cuts.Sum(p => p.Notches?.Count ?? 0) == notches &&
                            studio.Document.Pieces.Count(p => !p.Closed && p.Name.EndsWith(" · NET", StringComparison.Ordinal)) == templates,
                        $"{model} CAD kopyasında adet, çıt veya NET hatları eksik.");
                    string copy = Path.Combine(directory, model + ".tcad");
                    protectedFiles.Add(ProjectStorage.CaptureVersion(Path.Combine(folder, "review.tcad")));
                    protectedFiles.Add(ProjectStorage.CaptureVersion(Path.Combine(folder, "marker.json")));
                    var expected = studio.CaptureSaveAsDestination(copy, true);
                    Require(expected.Sha256 == null, "Takımın farklı kaydet hedefi zaten var.");
                    studio.SaveAsTo(copy, expected, true);
                    Require(TekstilCAD.Core.DocumentSession.ContentEquals(studio.Document, ProjectStorage.Load(copy)) &&
                            !Application.Current.Windows.Cast<Window>().Any(w => w.IsVisible),
                        $"{model} CAD kopyası gizli doğrulamada kaydedilip yeniden okunamadı.");
                    protectedFiles.Add(ProjectStorage.CaptureVersion(copy));
                    report[model + "SavedCad"] = copy;
                    checks.Add($"suit-{model}-generate-13-checks-open-save-cad");
                }
                SuitJob(0, "ceket", 620, 12, 21, 35);
                SuitJob(1, "pantolon", 1120, 3, 5, 18);
                window.ImportPhotoFile(Path.GetFullPath(photo!));
                WaitForPhotoPreview(window);
                Layout(window, 1200, 800);
                NoSuitResult();
                Require(options.Visibility == Visibility.Collapsed && Equals(beforePhoto, ProjectStorage.CaptureVersion(source)) &&
                        protectedFiles.All(version => Equals(version, ProjectStorage.CaptureVersion(version.FullPath))),
                    "Başka fotoğrafa geçerken takım seçimi kaldı veya önceki dosyalardan biri değişti.");
                checks.Add("suit-switch-clears-results-preserves-cad");
                RegisteredPhoneAcceptance.Check(window, directory, output, checks);
                RegisteredPhotoDefaultsAcceptance.Check(window, Path.GetFullPath(photo!), checks);
            }
            CheckEditedCadReturn(studio, window, photo!, directory);
            checks.Add("edited-saved-cad-blocks-original-marker");
            report["ok"] = true;
        }
        catch (Exception error)
        {
            report["error"] = error.ToString();
            if (status != null) report["lastStatus"] = status.Text;
            try
            {
                if (window != null) report["failureScreenshot"] = Snapshot(window, directory, "failure.png");
            }
            catch (Exception capture) { report["captureError"] = capture.Message; }
        }
        finally
        {
            File.WriteAllText(destination, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            window?.Close();
            // Test edits and imported copies are deliberately unsaved. Never prompt on teardown.
            if (studio is { IsWindowClosed: false }) studio.LoadDocument(new TekstilCAD.Core.ProjectDocument());
            studio?.Close();
        }
        return (bool)report["ok"] ? 0 : 1;
    }

    private static void CheckDressMarker(string folder, ProjectFileVersion photo)
    {
        using var file = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        var job = file.RootElement;
        Require(job.GetProperty("model").GetString() == "elbise" && job.GetProperty("size").GetInt32() == 36 &&
                job.GetProperty("lengthMm").GetInt32() == 1100 && job.GetProperty("widthMm").GetInt32() == 1500 &&
                job.GetProperty("sets").GetInt32() == 1 && job.GetProperty("templates").GetInt32() == 14 &&
                job.GetProperty("quantity").GetInt32() == 16 && job.GetProperty("status").GetString() == "paper_review" &&
                !job.GetProperty("productionApproved").GetBoolean() && !job.GetProperty("physicalFit").GetBoolean() &&
                !job.GetProperty("deviceSent").GetBoolean() && !job.GetProperty("physicalFaceVerified").GetBoolean() &&
                string.Equals(job.GetProperty("photoSha256").GetString(), photo.Sha256, StringComparison.OrdinalIgnoreCase),
            "Elbisenin fotoğrafı, onay durumu veya ölçüleri uyuşmuyor.");
        var pages = job.GetProperty("layouts").EnumerateArray().ToArray();
        var copies = pages.SelectMany(page => page.GetProperty("pieces").EnumerateArray()).ToArray();
        Require(pages.Select(p => p.GetProperty("material").GetString()).ToHashSet().SetEquals(["Ana kumaş", "Astar"]) &&
                copies.Length == 16 && copies.Select(p => p.GetProperty("copyId").GetGuid()).Distinct().Count() == 16 &&
                copies.Count(p => p.GetProperty("material").GetString() == "Ana kumaş") == 8 &&
                copies.Count(p => p.GetProperty("material").GetString() == "Astar") == 8 &&
                copies.Sum(p => p.GetProperty("notches").GetInt32()) == 96 &&
                pages.All(page => page.GetProperty("pieces").EnumerateArray().All(piece =>
                    piece.GetProperty("material").GetString() == page.GetProperty("material").GetString())),
            "Elbise pastalında 8 ana kumaş, 8 astar ve 96 kopya çıtı olmalı.");
        CheckRegisteredPaper(folder, job);
    }

    private static void CheckBlouseMarker(string folder, ProjectFileVersion photo)
    {
        using var file = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        var job = file.RootElement;
        Require(job.GetProperty("model").GetString() == "bluz" && job.GetProperty("size").GetInt32() == 36 &&
                job.GetProperty("lengthMm").GetInt32() == 700 && job.GetProperty("widthMm").GetInt32() == 1500 &&
                job.GetProperty("sets").GetInt32() == 1 && job.GetProperty("templates").GetInt32() == 7 &&
                job.GetProperty("quantity").GetInt32() == 14 && job.GetProperty("status").GetString() == "paper_review" &&
                !job.GetProperty("productionApproved").GetBoolean() && !job.GetProperty("physicalFit").GetBoolean() &&
                !job.GetProperty("deviceSent").GetBoolean() && photo.Sha256 != null &&
                string.Equals(job.GetProperty("photoSha256").GetString(), photo.Sha256, StringComparison.OrdinalIgnoreCase),
            "Ana düğmeden oluşturulan pastal bluzun fotoğrafı veya ölçüleriyle uyuşmuyor.");
        var pages = job.GetProperty("layouts").EnumerateArray().ToArray();
        var copies = pages.SelectMany(page => page.GetProperty("pieces").EnumerateArray()).ToArray();
        Require(pages.Select(p => p.GetProperty("material").GetString()).ToHashSet().SetEquals(["Dokuma", "Dantel"]) &&
                copies.Length == 14 && copies.Select(p => p.GetProperty("copyId").GetGuid()).Distinct().Count() == 14 &&
                copies.Count(p => p.GetProperty("material").GetString() == "Dokuma") == 11 &&
                copies.Count(p => p.GetProperty("material").GetString() == "Dantel") == 3 &&
                pages.All(page => page.GetProperty("pieces").EnumerateArray().All(piece =>
                    piece.GetProperty("material").GetString() == page.GetProperty("material").GetString())),
            "Bluz pastalında 11 dokuma ve 3 dantel kopyası ayrı malzemelerde bulunmalı.");
        CheckRegisteredPaper(folder, job);
    }

    private static void CheckRegisteredPaper(string folder, JsonElement job)
    {
        var pdf = File.ReadAllBytes(Path.Combine(folder, "pastal.pdf"));
        Require(pdf.AsSpan().StartsWith("%PDF-"u8) &&
                string.Equals(Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(pdf)),
                    job.GetProperty("pdfSha256").GetString(), StringComparison.OrdinalIgnoreCase),
            "Kayıtlı modelin tam ölçek PDF dosyası kayda uymuyor.");
        var quality = job.GetProperty("quality");
        var rows = quality.GetProperty("checks").EnumerateArray().ToArray();
        string[] names = ["design", "body", "fabric-ease", "closure", "seams-notches", "fold", "allowance",
                          "all-sizes", "inventory", "labels", "export", "plotter", "fit"];
        var states = rows.Select(row => row.GetProperty("status").GetString()).ToArray();
        Require(quality.GetProperty("schema").GetInt32() == 1 && !quality.GetProperty("productionApproved").GetBoolean() &&
                rows.Select(row => row.GetProperty("id").GetString()).SequenceEqual(names) &&
                states.All(s => s is "pass" or "blocked" or "not_run") &&
                states[^1] == "not_run" && states[^2] == "blocked" &&
                new[] { "pass", "blocked", "failed", "not_run" }.All(s =>
                    quality.GetProperty("counts").GetProperty(s).GetInt32() == states.Count(actual => actual == s)),
            "Kayıtlı modelin 13 kontrolü, toplamları veya onay durumu uyuşmuyor.");
    }

    private static void CheckBlouseCopy(MainWindow studio, string folder, ProjectFileVersion photo)
    {
        string FindFile(string name) => Directory.EnumerateFiles(folder, name, SearchOption.AllDirectories).Single();
        var original = FindFile("review.tcad");
        using var manifest = JsonDocument.Parse(File.ReadAllBytes(FindFile("reference.json")));
        var result = manifest.RootElement;
        var job = result.GetProperty("jobs").EnumerateArray().Single();
        Require(result.GetProperty("match").GetString() == "exact_sha256" && photo.Sha256 != null &&
                string.Equals(result.GetProperty("photoSha256").GetString(), photo.Sha256, StringComparison.OrdinalIgnoreCase) &&
                result.GetProperty("deviceSent").ValueKind == JsonValueKind.False &&
                result.GetProperty("physicalFit").ValueKind == JsonValueKind.False &&
                result.GetProperty("productionApproved").ValueKind == JsonValueKind.False &&
                job.GetProperty("model").GetString() == "bluz" && job.GetProperty("size").GetInt32() == 36 &&
                string.Equals(job.GetProperty("reviewSha256").GetString(), ProjectStorage.CaptureVersion(original).Sha256,
                    StringComparison.OrdinalIgnoreCase),
            "Kayıtlı fotoğraf ile açılan bluz kalıbının kimlikleri veya numune durumu uyuşmuyor.");
        using var pattern = JsonDocument.Parse(File.ReadAllBytes(FindFile("kalip.json")));
        using var review = JsonDocument.Parse(File.ReadAllBytes(FindFile("review.json")));
        var sheet = pattern.RootElement;
        var document = studio.Document;
        Require(sheet.GetProperty("kind").GetString() == "bluz" && sheet.GetProperty("size").GetInt32() == 36 &&
                sheet.GetProperty("params").GetProperty("lengthMm").GetDouble() == 700 &&
                sheet.GetProperty("productionApproved").ValueKind == JsonValueKind.False &&
                document.Name.Contains("bluz", StringComparison.OrdinalIgnoreCase) &&
                TekstilCAD.Core.DocumentSession.ContentEquals(document, ProjectStorage.Load(original)),
            "CAD’deki kalıp, kayıtlı EUR 36 bluzun yeni inceleme kopyasıyla uyuşmuyor.");
        const System.Reflection.BindingFlags fields =
            System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
        Require(typeof(MainWindow).GetField("filePath", fields)!.GetValue(studio) == null &&
                typeof(MainWindow).GetField("fileVersion", fields)!.GetValue(studio) == null,
            "Bluzun ilk kaydında dosya adını kullanıcı seçmeli.");

        var cuts = document.Pieces.Where(p => p.Closed).ToArray();
        var nets = document.Pieces.Where(p => !p.Closed && p.Name.EndsWith(" · NET", StringComparison.Ordinal)).ToArray();
        Require(cuts.Length == 7 && nets.Length == 7 && cuts.Sum(p => p.Metadata?.Quantity ?? 0) == 14 &&
                cuts.Sum(p => p.Notches?.Count ?? 0) == 22, "Bluzun kesim, NET, adet veya çıt sayısı değişti.");
        var rows = review.RootElement.GetProperty("pieces").EnumerateArray().ToDictionary(p => p.GetProperty("id").GetString()!);
        var sources = sheet.GetProperty("pieces").EnumerateArray().ToDictionary(p => p.GetProperty("id").GetString()!);
        foreach (string code in new[] { "B01", "B02", "S01", "L01", "L02", "T01", "C01" })
        {
            var row = rows[code];
            var source = sources[code];
            var cut = cuts.Single(p => p.Id == row.GetProperty("tcadId").GetGuid());
            var net = nets.Single(p => p.Id == row.GetProperty("helperIds")[0].GetGuid());
            var offset = row.GetProperty("translationMm");
            TekstilCAD.Core.Point2 Placed(JsonElement xy) =>
                new(xy[0].GetDouble() + offset[0].GetDouble(), xy[1].GetDouble() + offset[1].GetDouble());
            Require(cut.Name.StartsWith(code + " · " + source.GetProperty("name").GetString() + " · ", StringComparison.Ordinal) &&
                    cut.Metadata is { Role: "Kesim", Size: "36" } &&
                    cut.Metadata.Quantity == source.GetProperty("quantity").GetInt32() &&
                    net.Name == code + " · NET" && net.Metadata is { Role: "Yardımcı", Size: "36" } &&
                    cut.Points.SequenceEqual(source.GetProperty("cut").EnumerateArray().SkipLast(1).Select(Placed)) &&
                    net.Points.SequenceEqual(source.GetProperty("net").EnumerateArray().Select(Placed)),
                $"Bluzun {code} etiketi, kesim yolu veya NET hattı kaynakla eşleşmiyor.");
        }
    }

    private static void CheckProjectDirectoryFallback()
    {
        string preferred = Path.Combine(AppPaths.DataDirectory, "klasor-yerinde-dosya");
        string fallback = Path.Combine(AppPaths.DataDirectory, "Projects");
        var previous = AppPaths.InteractiveProjectsDirectory;
        // CreateNew and the read-only share protect the existing file throughout the attempt.
        using var sentinel = new FileStream(preferred, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.Read);
        sentinel.WriteByte(0x51);
        sentinel.Flush();
        try
        {
            AppPaths.InteractiveProjectsDirectory = preferred;
            string actual = AppPaths.PrepareProjectsDirectory();
            Require(string.Equals(actual, fallback, StringComparison.OrdinalIgnoreCase) && Directory.Exists(fallback),
                "Tercih edilen konum dosya olduğunda yerel Projects klasörü hazırlanmadı.");
            sentinel.Position = 0;
            Require(sentinel.Length == 1 && sentinel.ReadByte() == 0x51,
                "Tercih edilen klasörün yerindeki dosya değişti.");
        }
        finally { AppPaths.InteractiveProjectsDirectory = previous; }
    }

    private static string CheckMobilePdf(string folder)
    {
        using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        using var proof = File.OpenRead(Path.Combine(folder, "telefon.pdf"));
        Span<byte> signature = stackalloc byte[5];
        proof.ReadExactly(signature);
        Require(signature.SequenceEqual("%PDF-"u8), "Telefon önizlemesi geçerli bir PDF değil.");
        proof.Position = 0;
        string hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(proof)).ToLowerInvariant();
        Require(string.Equals(hash, marker.RootElement.GetProperty("mobileSha256").GetString(), StringComparison.OrdinalIgnoreCase),
            "Telefon PDF içeriği pastal kaydıyla uyuşmuyor.");
        return hash;
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private static T Find<T>(Window window, string name) where T : FrameworkElement
    {
        return DesktopVerification.Descendants<T>((FrameworkElement)window.Content).SingleOrDefault(item => item.Name == name)
            ?? throw new InvalidOperationException($"Denetim bulunamadı {name}");
    }

    private static void Click(Button button)
    {
        Require(button.IsEnabled && button.Visibility == Visibility.Visible && button.ActualWidth > 0 && button.ActualHeight > 0,
            $"Düğme kullanılamıyor {button.Name}");
        button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent, button));
    }

    private static void WaitFor(Func<bool> ready, string timeout = "Fotoğraftan pastal işlemi zamanında sonuçlanmadı.")
    {
        if (ready()) return;
        var frame = new DispatcherFrame();
        var clock = System.Diagnostics.Stopwatch.StartNew();
        var timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(20) };
        timer.Tick += (_, _) => { if (ready() || clock.Elapsed >= TimeSpan.FromSeconds(120)) frame.Continue = false; };
        timer.Start();
        try { Dispatcher.PushFrame(frame); }
        finally { timer.Stop(); }
        if (!ready()) throw new TimeoutException(timeout);
    }

    private static void Layout(Window window, int width, int height)
    {
        Require(!Application.Current.Windows.Cast<Window>().Any(item => item.IsVisible), "Kabul penceresi görünür oldu.");
        var content = (FrameworkElement)window.Content;
        content.Measure(new Size(width, height));
        content.Arrange(new Rect(0, 0, width, height));
        content.UpdateLayout();
    }

    private static string Snapshot(Window window, string directory, string file, int width = 1200, int height = 800)
    {
        Require(!Application.Current.Windows.Cast<Window>().Any(item => item.IsVisible), "Kabul penceresi görünür oldu.");
        string path = Path.Combine(directory, file);
        DesktopVerification.Render(window, path, width, height);
        return path;
    }
}
