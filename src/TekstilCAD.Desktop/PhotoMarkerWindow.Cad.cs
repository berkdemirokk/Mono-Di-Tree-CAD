using System.Windows;
using System.Windows.Automation;
using TekstilCAD.Core;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    private sealed record CadCopy(PhotoMarkerJob Source, Guid Epoch, ProjectDocument Original, bool IsTemplate);
    private CadCopy? cadCopy;

    // Project titles, layer visibility and selection don't change the paper pattern.
    // Compare all pieces (including guides), their metadata and grading after save/undo.
    private static ProjectDocument PatternOf(ProjectDocument document) =>
        new() { Pieces = document.Pieces, GradingRules = document.GradingRules };

    private bool CadNoticeVisible => CadChangePanel.Visibility == Visibility.Visible;

    private bool CadHasChanges() =>
        cadCopy is { } copy && ReferenceEquals(copy.Source, job) && copy.Epoch == studio.MarkerProjectEpoch &&
        (studio.HasPendingCanvasOrPropertyWork || !DocumentSession.ContentEquals(copy.Original, PatternOf(studio.Document)));

    internal void RefreshCadState()
    {
        if (closed || cadCopy == null) return;
        if (cadCopy.Epoch != studio.MarkerProjectEpoch) cadCopy = null;
        if (CadNoticeVisible != CadHasChanges()) ShowPage();
        else if (CadNoticeVisible) RefreshEdited();
    }

    private void SetCadNotice(bool visible)
    {
        CadChangePanel.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        OpenCurrentCadNesting.IsEnabled = visible;
        PageChoice.IsEnabled = !visible;
        GenerateTitle.Text = visible ? "Fotoğraftan yeniden hazırla" : "Pastal hazırla";
        AutomationProperties.SetName(Generate, GenerateTitle.Text);
        Generate.IsDefault = !visible;
        RefreshEdited();
    }

    private void ShowCadNotice(PhotoMarkerJob result)
    {
        revision++;
        ClearProfileReview();
        Preview.Source = null;
        SetActions(false);
        Blank.Visibility = Quality.Visibility = Visibility.Collapsed;
        SetCadNotice(true);
        Summary.Text = $"EUR {result.Size}   ·   Özgün pastal güncel değil";
        SheetInfo.Text = "CAD değişiklikleri için yeni yerleşim gerekir.";
        SheetInfo.ToolTip = null;
        Report("Fotoğraftan yeniden hazırlarsanız yalnızca özgün fotoğraf ve soldaki ayarlar kullanılır.");
    }

    private void PreviewCadNesting(object sender, RoutedEventArgs e)
    {
        RefreshCadState();
        if (closed || !CadNoticeVisible || !CadHasChanges()) return;
        if (studio.HasPendingCanvasOrPropertyWork || studio.MarkerNestingBusy)
        {
            Report("Önce CAD’deki bekleyen işlemi tamamlayın veya iptal edin.", true);
            return;
        }
        var dialog = new ProductionNestingWindow(studio, this);
        if (!studio.PhotoMarkerVerification) dialog.ShowDialog();
    }

    private async Task OpenEditableCopyAsync(PhotoMarkerJob source, string path, string digest,
        bool isTemplate, ProjectDocument? original = null)
    {
        bool opened = false;
        if (!studio.PhotoMarkerVerification) Hide();
        try
        {
            // Capture after a successful replacement, before the first editor refresh.
            // A cancelled open leaves the previous copy and its baseline intact.
            opened = await studio.OpenMarkerCopyAsync(path, digest, () =>
            {
                if (!closed && series.Contains(source))
                    cadCopy = new(source, studio.MarkerProjectEpoch, original ?? PatternOf(studio.Document).Clone(), isTemplate);
            });
        }
        finally
        {
            if (!opened && !studio.PhotoMarkerVerification && !closed && !studio.WindowIsClosingForMarker)
                Show();
        }
    }
}
