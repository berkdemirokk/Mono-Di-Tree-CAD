using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

internal sealed partial class PhotoMarkerJob
{
    // An edited layout is neither a new photo job nor a replacement for the
    // review files. It has its own proof, per-sheet DXFs and immutable CAD copy.
    internal sealed record EditedResult(string Folder, IReadOnlyDictionary<string, string> Digests,
        string[] Materials, int[] LengthsMm, string[] PlotFiles);

    private sealed record EditedReceipt(string Folder, string Marker, string MarkerSha256, string SourceMarkerSha256,
        string EditedCadSha256, bool ProductionApproved, bool DeviceSent);
    private sealed record EditedCheck(string Id, string Status);
    private sealed record EditedQuality(EditedCheck[] Checks, bool ProductionApproved);
    private sealed record CopyKey(string Code, int Set, int Copy, bool Mirror, string Material, string Method);
    private sealed record EditedPage(string Material, int WidthMm, int LengthMm, JsonElement Pieces,
        string Plt, string PltSha256, string Dxf, string DxfSha256, string PreviewSha256);
    private sealed record EditedManifest(int Schema, string Kind, string Model, int Size, int WidthMm, int Sets, int Quantity,
        string SourceMarkerSha256, string EditedCadSha256, Dictionary<string, string> Files,
        EditedPage[] Layouts, EditedQuality Quality, bool ProductionApproved, bool PhysicalFit, bool DeviceSent);

