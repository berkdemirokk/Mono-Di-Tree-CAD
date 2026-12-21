using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;
using TekstilCAD.Core.Theme;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow : Window
{
    private readonly MainWindow studio;
    private CancellationTokenSource? pending;
    private CancellationTokenSource? pageWork;
    private PhotoMarkerJob? job;
    private PhotoMarkerJob[] series = [];
    private int revision;
    private bool dark;
    private bool closed;
    private string? registeredIdentity;
    private string? selectedPhotoDigest;
    internal Window? PreviewForVerification { get; private set; }
    internal Window? QualityForVerification { get; private set; }
    internal ModifierKeys? ModifiersForVerification { get; set; }
    private ModifierKeys ActiveModifiers => studio.PhotoMarkerVerification
        ? ModifiersForVerification ?? Keyboard.Modifiers : Keyboard.Modifiers;

    internal PhotoMarkerWindow(MainWindow owner)
    {
        studio = owner;
        InitializeComponent();
        SetPalette(false);
        Width = Math.Min(Width, SystemParameters.WorkArea.Width - 14);
        Height = Math.Min(Height, SystemParameters.WorkArea.Height - 12);
        EurSize.ItemsSource = Enumerable.Range(16, 16).Select(i => (i * 2).ToString(CultureInfo.InvariantCulture)).ToArray();
        EurSize.SelectedItem = "36";
        ResultSize.SelectionChanged += (_, _) => DisplayCurrent();
        PageChoice.SelectionChanged += (_, _) => ShowPage();
        ExtraSizes.TextChanged += (_, _) =>
        {
            SeriesTip.Visibility = ExtraSizes.Text.Length == 0 ? Visibility.Visible : Visibility.Collapsed;
            InvalidateResult();
        };
        EurSize.SelectionChanged += (_, _) => InvalidateResult();
        foreach (var field in new[] { LengthMm, WidthMm, Sets }) field.TextChanged += (_, _) => InvalidateResult();
        SuitComponent.ItemsSource = new[] { "Ceket", "Pantolon" };
        SuitComponent.SelectionChanged += (_, _) =>
        {
            if (registeredIdentity == RegisteredPhotoRequest.SuitPhoto && SuitComponent.SelectedItem is string selected)
                LengthMm.Text = RegisteredPhotoRequest.ExpectedLength(registeredIdentity, selected.ToLowerInvariant())
                    ?.ToString(CultureInfo.InvariantCulture) ?? "";
            InvalidateResult();
        };
        PhotoPath.TextChanged += (_, _) => UpdatePhoto();
        Closed += (_, _) => { closed = true; pending?.Cancel(); pageWork?.Cancel(); profileWork?.Cancel(); ReleaseTemporaryPhoto(); };
        InvalidateResult();
    }

    private void SetPalette(bool night)
    {
        dark = night;
        foreach (var (key, hex) in (night ? ThemePalette.Dark : ThemePalette.Light).Hex)
            Resources["Studio." + key] = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
        Resources["Studio.Accent"] = new SolidColorBrush(night ? Color.FromRgb(154,192,255) : Color.FromRgb(29,76,181));
        Resources["Studio.AccentSoft"] = new SolidColorBrush(night ? Color.FromRgb(33,54,86) : Color.FromRgb(234,241,255));
        Resources["Studio.BorderStrong"] = new SolidColorBrush(night ? Color.FromRgb(83,102,129) : Color.FromRgb(168,183,202));
        ThemeIcon.Text = night ? "\uE706" : "\uE708";
        Theme.ToolTip = night ? "Açık tema" : "Koyu tema";
    }

    private void ChangeTheme(object sender, RoutedEventArgs e) => SetPalette(!dark);

    private void Report(string message, bool error = false)
    {
        Status.Text = message;
        Status.ToolTip = message;
        Status.SetResourceReference(TextBlock.ForegroundProperty, error ? "Studio.Danger" : "Studio.Text");
        StatusIcon.SetResourceReference(TextBlock.ForegroundProperty, error ? "Studio.Danger" : "Studio.Accent");
        StatusIcon.Text = error ? "\uE7BA" : job is null ? "\uE946" : "\uE73E";
    }

    private void SetActions(bool enabled)
    {
        foreach (var b in new[] { OpenPdf, OpenMobile, OpenPlt, OpenDxf, OpenTcad, OpenFolder, Zoom }) b.IsEnabled = enabled;
        ReviewProfileButton.Visibility = enabled ? Visibility.Visible : Visibility.Collapsed;
        ReviewProfileButton.IsEnabled = enabled && profileWork == null;
        OpenPageCad.Visibility = enabled ? Visibility.Visible : Visibility.Collapsed;
        OpenPageCad.IsEnabled = enabled && pageWork == null && PageChoice.SelectedIndex > 0;
        Preview.Cursor = enabled ? Cursors.Hand : Cursors.Arrow;
        Frame.Visibility = Blank.Visibility = enabled ? Visibility.Collapsed : Visibility.Visible;
    }

    private void InvalidateResult()
    {
        revision++;
        ClearProfileReview();
        pageWork?.Cancel();
        job = null;
        series = [];
        ReferenceActions.Children.Clear();
        ReferenceActions.Visibility = Visibility.Collapsed;
        ResultSize.ItemsSource = null;
        PageChoice.ItemsSource = null;
        PageChoice.Visibility = Visibility.Collapsed;
        ResultSize.Visibility = Quality.Visibility = Visibility.Collapsed;
        Preview.Source = null;
        SetActions(false);
        Summary.Text = "Her malzeme ayrı paftada gösterilir.";
        SheetInfo.Text = "PDF ve PLT  ·  1:1";
        SheetInfo.ToolTip = null;
        bool empty = string.IsNullOrWhiteSpace(PhotoPath.Text);
        BlankHeading.Text = empty ? "İlk pastalınızı hazırlayın" : "Ölçüleri kontrol edin";
        BlankHint.Text = empty ? "Etek, pantolon veya arşivdeki bluz, elbise ya da takım fotoğrafını seçin.\nÖlçüleri kontrol edip Pastal hazırla’ya basın."
            : "Bitmiş boy ve kullanılabilir en doğruysa\nPastal hazırla’ya basın.";
        Report(empty ? "Önce ürünün önden çekilmiş bir fotoğrafını seçin." :
            "Seçilen bedenin vücut ölçüleri kullanılır. Bitmiş boyu ayrıca girin.");
    }

    private void SetBusy(bool running)
    {
        OpenReference.IsEnabled = Settings.IsEnabled = Browse.IsEnabled = DropArea.IsEnabled = !running;
        Progress.Visibility = running ? Visibility.Visible : Visibility.Collapsed;
        Progress.IsIndeterminate = running;
        Generate.IsEnabled = !running;
        Generate.Visibility = running ? Visibility.Collapsed : Visibility.Visible;
        CancelJob.Visibility = running ? Visibility.Visible : Visibility.Collapsed;
        if (running)
        {
            BlankHeading.Text = "Kalıp hazırlanıyor";
            BlankHint.Text = "Parçalar ölçülüyor ve kumaş enine yerleştiriliyor.";
            Report("Fotoğraf ve kalıp eşleşmesi denetleniyor…");
        }
    }

    private void CancelWork(object sender, RoutedEventArgs e) => pending?.Cancel();

    private static int JpegOrientation(BitmapFrame frame)
    {
        // Only IFD0 describes the original JPEG. Missing or invalid metadata leaves its pixels as stored.
        try
        {
            if (frame.Metadata is BitmapMetadata metadata &&
                metadata.GetQuery("/app1/ifd/{ushort=274}") is ushort orientation and >= 1 and <= 8)
                return orientation;
        }
        catch (Exception ex) when (ex is IOException or FormatException or NotSupportedException or
            ArgumentException or InvalidOperationException or System.Runtime.InteropServices.COMException)
        {
            return 1;
        }
        return 1;
    }

    private static BitmapSource ReadImage(string file, int longest, string? digest = null, bool photo = false)
    {
        using var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read);
        if (digest != null)
        {
            string current = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(stream));
            if (!string.Equals(current, digest, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Önizleme değişti.");
            stream.Position = 0;
        }
        if (stream.Length > 48 * 1024 * 1024) throw new InvalidDataException("Fotoğraf çok büyük.");
        var decoder = BitmapDecoder.Create(stream, BitmapCreateOptions.DelayCreation, BitmapCacheOption.None);
        var source = decoder.Frames[0];
        if ((long)source.PixelWidth * source.PixelHeight > 60000000) throw new InvalidDataException("Çözünürlük çok yüksek.");
        int orientation = !photo ? 1 : decoder switch
        {
            JpegBitmapDecoder => JpegOrientation(source),
            PngBitmapDecoder => PngOrientation(stream),
            _ => 1
        };
        stream.Position = 0;
        var image = new BitmapImage();
        image.BeginInit();
        image.StreamSource = stream;
        image.CacheOption = BitmapCacheOption.OnLoad;
        if (source.PixelWidth >= source.PixelHeight) image.DecodePixelWidth = Math.Min(longest, source.PixelWidth);
        else image.DecodePixelHeight = Math.Min(longest, source.PixelHeight);
        image.EndInit();
        // Rotate only the bounded preview. In EXIF 5 and 7 the reflection is in the rotated frame.
        BitmapSource preview = orientation switch
        {
            3 => new TransformedBitmap(image, new RotateTransform(180)),
            5 or 6 or 7 => new TransformedBitmap(image, new RotateTransform(90)),
            8 => new TransformedBitmap(image, new RotateTransform(270)),
            _ => image
        };
        preview = orientation switch
        {
            2 or 5 => new TransformedBitmap(preview, new ScaleTransform(-1, 1)),
            4 or 7 => new TransformedBitmap(preview, new ScaleTransform(1, -1)),
            _ => preview
        };
        preview.Freeze();
        return preview;
    }

    private static bool Local(string file) => Path.IsPathFullyQualified(file) &&
        !file.StartsWith(@"\\", StringComparison.Ordinal) && !file.StartsWith("//", StringComparison.Ordinal);

    private void UpdatePhoto()
    {
        InvalidateResult();
        string file = PhotoPath.Text;
        registeredIdentity = null;
        selectedPhotoDigest = null;
        SuitOptions.Visibility = Visibility.Collapsed;
        LengthHint.Text = "Kemer dahil yan boy: etek 560–850, pantolon 980–1190 mm.";
        SuitComponent.SelectedIndex = -1;
        Photo.Source = null;
        DropPrompt.Visibility = Visibility.Visible;
        FileCaption.Text = "Düz zeminde tek ürün, önden çekim";
        FileCaption.ToolTip = null;
        if (file.Length == 0) return;
        if (!Local(file) || !File.Exists(file)) { Report("Bilgisayarda kayıtlı bir fotoğraf seçin.", true); return; }
        FileCaption.Text = Path.GetFileName(file);
        FileCaption.ToolTip = file;
        try
        {
            using var source = File.OpenRead(file);
            Photo.Source = ReadImage(file, 850, photo: true);
            selectedPhotoDigest = Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(source));
            registeredIdentity = RegisteredPhotoRequest.IdentifyPhoto(selectedPhotoDigest);
            if (registeredIdentity != null)
            {
                EurSize.SelectedItem = "36";
                ExtraSizes.Clear();
                if (registeredIdentity == RegisteredPhotoRequest.SuitPhoto)
                {
                    SuitOptions.Visibility = Visibility.Visible;
                    LengthMm.Clear();
                    LengthHint.Text = "EUR 36 takım. Parçayı seçince kayıtlı boy dolar.";
                }
                else
                {
                    var mm = RegisteredPhotoRequest.ExpectedLength(registeredIdentity, null)!.Value;
                    LengthMm.Text = mm.ToString(CultureInfo.InvariantCulture);
                    LengthHint.Text = $"EUR 36 · Kayıtlı bitmiş boy omuzdan {mm} mm.";
                }
            }
            DropPrompt.Visibility = Visibility.Collapsed;
        }
        catch (Exception ex) when (ex is IOException or NotSupportedException or FormatException or
            ArgumentException or InvalidOperationException or UnauthorizedAccessException or InvalidDataException or System.Runtime.InteropServices.COMException)
        {
            selectedPhotoDigest = null;
            Photo.Source = null;
            Report("Önizleme okunamadı. Geçerli bir fotoğraf seçin.", true);
        }
    }

    private void SetPhoto(string value)
    {
        if (pending != null) return;
        if (PhotoPath.Text == value) UpdatePhoto();
        else PhotoPath.Text = value;
    }

    private void ChoosePhoto(object sender, RoutedEventArgs e)
    {
        if (pending != null) return;
        var picker = new OpenFileDialog { Filter = "Ürün fotoğrafı veya iPhone isteği|*.jpg;*.jpeg;*.png;*.bmp;*.webp;*.json|iPhone isteği|*.json", Title = "Fotoğraf veya iPhone isteği seçin" };
        if (picker.ShowDialog(this) == true) ImportPhotoFile(picker.FileName);
    }

    private void OnDragOverPhoto(object sender, DragEventArgs e)
    {
        e.Effects = pending == null && e.Data.GetDataPresent(DataFormats.FileDrop) ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private void OnDropPhoto(object sender, DragEventArgs e)
    {
        e.Handled = true;
        if (pending != null) return;
        if (e.Data.GetData(DataFormats.FileDrop) is string[] { Length: 1 } paths) ImportPhotoFile(paths[0]);
        else { ReleaseTemporaryPhoto(); SetPhoto(""); Report("Tek bir fotoğraf veya iPhone isteği bırakın.", true); }
    }

    private void Shortcuts(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Escape && pending != null) { pending.Cancel(); e.Handled = true; }
        if (ActiveModifiers != ModifierKeys.Control) return;
        if (e.Key == Key.O) { ChoosePhoto(this, e); e.Handled = true; }
        if (e.Key == Key.Enter && job != null) { Expand(this, e); e.Handled = true; }
    }

    private static int Number(TextBox box) =>
        int.TryParse(box.Text, NumberStyles.None, CultureInfo.InvariantCulture, out int n) ? n : -1;

    private async void LoadReference(object sender, RoutedEventArgs e)
    {
        if (pending != null || rechecking) return;
        InvalidateResult();
        string input = PhotoPath.Text;
        if (!Local(input) || !File.Exists(input))
        {
            Report("Özgün bluz, tek omuz elbise veya takım fotoğrafını seçin.", true);
            return;
        }
        if (EurSize.SelectedItem as string != "36" || !string.IsNullOrWhiteSpace(ExtraSizes.Text))
        {
            Report("Kayıtlı tasarımlar yalnız EUR 36 için doğrulandı. Ek beden alanını boş bırakın.", true);
            return;
        }

        int request = revision;
        using var cancellation = pending = new CancellationTokenSource();
        SetBusy(true);
        BlankHeading.Text = "Kayıtlı kalıp aranıyor";
        BlankHint.Text = "Özgün fotoğraf ve modelin kendi ölçüleri denetleniyor.";
        try
        {
            using var inputLock = LockPhotoInput(input);
            var copies = await PhotoMarkerJob.ReferenceAsync(input, cancellation.Token);
            if (closed || request != revision) return;
            cancellation.Token.ThrowIfCancellationRequested();
            Summary.Text = "Kayıtlı kalıp   ·   EUR 36   ·   Düzenlenebilir kopya";
            BlankHeading.Text = copies.Length == 1 ? copies[0].Label : "Ceket ve pantolon";
            BlankHint.Text = string.Join("\n", copies.Select(c =>
                $"{c.Label}   ·   {c.LengthMm} mm   ·   {c.Templates} şablon   ·   {c.Quantity} kesim"));
            SheetInfo.Text = "Modelin kayıtlı boyu kullanıldı.";
            foreach (var item in copies)
            {
                var open = new Button
                {
                    Style = (Style)FindResource("Soft"), Content = item.Label + " aç",
                    Margin = new Thickness(4), MinHeight = 40
                };
                open.Click += async (_, _) => await OpenReferenceCopy(item);
                ReferenceActions.Children.Add(open);
            }
            ReferenceActions.Visibility = Visibility.Visible;
            Report("Kayıtlı kalıp hazır. CAD’de açılan kopyayı ayrı bir adla kaydedin.");
            if (copies.Length == 1) await OpenReferenceCopy(copies[0]);
        }
        catch (Exception ex)
        {
            if (closed || request != revision) return;
            InvalidateResult();
            BlankHeading.Text = "Kayıtlı kalıp açılamadı";
            BlankHint.Text = "Doğru model için yalnız özgün EUR 36 fotoğrafı kullanılır.";
            Report(ex switch
            {
                OperationCanceledException when cancellation.IsCancellationRequested => "İşlem iptal edildi.",
                OperationCanceledException => "Kalıp motorunun süre sınırı aşıldı.",
                InvalidDataException or IOException => ex.Message,
                _ => "Kayıtlı kalıp doğrulanamadı. Dosyaları ve yerel kurulumu kontrol edin."
            }, true);
        }
        finally
        {
            pending = null;
            if (!closed) SetBusy(false); else ReleaseTemporaryPhoto();
        }
    }

    private async Task OpenReferenceCopy(PhotoMarkerJob.ReferenceWork copy)
    {
        if (closed || !ReferenceActions.IsEnabled) return;
        ReferenceActions.IsEnabled = false;
        try
        {
            using var inputLock = LockPhotoInput(PhotoPath.Text);
            if (!studio.PhotoMarkerVerification) Hide();
            bool opened = await studio.OpenMarkerCopyAsync(copy.Files["tcad"], copy.ReviewSha256);
            if (!opened && !studio.PhotoMarkerVerification && !closed && !studio.WindowIsClosingForMarker)
                Show();
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException)
        {
            InvalidateResult();
            if (!studio.PhotoMarkerVerification && !IsVisible && !closed && !studio.WindowIsClosingForMarker) Show();
            Report(ex.Message, true);
        }
        finally { ReferenceActions.IsEnabled = true; }
    }

    private async void GenerateNow(object sender, RoutedEventArgs e)
    {
        if (pending != null) return;
        InvalidateResult();
        string input = PhotoPath.Text;
        int length = Number(LengthMm), width = Number(WidthMm), sets = Number(Sets);
        if (!Local(input) || !File.Exists(input)) { Report("Etek, pantolon veya arşivdeki bluz, elbise ya da takım fotoğrafını seçin.", true); return; }
        if (registeredIdentity == RegisteredPhotoRequest.SuitPhoto && SuitComponent.SelectedIndex < 0)
        {
            Report("Pastal için ceket veya pantolon seçin.", true); SuitComponent.Focus(); return;
        }
        if (length is not (>= 560 and <= 850 or >= 980 and <= 1190))
        {
            Report("Etekte 560–850, pantolonda 980–1190 mm yan boy girin. Kayıtlı EUR 36 için omuzdan boy bluzda 700, elbisede 1100 mm.", true);
            LengthMm.Focus();
            return;
        }
        if (width is < 300 or > 3200) { Report("Kullanılabilir en 300–3200 mm olmalı.", true); WidthMm.Focus(); return; }
        if (sets is < 1 or > 10) { Report("Takım sayısı 1 ile 10 arasında olmalı.", true); Sets.Focus(); return; }
        if (!int.TryParse(EurSize.SelectedItem as string, out int size)) { Report("EUR bedeni seçin.", true); return; }
        List<int> sizes = [size];
        if (!string.IsNullOrWhiteSpace(ExtraSizes.Text))
        {
            foreach (var value in ExtraSizes.Text.Split(',', StringSplitOptions.TrimEntries))
            {
                if (value.Length != 2 || !int.TryParse(value, out int n) || n is < 32 or > 62 || n % 2 != 0 || sizes.Contains(n))
                {
                    Report("Ek bedenler farklı ve çift olmalı. 32–62 arası bedenleri virgülle ayırın.", true);
                    ExtraSizes.Focus();
                    return;
                }
                sizes.Add(n);
            }
        }
        string? component = null;
        if (SuitOptions.Visibility == Visibility.Visible)
        {
            component = SuitComponent.SelectedIndex switch { 0 => "ceket", 1 => "pantolon", _ => null };
            int? expected = RegisteredPhotoRequest.ExpectedLength(RegisteredPhotoRequest.SuitPhoto, component);
            if (sizes.Count != 1 || size != 36 || length != expected)
            {
                Report($"Kayıtlı {component} için EUR 36 ve {expected} mm bitmiş boy girin.", true);
                return;
            }
        }
        int request = revision;
        using var cancellation = pending = new CancellationTokenSource();
        SetBusy(true);
        try
        {
            using var inputLock = LockPhotoInput(input);
            string? expectedDigest = selectedPhotoDigest;
            var results = await PhotoMarkerJob.RunSeriesAsync(input, sizes.ToArray(), length, width, sets, cancellation.Token, component);
            if (results.Any(r => !string.Equals(r.InputDigest, expectedDigest, StringComparison.OrdinalIgnoreCase)))
                throw new InvalidDataException("Pastal fotoğrafı önizlemeyle eşleşmedi. Dosyayı yeniden seçin.");
            if (closed || request != revision) return;
            cancellation.Token.ThrowIfCancellationRequested();
            series = results;
            ResultSize.ItemsSource = series.Select(item => item.Size.ToString(CultureInfo.InvariantCulture)).ToArray();
            ResultSize.Visibility = series.Length > 1 ? Visibility.Visible : Visibility.Collapsed;
            ResultSize.SelectedIndex = 0;
        }
        catch (Exception ex)
        {
            if (closed || request != revision) return;
            InvalidateResult();
            if (ex is OperationCanceledException) { Report("İşlem iptal edildi."); return; }
            BlankHeading.Text = "Pastal oluşturulamadı";
            BlankHint.Text = "Fotoğrafı ve ölçüleri kontrol edip yeniden deneyin.";
            Report(ex is IOException or TimeoutException or InvalidDataException ? ex.Message :
                "Çıktı doğrulanamadı. Fotoğrafı ve kurulumu kontrol edin.", true);
        }
        finally
        {
            pending = null;
            if (!closed) SetBusy(false); else ReleaseTemporaryPhoto();
        }
    }

    private void DisplayCurrent()
    {
        if (ResultSize.SelectedIndex < 0 || ResultSize.SelectedIndex >= series.Length) return;
        var result = series[ResultSize.SelectedIndex];
        ClearProfileReview();
        job = result;
        PageChoice.SelectedIndex = -1;
        PageChoice.ItemsSource = result.Materials.Select((m, i) => $"{i+1:00}   {m}")
            .Prepend("Tüm paftalar").ToArray();
        PageChoice.Visibility = Visibility.Visible;
        PageChoice.SelectedIndex = 0;
    }

    private void ShowPage()
    {
        pageWork?.Cancel();
        int index = PageChoice.SelectedIndex;
        if (index < 0 || job is not { } result || index > result.Materials.Length) return;
        try
        {
            var file = index == 0 ? "pastal.png" : PhotoMarkerJob.PageImage(index);
            Preview.Source = ReadImage(Path.Combine(result.Folder, file), 2200, result.Digests[file]);
            SetActions(true);
            Quality.Visibility = Visibility.Visible;
            Summary.Text = $"EUR {result.Size}   ·   {result.Templates} şablon   ·   {result.Quantity} parça   ·   {Number(Sets)} takım";
            SheetInfo.Text = index == 0
                ? $"{result.Materials.Length} pafta   ·   {Number(WidthMm)} mm en   ·   1:1"
                : $"{Number(WidthMm)} × {result.LengthsMm[index-1]} mm";
            SheetInfo.ToolTip = $"{PageChoice.SelectedItem}   ·   {SheetInfo.Text}   ·   Önizleme ölçeksizdir.";
            string prefix = series.Length > 1 ? $"{series.Length} beden hazır." : "Pastal hazır.";
            Report(prefix + (result.CircleAngleDegrees is int angle ?
                $" Kloş etek için fotoğraftan önerilen açı {angle}°. Ön eteği kumaş katına yerleştirin." :
                result.Model == "elbise" ?
                " Ana kumaş ve astar ayrı paftalarda. Tek kat yerleşim yönünü kesmeden önce kontrol edin." :
                result.Model == "bluz" ?
                " Dokuma ve dantel ayrı paftalarda. Bağları verev iplik okuna göre kesin. Yazıcıya gönderilmedi." :
                result.Model == "ceket" ?
                " Ana kumaş, dantel ve tela ayrı paftalarda. Kat işaretlerini kontrol edin." :
                result.Model is "olcupantolon" or "pantolon" ?
                " Fermuar için giyenin solunu kumaş yüzünde kontrol edin. Yazıcıya gönderilmedi." :
                " Kumaş katını ve iplik yönünü numunede kontrol edin. Yazıcıya gönderilmedi."));
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or FormatException or
            UnauthorizedAccessException or NotSupportedException or InvalidOperationException or
                                   System.Runtime.InteropServices.COMException or ArgumentException)
        {
            InvalidateResult();
            Report("Pafta önizlemesi okunamadı. Dosyaları kontrol edip yeniden deneyin.", true);
        }
    }

    private void EnlargeImage(object sender, MouseButtonEventArgs e) => Expand(sender, e);

    private void Expand(object sender, RoutedEventArgs e)
    {
        if (Preview.Source is not BitmapSource source) return;
        var image = new Image { Source = source, Width = source.PixelWidth, Height = source.PixelHeight };
        var canvas = new ScrollViewer { Content = image, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto };
        var popup = new Window { Title = $"{PageChoice.SelectedItem}   ·   {Summary.Text}    ·    Ctrl + fare tekerleği ile büyüt    ·    Esc ile kapat",
            Background = Background, Content = canvas, WindowState = WindowState.Maximized };
        popup.PreviewMouseWheel += (_, args) =>
        {
            if (!ActiveModifiers.HasFlag(ModifierKeys.Control)) return;
            double w = Math.Clamp(image.Width * (args.Delta > 0 ? 1.20 : 1 / 1.20), 450, source.PixelWidth * 4);
            image.Height *= w / image.Width;
            image.Width = w;
            args.Handled = true;
        };
        popup.PreviewKeyDown += (_, args) => { if (args.Key == Key.Escape) popup.Close(); };
        if (studio.PhotoMarkerVerification)
        {
            PreviewForVerification = popup;
            popup.Closed += (_, _) => PreviewForVerification = null;
            return;
        }
        popup.Owner = this;
        popup.ShowDialog();
    }

    private bool rechecking;

    private async Task<bool> CurrentIsValidAsync()
    {
        if (job == null || rechecking || pageWork != null || closed) return false;
        var selected = job;
        int request = revision;
        rechecking = true;
        try
        {
            await selected.RecheckAsync();
            return !closed && request == revision && job == selected;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidDataException)
        {
            if (!closed && request == revision && job == selected)
            {
                InvalidateResult();
                Report("Fotoğraf veya iş dosyası değişti. Pastalı yeniden hazırlayın.", true);
            }
            return false;
        }
        finally { rechecking = false; RetryCleanup(); }
    }

    private async Task OpenEditableCopyAsync(string path, string digest)
    {
        bool opened = false;
        if (!studio.PhotoMarkerVerification) Hide();
        try { opened = await studio.OpenMarkerCopyAsync(path, digest); }
        finally
        {
            if (!opened && !studio.PhotoMarkerVerification && !closed && !studio.WindowIsClosingForMarker)
                Show();
        }
    }

    private async void OpenSelectedPageCad(object sender, RoutedEventArgs e)
    {
        int page = PageChoice.SelectedIndex;
        if (closed || rechecking || pageWork != null || page <= 0 || job is not { } selected) return;
        int request = revision;
        using var cancellation = pageWork = new CancellationTokenSource(TimeSpan.FromMinutes(5));
        bool IsCurrent() => !closed && job == selected && revision == request && PageChoice.SelectedIndex == page;
        OpenPageCad.IsEnabled = false;
        try
        {
            await selected.RecheckAsync();
            cancellation.Token.ThrowIfCancellationRequested();
            var drawing = await selected.ReadPageDrawingAsync(page, cancellation.Token);
            await selected.RecheckAsync();
            cancellation.Token.ThrowIfCancellationRequested();
            if (IsCurrent()) await OpenEditableCopyAsync(drawing.Tcad, drawing.Sha256);
        }
        catch (OperationCanceledException)
        {
            if (IsCurrent()) Report("Pafta açılamadı. Aynı paftayı yeniden seçip deneyin.", true);
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or
            InvalidOperationException or System.Text.Json.JsonException or System.ComponentModel.Win32Exception)
        {
            if (IsCurrent()) Report("Pafta CAD’de açılamadı. " + ex.Message, true);
        }
        finally
        {
            pageWork = null;
            if (!closed) OpenPageCad.IsEnabled = job != null && PageChoice.SelectedIndex > 0;
            RetryCleanup();
        }
    }

    private async void OpenOutput(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: string key } || !await CurrentIsValidAsync() || job == null) return;
        string file = key == "folder" ? job.Folder : job.Files[key];
        try
        {
            if (!(key == "folder" ? Directory.Exists(file) : File.Exists(file)))
                throw new FileNotFoundException();
            switch (key)
            {
                case "tcad":
                    await OpenEditableCopyAsync(file, job.ReviewDigest);
                    break;
                case "plt":
                    ShowPlotPages(job);
                    break;
                case "dxf":
                    // Do not trigger a CAD or print association when browsing plot data.
                    using (Process.Start(new ProcessStartInfo("explorer.exe") { Arguments = "/select,\"" + file + "\"" })) { }
                    break;
                case "mobile":
                case "pdf":
                case "folder":
                    using (Process.Start(new ProcessStartInfo(file) { UseShellExecute = true, Verb = "open" })) { }
                    break;
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            if (!closed) Report("Sonuç açılamadı. İş klasörünü ve dosyaları kontrol edin.", true);
        }
    }

    private async void OpenQuality(object sender, RoutedEventArgs e)
    {
        if (!await CurrentIsValidAsync() || job == null) return;
        try
        {
            using var report = System.Text.Json.JsonDocument.Parse(File.ReadAllBytes(Path.Combine(job.Folder, "marker.json")));
            var root = report.RootElement;
            if (root.GetProperty("size").GetInt32() != job.Size || root.GetProperty("productionApproved").GetBoolean())
                throw new InvalidDataException();
            var items = root.GetProperty("quality").GetProperty("checks");
            var stack = new StackPanel { Margin = new Thickness(22) };
            stack.Children.Add(new TextBlock { Text = $"Numune kontrolleri   ·   EUR {job.Size}", FontSize = 22, FontWeight = FontWeights.SemiBold });
            stack.Children.Add(new TextBlock { Text = "Sonuçlar bu paftaya aittir. Kumaş provası ve cihaz kabulü ayrıca yapılır.",
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 7, 0, 14) });
            foreach (var item in items.EnumerateArray())
            {
                var (text, token) = item.GetProperty("status").GetString() switch
                {
                    "pass" => ("Geçti", "Success"),
                    "blocked" => ("Kanıt eksik", "Warning"),
                    "failed" => ("Hata", "Danger"),
                    _ => ("Yapılmadı", "Muted")
                };
                var row = new DockPanel { Margin = new Thickness(0, 11, 0, 4) };
                var label = new TextBlock { Text = text, FontWeight = FontWeights.SemiBold, Foreground = (Brush)Resources["Studio." + token] };
                DockPanel.SetDock(label, Dock.Right);
                row.Children.Add(label);
                row.Children.Add(new TextBlock { Text = item.GetProperty("name").GetString(), FontWeight = FontWeights.SemiBold });
                stack.Children.Add(row);
                stack.Children.Add(new TextBlock { Text = item.GetProperty("message").GetString(), TextWrapping = TextWrapping.Wrap,
                    Foreground = (Brush)Resources["Studio.Muted"], Margin = new Thickness(0, 0, 0, 6) });
                stack.Children.Add(new Border { Height = 1, Background = (Brush)Resources["Studio.Border"] });
            }
            var popup = new Window { Title = "Kalıp Atölyesi   ·   Denetim", Background = Background, Foreground = Foreground,
                FontSize = 14, Content = new ScrollViewer { Content = stack, VerticalScrollBarVisibility = ScrollBarVisibility.Auto },
                Width = 630, Height = Math.Min(730, Height), WindowStartupLocation = WindowStartupLocation.CenterOwner };
            popup.Resources.MergedDictionaries.Add(Resources);
            popup.PreviewKeyDown += (_, args) => { if (args.Key == Key.Escape) popup.Close(); };
            if (studio.PhotoMarkerVerification)
            {
                QualityForVerification = popup;
                popup.Closed += (_, _) => QualityForVerification = null;
                return;
            }
            popup.Owner = this;
            popup.ShowDialog();
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or
            System.Text.Json.JsonException or KeyNotFoundException or InvalidOperationException or FormatException)
        {
            Report("Bu işin denetim raporu okunamadı.", true);
        }
    }

    private void ShowPlotPages(PhotoMarkerJob result)
    {
        var panel = new DockPanel { Margin = new Thickness(18) };
        var select = new ComboBox { Margin = new Thickness(0, 0, 0, 12) };
        var contents = new TextBox { IsReadOnly = true, FontFamily = new FontFamily("Consolas"), FontSize = 14,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto };
        DockPanel.SetDock(select, Dock.Top);
        panel.Children.Add(select);
        panel.Children.Add(contents);
        var popup = new Window { Owner = this, Title = "PLT incele   ·   Salt okunur   ·   Plottera gönderilmez",
            Background = Background, Content = panel, Width = 790, Height = 530, WindowStartupLocation = WindowStartupLocation.CenterOwner };
        select.ItemsSource = result.PlotFiles.Select((path, i) => $"{Path.GetFileName(path)}     ·     Rulo boyu {result.LengthsMm[i]} mm").ToArray();
        select.SelectionChanged += (_, _) =>
        {
            if (select.SelectedIndex < 0) return;
            try
            {
                using var reader = File.OpenText(result.PlotFiles[select.SelectedIndex]);
                char[] buffer = new char[64000];
                int count = reader.ReadBlock(buffer, 0, buffer.Length);
                contents.Text = new string(buffer, 0, count).Replace(";", ";\r\n") +
                    (reader.EndOfStream ? "" : "\r\n… Önizleme ilk 64.000 karakteri gösteriyor.");
                contents.ScrollToHome();
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                contents.Text = "Bu paftanın PLT dosyası açılamadı.";
            }
        };
        select.SelectedIndex = 0;
        popup.ShowDialog();
    }
}
