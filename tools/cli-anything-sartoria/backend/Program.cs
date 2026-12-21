using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Unicode;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.FileFormats;

var options = new JsonSerializerOptions
{
    PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    Encoder = JavaScriptEncoder.Create(UnicodeRanges.All)
};
try
{
    object result = args switch
    {
        ["inspect", var path] => Inspect(path, null),
        ["inspect", var path, var unit] => Inspect(path, unit),
        ["report", var path] => Report(path),
        ["paper-layout", var path] => ArrangePaper(path),
        ["preview", var path, var text] => Preview(path, text, null),
        ["preview", var path, var text, var id] => Preview(path, text, id),
        _ => throw new ArgumentException("inspect PATH [mm|cm|in] | report PATH | preview PATH TEXT [PIECE_ID]")
    };
    Write(result);
    return 0;
}
catch (Exception e)
{
    Write(new { error = e.Message });
    return 1;
}

void Write(object result)
{
    var bytes = JsonSerializer.SerializeToUtf8Bytes(result, options);
    using var output = Console.OpenStandardOutput();
    output.Write(bytes);
    output.WriteByte(10);
}

// One input contour per actual paper copy. The photo adapter has already
// expanded quantities, aligned grain and separated material/fold groups.
static object ArrangePaper(string path)
{
    if (new FileInfo(path).Length > 16 * 1024 * 1024)
        throw new InvalidDataException("Pastal isteği çok büyük.");
    using var input = JsonDocument.Parse(File.ReadAllBytes(path));
    var request = input.RootElement;
    var width = request.GetProperty("width").GetInt32();
    var copies = request.GetProperty("copies");
    if (width is < 300 or > 3200 || copies.GetArrayLength() is < 1 or > 256)
        throw new InvalidDataException("Pastal eni veya parça adedi desteklenmiyor.");
    var pieces = new List<PatternPiece>();
    foreach (var copy in copies.EnumerateArray())
    {
        var points = copy.GetProperty("points").EnumerateArray()
            .Select(p => new Point2(p[0].GetDouble(), p[1].GetDouble())).ToList();
        pieces.Add(new PatternPiece { Id = copy.GetProperty("id").GetGuid(),
            Name = $"Kopya {pieces.Count+1}", Points = points, Closed = true });
    }
    var plan = TekstilCAD.Nesting.NestingEngine.Arrange(pieces, width, gap: 8, edgeMargin: 12);
    var byId = plan.Layout.Pieces.ToDictionary(p => p.Id);
    var placements = pieces.Select(original =>
    {
        var output = byId[original.Id];
        var dx = output.Points[0].X - original.Points[0].X;
        var dy = output.Points[0].Y - original.Points[0].Y;
        if (output.Points.Count != original.Points.Count ||
            original.Points.Where((pt,i) => Math.Abs(pt.X+dx-output.Points[i].X) > 1e-6 ||
                Math.Abs(pt.Y+dy-output.Points[i].Y) > 1e-6).Any())
            throw new InvalidDataException("Yerleşimde kontur değişti.");
        return new { original.Id, dx, dy };
    }).ToArray();
    return new { placements, plan.UsedLength, plan.UtilizationPercent };
}

static ProjectLoadResult ReadProject(string path)
{
    if (!Path.GetExtension(path).Equals(".tcad", StringComparison.OrdinalIgnoreCase))
        throw new InvalidDataException("Bir .tcad dosyası seçin.");
    // The same read path as ProjectStorage.Load, keeping the digest of the parsed bytes.
    var loaded = ProjectStorage.LoadWithVersion(path);
    ProjectStorage.Validate(loaded.Project);
    return loaded;
}

static object Inspect(string path, string? unit)
{
    ProjectDocument project;
    string? digest;
    DxfImportResult? dxf = null;
    List<string> warnings = [];
    if (Path.GetExtension(path).Equals(".dxf", StringComparison.OrdinalIgnoreCase))
    {
        double factor = unit switch
        {
            null or "mm" => 1, "cm" => 10, "in" => 25.4,
            _ => throw new ArgumentException("DXF birimi mm, cm veya in olmalıdır.")
        };
        dxf = DxfFormat.Import(path, factor);
        if (unit is null && (!dxf.Units.IsReliable || dxf.Units.Code != 4))
            throw new InvalidDataException($"DXF için güvenilir INSUNITS=4 yok ({dxf.Units.Description}). Birimi açıkça seçin (mm, cm, in).");
        warnings.AddRange(dxf.Warnings);
        if (dxf.Units.IsReliable && factor != dxf.Units.MillimetersPerUnit)
            warnings.Add($"Seçilen {unit} birimi DXF başlığındaki {dxf.Units.Description} değerini geçersiz kıldı.");
        project = dxf.Project;
        digest = dxf.SourceSha256;
        ProjectStorage.Validate(project);
    }
    else
    {
        if (unit is not null) throw new ArgumentException("Birim yalnızca DXF için seçilebilir.");
        var loaded = ReadProject(path);
        project = loaded.Project;
        digest = loaded.Version.Sha256;
    }

