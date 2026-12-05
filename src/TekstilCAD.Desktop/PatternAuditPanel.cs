using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using Microsoft.Win32;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

public sealed partial class TextileToolsWindow
{
    internal Func<string?>? PatternAuditReportPickerForVerification { get; set; }

    private PatternAuditPanel CreatePatternAuditPanel() => new(() =>
    {
        if (PatternAuditReportPickerForVerification is { } pick) return pick();
        var dialog = new OpenFileDialog { Title = "KalipDenetim raporunu aç", Filter = "KalipDenetim raporu (*.json)|*.json" };
        return dialog.ShowDialog(this) == true ? dialog.FileName : null;
    }, () => workspace.Document.ImportProvenance);
}

internal sealed class PatternAuditPanel : DockPanel
{
    private readonly Button open = new() { Content = "Kalıp denetim raporu…", HorizontalAlignment = HorizontalAlignment.Left };
    private readonly TextBlock scope = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 6) };
    private readonly TextBlock counts = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 0, 8) };
    private readonly ComboBox sizes = new() { MinWidth = 80, Margin = new Thickness(8, 0, 0, 0) };
    private readonly ListBox rows = new() { DisplayMemberPath = nameof(Item.Label) };
    private readonly TextBox detail = new() { IsReadOnly = true, TextWrapping = TextWrapping.Wrap,
        VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Margin = new Thickness(8, 0, 0, 0) };
    private readonly StackPanel filter = new() { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 8) };
    private readonly Grid results = new();
    private PatternAuditReport? report;
    private sealed record Item(string Label, PatternAuditCheck Check);

    internal PatternAuditPanel(Func<string?> pick, Func<Core.DxfImportProvenance?> getDxf)
    {
        Margin = new Thickness(12);
        var controls = new StackPanel();
        controls.Children.Add(open);
        controls.Children.Add(scope);
        filter.Children.Add(new TextBlock { Text = "Rapor bedeni", VerticalAlignment = VerticalAlignment.Center });
        AutomationProperties.SetName(sizes, "Rapor bedeni");
        filter.Children.Add(sizes);
        controls.Children.Add(filter);
        controls.Children.Add(counts);
        SetDock(controls, Dock.Top);
        Children.Add(controls);
        results.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(2, GridUnitType.Star) });
        results.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(3, GridUnitType.Star) });
        AutomationProperties.SetName(rows, "Bedene ait kontrol kayıtları");
        AutomationProperties.SetName(detail, "Kontrol ayrıntıları");
        AutomationProperties.SetLiveSetting(scope, AutomationLiveSetting.Polite);
        Grid.SetColumn(detail, 1);
        results.Children.Add(rows);
        results.Children.Add(detail);
        Children.Add(results);
        Clear("KalipDenetim C# 2.2.1 veya 2.3.0 ile oluşturulan report.json dosyasını seçin.");
        sizes.SelectionChanged += (_, _) => ShowSize();
        rows.SelectionChanged += (_, _) => ShowDetail();
        open.Click += async (_, _) =>
        {
            var path = pick();
            if (path is null) return;
            var dxf = getDxf();
            Clear("Rapor okunuyor…");
            open.IsEnabled = false;
            try
            {
                report = await Task.Run(() => PatternAuditReport.Load(path, dxf?.SourceSha256, dxf?.SourceByteLength));
                var notice = $"Model {report.Model}  ·  Revizyon {report.Revision}  ·  KalipDenetim {report.EngineVersion}  ·  {report.CreatedAt.ToLocalTime():dd.MM.yyyy HH:mm zzz}\n" +
                    "Açık çizimle girdi eşleşmesi doğrulanmadı. Sonuçlar raporun oluşturulduğu tarihe aittir. Sonraki değişiklikler izlenmez.\n" +
                    "Fiziksel prova ve üretim onayı verilmedi.";
                if (report.ChangedDuringRun) notice += "\nDenetim sırasında girdiler değişti. Etkilenen kontroller güncelliğini yitirdi.";
                if (report.RefreshFailed) notice += "\nMotor kaynakları yenileyemedi. Bu çalıştırmanın sonuçları güncelliğini yitirdi.";
                SetNotice(notice);
                filter.Visibility = results.Visibility = Visibility.Visible;
                sizes.ItemsSource = report.Sizes;
                sizes.SelectedIndex = 0;
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or System.Security.SecurityException)
            {
                Clear(ex is InvalidDataException ? ex.Message : "Seçtiğiniz rapor dosyası açılamadı. Dosyaya erişimi kontrol edin.");
            }
            finally { open.IsEnabled = true; }
        };
    }

    private void Clear(string notice)
    {
        report = null;
        sizes.ItemsSource = null;
        rows.ItemsSource = null;
        detail.Clear();
        counts.Text = "";
        filter.Visibility = results.Visibility = Visibility.Collapsed;
        SetNotice(notice);
    }

    private void SetNotice(string notice)
    {
        scope.Text = notice;
        AutomationProperties.SetName(scope, notice);
        if (System.Windows.Automation.Peers.UIElementAutomationPeer.FromElement(scope) is { } peer)
            peer.RaiseAutomationEvent(System.Windows.Automation.Peers.AutomationEvents.LiveRegionChanged);
    }

    private void ShowSize()
    {
        if (report is null || sizes.SelectedItem is not string size) return;
        var scoped = report.Checks.Where(c => c.Size == size).ToArray();
        var digital = scoped.Where(c => !c.IsPhysical && !c.IsStale).ToArray();
        counts.Text = $"Beden {size} dijital kayıtları · {digital.Count(c => c.Status == "pass")} geçti, " +
            $"{digital.Count(c => c.Status == "fail")} başarısız, {digital.Count(c => c.Status == "blocked")} tamamlanamadı, " +
            $"{scoped.Count(c => !c.IsPhysical && c.IsStale)} eski kayıt. " +
            (scoped.Any(c => c.IsPhysical) ? "Fiziksel prova kaydı bekleniyor." : "Fiziksel prova kontrolü bu beden için rapora dahil edilmemiş.");
        rows.ItemsSource = scoped
            .Select(c => new Item($"{NameOf(c.Check)} · {Status(c)}", c)).ToList();
        rows.SelectedIndex = 0;
    }

    private void ShowDetail()
    {
        if (rows.SelectedItem is not Item item || report is null) { detail.Clear(); return; }
        var c = item.Check;
        string source = c.MatchesHistoricalDxf
            ? "Rapor açılırken projede kayıtlı DXF kaynağının SHA-256 özeti ve bayt sayısı bu kontrolün bir DXF girdisiyle eşleşti."
            : "Bu kontrol için projede kayıtlı bir DXF kaynağıyla eşleşme gösterilemedi.";
        string description = (c.IsPhysical ? "Fiziksel prova" : "Dijital kontrol") + $" · {c.Check}\n" +
            $"{report.Model} / {report.Revision} / Beden {c.Size}\n{Status(c)}\n\n{c.Message}\n\n{source}\n" +
            $"Raporda kayıtlı girdi imzası (SHA-256)\n{c.InputSignature}";
        if (c.Issues.Count != 0)
        {
            var findings = new System.Text.StringBuilder();
            foreach (string issue in c.Issues)
            {
                if (findings.Length + issue.Length > 65536) { findings.AppendLine("Kalan bulgular özgün rapordadır."); break; }
                findings.AppendLine(issue);
            }
            description += "\n\nBulgular\n" + findings;
        }
        if (c.IsStale || c.HasUnreadableSource) description += "\n\nMotorun kaydettiği durum: " + c.RecordedStatus;
        if (c.HasUnreadableSource) description += "\nMotor bu kontroldeki en az bir girdi için SHA-256 özeti kaydedememiş.";
        if (c.NumericMetrics.Count != 0)
        {
            description += "\n\nRaporun sayısal değerleri\n" + string.Join("\n", c.NumericMetrics.Take(PatternAuditCheck.MaximumDisplayedMetrics));
            if (c.NumericMetrics.Count > PatternAuditCheck.MaximumDisplayedMetrics)
                description += "\nİlk 80 sayısal değer gösteriliyor. Tam liste özgün rapordadır.";
        }
        detail.Text = description;
        detail.ScrollToHome();
    }

    private static string Status(PatternAuditCheck check) => check.IsStale ? "Kayıt güncelliğini yitirdi"
        : check.IsPhysical ? "Prova kaydı bekleniyor"
        : check.Status switch { "pass" => "Geçti", "fail" => "Başarısız", _ => "Denetim tamamlanamadı" };

    private static string NameOf(string check) => check switch
    {
        "model-requirements" => "Model gereksinimleri", "identity-body" => "Model ve beden",
        "topology" => "Kontur topolojisi", "seam-segments" => "Dikiş eşleşmeleri",
        "finished-targets" => "Bitmiş ölçüler", "design-details" => "Tasarım ayrıntıları",
        "notches-direction" => "Çıtlar ve yön", "point-types" => "Nokta türleri",
        "allowances" => "Dikiş payları", "native-curve" => "Kaynak eğriler",
        "folded-truing" => "Kat kapanışları", "piece-inventory" => "Parça listesi",
        "methods-fabric" => "Yöntem ve kumaş", "physical-fit" => "Fiziksel prova",
        "native-export" => "Yerel dışa aktarım", "native-annotations" => "Yerel çizim işaretleri",
        "legacy-record" => "Arşiv kaydı", _ => check
    };
}
