using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows;
using Microsoft.Win32;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    private CancellationTokenSource? profileWork;

    private void ClearProfileReview()
    {
        profileWork?.Cancel();
        ProfileStatus.Text = ProfileLines.Text = "";
        ProfileDetails.Visibility = Visibility.Collapsed;
    }

    private async void ChoosePlotterProfile(object sender, RoutedEventArgs args)
    {
        var dialog = new OpenFileDialog
        {
            Title = "Paftaları karşılaştırmak için cihaz profilini seçin",
            Filter = "Plotter profili (*.json)|*.json",
            CheckFileExists = true
        };
        if (dialog.ShowDialog(this) == true) await ReviewPlotterProfileAsync(dialog.FileName);
    }

    internal async Task ReviewPlotterProfileAsync(string path)
    {
        RefreshCadState();
        if (closed || CadNoticeVisible || profileWork != null || job is not { } selected) return;
        int request = revision;
        using var cancellation = profileWork = new CancellationTokenSource(TimeSpan.FromMinutes(2));
        bool Current() => !closed && job == selected && request == revision && !cancellation.IsCancellationRequested;
        ReviewProfileButton.IsEnabled = false;
        ProfileDetails.Visibility = Visibility.Collapsed;
        ProfileLines.Text = ProfileStatus.Text = "";
        try
        {
            if (!Local(path)) throw new InvalidDataException("Bu bilgisayardaki JSON profilini seçin.");
            using var input = File.Open(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            string digest = Convert.ToHexString(await SHA256.HashDataAsync(input, cancellation.Token));
            if (!await CurrentIsValidAsync() || !Current()) return;
            Report("Paftalar seçilen profille karşılaştırılıyor…");
            var review = await selected.ReadPlotterProfileAsync(path, cancellation.Token);
            if (!string.Equals(review.GetProperty("profileSha256").GetString(), digest, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Okunan dosyayla karşılaştırılan profil farklı.");
            if (!Current() || !await CurrentIsValidAsync() || !Current()) return;
            string outcome = review.GetProperty("status").GetString() switch
            {
                "matches" => "Biçim, birim, en ve boy uyuyor",
                "mismatch" => "Pafta ile profil uyuşmuyor",
                "unknown" => "Profil bilgisi eksik",
                _ => throw new InvalidDataException("Profil sonucu okunamadı.")
            };
            var limits = review.GetProperty("limits");
            var rows = new List<string>();
            foreach (var page in review.GetProperty("pages").EnumerateArray())
            {
                var checks = page.GetProperty("checks");
                var issues = new List<string>();
                foreach (var (key, label) in new[] { ("formats", "Biçim"), ("unitsPerMillimeter", "Birim/mm"),
                             ("mediaWidthMm", "Kullanılabilir en"), ("maximumJobLengthMm", "En uzun pafta") })
                {
                    switch (checks.GetProperty(key).GetString())
                    {
                        case "matches": break;
                        case "unknown": issues.Add(label + " eksik"); break;
                        case "mismatch":
                            var value = limits.GetProperty(key);
                            string shown = value.ValueKind == JsonValueKind.Array
                                ? string.Join(", ", value.EnumerateArray().Select(v => v.GetString()))
                                : value.ToString();
                            issues.Add($"{label} uyuşmuyor (profil {shown})");
                            break;
                        default: throw new InvalidDataException("Pafta denetimi okunamadı.");
                    }
                }
                int i = page.GetProperty("page").GetInt32() - 1;
                string result = issues.Count == 0 ? "Dört alan uyuyor" : string.Join(" · ", issues);
                rows.Add($"{i+1:00}  {selected.Materials[i]}  ·  {selected.WidthMm} × {selected.LengthsMm[i]} mm  ·  {result}");
            }
            ProfileStatus.Text = $"EUR {selected.Size} · {outcome}";
            ProfileLines.Text = string.Join(Environment.NewLine, rows);
            ProfileDetails.Visibility = Visibility.Visible;
            Report($"{Path.GetFileName(path)} · {rows.Count} pafta karşılaştırıldı. Fiziksel ölçek ve cihaz kabulü açık.");
        }
        catch (OperationCanceledException)
        {
            if (!closed && revision == request && job == selected)
                Report("Profil karşılaştırması tamamlanamadı.", true);
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or
            InvalidOperationException or JsonException or KeyNotFoundException or FormatException or System.ComponentModel.Win32Exception)
        {
            if (Current()) Report("Profil karşılaştırılamadı. " + ex.Message, true);
        }
        finally
        {
            profileWork = null;
            if (!closed) ReviewProfileButton.IsEnabled = job != null && !CadNoticeVisible;
        }
    }
}
