using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;

namespace TekstilCAD.Desktop;

public partial class MainWindow
{
    internal bool WindowIsClosingForMarker => windowClosed || recoveryClosing;
    internal bool PhotoMarkerVerification { get; set; }
    internal PhotoMarkerWindow? CurrentPhotoMarker { get; private set; }

    private Button BuildPhotoMarkerEntry()
    {
        Button entry = new()
        {
            Name = "PhotoMarkerEntry", Content = "Fotoğraftan pastal", FontWeight = FontWeights.SemiBold,
            Padding = new Thickness(12, 5, 12, 5), MinHeight = 36,
            ToolTip = "Fotoğraftan kalıp ve kâğıt pastalı hazırla   ·   Ctrl+Alt+P"
        };
        AutomationProperties.SetName(entry, "Fotoğraftan pastal");
        AutomationProperties.SetAcceleratorKey(entry, "Ctrl+Alt+P");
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
            if (!PhotoMarkerVerification)
            {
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
