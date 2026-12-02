using System.IO;
using TekstilCAD.Core;
using TekstilCAD.Core.Guide;
using TekstilCAD.Core.Theme;

namespace TekstilCAD.Desktop;

public partial class MainWindow
{
    internal static string DisplayName(string name) => SafePieceName(name);

    /// <summary>Interactive start only: the saved first steps and recent files, and whether this is the first launch.</summary>
    internal void LoadSimpleViewState(UiPreferences preferences, bool firstLaunch)
        => (simpleView ??= new SimpleViewController(this)).LoadState(preferences, firstLaunch);

    internal SideCardView? SideCard => simpleView?.Card;
    internal FirstStepsTracker FirstSteps => simpleView?.Steps ?? FirstStepsTracker.Fresh;
    internal IReadOnlyList<string> RecentProjectFiles => simpleView?.Recent ?? [];

    /// <summary>Verification only: sets the guide state without touching ui.json.</summary>
    internal void SetGuideStateForVerification(IEnumerable<string> recent, FirstStepsTracker steps, bool firstLaunch)
        => (simpleView ??= new SimpleViewController(this)).SetState(recent, steps, firstLaunch);

    /// <summary>An export finished writing its file: ticks "Çıktı alın". Never called for a cancelled, declined or failed export.</summary>
    private void NoteOutputWritten() => simpleView?.OutputWritten();

    private sealed partial class SimpleViewController
    {
        private static readonly string[] StepIds = ["draw", "size", "move", "undo", "save", "reopen", "name", "seam", "export"];
        private FirstStepsTracker steps = FirstStepsTracker.Fresh;
        private List<string> recent = [];
        private bool recentExists, firstLaunch, observed;
        private Guid? exampleEpoch;
        // The project epoch in which "Hazır örneği aç" offered the sample choice; any other project closes it.
        private Guid? sampleChoiceEpoch;
        private Guid prevEpoch, prevSelected;
        private int prevPieces;
        private long prevCommits, prevUndone, prevRedone;
        private bool prevUnsaved;
        private string? prevFile, prevSelectedName;
        private Bounds2 prevBounds;
        private HashSet<Guid> prevPieceIds = [];

        internal FirstStepsTracker Steps => steps;
        internal IReadOnlyList<string> Recent => recent;
        internal SideCardView? Card => card;

        internal void LoadState(UiPreferences preferences, bool first)
        {
            recent = [.. preferences.Recent];
            steps = TrackerFrom(preferences.FirstSteps);
            firstLaunch = first;
            RefreshRecentExists();
        }

        internal void SetState(IEnumerable<string> files, FirstStepsTracker tracker, bool first)
        {
            recent = [.. files]; steps = tracker; firstLaunch = first;
            RefreshRecentExists();
        }

        private SideCardView BuildCard() => new(text => commandBar!.SetText(text), RunStartTask, sample => LoadExample(sample), CloseSampleChoice, DismissFirstSteps);

        private static FirstStepsTracker TrackerFrom(IEnumerable<string> ids)
        {
            var list = ids.ToList();
            var done = StepIds.Where(list.Contains).Select(id => "\"" + id + "\"");
            return FirstStepsTracker.FromJson($"{{\"v\":{FirstStepsTracker.JsonVersion},\"done\":[{string.Join(',', done)}],\"hidden\":{(list.Contains("hidden") ? "true" : "false")}}}");
        }

        private static List<string> IdsOf(FirstStepsTracker tracker)
        {
            var ids = StepIds.Where((_, i) => tracker.IsDone((FirstStep)i)).ToList();
            if (tracker.IsDismissed) ids.Add("hidden");
            return ids;
        }

        private void RefreshRecentExists()
        {
            try { recentExists = recent.Count > 0 && File.Exists(recent[0]); }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException) { recentExists = false; }
        }

        // Interactive windows keep the first steps and the recent files in ui.json; verification windows never write it.
        private void Persist()
        {
            if (!w.simpleViewSwitching) return;
            (UiPreferences.Load(AppPaths.UiPreferencesPath) with { Recent = recent, FirstSteps = IdsOf(steps) }).Save(AppPaths.UiPreferencesPath);
        }

        private void Record(FirstStepEvent observedEvent)
        {
            var next = steps.Observe(observedEvent);
            if (next.Equals(steps)) return;
            steps = next; firstLaunch = false;
            Persist();
        }

