namespace TekstilCAD.Core;

/// <summary>
/// Owns a document's editing transactions, selection, bounded history and saved-content checkpoint.
/// Consumers may read Document, but must perform mutations through Execute. This class is single-threaded.
/// Loaded inputs and committed results are cloned so callers cannot retain mutable input ownership.
/// </summary>
public sealed class DocumentSession
{
    private DocumentHistory history;
    private ProjectDocument savedDocument;
    private Guid? selectedId;
    private bool explicitlyUnsaved;
    private bool executing;

    public ProjectDocument Document { get; private set; }
    public Guid? SelectedId
    {
        get => selectedId;
        set => selectedId = value is { } id && Document.Pieces.Any(p => p.Id == id) ? id : null;
    }
    public bool IsDirty => explicitlyUnsaved || !ContentEquals(Document, savedDocument);
    public int UndoCount => history.UndoCount;
    public int RedoCount => history.RedoCount;
    public long StoredPointCount => history.StoredPointCount;
    /// <summary>Snapshots discarded for history capacity during this session's lifetime; loading a document does not reset this monotonic counter.</summary>
    public long CapacityDiscardedSnapshots => history.CapacityDiscardedSnapshots;
    /// <summary>Committed content changes (an <see cref="Execute"/> that changed the document) during this session's lifetime. Monotonic; loading does not reset it.</summary>
    public long CommittedEdits { get; private set; }
    /// <summary>Successful <see cref="Undo"/> steps during this session's lifetime. Monotonic; unlike <see cref="UndoCount"/> it also moves when the history is at capacity.</summary>
    public long UndoneSteps { get; private set; }
    /// <summary>Successful <see cref="Redo"/> steps during this session's lifetime. Monotonic; unlike <see cref="RedoCount"/> it also moves when the history is at capacity.</summary>
    public long RedoneSteps { get; private set; }
    public bool CanRetainCurrentUndoSnapshot => history.CanRetainSnapshot(Document);
    /// <summary>Checks whether a prospective document fits a single undo or redo snapshot.</summary>
    public bool CanRetainUndoSnapshot(ProjectDocument document) => history.CanRetainSnapshot(document);

    public DocumentSession(ProjectDocument? initial = null, int maximumSnapshots = 50, long maximumPoints = 2_000_000)
    {
        history = new(maximumSnapshots, maximumPoints);
        Document = (initial ?? new ProjectDocument()).Clone();
        savedDocument = Document.Clone();
    }

    public void Load(ProjectDocument document, Action<ProjectDocument>? validate = null)
    {
        EnsureNotExecuting();
        ArgumentNullException.ThrowIfNull(document);
        executing = true;
        try
        {
            var candidate = document.Clone();
            validate?.Invoke(candidate);
            // The validator must not retain ownership of the new live document either.
            var owned = candidate.Clone();
            var saved = owned.Clone();
            Document = owned;
            savedDocument = saved;
            selectedId = null;
            explicitlyUnsaved = false;
            history.Clear();
        }
        finally { executing = false; }
    }

    /// <summary>Install an unsaved import and its first undo step together, or keep the current session intact.</summary>
    public void LoadWithInitialEdit(ProjectDocument initial, ProjectDocument edited, Action<ProjectDocument> validate)
    {
        EnsureNotExecuting();
        ArgumentNullException.ThrowIfNull(initial);
        ArgumentNullException.ThrowIfNull(edited);
        ArgumentNullException.ThrowIfNull(validate);
        executing = true;
        try
        {
            var before = initial.Clone();
            var after = edited.Clone();
            validate(before);
            validate(after);
            if (ContentEquals(before, after))
                throw new InvalidOperationException("İlk düzenleme projeyi değiştirmedi.");
            var next = history.ForInitialEdit(before, after);
            var saved = before.Clone();
            var owned = after.Clone();
            Document = owned;
            savedDocument = saved;
            history = next;
            selectedId = null;
            explicitlyUnsaved = true;
            CommittedEdits++;
        }
        finally { executing = false; }
    }

    /// <returns>True only when document content changed. Selection alone is not a document edit.</returns>
    public bool Execute(Action<ProjectDocument> action, Action<ProjectDocument>? validate = null)
    {
        EnsureNotExecuting();
        ArgumentNullException.ThrowIfNull(action);
        var before = Document.Clone();
        var beforeSelection = selectedId;
        executing = true;
        try
        {
            action(Document);
            validate?.Invoke(Document);
            var changed = !ContentEquals(before, Document);
            // Clone even on no-op to detach lists/references supplied by the action or validator.
            var committed = changed ? Document.Clone() : before;
            if (changed) history.Record(before, beforeSelection);
            Document = committed;
            NormalizeSelection();
            if (changed) CommittedEdits++;
            return changed;
        }
        catch
        {
            Document = before;
            selectedId = beforeSelection;
            NormalizeSelection();
            throw;
        }
        finally { executing = false; }
    }

