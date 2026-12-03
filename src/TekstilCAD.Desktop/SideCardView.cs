using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using TekstilCAD.Core;
using TekstilCAD.Core.Guide;

namespace TekstilCAD.Desktop;

/// <summary>
/// The side card of the simple view: "Sıradaki adım", the four start tasks of an empty project (or, after "Hazır örneği aç",
/// the choice of ready-made samples in their place), the selected piece
/// (name, size, position as tiles that fill the command box) and the "İlk adımlar" list. It only shows what it is
/// given and reports clicks; the window decides what a click does.
/// </summary>
internal sealed class SideCardView : Border
{
    private readonly Action<string> fillBox;
    private readonly Action<StartTask> startTask;
    private readonly Action<SamplePattern> chooseSample;
    private readonly Action closeSamples;
    private readonly Action dismissFirstSteps;
    private readonly TextBlock nextStep = new(), pieceName = new(), noSelection = new(), stepsHeading = new();
    private readonly StackPanel startPanel = new(), piecePanel = new(), stepsPanel = new(), stepsList = new();
    private readonly Button widthTile = Tile(), heightTile = Tile(), positionTile = Tile(), dismiss = new();
    private string startKey = "";

    internal const string SampleHeading = "Hangi örneği açalım?";
    internal const string SampleBackName = "Örnek seçmekten vazgeç";

    internal SideCardView(Action<string> fillBox, Action<StartTask> startTask, Action<SamplePattern> chooseSample, Action closeSamples, Action dismissFirstSteps)
    {
        this.fillBox = fillBox; this.startTask = startTask; this.chooseSample = chooseSample; this.closeSamples = closeSamples; this.dismissFirstSteps = dismissFirstSteps;
        var stack = new StackPanel();
        // Next step: not a live region (the command bar owns the live row); focusable so it can be read by keyboard.
        nextStep.FontSize = 14; nextStep.TextWrapping = TextWrapping.Wrap; nextStep.Foreground = StudioTheme.Text; nextStep.Margin = new Thickness(0, 4, 0, 0); nextStep.Focusable = true;
        AutomationProperties.SetName(nextStep, "Sıradaki adım");
        stack.Children.Add(new Border
        {
            Background = StudioTheme.AccentSoft, CornerRadius = new CornerRadius(8), Padding = new Thickness(12, 10, 12, 10),
            Child = new StackPanel { Children = { new TextBlock { Text = "Sıradaki adım", FontSize = 14, FontWeight = FontWeights.SemiBold, Foreground = StudioTheme.Accent }, nextStep } },
        });

        startPanel.Margin = new Thickness(0, 14, 0, 0);
        stack.Children.Add(startPanel);

        noSelection.FontSize = 14; noSelection.Foreground = StudioTheme.Muted; noSelection.TextWrapping = TextWrapping.Wrap; noSelection.Margin = new Thickness(2, 14, 0, 0);
        stack.Children.Add(noSelection);

        piecePanel.Margin = new Thickness(0, 14, 0, 0);
        pieceName.FontSize = 16; pieceName.FontWeight = FontWeights.SemiBold; pieceName.Foreground = StudioTheme.Text; pieceName.TextTrimming = TextTrimming.CharacterEllipsis; pieceName.Focusable = true;
        piecePanel.Children.Add(pieceName);
        var tiles = new Grid { Margin = new Thickness(0, 8, 0, 0) };
        tiles.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        tiles.ColumnDefinitions.Add(new() { Width = new GridLength(1, GridUnitType.Star) });
        tiles.RowDefinitions.Add(new()); tiles.RowDefinitions.Add(new());
        Grid.SetColumn(heightTile, 1); Grid.SetRow(positionTile, 1); Grid.SetColumnSpan(positionTile, 2);
        widthTile.Margin = new Thickness(0, 0, 4, 8); heightTile.Margin = new Thickness(4, 0, 0, 8); positionTile.Margin = new Thickness(0);
        tiles.Children.Add(widthTile); tiles.Children.Add(heightTile); tiles.Children.Add(positionTile);
        piecePanel.Children.Add(tiles);
        stack.Children.Add(piecePanel);

        stepsPanel.Margin = new Thickness(0, 14, 0, 0);
        stepsHeading.FontSize = 14; stepsHeading.FontWeight = FontWeights.SemiBold; stepsHeading.Foreground = StudioTheme.Text; stepsHeading.Focusable = true;
        stepsPanel.Children.Add(stepsHeading);
        stepsPanel.Children.Add(stepsList);
        dismiss.Content = FirstStepsTracker.DismissLabel; dismiss.MinHeight = 40; dismiss.Padding = new Thickness(14, 3, 14, 3); dismiss.Margin = new Thickness(0, 6, 0, 0);
        dismiss.HorizontalAlignment = HorizontalAlignment.Left; dismiss.FontSize = 14; dismiss.Cursor = Cursors.Hand;
        AutomationProperties.SetName(dismiss, "İlk adımlar listesini gizle");
        dismiss.Click += (_, _) => this.dismissFirstSteps();
        stepsPanel.Children.Add(dismiss);
        // The first steps list is a separate element: the window puts it below the warning cluster, so it can never push a
        // permanent warning out of view.
        Margin = new Thickness(0, 0, 0, 12); Child = stack;
        AutomationProperties.SetName(this, "Sıradaki adım ve seçili parça");
    }