        internal void OutputWritten()
        {
            var before = steps;
            Record(FirstStepEvent.ExportCompleted);
            if (!ReferenceEquals(before, steps) && IsAttached && !w.windowClosed) w.Refresh();
        }

        private void NoteFile(string path)
        {
            var next = RecentProjects.Add(recent, path).ToList();
            if (next.SequenceEqual(recent)) return;
            recent = next; RefreshRecentExists(); Persist();
        }

        // Watches the project between refreshes and ticks the first steps; runs whether or not the simple view is on.
        private void Observe()
        {
            var epoch = w.projectEpoch; var pieces = w.Document.Pieces.Count;
            var selected = w.Selected is { Points.Count: > 0 } piece ? piece : null;
            var bounds = selected is null ? default : Geometry.Bounds(selected.Points);
            var unsaved = w.HasUnsavedDocumentWork; var file = w.filePath;
            // The session's own counters, not the history sizes: at the history cap a redo leaves UndoCount unchanged.
            var commits = w.session.CommittedEdits; var undone = w.session.UndoneSteps; var redone = w.session.RedoneSteps;
            var documentChanged = !observed || epoch != prevEpoch || commits != prevCommits || undone != prevUndone || redone != prevRedone;
            if (observed)
            {
                if (epoch != prevEpoch)
                {
                    if (file is not null) { Record(FirstStepEvent.ProjectReopened); NoteFile(file); }
                }
                else
                {
                    var stepBack = undone != prevUndone;
                    var moved = stepBack || redone != prevRedone;
                    // A committed edit (never an undo or redo) since the last refresh.
                    var committed = !moved && commits != prevCommits;
                    if (stepBack) Record(FirstStepEvent.UndoDone);
                    if (!moved)
                    {
                        if (pieces > prevPieces) Record(FirstStepEvent.PieceDrawn);
                        // Seen on the added piece itself, so any window or command that commits a seam-allowance piece counts.
                        if (committed && w.Document.Pieces.Any(p => !prevPieceIds.Contains(p.Id) && SeamAllowanceName.IsCreatedByOffset(p.Name)))
                            Record(FirstStepEvent.SeamAllowanceAdded);
                        if (selected is not null && selected.Id == prevSelected)
                        {
                            if (committed && !string.Equals(selected.Name, prevSelectedName, StringComparison.Ordinal)) Record(FirstStepEvent.PieceRenamed);
                            var sizeChanged = Math.Abs((bounds.MaxX - bounds.MinX) - (prevBounds.MaxX - prevBounds.MinX)) > 1e-9 || Math.Abs((bounds.MaxY - bounds.MinY) - (prevBounds.MaxY - prevBounds.MinY)) > 1e-9;
                            var positionChanged = Math.Abs(bounds.MinX - prevBounds.MinX) > 1e-9 || Math.Abs(bounds.MinY - prevBounds.MinY) > 1e-9;
                            if (sizeChanged) Record(FirstStepEvent.SizeChanged); else if (positionChanged) Record(FirstStepEvent.PieceMoved);
                        }
                    }
                    if (prevUnsaved && !unsaved && file is not null) { Record(FirstStepEvent.ProjectSaved); NoteFile(file); }
                    else if (file is not null && file != prevFile) NoteFile(file);
                }
            }
            (observed, prevEpoch, prevPieces, prevSelected, prevBounds, prevUnsaved, prevFile) =
                (true, epoch, pieces, selected?.Id ?? Guid.Empty, bounds, unsaved, file);
            (prevSelectedName, prevCommits, prevUndone, prevRedone) = (selected?.Name, commits, undone, redone);
            // The ids are only needed to find a newly added piece, so they are taken again only when the document changed.
            if (documentChanged) prevPieceIds = w.Document.Pieces.Select(p => p.Id).ToHashSet();
        }

        private GuideSituation Situation(PatternPiece? selected, int pieceCount) => new()
        {
            PieceCount = pieceCount, IsEmptyProject = pieceCount == 0, HasSelectedPiece = selected is not null,
            HasUnsavedChanges = w.HasUnsavedWork, FilePathKnown = w.filePath is not null,
            HasRecoveryNotice = w.recoveryNotice.Visibility == System.Windows.Visibility.Visible,
            ImportedWithWarnings = w.dxfReview.Visibility == System.Windows.Visibility.Visible,
            IsFirstLaunch = firstLaunch, ActiveToolName = w.ActiveTool, HasPendingDrawing = w.canvas.HasPendingDrawing,
            SelectedCanResize = selected is not null && w.IsPlainRectangle(selected),
            ExampleLoaded = exampleEpoch == w.projectEpoch && w.filePath is null, HasTriedEditing = steps.HasTriedEditing,
            // A dismissed list ("Gizle") leaves the guide exactly as it was before the list continued.
            NextFirstStep = steps.IsDismissed ? null : steps.NextPending,
            SelectedPieceName = selected?.Name,
        };

