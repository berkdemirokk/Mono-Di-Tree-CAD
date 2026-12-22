using System.Buffers.Binary;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace TekstilCAD.Desktop;

internal sealed partial class PhotoMarkerJob
{
    public required int Size { get; init; }
    public int? CircleAngleDegrees { get; init; }
    public required string ReviewDigest { get; init; }
    public required string PreviewDigest { get; init; }
    public required IReadOnlyDictionary<string, string> Digests { get; init; }
    public required string Input { get; init; }
    public required string InputDigest { get; init; }
    public required int Templates { get; init; }
    public required int Quantity { get; init; }
    public required string Model { get; init; }
    public required string InputMode { get; init; }
    public required string Folder { get; init; }
    public required Dictionary<string, string> Files { get; init; }
    public required string[] PlotFiles { get; init; }
    public required int WidthMm { get; init; }
    public required int[] PageQuantities { get; init; }
    public required int[] LengthsMm { get; init; }
    public required string[] Materials { get; init; }
    public static string PageImage(int n) => FormattableString.Invariant($"pafta-{n:00}.png");

    private sealed record Response(bool Ok, string? Command = null, bool? ProductionApproved = null,
        JsonElement Error = default, JsonElement Data = default);
    private sealed record Series(int Schema, string Folder, int[] Sizes, Result[] Jobs, bool ProductionApproved, bool DeviceSent);
    private sealed record Result(string Folder, int Size, int LengthMm, int WidthMm, int Sets, string Model,
        string Mode, int Templates, int Quantity, string PhotoSha256, bool? ProductionApproved, bool? DeviceSent,
        Dictionary<string, string> Files, string[] PlotFiles, int[] LengthsMm);
    private sealed record Report(int Schema, string Status, int Size, int LengthMm, int WidthMm, int Sets,
        string Model, string InputMode, int Templates, int Quantity, bool? ProductionApproved, bool? DeviceSent,
        bool? PhysicalFit, string PhotoSha256, string PdfSha256, string MobileSha256, string PreviewSha256, string ReviewMetadataSha256,
        Dictionary<string, string> Sources, Layout[] Layouts);
    private sealed record Review(string Status, bool ProductionApproved, string Model, int Size, int Templates,
        int Quantity, string ReviewSha256, Dictionary<string, string> Sha256);
    private sealed record CircleTrace(string InputSha256);
    private sealed record CircleInputs(int LengthMm, int ArcDeg);
    private sealed record CircleDecision(string Kind, int Size, string Unit, int Adopted, CircleInputs Inputs);
    private sealed record CirclePhoto(CircleTrace Trace, CircleDecision Decision);
    private sealed record Layout(string Plt, string PltSha256, int WidthMm, int LengthMm, JsonElement Pieces, string Material, string PreviewSha256);

