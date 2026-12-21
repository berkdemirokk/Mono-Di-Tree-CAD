using System.Buffers.Binary;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    private static void CheckPhotoOrientation(PhotoMarkerWindow window, string directory, List<object> evidence,
        bool png = false)
    {
        var folder = Directory.CreateDirectory(Path.Combine(directory, "exif")).FullName;
        var image = Find<Image>(window, "Photo");
        var input = Find<TextBox>(window, "PhotoPath");
        var digest = typeof(PhotoMarkerWindow).GetField("selectedPhotoDigest", BindingFlags.Instance | BindingFlags.NonPublic)
            ?? throw new InvalidOperationException("Seçilen fotoğrafın özgün özeti bulunamadı.");
        // TL, TR, BL, BR as returned by ImageOps.exif_transpose. Zero means no EXIF block.
        string[] expected = ["RGBY", "RGBY", "GRYB", "YBGR", "BYRG", "RBGY", "BRYG", "YGBR", "GYRB"];
        byte[] sensor = OrientationSensor(png);
        // PNG cases 1–8 use little-endian eXIf after IHDR. Cases 9–16 repeat the same
        // transforms with a big-endian IFD after IDAT. Case 17 has >1 MiB of valid metadata.
        // 18 is XMP only. In 19 the XMP comes first, but IFD0 must take precedence.
        for (int sample = 0; sample <= (png ? 19 : 8); sample++)
        {
            byte orientation = sample switch
            {
                19 => 2,
                17 or 18 => 6,
                >= 9 => (byte)(sample - 8),
                _ => (byte)sample
            };
            string name = png ? $"test-{sample}.png" : $"test-{orientation}.jpg";
            string path = Path.Combine(folder, name);
            byte[] bytes = sample switch
            {
                18 => WithPngXmp(sensor),
                19 => WithPngXmp(WithPngOrientation(sensor, 2, late: false, large: false)),
                _ when png => WithPngOrientation(sensor, orientation, sample is >= 9 and <= 16, sample == 17),
                _ => WithExifOrientation(sensor, orientation)
            };
            string original = Convert.ToHexStringLower(SHA256.HashData(bytes));
            using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write)) stream.Write(bytes);
            window.ImportPhotoFile(path);
            WaitForPhotoPreview(window);
            var bitmap = image.Source as BitmapSource
                ?? throw new InvalidOperationException($"{name} EXIF {orientation} önizlemesi okunamadı.");
            var converted = new FormatConvertedBitmap(bitmap, PixelFormats.Bgra32, null, 0);
            int w = converted.PixelWidth, h = converted.PixelHeight;
            byte[] pixels = new byte[checked(w * h * 4)];
            converted.CopyPixels(pixels, w * 4, 0);
            char Sample(int x, int y)
            {
                int i = (w * (h * y / 4) + w * x / 4) * 4;
                var (red, green, blue) = (pixels[i + 2], pixels[i + 1], pixels[i]);
                return (red, green, blue) switch
                {
                    (> 180, > 160, < 95) => 'Y',
                    (> 180, < 95, < 95) => 'R',
                    (< 95, > 160, < 125) => 'G',
                    (< 95, < 120, > 180) => 'B',
                    _ => '?'
                };
            }
            string corners = new string(new[] { Sample(1, 1), Sample(3, 1), Sample(1, 3), Sample(3, 3) });
            string size = $"{w}x{h}", wanted = orientation >= 5 ? "96x160" : "160x96";
            bool sameFile = File.ReadAllBytes(path).AsSpan().SequenceEqual(bytes);
            bool sameDigest = input.Text == path && string.Equals(digest.GetValue(window) as string,
                original, StringComparison.OrdinalIgnoreCase);
            evidence.Add(new { file = name, sha256 = original, exif = orientation, expectedSize = wanted, observedSize = size,
                expectedCorners = expected[orientation], observedCorners = corners,
                originalUnchanged = sameFile, sourceDigestMatches = sameDigest });
            Require(size == wanted && corners == expected[orientation],
                $"{name} EXIF {orientation} için {wanted} {expected[orientation]} bekleniyordu, {size} {corners} görüldü.");
            Require(sameFile && sameDigest, $"{name} EXIF {orientation} özgün dosyası veya iş girdisinin özeti değişti.");
        }
        window.ImportPhotoFile("");
        WaitForPhotoPreview(window);
        Require(image.Source == null && input.Text.Length == 0, "Yön denemesi fotoğraf seçimini temizlemedi.");
    }

    private static byte[] OrientationSensor(bool png)
    {
        // Deliberately off-centre quadrants. Sample well inside each one to avoid JPEG boundary noise.
        byte[][] bgr = [[48, 32, 240], [72, 200, 36], [224, 56, 28], [24, 215, 245]];
        var pixels = new byte[160 * 96 * 3];
        for (int y = 0; y < 96; y++)
        for (int x = 0; x < 160; x++)
            bgr[(x >= 72 ? 1 : 0) + (y >= 40 ? 2 : 0)].CopyTo(pixels, (y * 160 + x) * 3);
        var sensor = BitmapSource.Create(160, 96, 96, 96, PixelFormats.Bgr24, null, pixels, 160 * 3);
        BitmapEncoder encoder = png ? new PngBitmapEncoder() : new JpegBitmapEncoder { QualityLevel = 97 };
        encoder.Frames.Add(BitmapFrame.Create(sensor));
        using var output = new MemoryStream();
        encoder.Save(output);
        return output.ToArray();
    }

    private static byte[] WithPngOrientation(byte[] png, byte orientation, bool late, bool large)
    {
        if (orientation == 0) return png;
        // PNG eXIf contains a TIFF header without the JPEG APP1 prefix.
        byte[] tiff = late
            ? [77, 77, 0, 42, 0, 0, 0, 8, 0, 1, 1, 0x12, 0, 3, 0, 0, 0, 1, 0, orientation, 0, 0, 0, 0, 0, 0]
            : [73, 73, 42, 0, 8, 0, 0, 0, 1, 0, 0x12, 1, 3, 0, 1, 0, 0, 0, orientation, 0, 0, 0, 0, 0, 0, 0];
        if (large)
        {
            // IFD0 has two sorted tags. ImageDescription (270, ASCII) references
            // a 1 MiB NUL-terminated string at offset 38. Orientation (274) is inline.
            // Keep the original 160 x 96 pixels and stay below both file input limits.
            byte[] directory = [73, 73, 42, 0, 8, 0, 0, 0, 2, 0,
                0x0e, 1, 2, 0, 0, 0, 0x10, 0, 38, 0, 0, 0,
                0x12, 1, 3, 0, 1, 0, 0, 0, orientation, 0, 0, 0, 0, 0, 0, 0];
            tiff = new byte[directory.Length + 1_048_576];
            directory.CopyTo(tiff, 0);
            tiff.AsSpan(directory.Length, 1_048_575).Fill((byte)'A');
        }
        return InsertPngChunk(png, "eXIf"u8, tiff, late ? png.Length - 12 : 33);
    }

    private static byte[] WithPngXmp(byte[] png)
    {
        // Uncompressed iTXt with empty language and translated keyword. The
        // original orientation lives in the RDF attribute read by Pillow.
        byte[] data = [.. "XML:com.adobe.xmp"u8, 0, 0, 0, 0, 0,
            .. """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">"""u8,
            .. """<rdf:Description rdf:about="" xmlns:tiff="http://ns.adobe.com/tiff/1.0/" tiff:Orientation="6"/></rdf:RDF></x:xmpmeta>"""u8];
        return InsertPngChunk(png, "iTXt"u8, data, 33);
    }

    private static byte[] InsertPngChunk(byte[] png, ReadOnlySpan<byte> type, ReadOnlySpan<byte> data, int offset)
    {
        byte[] chunk = [0, 0, 0, 0, .. type, .. data, 0, 0, 0, 0];
        BinaryPrimitives.WriteInt32BigEndian(chunk, data.Length);
        uint crc = uint.MaxValue;
        foreach (byte value in chunk.AsSpan(4, 4 + data.Length))
        {
            crc ^= value;
            for (int bit = 0; bit < 8; bit++)
                crc = (crc & 1) == 0 ? crc >> 1 : (crc >> 1) ^ 0xedb88320u;
        }
        BinaryPrimitives.WriteUInt32BigEndian(chunk.AsSpan(chunk.Length - 4), ~crc);
        return [.. png[..offset], .. chunk, .. png[offset..]];
    }

    private static byte[] WithExifOrientation(byte[] jpeg, byte orientation)
    {
        if (orientation == 0) return jpeg;
        // Add a single little-endian IFD0 SHORT 274 immediately after the optional JFIF header.
        int offset = jpeg[2] == 0xff && jpeg[3] == 0xe0 ? 4 + jpeg[4] * 256 + jpeg[5] : 2;
        byte[] segment = [0xff, 0xe1, 0, 34, 69, 120, 105, 102, 0, 0, 73, 73, 42, 0, 8, 0, 0, 0,
            1, 0, 0x12, 1, 3, 0, 1, 0, 0, 0, orientation, 0, 0, 0, 0, 0, 0, 0];
        return [.. jpeg[..offset], .. segment, .. jpeg[offset..]];
    }
}
