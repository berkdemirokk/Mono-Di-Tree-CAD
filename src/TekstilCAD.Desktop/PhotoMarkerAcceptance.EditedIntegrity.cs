using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;

namespace TekstilCAD.Desktop;

internal static partial class PhotoMarkerAcceptance
{
    // Both substitutions happen in a private copy. Do not change the CAD job,
    // the actual edited output, or anything selected from the file picker.
    private static void CheckEditedIntegrity(PhotoMarkerWindow window, string directory)
    {
        const BindingFlags hidden = BindingFlags.Instance | BindingFlags.NonPublic;
        var type = typeof(PhotoMarkerWindow);
        var source = (PhotoMarkerJob)type.GetField("job", hidden)!.GetValue(window)!;
        var outputField = type.GetField("editedResult", hidden)!;
        var output = (PhotoMarkerJob.EditedResult)outputField.GetValue(window)!;
        string folder = Directory.CreateDirectory(Path.Combine(directory, "edit-check-" + Guid.NewGuid().ToString("N"))).FullName;
        foreach (string name in output.Digests.Keys)
            File.Copy(Path.Combine(output.Folder, name), Path.Combine(folder, name));
        string manifest = Path.Combine(folder, "edited-marker.json");
        var read = typeof(PhotoMarkerJob).GetMethod("ReadEditedAsync", hidden)!;
        var receipt = JsonSerializer.SerializeToUtf8Bytes(new
        {
            folder, marker = manifest, markerSha256 = output.Digests["edited-marker.json"].ToLowerInvariant(),
            sourceMarkerSha256 = source.Digests["marker.json"].ToLowerInvariant(),
            editedCadSha256 = output.Digests["saved.tcad"], productionApproved = false, deviceSent = false
        });
        var trusted = JsonSerializer.Deserialize(receipt, read.GetParameters()[0].ParameterType,
            new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase })!;
        PhotoMarkerJob.EditedResult Bind()
        {
            var task = (Task<PhotoMarkerJob.EditedResult>)read.Invoke(source, [trusted, CancellationToken.None])!;
            WaitFor(() => task.IsCompleted);
            return task.GetAwaiter().GetResult();
        }

        var copy = Bind();
        Require(copy.PlotFiles.Length >= 2 && copy.PlotFiles.All(p => Path.GetDirectoryName(p) == folder),
            "İki bağımsız deneme paftası gerekli.");
        bool plotRejected, manifestRejected = false;
        outputField.SetValue(window, copy);
        try
        {
            var property = type.GetProperty("PlotForVerification", hidden);
            Window popup;
            if (property == null)
                popup = LegacyPlotSelection(copy.PlotFiles);
            else
            {
                Click(Find<Button>(window, "OpenEditedPlt"));
                WaitFor(() => property.GetValue(window) is Window || Find<Button>(window, "GenerateEditedMarker").IsEnabled);
                popup = property.GetValue(window) as Window
                    ?? throw new InvalidOperationException("Düzenlenen PLT önizlemesi açılmadı.");
            }
            try
            {
                Require(!popup.IsVisible, "PLT kabulü gizli kalmalı.");
                var panel = (DockPanel)popup.Content;
                var selection = panel.Children.OfType<ComboBox>().Single();
                var text = panel.Children.OfType<TextBox>().Single();
                string second = copy.PlotFiles[1];
                byte[] right = File.ReadAllBytes(second);
                byte[] wrong = File.ReadAllBytes(copy.PlotFiles[0]);
                Require(!right.SequenceEqual(wrong) && selection.SelectedIndex == 0 &&
                    text.Text.StartsWith("IN;", StringComparison.Ordinal), "İlk PLT okunmadı.");
                selection.SelectedIndex = 1;
                Require(text.Text.StartsWith("IN;", StringComparison.Ordinal), "Geçerli ikinci PLT okunmadı.");
                selection.SelectedIndex = 0;
                try
                {
                    File.WriteAllBytes(second, wrong);
                    selection.SelectedIndex = 1;
                    plotRejected = text.Text.Contains("değişti", StringComparison.Ordinal) &&
                        !text.Text.Contains("IN;", StringComparison.Ordinal);
                }
                finally { File.WriteAllBytes(second, right); }
            }
            finally { popup.Close(); }
        }
        finally { outputField.SetValue(window, output); }

        // Start again at the first read. A post-read recheck alone would trust
        // a different PDF when its hash was changed in the same manifest.
        string pdf = Path.Combine(folder, "pastal.pdf");
        byte[] originalManifest = File.ReadAllBytes(manifest), originalPdf = File.ReadAllBytes(pdf);
        byte[] replacement = File.ReadAllBytes(Path.Combine(source.Folder, "pastal.pdf"));
        Require(!replacement.SequenceEqual(originalPdf), "Düzenlenen PDF ve kaynak PDF ayrışmadı.");
        try
        {
            var changed = JsonNode.Parse(originalManifest)!;
            changed["files"]!["pastal.pdf"] = Convert.ToHexStringLower(SHA256.HashData(replacement));
            File.WriteAllBytes(pdf, replacement);
            File.WriteAllBytes(manifest, JsonSerializer.SerializeToUtf8Bytes(changed));
            try { _ = Bind(); }
            catch (InvalidDataException) { manifestRejected = true; }
        }
        finally
        {
            File.WriteAllBytes(pdf, originalPdf);
            File.WriteAllBytes(manifest, originalManifest);
        }
        File.WriteAllBytes(Path.Combine(directory, "edited-integrity.json"),
            JsonSerializer.SerializeToUtf8Bytes(new { manifestRejected, plotRejected }));
        foreach (string name in output.Digests.Keys) File.Delete(Path.Combine(folder, name));
        Directory.Delete(folder);
        Require(manifestRejected && plotRejected,
            $"İlk okumada değişen bildirim engellendi={manifestRejected}, seçimde değişen PLT engellendi={plotRejected}.");
    }

    // Before the hidden preview hook exists, execute the existing selection
    // delegate against hidden controls. Never call the old modal ShowDialog.
    private static Window LegacyPlotSelection(string[] files)
    {
        const BindingFlags all = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        var handler = typeof(PhotoMarkerWindow).GetNestedTypes(BindingFlags.NonPublic)
            .SelectMany(t => t.GetMethods(all)).Single(m => m.Name.StartsWith("<ShowPlotPages>b__", StringComparison.Ordinal)
                && m.ReturnType == typeof(void));
        var state = Activator.CreateInstance(handler.DeclaringType!, nonPublic: true)!;
        var select = new ComboBox { ItemsSource = files };
        var contents = new TextBox();
        foreach (var (name, value) in new (string,object)[] { ("files", files), ("select", select), ("contents", contents) })
            state.GetType().GetField(name, all)!.SetValue(state, value);
        select.SelectionChanged += (sender,e) => handler.Invoke(state, [sender, e]);
        select.SelectedIndex = 0;
        return new Window { Content = new DockPanel { Children = { select, contents } } };
    }
}
