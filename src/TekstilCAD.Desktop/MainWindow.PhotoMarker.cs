using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;

namespace TekstilCAD.Desktop;

public partial class MainWindow
{
    internal bool WindowIsClosingForMarker => windowClosed || recoveryClosing;
    internal Guid MarkerProjectEpoch => projectEpoch;
    internal bool MarkerNestingBusy => projectOpenRunning || DxfImportRunning || dxfReviewActive ||
        ExportRunning || recoveryRestoreIncomplete || WindowIsClosingForMarker;
    internal bool PhotoMarkerVerification { get; set; }
    internal PhotoMarkerWindow? CurrentPhotoMarker { get; private set; }

    private static bool HasPackagedWorkshop => System.IO.File.Exists(System.IO.Path.Combine(
        AppContext.BaseDirectory, "Sartoria", "runtime", "workspace.txt"));

    internal static bool WantsPhotoMarkerOnStartup(string[] args) =>
        args is ["--atolye"] || (args.Length == 0 && HasPackagedWorkshop);

    private Button BuildPhotoMarkerEntry()
    {
        Button entry = new()
        {
            Name = "PhotoMarkerEntry", Content = "Fotoğraftan pastal", FontWeight = FontWeights.SemiBold,
            Padding = new Thickness(12, 5, 12, 5), MinHeight = 40,
            ToolTip = "Yerel çalışma · mm   ·   Fotoğraftan kalıp ve kâğıt pastalı hazırla   ·   Ctrl+Alt+P"
        };
        AutomationProperties.SetName(entry, "Fotoğraftan pastal");
        AutomationProperties.SetAcceleratorKey(entry, "Ctrl+Alt+P");
        if (!HasPackagedWorkshop && string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("SARTORIA_TOOL_ROOT")))
        {
            entry.IsEnabled = false;
            entry.ToolTip = "Fotoğraf için Kalıp Atölyesi yerel paketini açın.";
            ToolTipService.SetShowOnDisabled(entry, true);
            return entry;
        }
        entry.Click += (_, _) => OpenPhotoMarker();
        var command = new RoutedCommand();
        CommandBindings.Add(new CommandBinding(command, (_, _) => OpenPhotoMarker()));
        InputBindings.Add(new KeyBinding(command, Key.P, ModifierKeys.Control | ModifierKeys.Alt));
        return entry;
    }

    internal void OpenPhotoMarker()
    {
        if (CurrentPhotoMarker is { } current)
        {
            current.RefreshCadState();
            if (!PhotoMarkerVerification)
            {
                if (!current.IsVisible) current.Show();
                if (current.WindowState == WindowState.Minimized) current.WindowState = WindowState.Normal;
                current.Activate();
            }
            return;
        }
        var window = new PhotoMarkerWindow(this);
        CurrentPhotoMarker = window;
        window.Closed += (_, _) => CurrentPhotoMarker = null;
        if (PhotoMarkerVerification) return;
        window.Owner = this;
        window.Show();
    }
}