    private static readonly JsonSerializerOptions Json = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase, AllowDuplicateProperties = false,
        RespectNullableAnnotations = true, RespectRequiredConstructorParameters = true
    };
    private const StringComparison PathComparison = StringComparison.OrdinalIgnoreCase;
    private const string InvalidResult = "Kalıp motorunun iş kaydı eksik veya bu çalışmayla uyuşmuyor.";

    public static async Task<PhotoMarkerJob> RunAsync(string input, int size, int length, int width, int sets,
        CancellationToken cancellationToken) =>
        (await RunSeriesAsync(input, [size], length, width, sets, cancellationToken).ConfigureAwait(false))[0];

    public static async Task<PhotoMarkerJob[]> RunSeriesAsync(string input, int[] sizes, int length, int width, int sets,
        CancellationToken cancellationToken, string? component = null)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (string.IsNullOrWhiteSpace(input) || !File.Exists(input))
            throw new InvalidDataException("Geçerli bir ürün fotoğrafı seçin.");
        if (sizes is not { Length: >= 1 and <= 16 })
            throw new InvalidDataException("EUR 32–62 aralığında en az bir beden seçin.");
        if (component is not null && (component is not ("ceket" or "pantolon") || sizes.Length != 1))
            throw new InvalidDataException("Kayıtlı takım için tek bir bileşen ve beden seçin.");
        sizes = (int[])sizes.Clone();
        if (sizes.Distinct().Count() != sizes.Length)
            throw new InvalidDataException("Aynı bedeni seriye yalnızca bir kez ekleyin.");
        if (sizes.Any(size => size is < 32 or > 62 || size % 2 != 0) || length is < 200 or > 2000 ||
            width is < 300 or > 3200 || sets is < 1 or > 10)
            throw new InvalidDataException("Beden, boy, kullanılabilir en ve takım sayısını kontrol edin.");

        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(TimeSpan.FromSeconds(300));
        try
        {
            input = Path.GetFullPath(input);
            string folder = NewFolder(sizes[0]);
            var payload = await InvokeAsync(input, folder, sizes, length, width, sets, timeout.Token, component: component).ConfigureAwait(false);
            Result[] results = sizes.Length == 1
                ? [payload.Deserialize<Result>(Json) ?? throw new InvalidDataException(InvalidResult)]
                : await ReadSeriesAsync(payload, folder, sizes, timeout.Token).ConfigureAwait(false);
            var jobs = new PhotoMarkerJob[sizes.Length];
            for (int i = 0; i < sizes.Length; i++)
            {
                int size = sizes[i];
                string expected = sizes.Length == 1 ? folder : Path.Combine(folder, FormattableString.Invariant($"EUR-{size}"));
                Result data = results[i];
                if (data == null || !string.Equals(data.Folder, expected, PathComparison) || data.Size != size ||
                    data.LengthMm != length || data.WidthMm != width || data.Sets != sets ||
                    data.Mode is not ("saved" or "generated") || data.ProductionApproved != false || data.DeviceSent != false ||
                    string.IsNullOrWhiteSpace(data.Model) || data.Model != results[0].Model || data.PhotoSha256 != results[0].PhotoSha256 ||
                    (component != null && data.Model != component) || data.Templates < 1 || data.Quantity / sets < data.Templates || data.Quantity % sets != 0 ||
                    data.PlotFiles.Length == 0 || data.PlotFiles.Length != data.LengthsMm.Length)
                    throw new InvalidDataException(InvalidResult);
                jobs[i] = await VerifyAsync(input, expected, data, timeout.Token).ConfigureAwait(false);
            }
            return jobs;
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            throw new TimeoutException("Yerel kalıp motoru 300 saniyelik süre sınırını aştı.");
        }
        catch (JsonException ex) { throw new InvalidDataException(InvalidResult, ex); }
        catch (Win32Exception ex) { throw new IOException("Yerel kalıp motoru başlatılamadı. Kurulumu kontrol edin.", ex); }
        catch (UnauthorizedAccessException ex) { throw new IOException("Fotoğraf veya pastal klasörü için erişim izni yok.", ex); }
    }

    private static DirectoryInfo OutputDirectory()
    {
        string? home = Environment.GetEnvironmentVariable("SARTORIA_TEST_OUTPUT");
        if (!string.IsNullOrWhiteSpace(home)) return PrepareDirectory(home);

        string documents = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        if (Path.IsPathFullyQualified(documents) && !documents.Split(Path.DirectorySeparatorChar)
                .Any(part => part.StartsWith("OneDrive", PathComparison)))
        {
            try { return PrepareDirectory(Path.Combine(documents, "Kalıp Atölyesi", "Pastallar")); }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
        }
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (!Path.IsPathFullyQualified(local)) throw new IOException("Yerel pastal klasörü bulunamadı.");
        return PrepareDirectory(Path.Combine(local, "MonoDiTreeCAD", "Pastallar"));
    }

    private static DirectoryInfo PrepareDirectory(string home)
    {
        var directory = new DirectoryInfo(home);
        if (directory.FullName.StartsWith(@"\\") || new DriveInfo(directory.Root.FullName).DriveType == DriveType.Network)
            throw new IOException("Pastallar için yerel bir klasör seçin.");
        // Check before creating even the parent. The CLI itself publishes the new job directory atomically.
        string[] protectedRoots = [@"C:\WearCadfe", @"C:\HPGL", @"C:\Nester", @"C:\Nester1", @"C:\NST"];
        for (DirectoryInfo? p = directory; p != null; p = p.Parent)
            if (protectedRoots.Contains(Path.TrimEndingDirectorySeparator(p.FullName), StringComparer.OrdinalIgnoreCase) ||
                (p.Exists && p.Attributes.HasFlag(FileAttributes.ReparsePoint)))
                throw new IOException("Makine klasörleri ve yönlendirilmiş klasörler pastal için kullanılamaz.");
        directory.Create();
        return directory;
    }

    private static string NewFolder(int size, bool placedPage = false)
    {
        var directory = OutputDirectory();
        if (placedPage)
        {
            var parent = directory.Parent ?? throw new IOException("Pafta çizimleri için yerel klasör bulunamadı.");
            directory = PrepareDirectory(Path.Combine(parent.FullName, "Pafta CAD"));
        }
        string name = FormattableString.Invariant($"{DateTime.Now:yyyyMMdd-HHmmss}-EUR{size}-{Guid.NewGuid():N}");
        string folder = Path.Combine(directory.FullName, name);
        if (Path.Exists(folder)) throw new IOException("Pastal klasörü kullanımda. Yeniden deneyin.");
        return folder;
    }

    internal sealed record ReferenceWork(string Folder, string Model, int Size, double LengthMm, int Templates,
        int Quantity, string Status, string ReviewSha256, bool? ProductionApproved, bool? DeviceSent,
        bool? PhysicalFit, Dictionary<string,string> Files)
    {
        public string Label => Model switch
        {
            "elbise" => "Tek omuz elbise", "bluz" => "Dantelli bluz",
            "ceket" => "Ceket", "pantolon" => "Pantolon", _ => throw new InvalidDataException(InvalidResult)
        };
    }

    private sealed record ReferenceBatch(int Schema, string Status, string Match, string Folder, string PhotoSha256,
        int Size, bool? ProductionApproved, bool? DeviceSent, bool? PhysicalFit, ReferenceWork[] Jobs);

    internal static async Task<ReferenceWork[]> ReferenceAsync(string input, CancellationToken token)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(300));
        string folder = NewFolder(36);
        input = Path.GetFullPath(input);
        var result = await InvokeAsync(input, folder, [36], 0, 0, 0, timeout.Token, reference:true);
        var batch = result.Deserialize<ReferenceBatch>(Json);
        if (batch is not { Schema: 1, Status: "review_only", Match: "exact_sha256", Size: 36,
                           ProductionApproved: false, DeviceSent: false, PhysicalFit: false } ||
            !string.Equals(batch.Folder, folder, PathComparison) || batch.Jobs is not { Length: 1 or 2 })
            throw new InvalidDataException(InvalidResult);
        CheckFolder(folder);
        await using var stream = File.OpenRead(CheckFile(folder, "reference.json"));
        var stored = await JsonSerializer.DeserializeAsync<JsonElement>(stream, Json, timeout.Token);
        if (!JsonElement.DeepEquals(result, stored)) throw new InvalidDataException(InvalidResult);
        await VerifyHashAsync(input, batch.PhotoSha256, timeout.Token);
        string[] names = batch.Jobs.Select(j => j.Model).ToArray();
        if (names is not (["bluz"] or ["elbise"] or ["ceket","pantolon"]))
            throw new InvalidDataException("Kayıtlı modelin parça grupları uyuşmuyor.");
        foreach (var job in batch.Jobs)
        {
            if (job is not { Size:36, Status:"review_only", ProductionApproved:false, DeviceSent:false,
                             PhysicalFit:false, Templates: >0, LengthMm: >0 } || job.Quantity < job.Templates ||
                !string.Equals(Path.GetDirectoryName(Path.GetFullPath(job.Folder)), folder, PathComparison))
                throw new InvalidDataException(InvalidResult);
            CheckFolder(job.Folder);
            string reviewDir = Path.Combine(job.Folder, "inceleme");
            CheckFolder(reviewDir);
            string file = CheckFile(reviewDir, "review.tcad");
            if (!string.Equals(job.Files.GetValueOrDefault("tcad"), file, PathComparison))
                throw new InvalidDataException(InvalidResult);
            await VerifyHashAsync(file, job.ReviewSha256, timeout.Token);
            await using var metadata = File.OpenRead(CheckFile(reviewDir, "review.json"));
            var review = await JsonSerializer.DeserializeAsync<Review>(metadata, Json, timeout.Token);
            if (review is not { Status:"review_only", ProductionApproved:false, Size:36 } ||
                review.Model != job.Model || review.Templates != job.Templates ||
                review.Quantity != job.Quantity || review.ReviewSha256 != job.ReviewSha256)
                throw new InvalidDataException(InvalidResult);
            await VerifyHashAsync(CheckFile(job.Folder, "kalip.json"), review.Sha256["json"], timeout.Token);
            await VerifyHashAsync(CheckFile(job.Folder, "kalip.dxf"), review.Sha256["dxf"], timeout.Token);
        }
        return batch.Jobs;
    }

    private static Task<JsonElement> InvokeAsync(string input, string folder, int[] sizes, int length, int width, int sets,
        CancellationToken token, bool reference = false, string? component = null)
    {
        static string Number(int n) => n.ToString(CultureInfo.InvariantCulture);
        string command = reference ? "photo-review" : sizes.Length == 1 ? "photo-marker" : "photo-series";
        var args = new List<string> { input, sizes.Length == 1 ? "--size" : "--sizes",
            string.Join(",", sizes.Select(Number)), "--out", folder };
        if (component != null) args.AddRange(["--component", component]);
        if (!reference) args.AddRange(["--length-mm", Number(length), "--width-mm", Number(width), "--sets", Number(sets)]);
        return InvokeEngineAsync(command, args, token);
    }

    internal sealed record PageDrawing(string Tcad, string Sha256, string SourceMarkerSha256, int Page,
        string Model, int Size, string Material, int WidthMm, int LengthMm, int Quantity,
        bool? ProductionApproved, bool? DeviceSent);

    private readonly Dictionary<int, PageDrawing> pageDrawings = new();

    internal async Task<PageDrawing> ReadPageDrawingAsync(int page, CancellationToken token)
    {
        if (page < 1 || page > Materials.Length) throw new InvalidDataException(InvalidResult);
        if (pageDrawings.TryGetValue(page, out var saved) && File.Exists(saved.Tcad))
        {
            await RecheckAsync(token);
            string cachedFolder = Path.GetDirectoryName(saved.Tcad) ?? throw new InvalidDataException(InvalidResult);
            CheckFolder(cachedFolder);
            await VerifyHashAsync(CheckFile(cachedFolder, "pafta.tcad"), saved.Sha256, token);
            return saved;
        }
        string folder = NewFolder(Size, placedPage: true);
        var payload = await InvokeEngineAsync("marker-page-cad",
            [Folder, "--page", page.ToString(CultureInfo.InvariantCulture), "--out", folder], token);
        var drawing = payload.Deserialize<PageDrawing>(Json);
        CheckFolder(folder);
        string path = CheckFile(folder, "pafta.tcad");
        if (drawing is not { ProductionApproved: false, DeviceSent: false } ||
            !string.Equals(drawing.Tcad, path, PathComparison) ||
            !string.Equals(drawing.SourceMarkerSha256, Digests["marker.json"], StringComparison.OrdinalIgnoreCase) ||
            drawing.Page != page || drawing.Model != Model || drawing.Size != Size ||
            drawing.WidthMm != WidthMm || drawing.LengthMm != LengthsMm[page - 1] ||
            drawing.Material != Materials[page - 1] || drawing.Quantity != PageQuantities[page - 1])
            throw new InvalidDataException(InvalidResult);
        await VerifyHashAsync(path, drawing.Sha256, token);
        pageDrawings[page] = drawing;
        return drawing;
    }

    internal async Task<JsonElement> ReadPlotterProfileAsync(string profile, CancellationToken token)
    {
        var result = await InvokeEngineAsync("marker-profile", [Folder, "--profile", profile], token);
        var pages = result.GetProperty("pages");
        if (result.GetProperty("ok").ValueKind != JsonValueKind.True || pages.GetArrayLength() != PlotFiles.Length ||
            new[] { "deviceQualified", "physicalSendEnabled", "deviceSent", "productionApproved", "paperScaleVerified" }
                .Any(key => result.GetProperty(key).ValueKind != JsonValueKind.False))
            throw new InvalidDataException(InvalidResult);

        int index = 0;
        foreach (var page in pages.EnumerateArray())
        {
            if (page.GetProperty("model").GetString() != Model || page.GetProperty("size").GetInt32() != Size ||
                page.GetProperty("page").GetInt32() != index + 1 || page.GetProperty("widthMm").GetInt32() != WidthMm ||
                page.GetProperty("lengthMm").GetInt32() != LengthsMm[index] || page.GetProperty("material").GetString() != Materials[index] ||
                !string.Equals(page.GetProperty("markerSha256").GetString(), Digests["marker.json"], StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(page.GetProperty("pltSha256").GetString(), Digests[Path.GetFileName(PlotFiles[index])], StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(InvalidResult);
            index++;
        }
        return result;
    }

    internal const long MaxPhotoBytes = 36L * 1024 * 1024;

    internal static async Task<(string Digest, byte[] Png)> PreviewPhotoAsync(string file, CancellationToken token)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
        timeout.CancelAfter(TimeSpan.FromSeconds(30));
        try
        {
            // Bind the preview to the exact original bytes. Keep the file read-locked
            // until the engine has finished, then recheck it on every job launch.
            using var source = File.OpenRead(file);
            if (source.Length is < 1 or > MaxPhotoBytes)
                throw new InvalidDataException("Fotoğraf boş veya 36 MB sınırını aşıyor.");
            string digest = Convert.ToHexStringLower(await SHA256.HashDataAsync(source, timeout.Token).ConfigureAwait(false));
            var data = await InvokeEngineAsync("photo-preview", [file], timeout.Token).ConfigureAwait(false);
            int width = data.GetProperty("widthPx").GetInt32(), height = data.GetProperty("heightPx").GetInt32();
            if (width < 64 || height < 64 || (long)width * height > 32_000_000 ||
                !string.Equals(data.GetProperty("sourceSha256").GetString(), digest, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Önizleme özgün fotoğrafla eşleşmedi.");
            byte[] png = data.GetProperty("previewPngBase64").GetBytesFromBase64();
            if (png.Length is < 33 or > 4 * 1024 * 1024 ||
                !png.AsSpan(0, 8).SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }) ||
                !png.AsSpan(12, 4).SequenceEqual("IHDR"u8))
                throw new InvalidDataException("Fotoğraf önizlemesi geçersiz.");
            int w = BinaryPrimitives.ReadInt32BigEndian(png.AsSpan(16));
            int h = BinaryPrimitives.ReadInt32BigEndian(png.AsSpan(20));
            int longest = Math.Max(width, height);
            if (w < 1 || h < 1 || Math.Max(w, h) != Math.Min(850, longest) ||
                (longest <= 850 ? (w != width || h != height) : Math.Abs((long)w * height - (long)h * width) > longest))
                throw new InvalidDataException("Fotoğraf önizlemesinin ölçüleri uyuşmuyor.");
            return (digest, png);
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested)
        {
            throw new TimeoutException("Fotoğraf önizlemesi zamanında hazırlanamadı.");
        }
        catch (Win32Exception ex)
        {
            throw new IOException("Yerel fotoğraf motoru başlatılamadı. Kurulumu kontrol edin.", ex);
        }
    }

    private static async Task<JsonElement> InvokeEngineAsync(string command,
        IReadOnlyList<string> arguments, CancellationToken token)
    {
        string? root = Environment.GetEnvironmentVariable("SARTORIA_TOOL_ROOT");
        if (string.IsNullOrWhiteSpace(root)) root = Path.Combine(AppContext.BaseDirectory, "Sartoria");
        root = Path.GetFullPath(root);
        string pythonFile = Path.Combine(root, "runtime", "python.txt");
        string harness = Path.Combine(root, "agent-harness");
        string python = File.Exists(pythonFile) ? (await File.ReadAllTextAsync(pythonFile, token).ConfigureAwait(false)).Trim() : "";
        if (!Path.IsPathFullyQualified(python) || !File.Exists(python) || !Directory.Exists(harness))
            throw new IOException("Yerel fotoğraf motoru bulunamadı. Kalıp Atölyesi kurulumunu kontrol edin.");

        var start = new ProcessStartInfo(python)
        {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        start.Environment["PYTHONPATH"] = harness;
        start.Environment["PYTHONNOUSERSITE"] = "1";
        start.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
        foreach (string arg in new[] { "-P", "-B", "-X", "utf8", "-m", "cli_anything.sartoria", "--json", command })
            start.ArgumentList.Add(arg);
        foreach (string arg in arguments) start.ArgumentList.Add(arg);

        token.ThrowIfCancellationRequested();
        using var process = Process.Start(start) ?? throw new IOException("Yerel kalıp motoru başlatılamadı.");
        var output = process.StandardOutput.ReadToEndAsync(token);
        var error = process.StandardError.ReadToEndAsync(token);
        try
        {
            await Task.WhenAll(output, error, process.WaitForExitAsync(token)).WaitAsync(token).ConfigureAwait(false);
        }
        catch (OperationCanceledException)
        {
            try
            {
                process.Kill(entireProcessTree: true);
                // The phone input may be removed immediately after this task ends.
                await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(2)).ConfigureAwait(false);
            }
            catch (InvalidOperationException) { } // Already exited.
            catch (TimeoutException) { }
            catch (Win32Exception) { }
            throw;
        }
        string text = await output.ConfigureAwait(false);
        if (string.IsNullOrWhiteSpace(text))
            throw new IOException("Yerel kalıp motoru yanıt vermedi. Uygulama kurulumunu kontrol edin.");
        var response = JsonSerializer.Deserialize<Response>(text, Json) ?? throw new InvalidDataException(InvalidResult);
        if (process.ExitCode != 0 || !response.Ok)
        {
            var reason = response.Error;
            if (reason.ValueKind == JsonValueKind.Object) reason.TryGetProperty("message", out reason);
            throw new InvalidDataException(reason.ValueKind == JsonValueKind.String && !string.IsNullOrWhiteSpace(reason.GetString())
                ? reason.GetString() : "Fotoğrafı ve ölçüleri kontrol edin.");
        }
        if (response.Command != command || response.ProductionApproved != false || response.Data.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException(InvalidResult);
        return response.Data;
    }

    private static async Task<Result[]> ReadSeriesAsync(JsonElement payload, string folder, int[] sizes, CancellationToken token)
    {
        var series = payload.Deserialize<Series>(Json);
        if (series is not { Schema: 1 } || !string.Equals(series.Folder, folder, PathComparison) || series.ProductionApproved ||
            series.DeviceSent || !series.Sizes.SequenceEqual(sizes) || series.Jobs.Length != sizes.Length)
            throw new InvalidDataException(InvalidResult);
        CheckFolder(folder);
        await using var stream = File.OpenRead(CheckFile(folder, "series.json"));
        var manifest = await JsonSerializer.DeserializeAsync<JsonElement>(stream, Json, token).ConfigureAwait(false);
        if (!JsonElement.DeepEquals(payload, manifest))
            throw new InvalidDataException("Kaydedilen seri, kalıp motorunun döndürdüğü bedenlerle uyuşmuyor.");
        return series.Jobs;
    }

    private static void CheckFolder(string folder)
    {
        if (!Directory.Exists(folder) || File.GetAttributes(folder).HasFlag(FileAttributes.ReparsePoint))
            throw new InvalidDataException("Yeni pastal klasörü bulunamadı.");
    }

    private static string CheckFile(string folder, string name)
    {
        if (string.IsNullOrEmpty(name) || name is "." or ".." || name != Path.GetFileName(name) ||
            name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
            throw new InvalidDataException(InvalidResult);
        string path = Path.Combine(folder, name);
        var file = new FileInfo(path);
        if (!file.Exists || file.Length == 0 || file.Attributes.HasFlag(FileAttributes.ReparsePoint))
            throw new InvalidDataException($"Bu çalışmaya ait geçerli bir {name} dosyası bulunamadı.");
        return path;
    }

    private static HashSet<string> SourceNames(string model)
    {
        var names = new HashSet<string>(StringComparer.Ordinal)
            { "kalip.json", "kalip.dxf", "kayit.json", "fotograf.json" };
        if (model is "duzetek" or "olcupantolon" or "etek") return names;
        if (model is not ("bluz" or "elbise" or "ceket" or "pantolon"))
            throw new InvalidDataException(InvalidResult);
        names.UnionWith(["kalip.pdf", "yontemler.json", "olcu.csv"]);
        if (model == "elbise") names.Add("pafta-kontrol.json");
        return names;
    }

    private static async Task<PhotoMarkerJob> VerifyAsync(string input, string folder, Result data, CancellationToken token)
    {
        CheckFolder(folder);
        string Artifact(string key, string name) =>
            string.Equals(Path.Combine(folder, name), data.Files.GetValueOrDefault(key), PathComparison)
                ? CheckFile(folder, name) : throw new InvalidDataException(InvalidResult);
        var files = new Dictionary<string, string>
        {
            ["mobile"] = Artifact("mobile", "telefon.pdf"),
            ["pdf"] = Artifact("pdf", "pastal.pdf"), ["dxf"] = Artifact("dxf", "kalip.dxf"),
            ["tcad"] = Artifact("tcad", "review.tcad"), ["preview"] = Artifact("preview", "pastal.png"),
            ["plt"] = Artifact("plt", "pastal-01.plt")
        };
        await using var stream = File.OpenRead(Artifact("report", "marker.json"));
        var report = await JsonSerializer.DeserializeAsync<Report>(stream, Json, token).ConfigureAwait(false);
        if (report is not { Schema: 1, Status: "paper_review", ProductionApproved: false, DeviceSent: false, PhysicalFit: false }
            || report.Model != data.Model || report.PhotoSha256 != data.PhotoSha256 || report.InputMode != data.Mode || report.Size != data.Size ||
            report.LengthMm != data.LengthMm || report.WidthMm != data.WidthMm || report.Sets != data.Sets ||
            report.Quantity != data.Quantity || report.Templates != data.Templates || report.Layouts.Length != data.PlotFiles.Length)
            throw new InvalidDataException(InvalidResult);
        await using var reviewStream = File.OpenRead(CheckFile(folder, "review.json"));
        var review = await JsonSerializer.DeserializeAsync<Review>(reviewStream, Json, token).ConfigureAwait(false);
        if (review is not { Status: "review_only", ProductionApproved: false } || review.Model != data.Model ||
            review.Size != data.Size || review.Templates != data.Templates || review.Quantity != data.Quantity / data.Sets ||
            review.Sha256 == null || report.Sources == null ||
            review.Sha256.GetValueOrDefault("json") != report.Sources.GetValueOrDefault("kalip.json") ||
            review.Sha256.GetValueOrDefault("dxf") != report.Sources.GetValueOrDefault("kalip.dxf"))
            throw new InvalidDataException(InvalidResult);
        var digests = new Dictionary<string, string>
        {
            ["pastal.png"] = report.PreviewSha256, ["review.json"] = report.ReviewMetadataSha256,
            ["telefon.pdf"] = report.MobileSha256, ["pastal.pdf"] = report.PdfSha256,
            ["review.tcad"] = review.ReviewSha256
        };
        stream.Position = 0;
        digests["marker.json"] = Convert.ToHexString(await SHA256.HashDataAsync(stream, token).ConfigureAwait(false));
        await VerifyHashAsync(files["preview"], report.PreviewSha256, token).ConfigureAwait(false);
        await VerifyHashAsync(reviewStream.Name, report.ReviewMetadataSha256, token).ConfigureAwait(false);
        await VerifyHashAsync(input, report.PhotoSha256, token).ConfigureAwait(false);
        await VerifyHashAsync(files["mobile"], report.MobileSha256, token).ConfigureAwait(false);
        await VerifyHashAsync(files["pdf"], report.PdfSha256, token).ConfigureAwait(false);
        await VerifyHashAsync(files["tcad"], review.ReviewSha256, token).ConfigureAwait(false);
        // Check the complete set before opening anything named in marker.sources.
        var sources = SourceNames(data.Model);
        if (!sources.SetEquals(report.Sources.Keys)) throw new InvalidDataException(InvalidResult);
        int? circleAngle = null;
        foreach (string source in sources)
        {
            string hash = report.Sources[source];
            string path = CheckFile(folder, source);
            if (data.Model == "etek" && source == "fotograf.json")
            {
                // Read the proposal from exactly the bytes covered by the job report.
                byte[] bytes = await File.ReadAllBytesAsync(path, token).ConfigureAwait(false);
                if (!string.Equals(Convert.ToHexString(SHA256.HashData(bytes)), hash, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(InvalidResult);
                var photo = JsonSerializer.Deserialize<CirclePhoto>(bytes, Json);
                if (photo?.Decision is not { Kind: "etek", Unit: "derece" } decision ||
                    decision.Size != data.Size || photo.Trace.InputSha256 != report.PhotoSha256 ||
                    decision.Inputs.LengthMm != data.LengthMm || decision.Inputs.ArcDeg != decision.Adopted ||
                    decision.Adopted is < 120 or > 360)
                    throw new InvalidDataException(InvalidResult);
                circleAngle = decision.Adopted;
            }
            else
                await VerifyHashAsync(path, hash, token).ConfigureAwait(false);
            digests.Add(source, hash);
        }
        var plots = new string[report.Layouts.Length];
        long quantity = 0;
        for (int i = 0; i < plots.Length; i++)
        {
            var page = report.Layouts[i];
            string name = FormattableString.Invariant($"pastal-{i + 1:00}.plt");
            if (page == null || page.Plt != name || page.WidthMm != data.WidthMm || page.LengthMm is < 1 or > 4990 ||
                page.LengthMm != data.LengthsMm[i] || page.Pieces.ValueKind != JsonValueKind.Array || page.Pieces.GetArrayLength() == 0)
                throw new InvalidDataException(InvalidResult);
            if (string.IsNullOrWhiteSpace(page.Material) || page.Material.Length > 120 || page.Material.Any(char.IsControl)
                || string.IsNullOrWhiteSpace(page.PreviewSha256))
                throw new InvalidDataException(InvalidResult);
            var preview = PageImage(i + 1);
            await VerifyHashAsync(CheckFile(folder, preview), page.PreviewSha256, token).ConfigureAwait(false);
            digests[preview] = page.PreviewSha256;
            quantity += page.Pieces.GetArrayLength();
            digests[name] = page.PltSha256;
            plots[i] = CheckFile(folder, name);
            if (!string.Equals(plots[i], data.PlotFiles[i], PathComparison)) throw new InvalidDataException(InvalidResult);
            await VerifyHashAsync(plots[i], page.PltSha256, token).ConfigureAwait(false);
        }
        if (quantity != data.Quantity) throw new InvalidDataException("Pastaldaki toplam kesim adedi iş kaydıyla uyuşmuyor.");
        return new PhotoMarkerJob
        {
            Size = data.Size, CircleAngleDegrees = circleAngle, Templates = data.Templates, Quantity = data.Quantity, Model = data.Model, InputMode = data.Mode,
            Input = input, InputDigest = report.PhotoSha256, Digests = digests, PreviewDigest = report.PreviewSha256,
            ReviewDigest = review.ReviewSha256, Folder = folder, Files = files, PlotFiles = plots, LengthsMm = data.LengthsMm,
            WidthMm = data.WidthMm, PageQuantities = report.Layouts.Select(page => page.Pieces.GetArrayLength()).ToArray(),
            Materials = report.Layouts.Select(page => page.Material).ToArray()
        };
    }

    public Task RecheckAsync() => RecheckAsync(CancellationToken.None);

    internal static string ReadPlotPreview(string path, IReadOnlyDictionary<string, string> digests)
    {
        string folder = Path.GetDirectoryName(path) ?? throw new InvalidDataException(InvalidResult);
        string name = Path.GetFileName(path);
        CheckFolder(folder);
        if (!digests.TryGetValue(name, out string? expected)) throw new InvalidDataException(InvalidResult);
        using var file = File.OpenRead(CheckFile(folder, name));
        if (file.Length is <= 0 or > 64 * 1024 * 1024) throw new InvalidDataException(InvalidResult);
        // The exporter writes ASCII. Capture only the visible prefix, but hash
        // every byte from this same open handle, including the undisplayed tail.
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        byte[] buffer = new byte[64_000];
        int count = file.ReadAtLeast(buffer, buffer.Length, throwOnEndOfStream: false);
        hash.AppendData(buffer, 0, count);
        string preview = Encoding.ASCII.GetString(buffer, 0, count);
        while ((count = file.Read(buffer)) != 0)
            hash.AppendData(buffer, 0, count);
        if (!string.Equals(Convert.ToHexString(hash.GetHashAndReset()), expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException(InvalidResult);
        return preview.Replace(";", ";\r\n") +
            (file.Length > buffer.Length ? "\r\n… Önizleme ilk 64.000 karakteri gösteriyor." : "");
    }

    private async Task RecheckAsync(CancellationToken token)
    {
        CheckFolder(Folder);
        await VerifyHashAsync(Input, InputDigest, token).ConfigureAwait(false);
        foreach (var (name, digest) in Digests)
            await VerifyHashAsync(CheckFile(Folder, name), digest, token).ConfigureAwait(false);
    }

    private static async Task VerifyHashAsync(string path, string expected, CancellationToken token)
    {
        await using var file = File.OpenRead(path);
        byte[] hash = await SHA256.HashDataAsync(file, token).ConfigureAwait(false);
        if (!string.Equals(Convert.ToHexString(hash), expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException($"İşlem sırasında dosya değişti. {Path.GetFileName(path)}");
    }
}
