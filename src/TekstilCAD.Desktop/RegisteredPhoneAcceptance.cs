using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

// Called on the hidden verification STA after the normal desktop photo journeys.
internal static class RegisteredPhoneAcceptance
{
    private const string Catalog = "e627929ba63360ff18d2c70df96248342c795f5cbeeb17b19f124e398855985b";
    private const string Suit = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a";
    private const string Blouse = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a";
    private const string Dress = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5";

    internal static void Check(PhotoMarkerWindow window, string directory, string output, List<string> checks)
    {
        window.Dispatcher.VerifyAccess();
        Require(Thread.CurrentThread.GetApartmentState() == ApartmentState.STA, "STA kabulü gerekli.");
        var engine = Environment.GetEnvironmentVariable("SARTORIA_TOOL_ROOT");
        if (string.IsNullOrWhiteSpace(engine)) engine = Path.Combine(AppContext.BaseDirectory, "Sartoria");
        var workspace = Environment.GetEnvironmentVariable("SARTORIA_WORKSPACE") ??
                        File.ReadAllText(Path.Combine(engine, "runtime", "workspace.txt")).Trim();
        Require(Path.IsPathFullyQualified(workspace), "Kayıtlı fotoğraf çalışma alanı eksik.");
        var catalogPath = Path.Combine(workspace, "work", "kalip-ustalik", "foto-kaynak", "baglar.json");
        byte[] bytes = File.ReadAllBytes(catalogPath);
        Require(Convert.ToHexStringLower(SHA256.HashData(bytes)) == Catalog, "Başvuru kataloğu değişti.");
        using var catalog = JsonDocument.Parse(bytes);
        var sources = new Dictionary<string, ProjectFileVersion>();
        foreach (var item in catalog.RootElement.GetProperty("items").EnumerateArray())
        {
            var version = ProjectStorage.CaptureVersion(item.GetProperty("path").GetString()!);
            string digest = item.GetProperty("sha256").GetString()!;
            Require(string.Equals(version.Sha256, digest, StringComparison.OrdinalIgnoreCase),
                "Katalogdaki fotoğraf beklenen özgün dosya değil.");
            sources.Add(digest, version);
        }

        T Control<T>(string name) where T : FrameworkElement => window.FindName(name) as T ??
            throw new InvalidOperationException($"Kayıtlı iPhone kabul denetimi eksik {name}");
        var path = Control<TextBox>("PhotoPath");
        var image = Control<Image>("Photo");
        var component = Control<ComboBox>("SuitComponent");
        var options = Control<FrameworkElement>("SuitOptions");
        var status = Control<TextBlock>("Status");
        var generate = Control<Button>("Generate");
        var active = Control<ComboBox>("ResultSize");
        var preview = Control<Image>("Preview");
        var actions = new[] { "OpenPdf", "OpenMobile", "OpenPlt", "OpenDxf", "OpenTcad", "OpenFolder" }
            .Select(Control<Button>).ToArray();
        var jobs = Directory.GetFileSystemEntries(output).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var requests = Directory.CreateDirectory(Path.Combine(directory, "registered-phone")).FullName;

        void Import(string name, string payload)
        {
            string request = Path.Combine(requests, name + ".json");
            using (var writer = new StreamWriter(new FileStream(request, FileMode.CreateNew, FileAccess.Write)))
                writer.Write(payload);
            window.ImportPhotoFile(request);
            PhotoMarkerAcceptance.WaitForPhotoPreview(window);
            window.Dispatcher.Invoke(() => { }, DispatcherPriority.ContextIdle);
            Require(!Application.Current.Windows.Cast<Window>().Any(w => w.IsVisible) &&
                    active.Items.Count == 0 && preview.Source == null && actions.All(b => !b.IsEnabled) &&
                    Control<Button>("Quality").Visibility != Visibility.Visible && !Control<Button>("Zoom").IsEnabled &&
                    Control<Button>("CancelJob").Visibility != Visibility.Visible &&
                    jobs.SetEquals(Directory.GetFileSystemEntries(output)) && File.ReadAllText(request) == payload,
                $"İstek açılırken eski sonuç kaldı, otomatik üretim başladı veya dosya değişti ({name}).");
        }

        static string Request(string hash, int mm, string? choice, int width = 1500, int sets = 1)
        {
            var fields = new Dictionary<string, object>
            {
                ["schema"] = 1, ["kind"] = "registered_photo_request", ["sizes"] = new[] { 36 },
                ["lengthMm"] = mm, ["widthMm"] = width, ["sets"] = sets, ["sourceSha256"] = hash
            };
            if (choice != null) fields.Add("component", choice);
            return JsonSerializer.Serialize(fields);
        }

        void Valid(string name, string hash, int mm, string? choice, int width = 1500, int sets = 1)
        {
            Import(name, Request(hash, mm, choice, width, sets));
            int index = choice switch { "ceket" => 0, "pantolon" => 1, _ => -1 };
            Require(generate.IsEnabled && image.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                    string.Equals(path.Text, sources[hash].FullPath, StringComparison.OrdinalIgnoreCase) &&
                    Control<ComboBox>("EurSize").SelectedItem as string == "36" &&
                    Control<TextBox>("ExtraSizes").Text.Length == 0 && Control<TextBox>("LengthMm").Text == mm.ToString() &&
                    Control<TextBox>("WidthMm").Text == width.ToString() && Control<TextBox>("Sets").Text == sets.ToString() &&
                    component.SelectedIndex == index && options.Visibility == (choice == null ? Visibility.Collapsed : Visibility.Visible),
                $"İstek yerel özgün fotoğrafı, bileşeni veya ölçüleri getirmedi ({name}).");
        }

        void Reject(string name, string payload)
        {
            Import(name, payload);
            Require(path.Text.Length == 0 && image.Source == null && component.SelectedIndex == -1 &&
                    options.Visibility == Visibility.Collapsed && !string.IsNullOrWhiteSpace(status.Text),
                $"Hatalı kayıtlı iPhone isteği kabul edildi veya eski fotoğraf kaldı ({name}).");
        }

        Control<ComboBox>("EurSize").SelectedItem = "38";
        Control<TextBox>("ExtraSizes").Text = "40,42";
        Valid("jacket", Suit, 620, "ceket", 1460, 2);
        Reject("unknown", Request(new string('a', 64), 620, "ceket"));
        Valid("blouse", Blouse, 700, null);
        Reject("wrong-component", Request(Blouse, 700, "ceket"));
        Valid("dress", Dress, 1100, null);
        Reject("multiple-sizes", Request(Dress, 1100, null).Replace("[36]", "[36,38]"));
        Reject("ambiguous", Request(Suit, 1120, null));
        Reject("wrong-length", Request(Suit, 620, "pantolon"));
        Reject("extra-field", Request(Suit, 620, "ceket")[..^1] + ",\"command\":\"export\"}");
        Valid("trousers", Suit, 1120, "pantolon");
        Require(generate.Visibility == Visibility.Visible && generate.ActualWidth > 0 && generate.ActualHeight > 0,
            "Normal pastal hazırlama düğmesine erişilemiyor.");
        generate.RaiseEvent(new RoutedEventArgs(Button.ClickEvent, generate));
        WaitForJob(generate);
        Require(actions.All(b => b.IsEnabled) && active.Items.Count == 1 && active.SelectedItem as string == "36" &&
                preview.Source is BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } &&
                Control<Button>("Quality") is { IsEnabled: true, Visibility: Visibility.Visible },
            "İstekten gerçek pastal üretilemedi. " + status.Text);
        string folder = Directory.GetDirectories(output).Single(d => !jobs.Contains(d));
        jobs.Add(folder);
        var marker = ProjectStorage.CaptureVersion(Path.Combine(folder, "marker.json"));
        using var document = JsonDocument.Parse(File.ReadAllBytes(marker.FullPath));
        var job = document.RootElement;
        Require(job.GetProperty("model").GetString() == "pantolon" && job.GetProperty("component").GetString() == "pantolon" &&
                job.GetProperty("inputMode").GetString() == "saved" && job.GetProperty("photoSha256").GetString() == Suit &&
                job.GetProperty("size").GetInt32() == 36 && job.GetProperty("lengthMm").GetInt32() == 1120 &&
                job.GetProperty("widthMm").GetInt32() == 1500 && job.GetProperty("sets").GetInt32() == 1 &&
                job.GetProperty("templates").GetInt32() == 3 && job.GetProperty("quantity").GetInt32() == 5 &&
                job.GetProperty("quality").GetProperty("checks").GetArrayLength() == 13 &&
                job.GetProperty("status").GetString() == "paper_review" && !job.GetProperty("productionApproved").GetBoolean() &&
                !job.GetProperty("deviceSent").GetBoolean() && !job.GetProperty("physicalFit").GetBoolean(),
            "Üretilen iş kayıtlı pantolon isteğine ait değil.");
        Reject("path-after-success", Request(Suit, 1120, "pantolon")[..^1] + ",\"path\":\"other.png\"}");
        Require(ProjectStorage.CaptureVersion(marker.FullPath) == marker &&
                sources.Values.All(original => ProjectStorage.CaptureVersion(original.FullPath) == original) &&
                File.ReadAllBytes(catalogPath).AsSpan().SequenceEqual(bytes),
            "İstek açıldığında özgün fotoğraf, katalog veya üretilen kayıt değişti.");
        checks.Add("registered-phone-request-import-reject-and-generate");
    }

    private static void WaitForJob(Button generate)
    {
        if (generate.IsEnabled) return;
        var frame = new DispatcherFrame();
        var timeout = Stopwatch.StartNew();
        var timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(30) };
        timer.Tick += (_, _) => { if (generate.IsEnabled || timeout.Elapsed >= TimeSpan.FromSeconds(305)) frame.Continue = false; };
        timer.Start();
        try { Dispatcher.PushFrame(frame); }
        finally { timer.Stop(); }
        Require(generate.IsEnabled, "Kayıtlı iPhone isteği süre sınırını aştı.");
    }

    private static void Require(bool valid, string problem)
    {
        if (!valid) throw new InvalidOperationException(problem);
    }
}