    private static Button Tile() => new()
    {
        MinHeight = 48, Padding = new Thickness(12, 6, 12, 6), HorizontalContentAlignment = HorizontalAlignment.Left,
        HorizontalAlignment = HorizontalAlignment.Stretch, Cursor = Cursors.Hand,
    };

    internal FrameworkElement FirstStepsPanel => stepsPanel;
    internal string NextStepText => nextStep.Text;
    internal IReadOnlyList<Button> TaskButtons => startPanel.Children.OfType<Button>().ToList();
    internal bool StartTasksVisible => startPanel.Visibility == Visibility.Visible;
    internal bool PieceVisible => piecePanel.Visibility == Visibility.Visible;
    internal string StepsHeadingText => stepsHeading.Text;
    internal bool FirstStepsVisible => stepsPanel.Visibility == Visibility.Visible;
    internal Button WidthTile => widthTile;
    internal Button HeightTile => heightTile;
    internal Button PositionTile => positionTile;
    internal string PieceNameText => pieceName.Text;

    /// <param name="samples">The samples to offer in place of the start tasks, or null to show the start tasks.</param>
    internal void Update(GuideStep step, IReadOnlyList<StartTask> allTasks, IReadOnlyList<SamplePattern>? samples, PatternPiece? selected, int pieceCount, FirstStepsTracker steps)
    {
        nextStep.Text = step.Sentence;
        // A disabled "continue" task (no recent file) only shows a dead button, so it is not drawn at all.
        var tasks = allTasks.Where(task => task.Enabled || task.Id != "continue-last").ToList();
        if (samples is not null && tasks.Count > 0) ShowSamples(samples); else ShowTasks(tasks);
        startPanel.Visibility = tasks.Count > 0 ? Visibility.Visible : Visibility.Collapsed;

        noSelection.Text = pieceCount == 0 ? "" : $"Projede {pieceCount} parça var. Seçili parça yok.";
        noSelection.Visibility = pieceCount > 0 && selected is null ? Visibility.Visible : Visibility.Collapsed;
        piecePanel.Visibility = selected is null ? Visibility.Collapsed : Visibility.Visible;
        if (selected is not null)
        {
            var bounds = Geometry.Bounds(selected.Points);
            var width = MeasurementInput.Format(bounds.MaxX - bounds.MinX); var height = MeasurementInput.Format(bounds.MaxY - bounds.MinY);
            var left = MeasurementInput.Format(bounds.MinX); var top = MeasurementInput.Format(bounds.MinY);
            pieceName.Text = MainWindow.DisplayName(selected.Name); pieceName.ToolTip = pieceName.Text;
            SetTile(widthTile, "Genişlik", width + " mm", "genişliği " + FillLength(bounds.MaxX - bounds.MinX) + " yap");
            SetTile(heightTile, "Yükseklik", height + " mm", "boyu " + FillLength(bounds.MaxY - bounds.MinY) + " yap");
            SetTile(positionTile, "Konum", "soldan " + left + " mm, yukarıdan " + top + " mm", "25 sağa taşı");
        }

        stepsPanel.Visibility = steps.IsVisible ? Visibility.Visible : Visibility.Collapsed;
        if (steps.IsVisible)
        {
            stepsHeading.Text = steps.Heading;
            AutomationProperties.SetName(stepsHeading, steps.Heading);
            stepsList.Children.Clear();
            for (var i = 0; i < FirstStepsTracker.Total; i++)
            {
                var done = steps.IsDone((FirstStep)i); var label = FirstStepsTracker.LabelOf((FirstStep)i);
                var line = new TextBlock
                {
                    Text = (done ? "✓ " : "○ ") + label, FontSize = 14, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(2, 3, 0, 0),
                    Foreground = done ? StudioTheme.Success : StudioTheme.Muted, Focusable = true,
                };
                AutomationProperties.SetName(line, (done ? "Tamamlandı: " : "Bekliyor: ") + label);
                stepsList.Children.Add(line);
            }
        }
    }

