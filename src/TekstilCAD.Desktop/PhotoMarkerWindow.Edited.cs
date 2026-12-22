using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using TekstilCAD.Core;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    private ProjectDocument? editedDrawing;
    private PhotoMarkerJob.EditedResult? editedResult;
    private CancellationTokenSource? editedWork;

    private void ClearEdited()
    {
        editedWork?.Cancel();
        editedWork = null;
        editedDrawing = null;
        editedResult = null;
        EditedPage.ItemsSource = null;
        EditedPreview.Source = null;
        EditedStatus.Text = "";
    }

    private void RefreshEdited()
    {
        bool supported = CadNoticeVisible && cadCopy is { IsTemplate: true } copy &&
            ReferenceEquals(job, copy.Source) && copy.Epoch == studio.MarkerProjectEpoch &&
            copy.Source.Model is "duzetek" or "olcupantolon";
        bool drafting = studio.HasPendingCanvasOrPropertyWork;
        if (!supported || editedDrawing != null && (drafting || !DocumentSession.ContentEquals(editedDrawing, studio.Document)))
            ClearEdited();
        bool busy = editedWork != null;
        EditedPanel.Visibility = supported ? Visibility.Visible : Visibility.Collapsed;
        GenerateEditedMarker.Visibility = supported && !busy ? Visibility.Visible : Visibility.Collapsed;
        GenerateEditedMarker.IsEnabled = supported && !drafting && !busy;
        CancelEditedMarker.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
        EditedOutputs.Visibility = editedResult == null ? Visibility.Collapsed : Visibility.Visible;
        EditedOutputs.IsEnabled = !busy && editedResult != null;
        if (supported && editedDrawing == null)
            EditedStatus.Text = drafting ? "Önce CAD’deki taslağı tamamlayın veya iptal edin." :
                "Açık CAD şablonlarından ayrı bir numune klasörü oluşturur. Özgün dosyalar korunur.";
    }

    private void ShowEditedPage(object sender, SelectionChangedEventArgs e)
    {
        int page = EditedPage.SelectedIndex + 1;
        if (page <= 0 || editedResult is not { } output) return;
        try
        {
            string image = PhotoMarkerJob.PageImage(page);
            EditedPreview.Source = ReadImage(Path.Combine(output.Folder, image), 2200, output.Digests[image]);
        }
        catch (Exception ex) when (ex is IOException or InvalidDataException or UnauthorizedAccessException or
            FormatException or NotSupportedException or InvalidOperationException or ArgumentException or
            System.Runtime.InteropServices.COMException)
        {
            ClearEdited();
            RefreshEdited();
            EditedStatus.Text = "Pafta önizlemesi değişti veya okunamadı. Düzenlenmiş pastalı yeniden hazırlayın.";
        }
    }

    private async void GenerateEdited(object sender, RoutedEventArgs e) => await UseEditedAsync(null);

    private async void OpenEdited(object sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string key }) await UseEditedAsync(key);
    }

    private async Task UseEditedAsync(string? key)
    {
        RefreshCadState();
        if (closed || !GenerateEditedMarker.IsEnabled || job is not { } source ||
            cadCopy is not { IsTemplate: true } copy) return;
        if (studio.MarkerNestingBusy)
        {
            EditedStatus.Text = "Önce CAD’deki bekleyen işlemi tamamlayın veya iptal edin.";
            return;
        }
        int page = EditedPage.SelectedIndex;
        if (key != null && (editedResult == null || page < 0)) return;
        if (key == null)
        {
            ClearEdited();
            editedDrawing = studio.Document.Clone();
            EditedStatus.Text = "CAD kopyası ve pafta dosyaları denetleniyor…";
        }
        using var work = editedWork = new CancellationTokenSource(TimeSpan.FromMinutes(5));
        RefreshEdited();
        bool Current()
        {
            RefreshCadState();
            return !closed && ReferenceEquals(work, editedWork) && ReferenceEquals(job, source);
        }
        try
        {
            if (key == null)
            {
                var result = await source.RunEditedAsync(editedDrawing!, work.Token);
                work.Token.ThrowIfCancellationRequested();
                if (!Current()) return;
                editedResult = result;
                EditedStatus.Text = $"EUR {source.Size} · {result.Materials.Length} yeni pafta. Ölçü ve prova onayı yok. Cihaza gönderilmedi.";
                EditedPage.ItemsSource = result.Materials.Select((m, i) =>
                    $"{i+1:00}   {m}   ·   {source.WidthMm} × {result.LengthsMm[i]} mm").ToArray();
                EditedPage.SelectedIndex = 0;
                return;
            }

            var output = editedResult!;
            await source.RecheckEditedAsync(output, work.Token);
            work.Token.ThrowIfCancellationRequested();
            if (!Current() || EditedPage.SelectedIndex != page) return;
            switch (key)
            {
                case "tcad":
                    await OpenEditableCopyAsync(source, Path.Combine(output.Folder, "saved.tcad"),
                        output.Digests["saved.tcad"], isTemplate: true, original: copy.Original);
                    break;
                case "plt":
                    ShowPlotPages(output.PlotFiles, output.LengthsMm, output.Digests, page);
                    break;
                case "dxf":
                    string dxf = Path.ChangeExtension(output.PlotFiles[page], ".dxf");
                    using (Process.Start(new ProcessStartInfo("explorer.exe") { Arguments = "/select,\"" + dxf + "\"" })) { }
                    break;
                case "pdf":
                case "mobile":
                case "folder":
                    string file = key == "folder" ? output.Folder :
                        Path.Combine(output.Folder, key == "pdf" ? "pastal.pdf" : "telefon.pdf");
                    using (Process.Start(new ProcessStartInfo(file) { UseShellExecute = true, Verb = "open" })) { }
                    break;
            }
        }
        catch (OperationCanceledException)
        {
            if (Current()) EditedStatus.Text = "İşlem iptal edildi veya süre doldu. CAD kopyası korundu.";
        }
        catch (Exception ex) when (ex is not OutOfMemoryException and not StackOverflowException and not AccessViolationException)
        {
            if (!Current()) return;
            ClearEdited();
            RefreshEdited();
            EditedStatus.Text = ex is IOException or InvalidDataException ? ex.Message :
                "Düzenlenmiş pastal doğrulanamadı. CAD kopyasını ve kaynak dosyaları kontrol edin.";
        }
        finally
        {
            if (!closed && ReferenceEquals(work, editedWork))
            {
                editedWork = null;
                RefreshEdited();
            }
            RetryCleanup();
        }
    }
}