        private string? RecentName => recentExists && recent.Count > 0 ? Path.GetFileName(recent[0]) : null;

        private void UpdateCard(PatternPiece? selected, int pieceCount, bool unsaved)
        {
            var situation = Situation(selected, pieceCount);
            var tasks = StartTasks.For(situation, RecentName);
            // The sample choice lasts only while a sample may still be opened into this same clean, empty project.
            if (sampleChoiceEpoch != w.projectEpoch || !tasks.Any(t => t.Id == "try-example" && t.Enabled)) sampleChoiceEpoch = null;
            card!.Update(GuideRules.NextStep(situation), tasks, sampleChoiceEpoch is null ? null : SamplePatterns.All, selected, pieceCount, steps);
        }

        private void RunStartTask(StartTask task)
        {
            try
            {
                switch (task.Id)
                {
                    case "type-size": commandBar!.SetText(task.SuggestedCommand ?? "120 x 80 dikdörtgen"); break;
                    case "open-file": RaiseClick("Aç…"); break;
                    case "try-example": OfferSamples(); break;
                    case "continue-last": ContinueLast(); break;
                }
            }
            catch (Exception ex) when (ex is InvalidOperationException or IOException or UnauthorizedAccessException)
            {
                w.SetStatus("İşlem tamamlanamadı · " + ex.Message);
            }
        }

        // True when a sample may be opened now (a clean, empty project); otherwise says why in the status line.
        private bool ExampleAllowed()
        {
            var situation = Situation(null, w.Document.Pieces.Count);
            var task = StartTasks.For(situation, RecentName).FirstOrDefault(t => t.Id == "try-example");
            if (task is { Enabled: true }) return true;
            w.SetStatus(task?.DisabledReason ?? "Örnek yalnızca boş, yeni bir projede açılır.");
            return false;
        }

        // "Hazır örneği aç": shows the sample choice in the side card; the project is not changed.
        private void OfferSamples()
        {
            if (!ExampleAllowed())
            {
                sampleChoiceEpoch = null;
                w.Refresh();
                return;
            }
            sampleChoiceEpoch = w.projectEpoch;
            w.Refresh();
        }

        // "Örnek seçmekten vazgeç": back to the start tasks; the project is not changed.
        private void CloseSampleChoice()
        {
            sampleChoiceEpoch = null;
            w.Refresh();
        }

        // Loads a sample (the body sample when none is named) only into a clean, empty project, as a new unsaved project with an
        // empty history (the one place a project changes without a preview). A choice clicked after the project changed is refused.
        internal bool LoadExample(SamplePattern? sample = null)
        {
            if (!ExampleAllowed())
            {
                sampleChoiceEpoch = null;
                w.Refresh();
                return false;
            }
            sampleChoiceEpoch = null;
            w.LoadDocument((sample ?? SamplePatterns.All[0]).Build());
            exampleEpoch = w.projectEpoch;
            w.SetStatus("Hazır örnek açıldı; kaydederseniz yeni bir proje olur.");
            w.Refresh();
            return true;
        }

        // Opens the most recent file through the same guarded path as the Aç button (it asks before discarding work).
        internal Task? ContinueLast()
        {
            RefreshRecentExists();
            if (recent.Count == 0 || !recentExists)
            {
                w.SetStatus("Son çalışma bulunamadı; Aç düğmesiyle seçin.");
                w.Refresh();
                return null;
            }
            return OpenRecent(recent[0]);
        }

        private async Task OpenRecent(string path)
        {
            try { await w.OpenProjectFileAsync(path); }
            catch (Exception ex) when (ex is InvalidOperationException or IOException or UnauthorizedAccessException)
            { w.SetStatus("Dosya açılamadı · " + ex.Message); }
        }

        private void DismissFirstSteps()
        {
            Record(FirstStepEvent.Dismissed);
            w.Refresh();
        }
    }
}
