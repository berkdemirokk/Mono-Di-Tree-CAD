using System.Text.Json;

namespace TekstilCAD.FileFormats;

/// <summary>Read-only snapshot of a KalipDenetim run. Paths named by the report are never opened.</summary>
public sealed record PatternAuditReport(string Model, string Revision, string EngineVersion, DateTimeOffset CreatedAt,
    IReadOnlyList<string> Sizes, bool ChangedDuringRun, bool RefreshFailed, IReadOnlyList<PatternAuditCheck> Checks)
{
    public const int MaximumFileBytes = 16 * 1024 * 1024;
    // Runner.Checks in the supported engines. --check restricts this list to one member.
    private static readonly HashSet<string> KnownChecks = new(StringComparer.Ordinal)
    {
        "legacy-record", "model-requirements", "identity-body", "topology", "seam-segments", "finished-targets",
        "design-details", "notches-direction", "point-types", "allowances", "native-curve", "folded-truing",
        "piece-inventory", "methods-fabric", "physical-fit", "native-export", "native-annotations"
    };

    public static PatternAuditReport Load(string path, string? historicalDxfSha256 = null, long? historicalDxfBytes = null, bool requireDxfContext = false)
    {
        using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        if (file.Length > MaximumFileBytes) throw new InvalidDataException("Rapor 16 MiB sınırını aşıyor.");
        try
        {
            using var json = JsonDocument.Parse(file, new JsonDocumentOptions { MaxDepth = 64, AllowDuplicateProperties = false });
            var root = json.RootElement;
            string version = Text(root, "version");
            if (root.GetProperty("schema").GetInt32() != 1 || Text(root, "language") != "C#" ||
                version is not ("2.2.1-csharp" or "2.3.0-csharp" or "2.3.1-csharp") || root.GetProperty("productionApproved").GetBoolean())
                throw new InvalidDataException("KalipDenetim C# 2.2.1, 2.3.0 veya 2.3.1 referans raporu seçin.");
            string model = Text(root, "model", 100), revision = Text(root, "revision", 100);
            var createdAt = root.GetProperty("createdAtUtc").GetDateTimeOffset();
            var sizes = Strings(root, "sizes", 1000, 3);
            var validSizes = sizes.ToHashSet(StringComparer.Ordinal);
            if (sizes.Length == 0 || validSizes.Count != sizes.Length || sizes.Any(s => !s.All(char.IsAsciiDigit)))
                throw new InvalidDataException("Rapordaki beden listesi geçersiz.");

            var changed = Strings(root, "changedDuringRun", 16000, 32767).ToHashSet(StringComparer.OrdinalIgnoreCase);
            var refreshError = root.GetProperty("sourceRefreshError");
            if (refreshError.ValueKind is not (JsonValueKind.Null or JsonValueKind.String))
                throw new InvalidDataException("Raporun kaynak yenileme durumu eksik veya geçersiz.");
            bool refreshFailed = refreshError.ValueKind == JsonValueKind.String;
            var stamps = new Dictionary<string, (string? Sha256, long Bytes)>(StringComparer.OrdinalIgnoreCase);
            foreach (var stamp in root.GetProperty("fingerprints").EnumerateObject())
            {
                if (stamps.Count >= 16000 || stamp.Name.Length is 0 or > 32767 || stamps.ContainsKey(stamp.Name))
                    throw new InvalidDataException("Raporun kaynak listesi geçersiz.");
                if (stamp.Value.TryGetProperty("error", out var error))
                {
                    if (error.ValueKind != JsonValueKind.String) throw new InvalidDataException("Kaynak okuma durumu geçersiz.");
                    stamps.Add(stamp.Name, (null, 0));
                }
                else
                {
                    var bytes = stamp.Value.GetProperty("bytes").GetInt64();
                    if (bytes < 0) throw new InvalidDataException("Kaynak boyutu geçersiz.");
                    stamps.Add(stamp.Name, (Hash(stamp.Value, "sha256"), bytes));
                }
            }
            if (!changed.IsSubsetOf(stamps.Keys)) throw new InvalidDataException("Değişmiş girdi raporun kaynak listesinde bulunamadı.");
            var rows = root.GetProperty("checks");
            if (rows.GetArrayLength() is 0 or > 16000) throw new InvalidDataException("Kontrol listesi boş veya çok büyük.");
            var checks = new List<PatternAuditCheck>();
            var seen = new HashSet<(string Size, string Check)>();
            foreach (var row in rows.EnumerateArray())
            {
                string size = Text(row, "size", 3), check = Text(row, "check", 100);
                if (!KnownChecks.Contains(check)) throw new InvalidDataException("Rapor desteklenmeyen bir kontrol içeriyor.");
                if (Text(row, "model", 100) != model || Text(row, "revision", 100) != revision ||
                    !validSizes.Contains(size) || !seen.Add((size, check)))
                    throw new InvalidDataException("Kontrolün model, revizyon veya beden kaydı uyuşmuyor ya da kontrol yineleniyor.");
                string status = Text(row, "status"), assessment = Text(row, "assessment");
                bool physical = check == "physical-fit";
                if (status is not ("pass" or "fail" or "blocked") || assessment != (physical ? "physical" : "digital") ||
                    (physical && status != "blocked"))
                    throw new InvalidDataException("Dijital kontrol veya fiziksel prova durumu bu rapor biçimiyle uyuşmuyor.");
                var dependencies = Strings(row, "dependencies", 16000, 32767);
                if (dependencies.Length == 0) throw new InvalidDataException("Kontrolün girdi kaydı eksik.");
                bool allDxfMatch = true, hasDxf = false, stale = refreshFailed, unreadable = false;
                foreach (string dependency in dependencies)
                {
                    if (!stamps.TryGetValue(dependency, out var stamp))
                        throw new InvalidDataException("Bir kontrolün girdi kaydı raporda bulunamadı.");
                    stale |= changed.Contains(dependency);
                    unreadable |= stamp.Sha256 == null;
                    if (!dependency.EndsWith(".dxf", StringComparison.OrdinalIgnoreCase)) continue;
                    hasDxf = true;
                    allDxfMatch &= stamp.Sha256 != null && stamp.Bytes == historicalDxfBytes &&
                        string.Equals(stamp.Sha256, historicalDxfSha256, StringComparison.OrdinalIgnoreCase);
                }
                var metrics = row.GetProperty("metrics");
                if (metrics.ValueKind != JsonValueKind.Object) throw new InvalidDataException("Kontrolün ölçüm alanı geçersiz.");
                var numbers = NumericMetrics(metrics, "").Take(PatternAuditCheck.MaximumDisplayedMetrics + 1).ToArray();
                // The file's recorded outcome is immutable. Reject an unrelated
                // drawing as evidence, without invalidating unrelated checks.
                bool dxfMatch = hasDxf && allDxfMatch;
                bool compareDxf = requireDxfContext || historicalDxfSha256 is not null || historicalDxfBytes is not null;
                bool dxfConflict = compareDxf && hasDxf && !dxfMatch;
                stale |= dxfConflict;
                string displayStatus = status == "pass" && (stale || unreadable) ? "blocked" : status;
                checks.Add(new(size, check, displayStatus, status, physical, stale, unreadable, dxfMatch, Hash(row, "inputSignature"),
                    Text(row, "message", 32768), Strings(row, "issues", 10000, 32768), numbers) { DxfContextConflict = dxfConflict });
            }
            // The runner applies one set of checks to every requested size, including single-check runs.
            int checkKinds = checks.Select(c => c.Check).Distinct(StringComparer.Ordinal).Count();
            if (checks.Count != sizes.Length * checkKinds)
                throw new InvalidDataException("Rapordaki kontrol kapsamı bedenler arasında uyuşmuyor.");
            return new(model, revision, version, createdAt, sizes, changed.Count != 0, refreshFailed, checks);
        }
        catch (Exception e) when (e is JsonException or KeyNotFoundException or FormatException or InvalidOperationException or OverflowException)
        {
            throw new InvalidDataException("KalipDenetim raporu okunamadı. Alanları ve dosya biçimini kontrol edin.", e);
        }
    }

    private static string Hash(JsonElement item, string key)
    {
        var value = Text(item, key, 64);
        if (value.Length != 64 || !value.All(char.IsAsciiHexDigit)) throw new InvalidDataException("Rapordaki SHA-256 özeti geçersiz.");
        return value;
    }

    private static IEnumerable<string> NumericMetrics(JsonElement value, string path)
    {
        if (path.Length > 2048) throw new InvalidDataException("Raporun ölçüm başlığı çok uzun.");
        if (value.ValueKind == JsonValueKind.Number)
        {
            string number = value.GetRawText();
            if (number.Length > 128) throw new InvalidDataException("Rapordaki sayı çok uzun.");
            yield return path + " = " + number;
        }
        else if (value.ValueKind == JsonValueKind.Object)
        {
            foreach (var property in value.EnumerateObject())
            {
                if (property.Name.Length > 512) throw new InvalidDataException("Raporun ölçüm başlığı çok uzun.");
                string key = property.Name switch
                {
                    "areaMm2" => "Alan (mm²)", "closureGapMm" => "Kapanış aralığı (mm)",
                    "perimeterMm" => "Çevre (mm)", _ => property.Name
                };
                foreach (var metric in NumericMetrics(property.Value, path.Length == 0 ? key : path + " / " + key)) yield return metric;
            }
        }
        else if (value.ValueKind == JsonValueKind.Array)
        {
            int index = 0;
            foreach (var entry in value.EnumerateArray())
            {
                foreach (var metric in NumericMetrics(entry, $"{path}[{index}]")) yield return metric;
                index++;
            }
        }
    }

    private static string Text(JsonElement item, string key, int max = 100) => Value(item.GetProperty(key), max);

    private static string Value(JsonElement item, int max)
    {
        var value = item.GetString();
        if (string.IsNullOrWhiteSpace(value) || value.Length > max) throw new InvalidDataException("Rapordaki metin alanı boş veya çok uzun.");
        return value;
    }

    private static string[] Strings(JsonElement item, string key, int maximumItems, int maximumLength)
    {
        var list = item.GetProperty(key);
        if (list.GetArrayLength() > maximumItems) throw new InvalidDataException("Raporun liste sınırı aşıldı.");
        return list.EnumerateArray().Select(s => Value(s, maximumLength)).ToArray();
    }
}

public sealed record PatternAuditCheck(string Size, string Check, string Status, string RecordedStatus, bool IsPhysical, bool IsStale,
    bool HasUnreadableSource, bool MatchesHistoricalDxf, string InputSignature, string Message, IReadOnlyList<string> Issues, IReadOnlyList<string> NumericMetrics)
{
    public bool DxfContextConflict { get; init; }
    public const int MaximumDisplayedMetrics = 80;
}
