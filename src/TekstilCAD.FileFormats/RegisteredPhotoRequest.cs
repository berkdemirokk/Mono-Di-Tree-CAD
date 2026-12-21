using System.Security.Cryptography;
using System.Text.Json;

namespace TekstilCAD.FileFormats;

/// <summary>A portable reference to a reviewed image already present at the workshop.</summary>
public sealed class RegisteredPhotoRequest
{
    public const string SuitPhoto = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a";
    private const string BlousePhoto = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a";
    private const string DressPhoto = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5";
    // Reviewed local catalog, also checked by the CLI before producing any pattern.
    private const string CatalogSha256 = "e627929ba63360ff18d2c70df96248342c795f5cbeeb17b19f124e398855985b";

    public string SourceSha256 { get; }
    public string? Component { get; }
    public int LengthMm { get; }
    public int WidthMm { get; }
    public int Sets { get; }
    public int Size => 36;

    private RegisteredPhotoRequest(string hash, string? component, int length, int width, int sets) =>
        (SourceSha256, Component, LengthMm, WidthMm, Sets) = (hash, component, length, width, sets);

    public static RegisteredPhotoRequest Parse(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object) throw Invalid();
        var fields = new HashSet<string>(StringComparer.Ordinal)
            { "schema", "kind", "sizes", "lengthMm", "widthMm", "sets", "sourceSha256" };
        bool hasComponent = root.TryGetProperty("component", out var choice);
        if (hasComponent) fields.Add("component");
        foreach (var field in root.EnumerateObject())
            if (!fields.Remove(field.Name)) throw Invalid();
        if (fields.Count != 0) throw Invalid();

        static int Number(JsonElement field) =>
            field.ValueKind == JsonValueKind.Number && field.TryGetInt32(out var n) ? n : throw Invalid();
        static string Text(JsonElement field) =>
            field.ValueKind == JsonValueKind.String ? field.GetString()! : throw Invalid();
        var sizes = root.GetProperty("sizes");
        if (Number(root.GetProperty("schema")) != 1 || Text(root.GetProperty("kind")) != "registered_photo_request"
            || sizes.ValueKind != JsonValueKind.Array || sizes.GetArrayLength() != 1 || Number(sizes[0]) != 36)
            throw Invalid();
        string hash = Text(root.GetProperty("sourceSha256"));
        string? component = hasComponent ? Text(choice) : null;
        int length = Number(root.GetProperty("lengthMm")), width = Number(root.GetProperty("widthMm"));
        int sets = Number(root.GetProperty("sets"));
        int? registeredLength = ExpectedLength(hash, component);
        if (registeredLength != length || width is < 300 or > 3200 || sets is < 1 or > 10) throw Invalid();
        return new(hash, component, length, width, sets);
    }

    public static int? ExpectedLength(string hash, string? component) => (hash, component) switch
    {
        (SuitPhoto, "ceket") => 620,
        (SuitPhoto, "pantolon") => 1120,
        (DressPhoto, null) => 1100,
        (BlousePhoto, null) => 700,
        _ => null
    };

    public static string? IdentifyPhoto(Stream input)
    {
        // Only original registered files can match. Avoid hashing other photographs on the UI thread.
        if (input.Length is not (152173 or 1835692 or 2224649)) return null;
        var hash = Convert.ToHexStringLower(SHA256.HashData(input));
        return hash is BlousePhoto or DressPhoto or SuitPhoto ? hash : null;
    }

    public string ResolvePhoto(string workspace)
    {
        if (!Local(workspace)) throw Invalid();
        var location = Path.Combine(workspace, "work", "kalip-ustalik", "foto-kaynak", "baglar.json");
        using var file = File.OpenRead(location);
        if (file.Length > 1024 * 1024 || !Matches(file, CatalogSha256)) throw Invalid();
        file.Position = 0;
        using var catalog = JsonDocument.Parse(file);
        var item = catalog.RootElement.GetProperty("items").EnumerateArray()
            .Single(row => row.GetProperty("sha256").GetString() == SourceSha256);
        var path = item.GetProperty("path").GetString();
        if (path == null || !Local(path)) throw Invalid();
        using var image = File.OpenRead(path);
        if (image.Length is < 1 or > 48 * 1024 * 1024 || !Matches(image, SourceSha256)) throw Invalid();
        return Path.GetFullPath(path);
    }

    private static bool Local(string path) =>
        Path.IsPathFullyQualified(path) && !path.StartsWith(@"\\") && !path.StartsWith("//");

    private static bool Matches(Stream file, string expected) =>
        Convert.ToHexStringLower(SHA256.HashData(file)) == expected;

    private static InvalidDataException Invalid() => new("Kayıtlı model, özgün fotoğraf veya ölçü eşleşmedi.");
}
