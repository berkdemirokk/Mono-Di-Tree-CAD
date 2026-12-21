using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace TekstilCAD.Desktop;

internal static class PhotoPageAcceptance
{
    internal static void Check(PhotoMarkerWindow window, string folder, string screenshotDirectory, List<string> checks)
    {
        Hidden();
        using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(folder, "marker.json")));
        var layouts = marker.RootElement.GetProperty("layouts").EnumerateArray().ToArray();
        Require(layouts.Select(p => p.GetProperty("material").GetString()).Distinct().Count() >= 2,
            "Pafta kabulü için farklı malzemeler içeren gerçek pastal gerekir.");
        var choice = Control<ComboBox>("PageChoice");
        var preview = Control<Image>("Preview");
        var zoom = Control<Button>("Zoom");
        Require(choice.IsEnabled && choice.Visibility == Visibility.Visible && choice.ActualWidth > 0 &&
                choice.ActualHeight > 0 && choice.Items.Count == layouts.Length + 1 && choice.SelectedIndex == 0,
            "Pafta listesinde önce tümü, ardından her gerçek pafta bir kez görünmeli.");
        var overview = Pixels(preview);
        var pages = new HashSet<string> { overview };
        var modifiers = window.ModifiersForVerification;
        try
        {
            for (int i = 1; i <= layouts.Length; i++)
            {
                choice.SelectedIndex = i;
                Snapshot(window, $"page-{i:00}.png");
                Require(choice.SelectedIndex == i && pages.Add(Pixels(preview)),
                    $"{i}. pafta seçildiğinde ayrı bir önizleme gösterilmedi.");
            }
            var selected = Pixels(preview);
            Require(zoom.IsEnabled && zoom.Visibility == Visibility.Visible && zoom.ActualWidth > 0 && zoom.ActualHeight > 0,
                "Pafta büyütme düğmesi kullanılamıyor.");
            window.ModifiersForVerification = ModifierKeys.None;
            zoom.RaiseEvent(new RoutedEventArgs(Button.ClickEvent, zoom));
            var first = CheckPopup(null);
            checks.Add("photo-zoom-control-wheel-escape");

            window.ModifiersForVerification = ModifierKeys.Control;
            KeyDown(window, Key.Enter);
            CheckPopup(first);
            checks.Add("photo-ctrl-enter-reopens-selected-page");
            Require(choice.SelectedIndex == layouts.Length && Pixels(preview) == selected,
                "Büyütme kapandığında seçilen pafta değişti.");
            choice.SelectedIndex = 0;
            Require(choice.SelectedIndex == 0 && Pixels(preview) == overview,
                "Tüm paftalar seçildiğinde başlangıç görseli geri gelmedi.");
            checks.Add("photo-layout-pages-and-overview");

            Window CheckPopup(Window? previous)
            {
                Hidden();
                var popup = window.PreviewForVerification
                    ?? throw new InvalidOperationException("Seçilen pafta büyütme penceresine aktarılmadı.");
                Require(popup != previous && popup != window, "Yeni büyütme görünümü açılmadı.");
                bool closed = false;
                popup.Closed += (_, _) => closed = true;
                try
                {
                    var root = (FrameworkElement)popup.Content;
                    Layout(root);
                    var image = DesktopVerification.Descendants<Image>(root).Single();
                    Require(Pixels(image) == selected, "Büyütme penceresi seçili paftayı göstermiyor.");
                    if (previous == null)
                    {
                        var original = SizeOnScreen();
                        Require(original.Width > 0 && original.Height > 0, "Pafta boyutu sıfır.");
                        Wheel(120);
                        Require(SizeOnScreen() == original, "Ctrl olmadan kaydırma paftanın ölçeğini değiştirdi.");
                        window.ModifiersForVerification = ModifierKeys.Control;
                        Wheel(120);
                        var larger = SizeOnScreen();
                        Require(larger.Width > original.Width && larger.Height > original.Height &&
                                Math.Abs(larger.Width / original.Width - larger.Height / original.Height) < 0.005,
                            "Ctrl ve tekerlek ile pafta orantılı büyümedi.");
                        Snapshot(popup, "page-zoom.png");
                        Wheel(-120);
                        var restored = SizeOnScreen();
                        Require(Math.Abs(restored.Width - original.Width) <= 1 && Math.Abs(restored.Height - original.Height) <= 1,
                            "Ters tekerlek adımı ilk ölçeği geri getirmedi.");
                    }
                    window.ModifiersForVerification = ModifierKeys.None;
                    KeyDown(popup, Key.Escape);
                    Require(closed, "Esc ile büyütme penceresi kapanmadı.");
                    Hidden();
                    return popup;

                    Size SizeOnScreen() => image.TransformToAncestor(root).TransformBounds(new Rect(image.RenderSize)).Size;
                    void Wheel(int delta)
                    {
                        popup.RaiseEvent(new MouseWheelEventArgs(Mouse.PrimaryDevice, Environment.TickCount, delta)
                            { RoutedEvent = Mouse.PreviewMouseWheelEvent });
                        Layout(root);
                    }
                }
                finally { if (!closed) popup.Close(); }
            }
        }
        finally
        {
            window.ModifiersForVerification = modifiers;
            choice.SelectedIndex = 0;
        }

        T Control<T>(string name) where T : FrameworkElement =>
            DesktopVerification.Descendants<T>((FrameworkElement)window.Content).Single(c => c.Name == name);

        void Snapshot(Window target, string name)
        {
            Hidden();
            DesktopVerification.Render(target, Path.Combine(screenshotDirectory, name), 1200, 800);
            Hidden();
        }
    }

    private static void KeyDown(Window target, Key key)
    {
        var source = HwndSource.FromHwnd(new WindowInteropHelper(target).EnsureHandle())
            ?? throw new InvalidOperationException("Gizli pencerede tuş olayı kaynağı eksik.");
        target.RaiseEvent(new KeyEventArgs(Keyboard.PrimaryDevice, source, Environment.TickCount, key)
            { RoutedEvent = Keyboard.PreviewKeyDownEvent });
    }

    private static string Pixels(Image image)
    {
        if (image.Source is not BitmapSource { PixelWidth: > 1, PixelHeight: > 1 } source)
            throw new InvalidOperationException("Gerçek pafta görüntüsü bulunamadı.");
        var bitmap = new FormatConvertedBitmap(source, PixelFormats.Pbgra32, null, 0);
        int stride = checked(bitmap.PixelWidth * 4);
        var data = new byte[checked(stride * bitmap.PixelHeight)];
        bitmap.CopyPixels(data, stride, 0);
        return $"{bitmap.PixelWidth}x{bitmap.PixelHeight}-{Convert.ToHexString(SHA256.HashData(data))}";
    }

    private static void Layout(FrameworkElement root)
    {
        root.Measure(new Size(1200, 800));
        root.Arrange(new Rect(0, 0, 1200, 800));
        root.UpdateLayout();
    }

    private static void Hidden() => Require(!Application.Current.Windows.Cast<Window>().Any(w => w.IsVisible),
        "Pafta kabulünde görünür pencere açıldı.");

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }
}