    internal async Task<EditedResult> RunEditedAsync(ProjectDocument snapshot, CancellationToken token)
    {
        if (Model is not ("duzetek" or "olcupantolon")) throw new InvalidDataException(InvalidResult);
        await RecheckAsync(token).ConfigureAwait(false);
        string folder = NewFolder(Size);
        if (folder.StartsWith(Path.TrimEndingDirectorySeparator(Folder) + Path.DirectorySeparatorChar, PathComparison))
            throw new IOException("Özgün iş klasörüne yeni pastal yazılamaz.");
        string scratch = Path.Combine(Path.GetDirectoryName(folder)!, $".duzenleme-{Guid.NewGuid():N}.tcad");
        var saved = await Task.Run(() => ProjectStorage.SaveIfUnchanged(snapshot, scratch,
            new ProjectFileVersion(scratch, null), token), token).ConfigureAwait(false);
        try
        {
            using var locked = File.OpenRead(scratch);
            var result = await InvokeEngineAsync("edited-marker", [Folder, scratch, "--out", folder], token)
                .ConfigureAwait(false);
            var receipt = result.Deserialize<EditedReceipt>(Json);
            CheckFolder(folder);
            string marker = CheckFile(folder, "edited-marker.json");
            if (receipt is not { ProductionApproved: false, DeviceSent: false } ||
                !string.Equals(receipt.Folder, folder, PathComparison) ||
                !string.Equals(receipt.Marker, marker, PathComparison) ||
                !string.Equals(receipt.SourceMarkerSha256, Digests["marker.json"], StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(receipt.EditedCadSha256, saved.Sha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(InvalidResult);
            var output = await ReadEditedAsync(receipt, token).ConfigureAwait(false);
            await RecheckEditedAsync(output, token).ConfigureAwait(false);
            return output;
        }
        finally
        {
            // Never delete a replacement file or anything from the original job.
            if (ProjectStorage.CaptureVersion(scratch) == saved)
            {
                ProjectStorage.EnsureWritableDestination(scratch);
                File.Delete(scratch);
            }
        }
    }

    private static async Task<T> ReadManifestAsync<T>(string file, string expected, CancellationToken token) where T : class
    {
        // The digest belongs to the producer, not to a second read of a mutable path.
        await using var stream = File.OpenRead(file);
        if (stream.Length is <= 0 or > 64 * 1024 * 1024) throw new InvalidDataException(InvalidResult);
        byte[] bytes = new byte[(int)stream.Length];
        await stream.ReadExactlyAsync(bytes, token).ConfigureAwait(false);
        if (!string.Equals(Convert.ToHexString(SHA256.HashData(bytes)), expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Pastal kaydı işlem sırasında değişti. Pastalı yeniden hazırlayın.");
        return JsonSerializer.Deserialize<T>(bytes, Json) ?? throw new InvalidDataException(InvalidResult);
    }

    private async Task<EditedResult> ReadEditedAsync(EditedReceipt receipt, CancellationToken token)
    {
        var original = await ReadManifestAsync<Report>(CheckFile(Folder, "marker.json"), receipt.SourceMarkerSha256, token)
            .ConfigureAwait(false);
        var report = await ReadManifestAsync<EditedManifest>(receipt.Marker, receipt.MarkerSha256, token).ConfigureAwait(false);
        if (report is not { Schema: 1, Kind: "edited-marker", ProductionApproved: false,
                DeviceSent: false, PhysicalFit: false, Quality.ProductionApproved: false } ||
            report.Model != Model || report.Size != Size || report.WidthMm != WidthMm || report.Sets != original.Sets ||
            report.SourceMarkerSha256 != receipt.SourceMarkerSha256 || report.EditedCadSha256 != receipt.EditedCadSha256 ||
            report.Files.GetValueOrDefault("saved.tcad") != report.EditedCadSha256 ||
            report.Quantity != Quantity || report.Layouts.Length == 0 || report.Layouts.Length > Quantity)
            throw new InvalidDataException(InvalidResult);

        HashSet<string> remaining = ["design", "body", "fabric-ease", "closure", "seams-notches", "fold",
            "allowance", "all-sizes", "inventory", "labels", "export", "plotter", "fit"];
        foreach (var check in report.Quality.Checks)
        {
            if (check == null || !remaining.Remove(check.Id)) throw new InvalidDataException(InvalidResult);
            string expectedStatus = check.Id switch
            {
                "inventory" or "labels" or "export" => "pass",
                "all-sizes" or "fit" => "not_run",
                _ => "blocked"
            };
            if (check.Status != expectedStatus)
                throw new InvalidDataException("Düzenlenmiş kalıbın denetim kapsamı doğrulanamadı.");
        }
        if (remaining.Count != 0) throw new InvalidDataException(InvalidResult);

        HashSet<string> expected = ["saved.tcad", "pastal.pdf", "telefon.pdf", "pastal.png"];
        var copies = new HashSet<CopyKey>();
        foreach (var originalPage in original.Layouts)
            foreach (var piece in originalPage.Pieces.EnumerateArray())
                if (piece.Deserialize<CopyKey>(Json) is not { } originalCopy || !copies.Add(originalCopy))
                    throw new InvalidDataException(InvalidResult);
        if (copies.Count != Quantity) throw new InvalidDataException(InvalidResult);
        for (int i = 0; i < report.Layouts.Length; i++)
        {
            var page = report.Layouts[i];
            string stem = FormattableString.Invariant($"pastal-{i+1:00}");
            string image = PageImage(i+1);
            if (page == null || page.WidthMm != WidthMm || page.LengthMm is < 1 or > 4990 ||
                !Materials.Contains(page.Material) || page.Pieces.ValueKind != JsonValueKind.Array ||
                page.Pieces.GetArrayLength() == 0 || page.Plt != stem+".plt" || page.Dxf != stem+".dxf" ||
                report.Files.GetValueOrDefault(page.Plt) != page.PltSha256 ||
                report.Files.GetValueOrDefault(page.Dxf) != page.DxfSha256 ||
                report.Files.GetValueOrDefault(image) != page.PreviewSha256)
                throw new InvalidDataException(InvalidResult);
            foreach (var piece in page.Pieces.EnumerateArray())
                if (piece.Deserialize<CopyKey>(Json) is not { } id || id.Material != page.Material || !copies.Remove(id))
                    throw new InvalidDataException("Yeni pastaldaki parça, adet veya yön özgün işle uyuşmuyor.");
            expected.UnionWith([page.Plt, page.Dxf, image]);
        }
        if (copies.Count != 0 || !expected.SetEquals(report.Files.Keys))
            throw new InvalidDataException(InvalidResult);
        report.Files.Add("edited-marker.json", receipt.MarkerSha256);
        return new(receipt.Folder, report.Files, report.Layouts.Select(p => p.Material).ToArray(),
            report.Layouts.Select(p => p.LengthMm).ToArray(),
            report.Layouts.Select(p => Path.Combine(receipt.Folder, p.Plt)).ToArray());
    }

    internal async Task RecheckEditedAsync(EditedResult result, CancellationToken token)
    {
        await RecheckAsync(token).ConfigureAwait(false);
        CheckFolder(result.Folder);
        foreach (var (name, digest) in result.Digests)
            await VerifyHashAsync(CheckFile(result.Folder, name), digest, token).ConfigureAwait(false);
    }
}
