using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows.Media.Imaging;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    private string? temporaryPhoto;
    private string? requestPhotoDigest;
    private string? registeredPhoto;
    private readonly HashSet<string> pendingCleanup = new(StringComparer.OrdinalIgnoreCase);

    // The request carries JPEG bytes and measurements, never a destination or command.
    internal void ImportPhotoFile(string path)
    {
        if (pending != null) return;
        ReleaseTemporaryPhoto();
        if (!path.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
        {
            SetPhoto(path);
            return;
        }
        SetPhoto("");
        try
        {
            if (!Local(path)) throw new InvalidDataException();
            using var stream = File.OpenRead(path);
            if (stream.Length is < 1 or > 16777216) throw new InvalidDataException();
            using var file = JsonDocument.Parse(stream, new JsonDocumentOptions { MaxDepth = 4 });
            var root = file.RootElement;
            if (root.TryGetProperty("kind", out var kind) && kind.ValueKind == JsonValueKind.String &&
                kind.GetString() == "registered_photo_request")
            {
                var request = RegisteredPhotoRequest.Parse(root);
                string? workspace = Environment.GetEnvironmentVariable("SARTORIA_WORKSPACE");
                if (string.IsNullOrWhiteSpace(workspace))
                {
                    string? tools = Environment.GetEnvironmentVariable("SARTORIA_TOOL_ROOT");
                    if (string.IsNullOrWhiteSpace(tools)) tools = Path.Combine(AppContext.BaseDirectory, "Sartoria");
                    workspace = File.ReadAllText(Path.Combine(tools, "runtime", "workspace.txt")).Trim();
                }
                string original = request.ResolvePhoto(workspace);
                SetPhoto(original);
                if (Photo.Source is null) throw new InvalidDataException();
                registeredPhoto = original;
                requestPhotoDigest = request.SourceSha256;
                SuitComponent.SelectedIndex = request.Component switch { "ceket" => 0, "pantolon" => 1, _ => -1 };
                ApplyPhoneFields(path, [request.Size], request.LengthMm, request.WidthMm, request.Sets);
                return;
            }
            RequireFields(root, "schema","kind","sizes","lengthMm","widthMm","sets","photo");
            if (root.GetProperty("schema").GetInt32() != 1 || root.GetProperty("kind").GetString() != "photo_request")
                throw new InvalidDataException();
            var sizes = root.GetProperty("sizes");
            if (sizes.GetArrayLength() is < 1 or > 16) throw new InvalidDataException();
            int[] requested = sizes.EnumerateArray().Select(s => s.GetInt32()).ToArray();
            int length = root.GetProperty("lengthMm").GetInt32();
            int width = root.GetProperty("widthMm").GetInt32();
            int sets = root.GetProperty("sets").GetInt32();
            if (requested.Distinct().Count() != requested.Length ||
                requested.Any(s => s is < 32 or > 62 || s % 2 != 0) ||
                length is not (>= 560 and <= 850 or >= 980 and <= 1190) ||
                width is < 300 or > 3200 || sets is < 1 or > 10)
                throw new InvalidDataException();

            var photo = root.GetProperty("photo");
            RequireFields(photo,"mediaType","sha256","base64");
            if (photo.GetProperty("mediaType").GetString() != "image/jpeg")
                throw new InvalidDataException();
            byte[] jpeg = photo.GetProperty("base64").GetBytesFromBase64();
            var sha = photo.GetProperty("sha256").GetString();
            if (jpeg.Length is < 4 or > 8388608 || jpeg[0] != 255 || jpeg[1] != 216 ||
                jpeg[^2] != 255 || jpeg[^1] != 217 ||
                !string.Equals(Convert.ToHexString(SHA256.HashData(jpeg)), sha, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException();
            using var imageStream = new MemoryStream(jpeg,false);
            var decoder = new JpegBitmapDecoder(imageStream, BitmapCreateOptions.DelayCreation, BitmapCacheOption.OnDemand);
            if (decoder.Frames.Count != 1 || decoder.Frames[0].PixelWidth is < 64 or > 3072 ||
                decoder.Frames[0].PixelHeight is < 64 or > 3072) throw new InvalidDataException();

            var directory = Path.Combine(AppPaths.DataDirectory, "PhoneInput");
            var temporary = Path.Combine(directory, Guid.NewGuid().ToString("N") + ".jpg");
            ProjectStorage.EnsureWritableDestination(temporary);
            Directory.CreateDirectory(directory);
            using (var image = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                temporaryPhoto = temporary;
                requestPhotoDigest = sha;
                image.Write(jpeg);
            }
            SetPhoto(temporary);
            if (Photo.Source is null) throw new InvalidDataException();
            ApplyPhoneFields(path, requested, length, width, sets);
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or
            NotSupportedException or FormatException or JsonException or InvalidOperationException or
            ArgumentException or KeyNotFoundException or System.Runtime.InteropServices.COMException)
        {
            ReleaseTemporaryPhoto();
            SetPhoto("");
            Report("iPhone isteği geçersiz. Fotoğraf ve ölçüleri içeren güncel istek dosyasını seçin.", true);
        }
    }

    private void ApplyPhoneFields(string path, int[] requested, int length, int width, int sets)
    {
        static string Format(int n) => n.ToString(CultureInfo.InvariantCulture);
        EurSize.SelectedItem = Format(requested[0]);
        ExtraSizes.Text = string.Join(",", requested.Skip(1).Select(Format));
        LengthMm.Text = Format(length);
        WidthMm.Text = Format(width);
        Sets.Text = Format(sets);
        FileCaption.Text = "iPhone  ·  " + Path.GetFileName(path);
        FileCaption.ToolTip = path;
        Report("iPhone isteği açıldı. Bedenleri ve ölçüleri kontrol edip Pastal hazırla’ya basın.");
    }

    private static void RequireFields(JsonElement node, params string[] names)
    {
        var wanted = new HashSet<string>(names, StringComparer.Ordinal);
        foreach (var prop in node.EnumerateObject())
            if (!wanted.Remove(prop.Name)) throw new InvalidDataException();
        if (wanted.Count != 0) throw new InvalidDataException();
    }

    // Keep the selected bytes read-locked throughout the background job.
    private FileStream LockPhotoInput(string input)
    {
        const string changed = "Fotoğraf önizlemeden sonra değişti. Dosyayı yeniden seçin.";
        string? boundPhoto = temporaryPhoto ?? registeredPhoto;
        if (selectedPhotoDigest == null) throw new InvalidDataException(changed);
        if (boundPhoto != null && (!string.Equals(input, boundPhoto, StringComparison.OrdinalIgnoreCase) ||
            !string.Equals(requestPhotoDigest, selectedPhotoDigest, StringComparison.OrdinalIgnoreCase)))
            throw new InvalidDataException("İstek fotoğrafı değişti. iPhone isteğini yeniden açın.");

        var file = File.Open(input, FileMode.Open, FileAccess.Read, FileShare.Read);
        try
        {
            long maximum = temporaryPhoto == null ? 48L * 1024 * 1024 : 8L * 1024 * 1024;
            if (file.Length > maximum || !string.Equals(Convert.ToHexString(SHA256.HashData(file)),
                    selectedPhotoDigest, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(changed);
            return file;
        }
        catch { file.Dispose(); throw; }
    }

    private void ReleaseTemporaryPhoto()
    {
        if (temporaryPhoto is { } owned) pendingCleanup.Add(owned);
        temporaryPhoto = registeredPhoto = requestPhotoDigest = null;
        RetryCleanup();
    }

    private void RetryCleanup()
    {
        foreach (var path in pendingCleanup.ToArray())
        {
            try
            {
                ProjectStorage.EnsureWritableDestination(path);
                File.Delete(path);
                pendingCleanup.Remove(path);
            }
            catch (Exception ex) when (ex is IOException or InvalidOperationException or UnauthorizedAccessException)
            {
                // Only retry app-created files on release, new input and completion of outstanding reads.
            }
        }
    }
}