    var sources = dxf?.PieceSources?.ToDictionary(s => s.PieceId);
    var layers = LayerTools.Layers(project).ToDictionary(l => l.Id);
    int curvePieces = project.Pieces.Count(p => p.Curves?.Count > 0);
    if (curvePieces > 0) warnings.Add("Eğrili parçaların xy noktaları görüntüleme için örneklenmiştir.");
    return new
    {
        model = project.Name, format = dxf is null ? "tcad" : "dxf", units = "mm",
        sourceUnits = unit ?? "mm", unitSource = dxf is null ? "tcad" : unit is null ? "INSUNITS" : "explicit",
        sourceSha256 = digest?.ToLowerInvariant(), insunits = dxf?.Units.Code,
        warnings, metadataPieces = project.Pieces.Count(p => p.Metadata != null), curvePieces,
        gradingRules = project.GradingRules.Count, hasNesting = project.NestingSnapshot != null,
        importedBlockDefinitions = dxf?.ImportedBlockDefinitions, skippedInserts = dxf?.SkippedInsertEntities,
        skippedGeometry = dxf?.SkippedSourceRecords is { } skipped
            ? new { truncated = skipped.Truncated,
                kinds = skipped.Records.GroupBy(r => r.EntityType).ToDictionary(g => g.Key, g => g.Count()) }
            : null,
        sourceGeometry = dxf?.SourceGeometry is { } geometry
            ? new { truncated = geometry.Truncated,
                entities = geometry.Records.Where(r => r.Section == "ENTITIES")
                    .GroupBy(r => r.EntityType).ToDictionary(g => g.Key, g => g.Count()) }
            : null,
        pieces = project.Pieces.Select((p, i) =>
        {
            var source = sources?.GetValueOrDefault(p.Id);
            return new
            {
                // DXF importer IDs are random on every call. Use a source-scoped ordinal for those records.
                id = dxf == null ? p.Id.ToString() : $"dxf-{digest![..12].ToLowerInvariant()}-{i + 1}",
                p.Name, layer = source?.Layer ?? layers[p.LayerId].Name,
                entityType = source?.EntityType, sourceSection = source?.Section,
                p.Closed, xy = p.Points.Select(pt => new[] { pt.X, pt.Y }),
                quantity = p.Metadata?.Quantity, grain = p.Grainline != null,
                grainNeedsReview = p.Grainline?.NeedsReview,
                grainXY = p.Grainline is { } g ? new[] { new[] {g.Start.X,g.Start.Y}, new[] {g.End.X,g.End.Y} } : null,
                notchIndices = p.Notches?.Select(m => m.VertexIndex),
                notches = p.Notches?.Count ?? 0, darts = p.Darts?.Count ?? 0,
                size = p.Metadata?.Size, role = p.Metadata?.Role, material = p.Metadata?.Material,
                curves = p.Curves?.Count ?? 0
            };
        })
    };
}

static object Report(string path)
{
    var report = PatternAuditReport.Load(path);
    var digital = report.Checks.Where(c => !c.IsPhysical).ToArray();
    return new
    {
        report.Model, report.Revision, version = report.EngineVersion, report.Sizes,
        createdAtUtc = report.CreatedAt.ToUniversalTime(), report.ChangedDuringRun, report.RefreshFailed,
        productionApproved = false,
        counts = new
        {
            pass = digital.Count(c => c.Status == "pass"), fail = digital.Count(c => c.Status == "fail"),
            blocked = digital.Count(c => c.Status == "blocked"), physical = report.Checks.Count(c => c.IsPhysical)
        },
        checks = report.Checks.Select(c => new
        {
            c.Size, c.Check, c.Status, c.RecordedStatus, assessment = c.IsPhysical ? "physical" : "digital",
            c.IsStale, c.HasUnreadableSource, c.Message, c.Issues, c.InputSignature
        })
    };
}

static object Preview(string path, string text, string? id)
{
    var project = ReadProject(path).Project;
    var selection = Selection.None;
    if (id != null)
    {
        if (!Guid.TryParse(id, out var pieceId) || !project.Pieces.Any(p => p.Id == pieceId))
            throw new ArgumentException("Seçilen parça bu projede yok.");
        selection = Selection.Of(pieceId);
    }
    var parsed = CommandParser.Parse(text, new ParserContext(project.Pieces.Select(p => p.Name).ToArray()));
    var view = new DocumentView(project, Guid.NewGuid()) { FileName = Path.GetFileName(path) };
    var result = CommandPlanner.Plan(parsed, view, selection);
    return new
    {
        model = project.Name, planned = result.IsPlan, applied = false, preview = result.Plan?.Preview,
        result.Code, message = result.Refusal?.Message, parsed.UnitAssumed, assumedUnit = parsed.AssumedUnit?.ToString()
    };
}
