using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Threading;
using TekstilCAD.Core;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

internal static partial class SimpleViewVerification
{
    private static void VerifyAuditEntry(List<string> checks) => WithFresh(window =>
    {
        Simple(window, false);
        var piece = new PatternPiece { Name = "Ön", Closed = true, Points = [new(0,0), new(100,0), new(100,150), new(0,150)] };
        var digest = new string('a', 64);
        window.LoadDocument(new ProjectDocument { Pieces = [piece], ImportProvenance = new DxfImportProvenance
        {
            SourceFileName = "on.dxf", SourceSha256 = digest, SourceByteLength = 42, MillimetersPerUnit = 1, PieceIds = [piece.Id]
        } });
        window.Select(piece.Id);
        var before = window.Document.Clone();
        var tools = new TextileToolsWindow(window);
        try
        {
            var tabs = Logical<TabControl>((FrameworkElement)tools.Content).Single();
            var contour = tabs.Items.OfType<TabItem>().Single(t => t.Header?.ToString()?.Contains("Kontur düzenleme") == true);
            tabs.SelectedItem = contour;
            var net = Logical<CheckBox>((DependencyObject)contour.Content).Single(x => Equals(x.Content, "Seçili konturun düz kenarlı ve dikiş paysız olduğunu kontrol ettim."));
            var preview = Logical<Button>((DependencyObject)contour.Content).Single(x => Equals(x.Content, "Kenar paylarını önizle…"));
            var input = Logical<TextBox>((DependencyObject)contour.Content).Single(x => AutomationProperties.GetName(x) == "Kenar payları · mm, noktalı virgülle ayırın");
            var guarded = !preview.IsEnabled;
            input.Text = "0;10;20;10";
            net.IsChecked = true;
            Check(guarded && preview.IsEnabled && DocumentSession.ContentEquals(before, window.Document),
                "Contour workshop requires the net contour confirmation before per-edge allowance preview", checks);

            var audit = tabs.Items.OfType<TabItem>().Single(t => t.Header?.ToString()?.Contains("Kalıp denetimi") == true);
            tabs.SelectedItem = audit;
            var entry = Logical<Button>((DependencyObject)audit.Content).Single(x => Equals(x.Content, "Kalıp denetim raporu…"));
            var picks = 0;
            tools.PatternAuditReportPickerForVerification = () => { picks++; return null; };
            Click(entry);
            Check(picks == 1 && DocumentSession.ContentEquals(before, window.Document),
                "Cancelling the pattern audit report picker preserves the current drawing", checks);
            VerifyAuditContent(tools, (DependencyObject)audit.Content, entry, digest, checks);
            Check(DocumentSession.ContentEquals(before, window.Document) && window.Selected?.Id == piece.Id,
                "Reading reports and changing report sizes preserve the drawing, selection and historical source", checks);
        }
        finally { tools.Close(); }
    });