    private void ShowTasks(IReadOnlyList<StartTask> tasks)
    {
        var key = string.Join('|', tasks.Select(t => $"{t.Id}/{t.Title}/{t.Description}/{t.Enabled}"));
        if (key == startKey) return;
        // Back from the sample choice with the keyboard inside it: the focus returns to "Hazır örneği aç".
        var refocus = startKey.StartsWith("samples|", StringComparison.Ordinal) && startPanel.IsKeyboardFocusWithin;
        startKey = key;
        startPanel.Children.Clear();
        if (tasks.Count == 0) return;
        startPanel.Children.Add(new TextBlock { Text = StartTasks.Heading, FontSize = 16, FontWeight = FontWeights.SemiBold, Foreground = StudioTheme.Text, Margin = new Thickness(0, 0, 0, 8), Focusable = true });
        foreach (var task in tasks)
        {
            var content = new StackPanel();
            content.Children.Add(new TextBlock { Text = task.Title, FontSize = 14, FontWeight = FontWeights.SemiBold });
            content.Children.Add(new TextBlock { Text = task.Description, FontSize = 14, Foreground = StudioTheme.Muted, TextTrimming = TextTrimming.CharacterEllipsis });
            if (!task.Enabled && task.DisabledReason is not null)
                content.Children.Add(new TextBlock { Text = task.DisabledReason, FontSize = 14, Foreground = StudioTheme.Muted, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 0, 0) });
            var button = new Button
            {
                Content = content, MinHeight = 48, Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 0, 8), HorizontalContentAlignment = HorizontalAlignment.Left,
                HorizontalAlignment = HorizontalAlignment.Stretch, IsEnabled = task.Enabled, Cursor = Cursors.Hand, Tag = task,
            };
            AutomationProperties.SetName(button, task.Title);
            AutomationProperties.SetHelpText(button, task.Enabled ? task.Description : task.DisabledReason ?? task.Description);
            button.ToolTip = task.Enabled ? task.Description : task.DisabledReason;
            button.Click += (_, _) => startTask(task);
            startPanel.Children.Add(button);
            if (refocus && task.Id == "try-example" && task.Enabled) button.Focus();
        }
        // Coming back from the sample choice with "Hazır örneği aç" now off (the project changed meanwhile): keep keyboard focus
        // in the card on the first task that can still be used instead of losing it with the removed choice button.
        if (refocus && !startPanel.IsKeyboardFocusWithin)
            startPanel.Children.OfType<Button>().FirstOrDefault(b => b.IsEnabled)?.Focus();
    }

    // The sample choice takes the place of the start tasks: a heading, one button per sample, then the way back. The buttons sit
    // in their own panel, so TaskButtons lists only start tasks. A click only reports the sample; the window re-checks that the
    // project is still clean and empty before it opens anything (a button can be clicked after the project changed).
    private void ShowSamples(IReadOnlyList<SamplePattern> samples)
    {
        var key = "samples|" + string.Join('|', samples.Select(s => s.Id));
        if (key == startKey) return;
        startKey = key;
        var refocus = startPanel.IsKeyboardFocusWithin;
        startPanel.Children.Clear();
        startPanel.Children.Add(new TextBlock { Text = SampleHeading, FontSize = 16, FontWeight = FontWeights.SemiBold, Foreground = StudioTheme.Text, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 8), Focusable = true });
        var choices = new StackPanel();
        AutomationProperties.SetName(choices, SampleHeading);
        Button? first = null;
        foreach (var sample in samples)
        {
            var content = new StackPanel();
            content.Children.Add(new TextBlock { Text = sample.Label, FontSize = 14, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
            content.Children.Add(new TextBlock { Text = sample.Description, FontSize = 14, Foreground = StudioTheme.Muted, TextTrimming = TextTrimming.CharacterEllipsis });
            var button = new Button
            {
                Content = content, MinHeight = 48, Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 0, 8), HorizontalContentAlignment = HorizontalAlignment.Left,
                HorizontalAlignment = HorizontalAlignment.Stretch, Cursor = Cursors.Hand, Tag = sample,
            };
            AutomationProperties.SetName(button, SamplePatterns.AutomationPrefix + sample.Label);
            AutomationProperties.SetHelpText(button, sample.Description + "; yeni, kaydedilmemiş bir proje olarak açılır");
            button.ToolTip = sample.Description;
            button.Click += (_, _) => chooseSample(sample);
            choices.Children.Add(button);
            first ??= button;
        }
        var back = new Button
        {
            Content = new TextBlock { Text = SampleBackName, TextWrapping = TextWrapping.Wrap }, MinHeight = 40, Padding = new Thickness(14, 3, 14, 3),
            HorizontalAlignment = HorizontalAlignment.Left, FontSize = 14, Cursor = Cursors.Hand,
        };
        AutomationProperties.SetName(back, SampleBackName);
        AutomationProperties.SetHelpText(back, "Başlangıç seçeneklerine döner; projede hiçbir şey değişmez");
        back.Click += (_, _) => closeSamples();
        choices.Children.Add(back);
        startPanel.Children.Add(choices);
        if (refocus) first?.Focus();
    }

    /// <summary>
    /// Command-box text for a tile length. The unit is written out because a bare number in the command box means
    /// centimetres (owner decision K4) while the tile shows millimetres. Rounded to 0.01 mm so the parser accepts it:
    /// it refuses float noise beyond six decimals and three-decimal values that read like "1.500".
    /// </summary>
    private static string FillLength(double mm) =>
        TekstilCAD.Core.Commands.TurkishText.FormatNumber(Math.Round(mm, 2, MidpointRounding.AwayFromZero)) + " mm";

    private void SetTile(Button tile, string label, string value, string typed)
    {
        tile.Content = new StackPanel { Children =
        {
            new TextBlock { Text = label, FontSize = 14, Foreground = StudioTheme.Muted },
            new TextBlock { Text = value, FontSize = 16, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap },
        } };
        AutomationProperties.SetName(tile, label + " " + value + "; komut kutusuna yazılır: " + typed);
        tile.ToolTip = "Komut kutusuna şunu yazar: " + typed;
        tile.Tag = typed;
        tile.Click -= TileClicked; tile.Click += TileClicked;
    }

    private void TileClicked(object sender, RoutedEventArgs e)
    {
        if (sender is Button { Tag: string typed }) fillBox(typed);
    }
}
