using System.IO;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Media;
using Microsoft.Win32;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Desktop;

public sealed partial class TextileToolsWindow
{
    internal Func<string?>? PatternAuditReportPickerForVerification { get; set; }

    private PatternAuditPanel CreatePatternAuditPanel()
    {
        var panel = new PatternAuditPanel(() =>
        {
            if (PatternAuditReportPickerForVerification is { } pick) return pick();
            var dialog = new OpenFileDialog { Title = "KalipDenetim raporunu aç", Filter = "KalipDenetim raporu (*.json)|*.json" };
            return dialog.ShowDialog(this) == true ? dialog.FileName : null;
        }, () => workspace.Document);
        void InvalidateDrawing() => panel.InvalidateIfChanged(workspace.Document);
        workspace.DrawingRefreshed += InvalidateDrawing;
        Closed += (_, _) => workspace.DrawingRefreshed -= InvalidateDrawing;
        return panel;
    }
}

internal sealed class PatternAuditPanel : DockPanel
{
    private readonly Button open = new() { Content = "Kalıp denetim raporu…", VerticalAlignment = VerticalAlignment.Center };
    private readonly TextBlock scope = new() { FontSize = 19, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis };
    private readonly TextBlock metadata = new() { FontSize = 12, Foreground = StudioTheme.Muted, TextWrapping = TextWrapping.Wrap };
    private readonly TextBlock context = new() { FontSize = 12, Foreground = StudioTheme.Muted, TextWrapping = TextWrapping.Wrap };
    private readonly TextBlock counts = new() { VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap };
    private readonly ComboBox sizes = new() { Width = 76, Margin = new Thickness(8, 0, 16, 0) };
    private readonly ListBox rows = new() { Background = Brushes.Transparent, BorderThickness = new Thickness(0), Padding = new Thickness(0) };
    private readonly TextBox detail = new() { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap,
        Background = StudioTheme.Surface, Foreground = StudioTheme.Text, BorderThickness = new Thickness(1), BorderBrush = StudioTheme.GridLine,
        Padding = new Thickness(10, 6, 10, 6), VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
    private readonly TextBlock checkTitle = new() { FontSize = 17, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap };
    private readonly TextBlock checkStatus = new() { FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap };
    private readonly Border filter = new() { Background = StudioTheme.Raised, CornerRadius = new CornerRadius(5),
        Padding = new Thickness(10, 3, 10, 3), Margin = new Thickness(0, 8, 0, 8) };
    private readonly Grid results = new();
    private PatternAuditReport? report;

    private Core.ProjectDocument? reportDocument;
    internal void InvalidateIfChanged(Core.ProjectDocument current)
    {
        // Transactions replace the owned document, while selection changes keep it.
        if (reportDocument is not null && !ReferenceEquals(reportDocument, current))
            Clear("Çizim değişti", "Önceki rapor kapatıldı. Güncel çizime ait denetim raporunu açın.");
    }

    internal PatternAuditPanel(Func<string?> pick, Func<Core.ProjectDocument> getDocument)
    {
        Margin = new Thickness(12);
        var header = new DockPanel();
        SetDock(header, Dock.Top);
        Children.Add(header);
        SetDock(open, Dock.Right);
        open.Margin = new Thickness(12, 0, 0, 0);
        header.Children.Add(open);
        var identity = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
        identity.Children.Add(scope);
        identity.Children.Add(metadata);
        header.Children.Add(identity);

        var selector = new DockPanel();
        filter.Child = selector;
        var sizeLabel = new TextBlock { Text = "Rapor bedeni", FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center };
        selector.Children.Add(sizeLabel);
        AutomationProperties.SetName(sizes, "Rapor bedeni");
        AutomationProperties.SetLabeledBy(sizes, sizeLabel);
        selector.Children.Add(sizes);
        selector.Children.Add(counts);
        SetDock(filter, Dock.Top);
        Children.Add(filter);

        context.Margin = new Thickness(0, 8, 0, 0);
        SetDock(context, Dock.Bottom);
        Children.Add(context);
        results.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star), MaxWidth = 250 });
        results.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(2.5, GridUnitType.Star) });
        AutomationProperties.SetName(rows, "Bedene ait kontrol kayıtları");
        AutomationProperties.SetName(detail, "Kontrol ayrıntıları");
        AutomationProperties.SetHelpText(detail, "Bulguları, rapor ölçülerini ve kaynak kaydını okuyabilir ve kopyalayabilirsiniz.");
        AutomationProperties.SetLiveSetting(scope, AutomationLiveSetting.Polite);
        var list = new DockPanel { Margin = new Thickness(0, 0, 12, 0) };
        var listHeading = new TextBlock { Text = "Kontrol kayıtları", FontWeight = FontWeights.SemiBold, Foreground = StudioTheme.Muted, Margin = new Thickness(4, 2, 0, 5) };
        SetDock(listHeading, Dock.Top);
        list.Children.Add(listHeading);
        list.Children.Add(rows);
        results.Children.Add(list);

        var reading = new DockPanel();
        var selected = new DockPanel { Margin = new Thickness(0, 0, 0, 6) };
        SetDock(checkStatus, Dock.Right);
        checkStatus.VerticalAlignment = VerticalAlignment.Center;
        checkStatus.Margin = new Thickness(10, 0, 0, 0);
        selected.Children.Add(checkStatus);
        selected.Children.Add(checkTitle);
        SetDock(selected, Dock.Top);
        reading.Children.Add(selected);
        reading.Children.Add(detail);
        Grid.SetColumn(reading, 1);
        results.Children.Add(reading);
        Children.Add(results);
        Clear("Kalıp denetimi", "KalipDenetim C# 2.2.1, 2.3.0 veya 2.3.1 ile oluşturulan report.json dosyasını seçin.");
        sizes.SelectionChanged += (_, _) => ShowSize();
        rows.SelectionChanged += (_, _) => ShowDetail();
        open.Click += async (_, _) =>
        {
            var path = pick();
            if (path is null) return;
            var document = getDocument();
            var dxf = document.ImportProvenance;
            Clear("Rapor okunuyor…", "");
            open.IsEnabled = false;
            try
            {
                var loaded = await Task.Run(() => PatternAuditReport.Load(path, dxf?.SourceSha256, dxf?.SourceByteLength, requireDxfContext: true));
                reportDocument = document;
                InvalidateIfChanged(getDocument());
                if (reportDocument is null) return;
                report = loaded;
                metadata.Text = $"KalipDenetim {report.EngineVersion}  ·  {report.CreatedAt.ToLocalTime():dd.MM.yyyy HH:mm zzz}";
                if (report.ChangedDuringRun) metadata.Text += "  ·  Denetim sırasında değişen girdilere ait kayıtlar güncelliğini yitirdi.";
                if (report.RefreshFailed) metadata.Text += "  ·  Kaynaklar yenilenemedi. Bu çalıştırmanın kayıtları güncelliğini yitirdi.";
                metadata.Foreground = report.ChangedDuringRun || report.RefreshFailed ? StudioTheme.Warning : StudioTheme.Muted;
                context.Text = "Sonuçlar rapor tarihine aittir. Beden ve revizyon rapora aittir. Açık çizimin tamamıyla eşleşme doğrulanmadı. Fiziksel prova ve üretim onayı verilmedi.";
                context.Visibility = Visibility.Visible;
                SetNotice($"Model {report.Model}  ·  Revizyon {report.Revision}", metadata.Text + ". " + context.Text);
                filter.Visibility = results.Visibility = Visibility.Visible;
                sizes.ItemsSource = report.Sizes;
                sizes.SelectedIndex = 0;
            }
            catch (Exception ex) when (ex is InvalidDataException or IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException or System.Security.SecurityException)
            {
                Clear(ex is InvalidDataException ? ex.Message : "Seçtiğiniz rapor dosyası açılamadı. Dosyaya erişimi kontrol edin.", "");
                scope.Foreground = StudioTheme.Danger;
                scope.TextWrapping = TextWrapping.Wrap;
            }
            finally { open.IsEnabled = true; }
        };
    }

    private void Clear(string notice, string instruction)
    {
        reportDocument = null;
        report = null;
        sizes.ItemsSource = null;
        rows.Items.Clear();
        detail.Clear();
        counts.Text = "";
        AutomationProperties.SetName(counts, "");
        checkTitle.Text = checkStatus.Text = context.Text = "";
        metadata.Text = instruction;
        metadata.Foreground = StudioTheme.Muted;
        scope.Foreground = StudioTheme.Text;
        scope.TextWrapping = TextWrapping.NoWrap;
        context.Visibility = Visibility.Collapsed;
        filter.Visibility = results.Visibility = Visibility.Collapsed;
        SetNotice(notice, instruction);
    }

    private void SetNotice(string notice, string information)
    {
        scope.Text = notice;
        scope.ToolTip = notice;
        AutomationProperties.SetName(scope, (notice + ". " + information).TrimEnd());
        if (System.Windows.Automation.Peers.UIElementAutomationPeer.FromElement(scope) is { } peer)
            peer.RaiseAutomationEvent(System.Windows.Automation.Peers.AutomationEvents.LiveRegionChanged);
    }

    private void ShowSize()
    {
        if (report is null || sizes.SelectedItem is not string size) return;
        var scoped = report.Checks.Where(c => c.Size == size).ToArray();
        var digital = scoped.Where(c => !c.IsPhysical && !c.IsStale).ToArray();
        counts.Text = $"Rapor özeti  ·  {digital.Count(c => c.Status == "fail")} başarısız  ·  {digital.Count(c => c.Status == "blocked")} tamamlanamadı  ·  " +
            $"{digital.Count(c => c.Status == "pass")} geçti  ·  {scoped.Count(c => !c.IsPhysical && c.IsStale)} eski kayıt";
        counts.Text += scoped.Any(c => c.IsPhysical) ? "  ·  Prova kaydı bekleniyor." : "  ·  Fiziksel prova rapora dahil edilmemiş.";
        AutomationProperties.SetName(counts, $"Beden {size} dijital kontrol özeti. {counts.Text}");
        rows.Items.Clear();
        // Keep the engine's order within each status, with actionable digital findings first.
        foreach (var check in scoped.OrderBy(c => c.IsPhysical ? 4 : c.IsStale ? 1 : c.Status switch { "fail" => 0, "blocked" => 2, _ => 3 }))
        {
            var label = NameOf(check.Check);
            var status = Status(check);
            var lines = new StackPanel();
            lines.Children.Add(new TextBlock { Text = label, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap });
            var row = new ListBoxItem { Content = lines, Tag = check, Padding = new Thickness(8, 4, 8, 4) };
            var statusStyle = new Style(typeof(TextBlock));
            statusStyle.Setters.Add(new Setter(TextBlock.ForegroundProperty, StatusBrush(check)));
            var selected = new DataTrigger { Binding = new Binding(nameof(ListBoxItem.IsSelected)) { Source = row }, Value = true };
            selected.Setters.Add(new Setter(TextBlock.ForegroundProperty, StudioTheme.Text));
            statusStyle.Triggers.Add(selected);
            lines.Children.Add(new TextBlock { Text = status, FontSize = 12, Style = statusStyle, TextWrapping = TextWrapping.Wrap });
            AutomationProperties.SetName(row, $"{label} · {status}");
            TextSearch.SetText(row, label);
            rows.Items.Add(row);
        }
        rows.SelectedIndex = 0;
    }

    private void ShowDetail()
    {
        if (rows.SelectedItem is not ListBoxItem { Tag: PatternAuditCheck c } || report is null)
        {
            checkTitle.Text = checkStatus.Text = "";
            detail.Clear();
            return;
        }
        checkTitle.Text = NameOf(c.Check);
        checkStatus.Text = Status(c);
        checkStatus.Foreground = StatusBrush(c);
        string source = c.DxfContextConflict
            ? "DXF kaynağı uyuşmuyor veya açık çizimde doğrulanabilir kaynak eksik."
            : c.MatchesHistoricalDxf
            ? "Rapor açılırken projede kayıtlı DXF kaynağının SHA-256 özeti ve bayt sayısı bu kontrolün bir DXF girdisiyle eşleşti."
            : "Bu kontrol için projede kayıtlı bir DXF kaynağıyla eşleşme gösterilemedi.";
        var description = new System.Text.StringBuilder();
        if (c.IsStale || c.HasUnreadableSource) description.AppendLine("Motorun kaydettiği durum: " + c.RecordedStatus);
        if (c.HasUnreadableSource) description.AppendLine("Motor bu kontroldeki en az bir girdi için SHA-256 özeti kaydedememiş.");
        if (c.Issues.Count != 0)
        {
            foreach (string issue in c.Issues)
            {
                if (description.Length + issue.Length > 65536) { description.AppendLine("Kalan bulgular özgün rapordadır."); break; }
                description.AppendLine(issue);
            }
        }
        description.AppendLine(c.Message);
        if (c.NumericMetrics.Count != 0)
        {
            description.AppendLine().AppendLine("Raporun sayısal değerleri");
            foreach (string metric in c.NumericMetrics.Take(PatternAuditCheck.MaximumDisplayedMetrics)) description.AppendLine(metric);
            if (c.NumericMetrics.Count > PatternAuditCheck.MaximumDisplayedMetrics)
                description.AppendLine("İlk 80 sayısal değer gösteriliyor. Tam liste özgün rapordadır.");
        }
        description.AppendLine().AppendLine("Kaynak kaydı")
            .AppendLine($"{report.Model} / {report.Revision} / Beden {c.Size}  ·  {c.Check}  ·  {Status(c)}")
            .AppendLine(source)
            .AppendLine("Raporda kayıtlı girdi imzası (SHA-256)")
            .Append(c.InputSignature);
        detail.Text = description.ToString();
        detail.ScrollToHome();
    }

    private static Brush StatusBrush(PatternAuditCheck check) => check.IsStale || check.HasUnreadableSource ? StudioTheme.Warning
        : check.IsPhysical ? StudioTheme.Muted : check.Status switch
        {
            "fail" => StudioTheme.Danger, "pass" => StudioTheme.Muted, _ => StudioTheme.Warning
        };

    private static string Status(PatternAuditCheck check) => check.DxfContextConflict ? "DXF kaynağı uyuşmuyor veya eksik"
        : check.IsStale ? "Kayıt güncelliğini yitirdi"
        : check.IsPhysical ? "Prova kaydı bekleniyor"
        : check.Status switch { "pass" => "Raporda geçti", "fail" => "Başarısız", _ => "Denetim tamamlanamadı" };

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
