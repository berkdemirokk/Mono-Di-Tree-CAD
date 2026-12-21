using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Media.Imaging;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    private CancellationTokenSource? photoWork;
    private bool updatingPhotoPath;
    internal Task PhotoPreviewTask { get; private set; } = Task.CompletedTask;

    internal void ImportPhotoFile(string path)
    {
        if (closed || pending != null) return;
        var previous = photoWork;
        photoWork = null;
        previous?.Cancel();
        ReleaseTemporaryPhoto();
        PhotoPreviewTask = SelectPhotoAsync(path);
    }

    private void SetPhotoPath(string value)
    {
        if (PhotoPath.Text == value) return;
        updatingPhotoPath = true;
        try { PhotoPath.Text = value; }
        finally { updatingPhotoPath = false; }
    }

    private void ClearPhoto(string file)
    {
        SetPhotoPath(file);
        registeredIdentity = selectedPhotoDigest = null;
        SuitOptions.Visibility = Visibility.Collapsed;
        LengthHint.Text = "Kemer dahil yan boy: etek 560–850, pantolon 980–1190 mm.";
        SuitComponent.SelectedIndex = -1;
        Photo.Source = null;
        DropPrompt.Visibility = Visibility.Visible;
        FileCaption.Text = file.Length == 0 ? "Düz zeminde tek ürün, önden çekim" : Path.GetFileName(file);
        FileCaption.ToolTip = file.Length == 0 ? null : file;
        InvalidateResult();
    }

    private async Task SelectPhotoAsync(string path)
    {
        const string invalidRequest = "iPhone isteği geçersiz. Fotoğraf ve ölçüleri içeren güncel istek dosyasını seçin.";
        bool fromPhone = path.EndsWith(".json", StringComparison.OrdinalIgnoreCase);
        ClearPhoto(fromPhone ? "" : path);
        if (path.Length == 0) { RefreshActivity(); return; }
        using var work = photoWork = new CancellationTokenSource();
        bool Current() => !closed && photoWork == work;
        RefreshActivity();
        BlankHeading.Text = "Fotoğraf okunuyor";
        BlankHint.Text = "Yön ve görüntü boyutu kontrol ediliyor.";
        Report("Fotoğraf önizlemesi hazırlanıyor…");
        try
        {
            if (!Local(path)) throw new InvalidDataException("Bilgisayarda kayıtlı bir fotoğraf seçin.");
            PhoneInput? request = null;
            string file = path;
            if (fromPhone)
            {
                try { request = await Task.Run(() => ReadPhoneRequest(path), work.Token); }
                catch (Exception ex) when (ex is InvalidDataException or System.Text.Json.JsonException or
                    InvalidOperationException or FormatException or ArgumentException or KeyNotFoundException or
                    NotSupportedException or System.Runtime.InteropServices.COMException)
                {
                    throw new InvalidDataException(invalidRequest, ex);
                }
                if (!Current()) return;
                work.Token.ThrowIfCancellationRequested();
                file = await PreparePhonePhotoAsync(request, work.Token);
                if (!Current()) return;
                work.Token.ThrowIfCancellationRequested();
            }

            var (digest, png) = await Task.Run(() => PhotoMarkerJob.PreviewPhotoAsync(file, work.Token), work.Token);
            if (!Current()) return;
            work.Token.ThrowIfCancellationRequested();
            if (request != null && !string.Equals(digest, request.Digest, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(invalidRequest);

            // Only the bounded, normalized PNG is decoded here. Jobs keep using the locked original.
            using var stream = new MemoryStream(png, writable: false);
            var decoder = new PngBitmapDecoder(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            if (decoder.Frames.Count != 1) throw new InvalidDataException("Fotoğraf önizlemesi geçersiz.");
            var image = decoder.Frames[0];
            image.Freeze();
            SetPhotoPath(file);
            Photo.Source = image;
            DropPrompt.Visibility = Visibility.Collapsed;
            selectedPhotoDigest = digest;
            registeredIdentity = RegisteredPhotoRequest.IdentifyPhoto(digest);
            InvalidateResult();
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
            if (request != null)
            {
                SuitComponent.SelectedIndex = request.Component switch { "ceket" => 0, "pantolon" => 1, _ => -1 };
                ApplyPhoneFields(path, request.Sizes, request.Length, request.Width, request.Sets);
            }
        }
        catch (Exception ex)
        {
            if (!Current()) return;
            ReleaseTemporaryPhoto();
            ClearPhoto(fromPhone || work.IsCancellationRequested ? "" : path);
            if (work.IsCancellationRequested) Report("Fotoğraf okuma iptal edildi.");
            else Report(ex is InvalidDataException or IOException or TimeoutException ? ex.Message :
                "Önizleme okunamadı. Geçerli bir fotoğraf seçin.", true);
        }
        finally
        {
            if (photoWork == work)
            {
                photoWork = null;
                if (!closed) RefreshActivity();
            }
            // A superseded read may have been holding a previous request's file open.
            RetryCleanup();
        }
    }
}