    public void MarkSaved()
    {
        EnsureNotExecuting();
        savedDocument = Document.Clone();
        explicitlyUnsaved = false;
    }

    /// <summary>Marks a newly imported/recovered document as requiring its first durable save.</summary>
    public void MarkUnsaved()
    {
        EnsureNotExecuting();
        explicitlyUnsaved = true;
    }

    public bool Undo()
    {
        EnsureNotExecuting();
        if (!Restore(history.UndoState(Document, selectedId))) return false;
        UndoneSteps++;
        return true;
    }

    public bool Redo()
    {
        EnsureNotExecuting();
        if (!Restore(history.RedoState(Document, selectedId))) return false;
        RedoneSteps++;
        return true;
    }

    private bool Restore(DocumentHistoryState? state)
    {
        if (state is null) return false;
        Document = state.Document;
        selectedId = state.SelectedId;
        NormalizeSelection();
        return true;
    }

    private void NormalizeSelection() => SelectedId = selectedId;

    private void EnsureNotExecuting()
    {
        if (executing) throw new InvalidOperationException("An editing transaction cannot start another transaction or change its save/history state.");
    }

    /// <summary>Exact equality of persisted model fields; selection and object identity are excluded.</summary>
    private static bool MetadataEquals(PieceMetadata? a, PieceMetadata? b) => ReferenceEquals(a,b) || (a is not null && b is not null && a.Role == b.Role && a.Size == b.Size && a.Material == b.Material && a.Quantity == b.Quantity);
    // Coordinate bits are persisted, including signed zero. Snapshot equality
    // must notice changes that a later grade or save would otherwise discard.
    private static bool PointBitsEqual(Point2 a,Point2 b) =>
        BitConverter.DoubleToInt64Bits(a.X)==BitConverter.DoubleToInt64Bits(b.X) &&
        BitConverter.DoubleToInt64Bits(a.Y)==BitConverter.DoubleToInt64Bits(b.Y);
    private static bool PointListsEqual(IReadOnlyList<Point2> a,IReadOnlyList<Point2> b)
    {
        if(a.Count!=b.Count)return false;
        for(var i=0;i<a.Count;i++)if(!PointBitsEqual(a[i],b[i]))return false;
        return true;
    }
    private static bool DoubleBitsEqual(double a, double b) =>
        BitConverter.DoubleToInt64Bits(a) == BitConverter.DoubleToInt64Bits(b);
    private static bool CurveEquals(CurveSegment a, CurveSegment b) => (a, b) switch
    {
        (CurveSegment.Line x, CurveSegment.Line y) =>
            PointBitsEqual(x.Start, y.Start) && PointBitsEqual(x.End, y.End),
        (CurveSegment.CubicBezier x, CurveSegment.CubicBezier y) =>
            PointBitsEqual(x.P0, y.P0) && PointBitsEqual(x.P1, y.P1) &&
            PointBitsEqual(x.P2, y.P2) && PointBitsEqual(x.P3, y.P3),
        (CurveSegment.Arc x, CurveSegment.Arc y) =>
            PointBitsEqual(x.Center, y.Center) && DoubleBitsEqual(x.Radius, y.Radius) &&
            DoubleBitsEqual(x.StartAngle, y.StartAngle) && DoubleBitsEqual(x.SweepAngle, y.SweepAngle),
        _ => false
    };
    private static bool CurvesEqual(List<CurveSegment>? a, List<CurveSegment>? b) =>
        ReferenceEquals(a, b) || (a is not null && b is not null &&
            a.Count == b.Count && a.Zip(b).All(pair => CurveEquals(pair.First, pair.Second)));
    private static bool GrainlineEquals(Grainline? a, Grainline? b) => ReferenceEquals(a,b) ||
        (a is not null && b is not null && PointBitsEqual(a.Start,b.Start) && PointBitsEqual(a.End,b.End) && a.NeedsReview == b.NeedsReview);
    private static bool NotchesEqual(List<NotchMark>? a,List<NotchMark>? b) => ReferenceEquals(a,b) ||
        (a is not null && b is not null && a.Count==b.Count && a.Zip(b).All(pair=>pair.First.VertexIndex==pair.Second.VertexIndex && PointBitsEqual(pair.First.Position,pair.Second.Position)));
    private static bool DartsEqual(List<DartMark>? a,List<DartMark>? b) => ReferenceEquals(a,b) ||
        (a is not null && b is not null && a.Count==b.Count && a.Zip(b).All(pair=>pair.First.EdgeIndex==pair.Second.EdgeIndex &&
            BitConverter.DoubleToInt64Bits(pair.First.StartFraction)==BitConverter.DoubleToInt64Bits(pair.Second.StartFraction) &&
            BitConverter.DoubleToInt64Bits(pair.First.EndFraction)==BitConverter.DoubleToInt64Bits(pair.Second.EndFraction) &&
            BitConverter.DoubleToInt64Bits(pair.First.DepthMm)==BitConverter.DoubleToInt64Bits(pair.Second.DepthMm)));
    private static bool NestingEquals(NestingSnapshot? a, NestingSnapshot? b) => ReferenceEquals(a,b) ||
        (a is not null && b is not null && a.FabricWidth == b.FabricWidth && a.UsedLength == b.UsedLength &&
         BitConverter.DoubleToInt64Bits(a.Gap)==BitConverter.DoubleToInt64Bits(b.Gap) &&
         BitConverter.DoubleToInt64Bits(a.EdgeMargin)==BitConverter.DoubleToInt64Bits(b.EdgeMargin) && a.Algorithm == b.Algorithm &&
         a.LayoutFingerprint == b.LayoutFingerprint && a.Placements.SequenceEqual(b.Placements) &&
         (a.RotationTrace is null ? b.RotationTrace is null : b.RotationTrace is not null && RotatedNestingTrace.ContentEquals(a.RotationTrace,b.RotationTrace)));
    private static bool ProvenanceEquals(DxfImportProvenance? a, DxfImportProvenance? b) => ReferenceEquals(a,b) ||
        (a is not null && b is not null && a.SourceFileName==b.SourceFileName && a.SourceSha256==b.SourceSha256 &&
         a.SourceByteLength==b.SourceByteLength && a.MillimetersPerUnit==b.MillimetersPerUnit &&
         a.Warnings.SequenceEqual(b.Warnings) && a.PieceIds.SequenceEqual(b.PieceIds));
    public static bool ContentEquals(ProjectDocument left, ProjectDocument right)
    {
        if (!ProvenanceEquals(left.ImportProvenance,right.ImportProvenance)) return false;
        if (!NestingEquals(left.NestingSnapshot,right.NestingSnapshot)) return false;
        if (!string.Equals(left.Name, right.Name, StringComparison.Ordinal) || left.Pieces.Count != right.Pieces.Count) return false;
        for (var i = 0; i < left.Pieces.Count; i++)
        {
            var a = left.Pieces[i]; var b = right.Pieces[i];
            if (a.Id != b.Id || a.LayerId != b.LayerId || !string.Equals(a.Name, b.Name, StringComparison.Ordinal) || a.Closed != b.Closed || a.Points.Count != b.Points.Count || !CurvesEqual(a.Curves,b.Curves) || !MetadataEquals(a.Metadata,b.Metadata) || !GrainlineEquals(a.Grainline,b.Grainline) || !NotchesEqual(a.Notches,b.Notches) || !DartsEqual(a.Darts,b.Darts)) return false;
            for (var j = 0; j < a.Points.Count; j++)
                if (!PointBitsEqual(a.Points[j],b.Points[j])) return false;
        }
        if (left.GradingRules.Count != right.GradingRules.Count) return false;
        if (!LayersEquals(left.Layers,right.Layers)) return false;
        for (var i = 0; i < left.GradingRules.Count; i++)
        {
            var a = left.GradingRules[i]; var b = right.GradingRules[i];
            if (a.SourcePieceId != b.SourcePieceId || a.SourceClosed != b.SourceClosed ||
                !PointListsEqual(a.SourcePoints,b.SourcePoints) || !PointListsEqual(a.Deltas,b.Deltas)) return false;
        }
        return true;
    }
    private static bool LayersEquals(List<Layer>? left, List<Layer>? right)
    {
        var a = left ?? Layer.Defaults();
        var b = right ?? Layer.Defaults();
        if (a.Count != b.Count) return false;
        for (var i = 0; i < a.Count; i++)
            if (a[i].Id != b[i].Id || !string.Equals(a[i].Name, b[i].Name, StringComparison.Ordinal) ||
                a[i].Visible != b[i].Visible || a[i].Locked != b[i].Locked) return false;
        return true;
    }
}