    private static void VerifyAuditContent(TextileToolsWindow tools, DependencyObject panel, Button entry, string digest, List<string> checks)
    {
        var sizes = Logical<ComboBox>(panel).Single(box => AutomationProperties.GetName(box) == "Rapor bedeni");
        var rows = Logical<ListBox>(panel).Single(box => AutomationProperties.GetName(box) == "Bedene ait kontrol kayıtları");
        var detail = Logical<TextBox>(panel).Single(box => AutomationProperties.GetName(box) == "Kontrol ayrıntıları");
        var scope = Logical<TextBlock>(panel).Single(block => AutomationProperties.GetLiveSetting(block) == AutomationLiveSetting.Polite);
        var path = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(ReportPath))!, $"audit-ui-{Guid.NewGuid():N}.json");
        var previousContext = SynchronizationContext.Current;
        try
        {
            SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(tools.Dispatcher));
            tools.PatternAuditReportPickerForVerification = () => path;
            void OpenReport(string json)
            {
                File.WriteAllText(path, json);
                Click(entry);
                PumpUntil(() => entry.IsEnabled);
            }

            OpenReport(AuditSample(path, digest, "2.3.1-csharp"));
            Check(AutomationProperties.GetName(scope).Contains("2.3.1-csharp", StringComparison.Ordinal) &&
                Equals(sizes.SelectedItem, "36") && rows.Items.Count == 2 &&
                detail.Text.Contains("36 referans ölçümü", StringComparison.Ordinal) &&
                detail.Text.Contains("bir DXF girdisiyle eşleşti", StringComparison.Ordinal),
                "Opening a 2.3.1 audit report preserves its engine version, measurement and DXF match", checks);
            OpenReport(AuditSample(path, digest, "2.3.2-csharp"));
            Check(sizes.Items.Count == 0 && rows.Items.Count == 0 && detail.Text.Length == 0 &&
                scope.Text.Contains("2.3.1", StringComparison.Ordinal) && !scope.Text.Contains("deneme", StringComparison.Ordinal),
                "An unsupported audit version clears the previous findings and identifies 2.3.1 as supported", checks);

            OpenReport(AuditSample(path, digest, "2.3.0-csharp"));
            Check(sizes.Items.Cast<string>().SequenceEqual(new[] { "36", "38" }) && Equals(sizes.SelectedItem, "36") &&
                scope.Text.Contains("deneme", StringComparison.Ordinal) && scope.Text.Contains("r01", StringComparison.Ordinal) &&
                rows.Items.Count == 2 && detail.Text.Contains("36 referans ölçümü", StringComparison.Ordinal) &&
                detail.Text.Contains("bir DXF girdisiyle eşleşti", StringComparison.Ordinal),
                "Opening the audit report shows size 36 results and its historical DXF input match", checks);

            sizes.SelectedItem = "38";
            Check(rows.Items.Count == 2 && detail.Text.Contains("38 referans ölçümü", StringComparison.Ordinal) &&
                detail.Text.Contains("Başarısız", StringComparison.Ordinal) && detail.Text.Contains("Dikiş çizgisi açık", StringComparison.Ordinal) &&
                detail.Text.Contains(new string('d', 64), StringComparison.Ordinal) &&
                detail.Text.Contains("Kapanış aralığı (mm) = 2.5", StringComparison.Ordinal),
                "Changing audit size displays that size's digital finding, measured gap and input signature", checks);
            Render(tools, Path.ChangeExtension(ReportPath, ".pattern-audit.png"), 1000, 680);
            var signatureIndex = detail.Text.IndexOf(new string('d', 64), StringComparison.Ordinal);
            Check(detail.Text.IndexOf("Dikiş çizgisi açık", StringComparison.Ordinal) < signatureIndex &&
                detail.Text.IndexOf("Kapanış aralığı (mm) = 2.5", StringComparison.Ordinal) < signatureIndex,
                "The audit detail prioritizes the operator's finding and its measurement before the technical fingerprint", checks);
            Render(tools, Path.ChangeExtension(ReportPath, ".pattern-audit-compact.png"), 740, 540);
            rows.SelectedIndex = 1;
            Check(detail.Text.Contains("physical-fit", StringComparison.Ordinal) && detail.Text.Contains("Prova kaydı bekleniyor", StringComparison.Ordinal) &&
                detail.Text.Contains("eşleşme gösterilemedi", StringComparison.Ordinal) && !detail.Text.Contains("Dikiş çizgisi açık", StringComparison.Ordinal),
                "The physical row shows pending fit and does not inherit the digital row's evidence", checks);

            OpenReport("{}");
            Check(sizes.Items.Count == 0 && rows.Items.Count == 0 && detail.Text.Length == 0 &&
                scope.Text.Contains("okunamadı", StringComparison.Ordinal) && !scope.Text.Contains("deneme", StringComparison.Ordinal),
                "Opening an invalid second report clears prior audit scope, sizes, rows and details", checks);
        }
        finally
        {
            SynchronizationContext.SetSynchronizationContext(previousContext);
            File.Delete(path);
        }
    }

    private static string AuditSample(string reportPath, string digest, string version)
    {
        var dxf = Path.ChangeExtension(reportPath, ".dxf");
        var contract = Path.ChangeExtension(reportPath, ".contract.json");
        object Row(string size, string check, string status, char signature)
        {
            bool physical = check == "physical-fit";
            return new {
                model = "deneme", revision = "r01", size, check, status, assessment = physical ? "physical" : "digital",
                reused = false, inputSignature = new string(signature, 64), dependencies = new[] { physical ? contract : dxf },
                message = physical ? "Dikilmiş numunenin fiziksel prova kaydı bekleniyor." : size + " referans ölçümü",
                issues = status == "fail" ? new[] { "Dikiş çizgisi açık" } : Array.Empty<string>(),
                metrics = physical ? (object)new Dictionary<string, object>() : new { closureGapMm = status == "fail" ? 2.5 : 0 }
            };
        }
        return JsonSerializer.Serialize(new {
            schema = 1, version, language = "C#", productionApproved = false,
            model = "deneme", revision = "r01", sizes = new[] { "36", "38" }, createdAtUtc = "2026-12-01T12:00:00Z",
            sourceRefreshError = (string?)null, changedDuringRun = Array.Empty<string>(),
            counts = new { pass = 1, fail = 1, blocked = 2 }, digitalCounts = new { pass = 1, fail = 1 }, physicalChecks = 2, digitalReady = false,
            fingerprints = new Dictionary<string, object> { [dxf] = new { sha256 = digest, bytes = 42 }, [contract] = new { sha256 = new string('f', 64), bytes = 84 } },
            checks = new[] { Row("36", "topology", "pass", 'b'), Row("36", "physical-fit", "blocked", 'c'),
                Row("38", "topology", "fail", 'd'), Row("38", "physical-fit", "blocked", 'e') }
        });
    }
}
