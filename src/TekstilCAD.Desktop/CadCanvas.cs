using System.Globalization;
using System.Text;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Automation.Peers;
using System.Windows.Input;
using System.Windows.Media;
using TekstilCAD.Core;
using TekstilCAD.FileFormats;
using TekstilCAD.Patterns;
using Geometry = TekstilCAD.Core.Geometry;

namespace TekstilCAD.Desktop;

public sealed class CadCanvas : FrameworkElement
{
    private readonly MainWindow owner;
    // Quadratic contour checks above this size run off the UI thread.
    internal const int SynchronousVertexLimit=512;
    // Distinguish a committed document change from a later UI refresh failure.
    private long observedCommits;
    private double scale=1.15;
    private Vector offset=new(80,65);
    private bool ghostViewSaved;
    private double ghostPreviousScale;
    private Vector ghostPreviousOffset;
    private List<Point2> drawing=[];
    private Point2 cursor;
    private Point? panStart;
    private Guid? dragId;
    internal bool HasActiveDragPreview => dragId is not null;
    private int dragVertex = -1;
    private Point2 dragOrigin;
    private Point? dragScreenOrigin;
    private List<Point2>? dragOriginal, dragPreview;
    private Grainline? dragOriginalGrainline;
    private Grainline? dragPreviewGrainline;
    private Point2 dragTranslation;
    private PatternPiece? dragSourceSnapshot;
    // Additional pieces moved with the primary one during a group drag.
    private List<PatternPiece> dragGroupSnapshots = [];
    private readonly Dictionary<Guid,List<Point2>> dragGroupPreviews = [];
    private readonly Dictionary<Guid,Grainline?> dragGroupPreviewGrainlines = [];
    private Guid? collapseSelectionOnClick;
    private GradingRuleSet? dragRuleReference,dragRuleSnapshot;
    private bool dragRuleEligible;
    private CancellationTokenSource? largeCompletionCancellation;
    private CancellationTokenSource? largeVertexCancellation;
    internal Task? LargeVertexValidationTask { get; private set; }
    internal Action? BeforeLargeVertexValidationForVerification { get; set; }
    internal bool LargeVertexValidationRunning => largeVertexCancellation is not null;
    internal Task? LargeCompletionTask { get; private set; }
    internal Action? BeforeLargeCompletionForVerification { get; set; }
    internal bool LargeCompletionRunning => largeCompletionCancellation is not null;
    /// <summary>True while an unfinished drawing has points not yet committed to the document.</summary>
    internal bool HasPendingDrawing => drawing.Count > 0;
    internal int PendingDrawingPointCount => drawing.Count;
    internal Point2? LastPendingDrawingPoint => drawing.Count == 0 ? null : drawing[^1];

    /// <summary>Describes the next actual drawing action; sampled curves are not parametric.</summary>
    internal string ToolGuidance(string tool) => tool switch
    {
        "Seç" => "Bir parçaya tıklayın; taşımak için parçayı veya noktasını sürükleyin.",
        "Çizgi" => drawing.Count == 0 ? "Çizginin başlangıcına tıklayın." : "Çizginin bitişine tıklayın; Esc iptal eder.",
        "Dikdörtgen" => drawing.Count == 0 ? "Dikdörtgenin ilk köşesine tıklayın." : "Karşı köşeye tıklayın; Esc iptal eder.",
        "Bézier" => drawing.Count switch
        {
            0 => "Eğrinin başlangıcına tıklayın. Sonuç örneklenmiş çizgidir.",
            1 => "Birinci kontrol noktasına tıklayın; Esc iptal eder.",
            2 => "İkinci kontrol noktasına tıklayın; Esc iptal eder.",
            _ => "Eğrinin bitişine tıklayın; Esc iptal eder."
        },
        "Yay" => drawing.Count switch
        {
            0 => "Yayın merkezine tıklayın. Sonuç örneklenmiş çizgidir.",
            1 => "Başlangıca tıklayın; merkezden uzaklık yarıçapı belirler. Esc iptal eder.",
            _ => "Saat yönünde bitiş yönüne tıklayın; yarıçap değişmez. Esc iptal eder."
        },
        "Çoklu çizgi" => $"Noktaları tıklayın ({drawing.Count} nokta); açık bitirmek için en az 2 nokta ve Shift+Enter veya Açık çizgiyi bitir düğmesi, kapatmak için en az 3 nokta ve Enter kullanın. Esc iptal eder.",
        _ => "Başlamak için çizim alanına tıklayın."
    };

    /// <summary>Returns an independent copy; no project geometry is committed.</summary>
    internal RecoveryPendingDrawing? CapturePendingDrawing() => drawing.Count == 0
        ? null : new RecoveryPendingDrawing(owner.ActiveTool, drawing.ToArray());

    /// <summary>Checks the complete snapshot before any active tool or canvas state changes.</summary>
    internal static void ValidatePendingDrawing(RecoveryPendingDrawing snapshot)
    {
        ArgumentNullException.ThrowIfNull(snapshot);
        var maximum = snapshot.Tool switch
        {
            "Çizgi" or "Dikdörtgen" => 1,
            "Bézier" => 3,
            "Yay" => 2,
            "Çoklu çizgi" => 10_000,
            _ => throw new ArgumentException("Kurtarılan çizimin aracı desteklenmiyor.")
        };
        if (snapshot.Points is null || snapshot.Points.Count < 1 || snapshot.Points.Count > maximum)
            throw new ArgumentException("Kurtarılan çizimin nokta sayısı geçersiz.");
        foreach (var point in snapshot.Points) Geometry.Validate(point);
    }

    // Prepare before the document is replaced: validation and allocation may fail.
    internal static List<Point2> PreparePendingDrawing(RecoveryPendingDrawing? snapshot)
    {
        if (snapshot is null) return [];
        ValidatePendingDrawing(snapshot);
        var points = snapshot.Points.ToList();
        ValidatePendingDrawing(new RecoveryPendingDrawing(snapshot.Tool, points));
        return points;
    }

    // Recovery calls this immediately after committing the document. No UI events,
    // cancellation callbacks, validation, or allocation may intervene here.
    internal void InstallPreparedPendingDrawing(List<Point2> points)
    {
        drawing = points;
        cursor = points.Count == 0 ? default : points[^1];
        ClearDrag();
        panStart = null;
    }

    /// <summary>Restores an unfinished preview only; the caller selects its validated tool first.</summary>
    internal void RestorePendingDrawing(RecoveryPendingDrawing snapshot)
    {
        ValidatePendingDrawing(snapshot);
        if (owner.ActiveTool != snapshot.Tool)
            throw new InvalidOperationException("Kurtarılan çizimin aracı seçili değil.");
        var points = snapshot.Points.ToList();
        // All checks precede mutation so invalid input leaves any existing preview intact.
        CancelLargeCompletion();
        drawing = points;
        cursor = points[^1];
        ClearDrag(); panStart = null; ReleaseMouseCapture(); InvalidateVisual();
        owner.PendingDrawingChanged();
    }
    private const string KeyboardHelp = "Kalıp alanı. Page Up ve Page Down ile yakınlaştırın veya uzaklaştırın; Alt ve oklarla görünümü kaydırın. Seçili parçayı oklarla 1 mm, Shift ve oklarla 10 mm, Ctrl ve oklarla 0,1 mm taşıyın. Backspace tamamlanmamış çizimin son noktasını kaldırır. Escape çizim veya sürükleme önizlemesini iptal eder. Proje işlemlerini geri almak için Ctrl+Z kullanın.";
    public CadCanvas(MainWindow owner)
    {
        this.owner=owner; Focusable=true; ClipToBounds=true;
        AutomationProperties.SetName(this,"Kalıp çalışma alanı");
        AutomationProperties.SetHelpText(this,KeyboardHelp);
        ToolTip=KeyboardHelp;
        GotKeyboardFocus+=(_,_)=> { InvalidateVisual();if(!LargeVertexValidationRunning && !LargeCompletionRunning)owner.SetStatus(ToolGuidance(owner.ActiveTool)+" · Oklar: 1 mm · Shift+ok: 10 mm · Ctrl+ok: 0,1 mm",announce:false); };
        LostKeyboardFocus+=(_,_)=>InvalidateVisual();
        MouseDown+=(s,e)=>Safe(()=>Down(s,e), restoreDrawingOnFailure:true); MouseMove+=(s,e)=>Safe(()=>Move(s,e));
        MouseUp+=(s,e)=>Safe(()=>Up(e)); MouseWheel+=(s,e)=>Safe(()=>Wheel(s,e));
        LostMouseCapture+=(_,_)=> { panStart=null; ClearDrag(); InvalidateVisual(); };
    }
    protected override AutomationPeer OnCreateAutomationPeer() => new CanvasAutomationPeer(this);
    private sealed class CanvasAutomationPeer(CadCanvas canvas) : FrameworkElementAutomationPeer(canvas)
    {
        protected override string GetClassNameCore() => nameof(CadCanvas);
        protected override AutomationControlType GetAutomationControlTypeCore() => AutomationControlType.Custom;
    }
    protected override void OnKeyDown(KeyEventArgs e)
    {
        base.OnKeyDown(e);
        // A text box, list or other control owns its arrow keys; never use IsKeyboardFocusWithin here.
        if(e.Handled || !IsKeyboardFocused)return;
        var key=e.Key==Key.System ? e.SystemKey : e.Key;
        var modifiers=Keyboard.Modifiers;
        if(modifiers==ModifierKeys.None && key is Key.PageUp or Key.PageDown)
        { e.Handled=true;ZoomView(key==Key.PageUp);return; }
        if(modifiers==ModifierKeys.Alt && IsMovementKey(key))
        {
            e.Handled=true;
            PanView(key==Key.Left ? 80 : key==Key.Right ? -80 : 0,
                    key==Key.Up ? 80 : key==Key.Down ? -80 : 0);
            return;
        }
        if(e.Key==Key.Escape)
        {
            e.Handled=true;CancelDrawing();owner.ClearCanvasError();owner.SetStatus("Önizleme iptal edildi · Proje geometrisi değişmedi");return;
        }
        if(!IsMovementKey(e.Key) || !IsMovementModifier(modifiers))return;
        e.Handled=true;Safe(()=>MoveSelectionByKeyboard(e.Key,modifiers));
    }
    private static bool IsMovementKey(Key key) => key is Key.Left or Key.Right or Key.Up or Key.Down;
    private static bool IsMovementModifier(ModifierKeys modifiers) => modifiers is ModifierKeys.None or ModifierKeys.Shift or ModifierKeys.Control;
    // Kept separate from the focus gate for deterministic command verification without showing a window.
    private void MoveSelectionByKeyboard(Key key,ModifierKeys modifiers)
    {
        if(!IsMovementKey(key) || !IsMovementModifier(modifiers))return;
        if(LargeVertexValidationRunning || LargeCompletionRunning)
        { owner.SetStatus("Doğrulama sürüyor; taşımak için bitmesini bekleyin veya Esc ile iptal edin.");return; }
        if(drawing.Count>0 || dragId is not null || panStart is not null)
        { owner.SetStatus("Önce çizimi tamamlayın veya Esc ile önizlemeyi iptal edin; ardından oklarla taşıyın.");return; }
        var piece=owner.Selected;
        if(piece is null)
        { owner.SetStatus("Taşımak için önce proje parçaları listesinden veya kalıp alanından bir parça seçin.");return; }
        if(owner.HasPropertyDraftFor(piece.Id))
        { owner.SetStatus("Parça taşınmadı · Önce bu parçanın ad ve konum taslağını uygulayın veya temizleyin.");return; }
        var step=modifiers==ModifierKeys.Control ? .1 : modifiers==ModifierKeys.Shift ? 10 : 1;
        var dx=key==Key.Left ? -step : key==Key.Right ? step : 0;
        var dy=key==Key.Up ? -step : key==Key.Down ? step : 0;
        var id=piece.Id;
        var (translated,translatedNotches)=MarkedPieceTranslation.Translate(piece,dx,dy);
        var translatedGrain=GrainlineTransform.Translate(piece.Grainline,piece.Points[0],translated[0],dx,dy);
        var rule=owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==id);
        var translatedRule=rule?.TranslatedFor(piece,translated,dx,dy);
        owner.CommitObserved($"Parça klavyeyle taşındı · X {dx.ToString("0.#",CultureInfo.GetCultureInfo("tr-TR"))} mm · Y {dy.ToString("0.#",CultureInfo.GetCultureInfo("tr-TR"))} mm",()=>
        {
            var target=owner.Document.Pieces.FirstOrDefault(p=>p.Id==id)
                ?? throw new InvalidOperationException("Seçili parça değişti. Yeniden seçerek taşıyın.");
            target.Points=translated;target.Notches=translatedNotches;
            target.Grainline=translatedGrain;
            if(translatedRule is not null)
                owner.Document.GradingRules[owner.Document.GradingRules.IndexOf(rule!)]=translatedRule;
        },()=>observedCommits++);
        if(rule is not null && translatedRule is null)
            owner.ShowCanvasError("Parça taşındı; kayıtlı serileme kuralı önceki kontura ait. Serilemeden önce kuralı gözden geçirin.");
        else owner.ClearCanvasError();
    }
    private void Safe(Action action, bool restoreDrawingOnFailure = false, Action<string>? reportError = null)
    {
        // A failed final click can append a point before validation. Restore the
        // earlier preview rather than losing the user's entire unfinished drawing.
        var previousDrawing = restoreDrawingOnFailure ? drawing.ToList() : null;
        var previousDocument=owner.Document;
        var commitsBefore=observedCommits;
        try { action(); if(restoreDrawingOnFailure && previousDrawing is not null && (!previousDrawing.SequenceEqual(drawing) || !ReferenceEquals(previousDocument,owner.Document)))owner.ClearCanvasError(); }
        catch (Exception ex) when ((observedCommits != commitsBefore && IsNonFatal(ex)) ||
            ex is ArgumentException or InvalidOperationException or ArithmeticException or System.IO.InvalidDataException or OperationCanceledException)
        {
            var committed=observedCommits!=commitsBefore;
            if (!committed && previousDrawing is not null) drawing = previousDrawing;
            ClearDrag(); panStart=null; ReleaseMouseCapture(); InvalidateVisual();
            var message=committed
                ? "İşlem projeye uygulandı, ancak görünüm yenilenemedi. Ana çalışma alanını ve geri alma geçmişini kontrol edin: " + ex.Message
                : "İşlem uygulanmadı: " + ex.Message + (drawing.Count > 0 ? " · Önceki çizim noktaları korundu." : "");
            owner.ShowCanvasError(message);
            reportError?.Invoke(message);
        }
        finally
        {
            // Notify only after the action (or rollback) has completed. This avoids
            // exposing an invalid intermediate final click to recovery/UI state.
            if (previousDrawing is not null && !previousDrawing.SequenceEqual(drawing))
            {
                CancelLargeCompletion();
                owner.PendingDrawingChanged();
            }
        }
    }
    // Once a mutation has committed, unexpected ordinary UI failures must not
    // escape as if the edit did not happen. Keep catastrophic CLR failures out.
    private static bool IsNonFatal(Exception ex) => ex is not (OutOfMemoryException or StackOverflowException or AccessViolationException);
    private void ClearDrag() { dragId=null;dragVertex=-1;dragOriginal=null;dragPreview=null;dragScreenOrigin=null;dragOriginalGrainline=null;dragPreviewGrainline=null;dragSourceSnapshot=null;dragRuleReference=null;dragRuleSnapshot=null;dragRuleEligible=false;dragTranslation=default;dragGroupSnapshots=[];dragGroupPreviews.Clear();dragGroupPreviewGrainlines.Clear();collapseSelectionOnClick=null; }
    internal void CancelLargeCompletion() => largeCompletionCancellation?.Cancel();
    internal void CancelLargeVertexValidation() => largeVertexCancellation?.Cancel();
    public void CancelDrawing() { CancelLargeCompletion();CancelLargeVertexValidation();var changed=drawing.Count>0;drawing.Clear();ClearDrag();panStart=null;ReleaseMouseCapture();InvalidateVisual();if(changed)owner.PendingDrawingChanged(); }
    /// <summary>Removes one uncommitted drawing point without altering project history.</summary>
    internal void RemoveLastPendingPoint()
    {
        if(LargeVertexValidationRunning || LargeCompletionRunning)
        { owner.SetStatus("Doğrulama sürüyor; son noktayı kaldırmak için bitmesini bekleyin veya Esc ile iptal edin.");return; }
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        if(drawing.Count==0 || owner.ActiveTool is not ("Çizgi" or "Dikdörtgen" or "Bézier" or "Yay" or "Çoklu çizgi"))return;
        drawing.RemoveAt(drawing.Count-1);
        owner.PendingDrawingChanged();
        owner.ClearCanvasError();
        InvalidateVisual();
        owner.SetStatus($"Son nokta kaldırıldı · {drawing.Count} nokta kaldı. {ToolGuidance(owner.ActiveTool)}");
    }
    // Coordinate entry has no live canvas pointer; after removing a point,
    // keep the rubber-band preview at the last retained vertex.
    internal void AnchorPreviewToLastPendingPoint()
    {
        cursor=drawing.Count>0 ? drawing[^1] : default;
        InvalidateVisual();
    }
    private void AddValidated(List<Point2> points,bool closed,CurveSegment? sourceCurve = null)
    {
        foreach(var point in points) Geometry.Validate(point);
        if(closed) Geometry.ValidateContour(points);
        else
        {
            // Drawing must obey the same open-path rules as later point edits
            // and joins. A sampled curve can double back or intersect itself.
            try { LargeOpenPathValidator.Validate(points); }
            catch (ArgumentException ex)
            { throw new ArgumentException("Açık çizgi sıfır uzunluklu, üst üste binen veya kesişen kenar içeriyor; çizim tamamlanmadı.", ex); }
        }
        owner.AddPiece(points,closed,()=> { observedCommits++;drawing.Clear(); },
            sourceCurve is null ? null : [sourceCurve]);
    }
    public void FinishPolyline()
        => FinishPolylineCore(true);
    internal void FinishOpenPolyline()
        => FinishPolylineCore(false);
    private void FinishPolylineCore(bool closed)
    {
        if(owner.ActiveTool!="Çoklu çizgi" || drawing.Count<(closed ? 3 : 2))
        { owner.SetStatus(closed ? "Kapalı kontur için Çoklu çizgi aracında en az 3 nokta gerekir." : "Açık çizgi için Çoklu çizgi aracında en az 2 nokta gerekir.");return; }
        if(LargeCompletionRunning || LargeVertexValidationRunning) { owner.SetStatus("Çizim veya nokta doğrulaması sürüyor; lütfen bekleyin.");return; }
        if(drawing.Count<=SynchronousVertexLimit)
        { Safe(()=> { AddValidated([..drawing],closed);InvalidateVisual(); }, restoreDrawingOnFailure:true);return; }
        var points=drawing.ToArray();
        var document=owner.Document;
        var cancellation=new CancellationTokenSource();
        largeCompletionCancellation=cancellation;
        LargeCompletionTask=FinishLargePolylineAsync(points,document,cancellation,closed);
    }
    private async Task FinishLargePolylineAsync(Point2[] points, ProjectDocument document, CancellationTokenSource cancellation,bool closed)
    {
        owner.SetStatus("Büyük çizim arka planda doğrulanıyor. Dikiş payı 4096, tek beden serileme 7071 ve pastal 2000 noktayla sınırlıdır; toplu serileme ortak iş bütçesine tabidir. HPGL iş yükü sınırı nedeniyle büyük veya çok parçalı iş reddedilebilir.");
        var committed=false;
        try
        {
            await Task.Run(()=> { BeforeLargeCompletionForVerification?.Invoke();cancellation.Token.ThrowIfCancellationRequested();if(closed && points.Length<=Geometry.MaxValidatedContourVertices)Geometry.ValidateContour(points,cancellation.Token);else if(closed)LargeContourValidator.Validate(points,cancellation.Token);else LargeOpenPathValidator.Validate(points,cancellation.Token); },cancellation.Token);
            // No await occurs between checking the snapshot and committing it.
            if(cancellation.IsCancellationRequested || owner.IsWindowClosed || owner.ActiveTool!="Çoklu çizgi" || !drawing.SequenceEqual(points))return;
            if(!ReferenceEquals(owner.Document,document))
            { owner.SetStatus("Doğrulama sırasında proje değişti; çizim korunuyor. Tamamlamak için yeniden deneyin.");return; }
            owner.AddPiece(points.ToList(),closed,()=> { committed=true;drawing.Clear(); });owner.ClearCanvasError();
            InvalidateVisual();
            owner.SetStatus("Büyük çizim tamamlandı. Dikiş payı 4096, tek beden serileme 7071 ve pastal 2000 noktayla sınırlıdır; toplu serileme ortak iş bütçesine tabidir. HPGL iş yükü sınırı nedeniyle büyük veya çok parçalı iş reddedilebilir.");
        }
        catch(OperationCanceledException) when(cancellation.IsCancellationRequested && !committed) { }
        catch(OperationCanceledException ex) when(committed)
        { if(!owner.IsWindowClosed)owner.ShowCanvasError("Büyük çizim projeye eklendi, ancak görünüm yenilenemedi. Ana çalışma alanını ve geri alma geçmişini kontrol edin: "+ex.Message); }
        catch(Exception ex) when((committed && IsNonFatal(ex)) ||
            ex is ArgumentException or InvalidOperationException or ArithmeticException or System.IO.InvalidDataException)
        {
            if(!owner.IsWindowClosed && (committed || !cancellation.IsCancellationRequested))
                owner.ShowCanvasError(committed
                    ? "Büyük çizim projeye eklendi, ancak görünüm yenilenemedi. Ana çalışma alanını ve geri alma geçmişini kontrol edin: "+ex.Message
                    : "Büyük çizim tamamlanamadı: "+ex.Message+" · Önizleme ve kurtarma kaydı korundu.");
        }
        finally
        {
            if(ReferenceEquals(largeCompletionCancellation,cancellation))largeCompletionCancellation=null;
            cancellation.Dispose();
            if(committed && !owner.IsWindowClosed)owner.PendingDrawingChanged();
        }
    }
    public void Fit()
    {
        if(LargeVertexValidationRunning || LargeCompletionRunning)
        { owner.SetStatus("Doğrulama sürüyor; görünümü değiştirmek için bitmesini bekleyin.");return; }
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        var width=ActualWidth;var height=ActualHeight;
        if(!double.IsFinite(width) || !double.IsFinite(height) || width<1 || height<1)
        { owner.SetStatus("Çalışma alanı henüz hazır değil; görünümü yeniden deneyin.");return; }
        double minX=double.PositiveInfinity,minY=double.PositiveInfinity,maxX=double.NegativeInfinity,maxY=double.NegativeInfinity;
        var found=false;
        foreach(var piece in owner.Document.Pieces)
        {
            // Hidden layers are not framed: "show all" should show what is visible.
            if(!LayerTools.IsPieceVisible(owner.Document,piece))continue;
            foreach(var point in piece.Points)
            {
                if(!point.IsFinite)
                { owner.SetStatus("Proje koordinatları geçersiz; görünüm değiştirilmedi.");return; }
                found=true;
                minX=Math.Min(minX,point.X);minY=Math.Min(minY,point.Y);
                maxX=Math.Max(maxX,point.X);maxY=Math.Max(maxY,point.Y);
            }
        }
        // Grainlines can lie outside a contour, particularly when an edit
        // marked them for review. They must remain visible in an all-fit view.
        foreach(var piece in owner.Document.Pieces)
        {
            if(piece.Points.Count==0 || piece.Grainline is not { } grain)continue;
            if(!LayerTools.IsPieceVisible(owner.Document,piece))continue;
            foreach(var point in new[] { grain.Start,grain.End })
            {
                if(!point.IsFinite)
                { owner.SetStatus("İplik yönü koordinatları geçersiz; görünüm değiştirilmedi.");return; }
                minX=Math.Min(minX,point.X);minY=Math.Min(minY,point.Y);
                maxX=Math.Max(maxX,point.X);maxY=Math.Max(maxY,point.Y);
            }
        }
        // Coordinate entry can put an unfinished contour far from existing
        // pieces, or be the first drawing in an empty document. Include its
        // actual points without completing or changing the draft.
        foreach(var point in drawing)
        {
            if(!point.IsFinite)
            { owner.SetStatus("Çizim koordinatları geçersiz; görünüm değiştirilmedi.");return; }
            found=true;
            minX=Math.Min(minX,point.X);minY=Math.Min(minY,point.Y);
            maxX=Math.Max(maxX,point.X);maxY=Math.Max(maxY,point.Y);
        }
        if(!found) { owner.SetStatus("Gösterilecek parça veya çizim yok.");return; }
        var extentX=maxX-minX;var extentY=maxY-minY;
        if(!double.IsFinite(extentX) || !double.IsFinite(extentY))
        { owner.SetStatus("Proje sınırları hesaplanamadı; görünüm değiştirilmedi.");return; }
        var padding=Math.Min(55,Math.Min(width,height)*0.1);
        var availableWidth=width-2*padding;var availableHeight=height-2*padding;
        var fitX=extentX==0 ? double.PositiveInfinity : availableWidth/extentX;
        var fitY=extentY==0 ? double.PositiveInfinity : availableHeight/extentY;
        var requested=Math.Min(fitX,fitY);
        var newScale=double.IsPositiveInfinity(requested) ? 30 : Math.Clamp(requested,.02,30);
        var centerX=minX+extentX/2;var centerY=minY+extentY/2;
        var newOffset=new Vector(width/2-centerX*newScale,height/2-centerY*newScale);
        if(!double.IsFinite(newScale) || !double.IsFinite(newOffset.X) || !double.IsFinite(newOffset.Y))
        { owner.SetStatus("Proje görünümü hesaplanamadı; görünüm değiştirilmedi.");return; }
        scale=newScale;offset=newOffset;InvalidateVisual();owner.CanvasViewChanged();
        owner.SetStatus(extentX*newScale>availableWidth || extentY*newScale>availableHeight
            ? "Proje ortalandı; en düşük yakınlık sınırı nedeniyle tamamı görünmeyebilir."
            : drawing.Count>0 ? "Parçalar ve tamamlanmamış çizim çalışma alanında gösteriliyor · Proje geometrisi değişmedi."
            : "Tüm parçalar çalışma alanında gösteriliyor · Proje geometrisi değişmedi.");
    }
    /// <summary>Frames the current selection without changing project geometry or history.</summary>
    internal void FitSelectedPiece()
    {
        if(LargeVertexValidationRunning || LargeCompletionRunning)
        { owner.SetStatus("Doğrulama sürüyor; görünümü değiştirmek için bitmesini bekleyin.");return; }
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        var pieces=owner.SelectedPieces.Where(piece=>piece.Points.Count>0 && LayerTools.IsPieceVisible(owner.Document,piece)).ToList();
        if(pieces.Count==0)
        { owner.SetStatus(owner.SelectedIds.Count>0 ? "Seçili parçalar gizli katmanlarda; göstermek için önce katmanları görünür yapın." : "Göstermek için önce bir parça seçin.");return; }
        var width=ActualWidth;var height=ActualHeight;
        if(!double.IsFinite(width) || !double.IsFinite(height) || width<1 || height<1)
        { owner.SetStatus("Çalışma alanı henüz hazır değil; görünümü yeniden deneyin.");return; }
        double minX=double.PositiveInfinity,minY=double.PositiveInfinity,maxX=double.NegativeInfinity,maxY=double.NegativeInfinity;
        foreach(var piece in pieces)
        {
            foreach(var point in piece.Points)
            {
                if(!point.IsFinite)
                { owner.SetStatus("Seçili parçanın koordinatları geçersiz; görünüm değiştirilmedi.");return; }
                minX=Math.Min(minX,point.X);minY=Math.Min(minY,point.Y);
                maxX=Math.Max(maxX,point.X);maxY=Math.Max(maxY,point.Y);
            }
            if(piece.Grainline is { } grain)
            {
                foreach(var point in new[] { grain.Start,grain.End })
                {
                    if(!point.IsFinite)
                    { owner.SetStatus("İplik yönü koordinatları geçersiz; görünüm değiştirilmedi.");return; }
                    minX=Math.Min(minX,point.X);minY=Math.Min(minY,point.Y);
                    maxX=Math.Max(maxX,point.X);maxY=Math.Max(maxY,point.Y);
                }
            }
        }
        var extentX=maxX-minX;var extentY=maxY-minY;
        if(!double.IsFinite(extentX) || !double.IsFinite(extentY))
        { owner.SetStatus("Seçili parçanın sınırları hesaplanamadı; görünüm değiştirilmedi.");return; }
        var padding=Math.Min(55,Math.Min(width,height)*0.1);
        var availableWidth=width-2*padding;var availableHeight=height-2*padding;
        var fitX=extentX==0 ? double.PositiveInfinity : availableWidth/extentX;
        var fitY=extentY==0 ? double.PositiveInfinity : availableHeight/extentY;
        var requested=Math.Min(fitX,fitY);
        var newScale=double.IsPositiveInfinity(requested) ? 30 : Math.Clamp(requested,.02,30);
        var centerX=minX+extentX/2;var centerY=minY+extentY/2;
        var newOffset=new Vector(width/2-centerX*newScale,height/2-centerY*newScale);
        if(!double.IsFinite(newScale) || !double.IsFinite(newOffset.X) || !double.IsFinite(newOffset.Y))
        { owner.SetStatus("Seçili parçanın görünümü hesaplanamadı; görünüm değiştirilmedi.");return; }
        scale=newScale;offset=newOffset;InvalidateVisual();owner.CanvasViewChanged();
        owner.SetStatus(extentX*newScale>availableWidth || extentY*newScale>availableHeight
            ? "Seçili parça ortalandı; en düşük yakınlık sınırı nedeniyle tamamı görünmeyebilir."
            : "Seçili parça çalışma alanında gösteriliyor · Proje geometrisi değişmedi.");
    }
    // View navigation changes only the display transform, never document geometry.
    internal void ZoomView(bool zoomIn)
    {
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        if(ActualWidth<1 || ActualHeight<1)return;
        var center=new Point(ActualWidth/2,ActualHeight/2);
        var world=World(center,false);
        scale=Math.Clamp(scale*(zoomIn ? 1.15 : 1/1.15),.02,30);
        offset=new(center.X-world.X*scale,center.Y-world.Y*scale);
        InvalidateVisual();owner.CanvasViewChanged();
        owner.SetStatus($"Görünüm yakınlığı: {scale*100:0}% · Parça geometrisi değişmedi");
    }
    internal void PanView(double dx,double dy)
    {
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        offset=new Vector(Math.Clamp(offset.X+dx,-1e12,1e12),Math.Clamp(offset.Y+dy,-1e12,1e12));
        InvalidateVisual();
        owner.SetStatus("Görünüm kaydırıldı · Parça geometrisi değişmedi");
    }
    // Grid spacing in millimetres that keeps the drawn lines between 18 and 120 DIP apart.
    private double GridStep() { var step=10.0;while(step*scale<18)step*=5;while(step*scale>120)step/=2;return step; }
    /// <summary>Unit, grid spacing and zoom of the current view, as shown beside the canvas title.</summary>
    internal string ViewInfo => $"mm  /  Izgara {GridStep():0.##}  /  {scale*100:0}%";
    private Point Screen(Point2 p)=>new(p.X*scale+offset.X,p.Y*scale+offset.Y+ghostShift);
    private Point2 World(Point p,bool snap=true) { var w=new Point2((p.X-offset.X)/scale,(p.Y-offset.Y-ghostShift)/scale); return snap && owner.Snap ? new(Math.Round(w.X),Math.Round(w.Y)) : w; }
    private void Down(object sender,MouseButtonEventArgs e)
    {
        if(LargeVertexValidationRunning || LargeCompletionRunning) { owner.SetStatus("Doğrulama sürüyor; bekleyin veya Esc ile iptal edin.");return; }
        Focus();
        if(e.ChangedButton==MouseButton.Middle)
        {
            if(dragId is not null) { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
            if(panStart is null) { panStart=e.GetPosition(this);CaptureMouse(); }
            return;
        }
        if(e.ChangedButton!=MouseButton.Left)return;
        if(panStart is not null || dragId is not null)
        { owner.SetStatus("Önce geçerli fare hareketini tamamlayın veya Esc ile iptal edin.");return; }
        var screenPosition=e.GetPosition(this);
        // Selection is based on what is visibly under the pointer. Grid snapping
        // applies to editing, not hit testing of fractional imported coordinates.
        var p=World(screenPosition,owner.ActiveTool!="Seç");
        Geometry.Validate(p);
        if(owner.ActiveTool=="Seç")
        {
            SelectAt(screenPosition,(Keyboard.Modifiers & ModifierKeys.Control)!=0);
            return;
        }
        AddDrawingPointCore(p);
    }
    /// <summary>
    /// Handles a select-tool press at a screen point. <paramref name="toggle"/>
    /// mirrors Ctrl+click and only changes the multi-selection.
    /// </summary>
    internal void SelectAt(Point screenPosition,bool toggle)
    {
        var p=World(screenPosition,false);
        Geometry.Validate(p);
        var (piece,vertex,ambiguous)=ResolvePointerSelection(p);
        if(ambiguous)
        {
            owner.ShowCanvasError("Birden fazla nokta aynı uzaklıkta olabilir veya noktanın üzeri başka bir parçayla örtülüdür. Yanlış noktayı taşımamak için yakınlaştırın veya farklı bir konumdan seçin.");
            return;
        }
        // Ctrl toggles one piece in the multi-selection without starting a drag.
        if(toggle)
        {
            if(piece is null) { owner.SetStatus("Ctrl ile seçim için bir parçanın üzerine tıklayın."); return; }
            if(!owner.ToggleSelection(piece.Id))
            { owner.SetStatus("Parça seçilemedi · Gizli veya kilitli katmandaki parçalar seçilemez."); return; }
            return;
        }
        // A plain click on an already selected group member keeps the group so
        // it can be dragged; without movement the click collapses to that piece.
        var inGroup=piece is not null && owner.SelectedIds.Count>1 && owner.SelectedIds.Contains(piece.Id);
        if(inGroup) collapseSelectionOnClick=piece!.Id;
        else owner.Select(piece?.Id);
        if(piece is not null && owner.HasPropertyDraftFor(piece.Id))
        { owner.SetStatus("Parça taşınmadı · Önce bu parçanın ad ve konum taslağını uygulayın veya temizleyin.");return; }
        if(vertex>=0 && piece?.Notches is not null)
        {
            if(!CanDragMarkedVertex(piece,vertex))return;
        }
        if(vertex>=0 && piece?.Darts is not null)
        { owner.SetStatus("Pens işaretleri varken kontur köşesi taşınamaz; önce pensi kaldırın.");return; }
        if(piece is not null)
        {
            // Moving a member of a multi-selection moves the whole group in
            // one undo step. A vertex handle always edits just its piece.
            var group=vertex<0 && owner.SelectedIds.Count>1 ? owner.SelectedPieces.Where(member=>member.Id!=piece.Id).ToList() : [];
            if(group.Count>0)
            {
                var lockedMember=group.FirstOrDefault(member=>!owner.IsPieceEditable(member));
                if(lockedMember is not null)
                { owner.SetStatus($"Grup taşıması başlatılmadı · “{CanvasPieceLabel(lockedMember.Name)}” parçası kilitli bir katmanda."); return; }
                var draftMember=group.FirstOrDefault(member=>owner.HasPropertyDraftFor(member.Id));
                if(draftMember is not null)
                { owner.SetStatus($"Grup taşıması başlatılmadı · “{CanvasPieceLabel(draftMember.Name)}” parçasının bekleyen alan taslağı var."); return; }
                dragGroupSnapshots=[..group.Select(member=>member.Clone())];
                foreach(var snapshot in dragGroupSnapshots)
                {
                    dragGroupPreviews[snapshot.Id]=[..snapshot.Points];
                    dragGroupPreviewGrainlines[snapshot.Id]=snapshot.Grainline?.Clone();
                }
            }
            dragSourceSnapshot=piece.Clone();dragRuleReference=owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==piece.Id);dragRuleSnapshot=dragRuleReference?.Clone();dragRuleEligible=!owner.OwnedWindows.OfType<TextileToolsWindow>().Any();dragId=piece.Id;dragVertex=vertex;dragOrigin=World(screenPosition);dragScreenOrigin=screenPosition;dragOriginal=[..piece.Points];dragPreview=[..piece.Points];dragOriginalGrainline=piece.Grainline?.Clone();dragPreviewGrainline=dragOriginalGrainline?.Clone();dragTranslation=default;CaptureMouse();
        }
    }
    /// <summary>Adds an explicit millimetre coordinate without grid snapping. Returns null on success.</summary>
    internal string? AddDrawingPointAt(Point2 point)
    {
        if(LargeVertexValidationRunning || LargeCompletionRunning)
            return "Doğrulama sürüyor; bitmesini bekleyin veya Esc ile iptal edin.";
        if(dragId is not null || panStart is not null)
            return "Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.";
        if(owner.ActiveTool is not ("Çizgi" or "Dikdörtgen" or "Bézier" or "Yay" or "Çoklu çizgi"))
            return "Nokta eklemek için önce bir çizim aracı seçin.";
        var before=drawing.ToArray();
        var beforeDocument=owner.Document;
        var beforeCommits=observedCommits;
        string? error=null;
        try
        {
            Safe(()=> { Geometry.Validate(point); AddDrawingPointCore(point); },restoreDrawingOnFailure:true,reportError:message=>error=message);
        }
        catch(Exception ex) when(IsNonFatal(ex))
        {
            // Safe's final recovery notification can itself fail after the
            // point or completed piece changed. Never invite a blind retry.
            if(observedCommits!=beforeCommits || !ReferenceEquals(beforeDocument,owner.Document))
                return "Çizim projeye uygulanmış olabilir, ancak durum güncellenemedi. Yeniden denemeden önce çalışma alanını ve geri alma geçmişini kontrol edin: " + ex.Message;
            if(!before.SequenceEqual(drawing))
                return "Çizim önizlemesi değişmiş olabilir, ancak durum güncellenemedi. Yeniden denemeden önce çizim noktalarını kontrol edin: " + ex.Message;
            return "Nokta işleminin durumu doğrulanamadı. Yeniden denemeden önce çalışma alanını kontrol edin: " + ex.Message;
        }
        if(error is not null)return error;
        if(beforeCommits==observedCommits && ReferenceEquals(beforeDocument,owner.Document) && before.SequenceEqual(drawing))
            return "Nokta eklenmedi. Önceki noktadan farklı ve seçilen araç için geçerli bir konum girin.";
        // The mouse may be elsewhere while a coordinate dialog adds a point.
        // Anchor the live preview to the accepted point until the next mouse move.
        if(drawing.Count>0) { cursor=drawing[^1];InvalidateVisual(); }
        return null;
    }
    // Shared with mouse input. The caller handles the source's coordinate
    // conversion and wraps this in Safe(..., restoreDrawingOnFailure: true).
    private void AddDrawingPointCore(Point2 p)
    {
        if(owner.ActiveTool=="Bézier")
        {
            drawing.Add(p);
            if(drawing.Count==4)
            {
                var curve = new CurveSegment.CubicBezier(drawing[0], drawing[1], drawing[2], drawing[3]);
                AddValidated(ParametricContour.Sample([curve]), false, curve);
            }
            else owner.SetStatus(ToolGuidance(owner.ActiveTool),announce:false);
            InvalidateVisual();return;
        }
        if(owner.ActiveTool=="Yay")
        {
            drawing.Add(p);
            if(drawing.Count==3)
            {
                var curve = ArcSource(drawing[0], drawing[1], drawing[2]);
                AddValidated(ParametricContour.Sample([curve]), false, curve);
            }
            else owner.SetStatus(ToolGuidance(owner.ActiveTool),announce:false);
            InvalidateVisual();return;
        }
        if(owner.ActiveTool=="Çoklu çizgi")
        {
            if(drawing.Count==0 || Geometry.Distance(drawing[^1],p)>.001)
            {
                // Input remains bounded by the persisted contour size; larger
                // validation runs asynchronously before committing the drawing.
                if(drawing.Count>=LargeContourValidator.MaximumStoredPoints)
                    throw new System.IO.InvalidDataException($"Çoklu çizgi en fazla {LargeContourValidator.MaximumStoredPoints:N0} nokta içerebilir. Çizimi tamamlayın veya iptal edin.");
                drawing.Add(p);
            }
        }
        else if(drawing.Count==0)drawing.Add(p);
        else { var first=drawing[0]; if(Geometry.Distance(first,p)<.001)return;
            if(owner.ActiveTool=="Dikdörtgen") { if(Math.Abs(first.X-p.X)<.001 || Math.Abs(first.Y-p.Y)<.001)return; AddValidated([first,new(p.X,first.Y),p,new(first.X,p.Y)],true); }
            else AddValidated([first,p],false); }
        if(drawing.Count>0)owner.SetStatus(ToolGuidance(owner.ActiveTool),announce:false);
        InvalidateVisual();
    }
    // Match paint order: a later piece covers the selected piece's handles.
    // Only consider ambiguity among selected handles when no later piece is hit.
    internal (PatternPiece? Piece,int Vertex,bool Ambiguous) ResolvePointerSelection(Point2 pointer)
    {
        var pieces=owner.Document.Pieces;
        var selected=owner.Selected;
        // Hidden and locked pieces are not pickable. A selection made from the
        // piece list therefore cannot be dragged on the canvas.
        if(selected is not null && !IsInteractive(selected))selected=null;
        if(selected is not null)
        {
            var selectedIndex=pieces.FindIndex(item=>item.Id==selected.Id);
            if(selectedIndex>=0)
            {
                for(var i=pieces.Count-1;i>selectedIndex;i--)
                    if(IsInteractive(pieces[i]) && HitVisibleOverlay(pieces[i],pointer))return (pieces[i],-1,false);
            }
            var (vertex,ambiguous)=FindNearestVertex(selected,pointer,scale);
            if(ambiguous)return (null,-1,true);
            if(vertex>=0)
            {
                // The pointer may lie outside an upper shape while still falling
                // within the eight-DIP picking radius of a hidden lower handle.
                // Be conservative if the handle centre is covered: do not infer
                // that an obscured vertex was the user's intended target.
                if(selectedIndex>=0)
                    for(var i=pieces.Count-1;i>selectedIndex;i--)
                        if(IsInteractive(pieces[i]) && HitVisibleOverlay(pieces[i],selected.Points[vertex]))return (null,-1,true);
                return (selected,vertex,false);
            }
        }
        return (pieces.LastOrDefault(item=>IsInteractive(item) && Hit(item,pointer)),-1,false);
    }
    /// <summary>Visible and unlocked pieces respond to the pointer.</summary>
    private bool IsInteractive(PatternPiece piece) =>
        LayerTools.IsPieceVisible(owner.Document,piece) && !LayerTools.IsPieceLocked(owner.Document,piece);
    // Mouse picking is screen-based: choose the closest visible vertex, not
    // the first vertex in storage order. A duplicate final closing vertex is
    // the same logical vertex; any other equal-distance tie remains ambiguous.
    private static (int Index,bool Ambiguous) FindNearestVertex(PatternPiece piece,Point2 pointer,double scale)
    {
        var count=piece.Points.Count;
        if(piece.Closed && count>1 && piece.Points[0]==piece.Points[^1])count--;
        var best=-1;var bestDistance=double.PositiveInfinity;var ambiguous=false;
        const double tiePixels=1e-7;
        for(var i=0;i<count;i++)
        {
            var distance=Geometry.Distance(piece.Points[i],pointer)*scale;
            if(distance>8)continue;
            if(distance<bestDistance-tiePixels) { best=i;bestDistance=distance;ambiguous=false; }
            else if(Math.Abs(distance-bestDistance)<=tiePixels)ambiguous=true;
        }
        return (best,ambiguous);
    }
    private void Move(object sender,MouseEventArgs e)
    {
        var pos=e.GetPosition(this);var panned=false;
        if(panStart is {} start) { panned=pos!=start;offset+=pos-start;panStart=pos; }
        var previousCursor=cursor;cursor=World(pos);
        var previewChanged=false;
        if(dragOriginal is not null && e.LeftButton==MouseButtonState.Pressed)
        {
            var previousPreview=dragPreview;
            UpdateDragPreview(pos);
            previewChanged=previousPreview is null ? dragPreview is not null : dragPreview is null || !previousPreview.SequenceEqual(dragPreview);
        }
        if(!LargeVertexValidationRunning && !LargeCompletionRunning) owner.SetStatus($"{ToolGuidance(owner.ActiveTool)}  ·  X {cursor.X:0.##} mm  Y {cursor.Y:0.##} mm  ·  Yakınlaşma {scale*100:0}%",announce:false);
        if(ShouldInvalidatePointerMove(panned,previewChanged,drawing.Count>0,previousCursor,cursor))InvalidateVisual();
    }
    // A free pointer is not drawn; its coordinate text updates without rebuilding all contours.
    internal static bool ShouldInvalidatePointerMove(bool panned,bool dragPreviewChanged,bool drawingActive,Point2 previousCursor,Point2 cursor)
        => panned || dragPreviewChanged || (drawingActive && previousCursor!=cursor);
    // Shared by the mouse path and background verification. Coordinates are
    // screen-space DIPs, as are the system drag thresholds.
    internal void UpdateDragPreview(Point pos)
    {
        if(dragOriginal is null)return;
        var dragPosition=World(pos);
        // Normal mouse jitter during a click must not snap an imported
        // fractional vertex to the grid. Returning inside this same
        // rectangle restores the original preview, even after dragging.
        if(dragScreenOrigin is { } startPosition &&
            Math.Abs(pos.X-startPosition.X)<SystemParameters.MinimumHorizontalDragDistance &&
            Math.Abs(pos.Y-startPosition.Y)<SystemParameters.MinimumVerticalDragDistance)
        { dragPreview=[..dragOriginal];dragPreviewGrainline=dragOriginalGrainline?.Clone();dragTranslation=default;ResetGroupPreviews(); }
        else if(dragVertex>=0)
        {
            var piece=owner.Document.Pieces.FirstOrDefault(p=>p.Id==dragId);
            // A handle can be picked up to eight DIPs from its centre. Preserve
            // that grab offset instead of jumping the vertex to the pointer.
            var vertexPosition=dragScreenOrigin is { } origin
                ? new Point2(dragOriginal[dragVertex].X+(pos.X-origin.X)/scale,dragOriginal[dragVertex].Y+(pos.Y-origin.Y)/scale)
                : dragPosition;
            if(owner.Snap)vertexPosition=new Point2(Math.Round(vertexPosition.X),Math.Round(vertexPosition.Y));
            dragPreview=PreviewVertexDrag(dragOriginal,dragVertex,vertexPosition,piece?.Closed == true);
            dragPreviewGrainline=dragOriginalGrainline?.Clone();
            if(dragPreviewGrainline is not null && !dragPreview.SequenceEqual(dragOriginal))dragPreviewGrainline.NeedsReview=true;
        }
        else
        {
            dragTranslation=new(dragPosition.X-dragOrigin.X,dragPosition.Y-dragOrigin.Y);
            dragPreview=dragSourceSnapshot is null ? Geometry.Translate(dragOriginal,dragTranslation.X,dragTranslation.Y)
                : MarkedPieceTranslation.Translate(dragSourceSnapshot,dragTranslation.X,dragTranslation.Y).Points;
            dragPreviewGrainline=GrainlineTransform.Translate(dragOriginalGrainline,dragOriginal[0],dragPreview[0],dragTranslation.X,dragTranslation.Y);
            ResetGroupPreviews();
            foreach(var snapshot in dragGroupSnapshots)
            {
                var points=MarkedPieceTranslation.Translate(snapshot,dragTranslation.X,dragTranslation.Y).Points;
                dragGroupPreviews[snapshot.Id]=points;
                dragGroupPreviewGrainlines[snapshot.Id]=GrainlineTransform.Translate(snapshot.Grainline,snapshot.Points[0],points[0],dragTranslation.X,dragTranslation.Y);
            }
        }
    }
    private void ResetGroupPreviews()
    {
        foreach(var snapshot in dragGroupSnapshots)
        {
            dragGroupPreviews[snapshot.Id]=[..snapshot.Points];
            dragGroupPreviewGrainlines[snapshot.Id]=snapshot.Grainline?.Clone();
        }
    }
    private static bool SamePointBits(IReadOnlyList<Point2> first,IReadOnlyList<Point2> second) =>
        first.Count==second.Count && first.Zip(second).All(pair=>BitConverter.DoubleToInt64Bits(pair.First.X)==BitConverter.DoubleToInt64Bits(pair.Second.X) && BitConverter.DoubleToInt64Bits(pair.First.Y)==BitConverter.DoubleToInt64Bits(pair.Second.Y));
    internal static bool CanDragMarkedVertex(PatternPiece piece,int vertex)
    {
        if(vertex<0 || vertex>=piece.Points.Count)return false;
        return true;
    }
    private bool RuleStillMatches(GradingRuleSet? live,GradingRuleSet? saved) =>
        live is not null && saved is not null && DocumentSession.ContentEquals(new ProjectDocument { GradingRules=[live] },new ProjectDocument { GradingRules=[saved] });
    private void Up(MouseButtonEventArgs e)
    {
        if(e.ChangedButton==MouseButton.Middle)
        {
            // A middle-button release must not release a left-drag capture.
            if(panStart is not null) { panStart=null;ReleaseMouseCapture(); }
            return;
        }
        if(e.ChangedButton!=MouseButton.Left || dragId is null)return;
        var piece=owner.Document.Pieces.FirstOrDefault(p=>p.Id==dragId);
        var result=dragPreview;
        if(piece is not null && dragOriginal is not null && (!SamePointBits(piece.Points,dragOriginal) || !GrainlineTransform.Same(piece.Grainline,dragOriginalGrainline)))
            throw new InvalidOperationException("Sürükleme sırasında parça değişti. İşlemi yeniden başlatın.");
        if(piece is not null && result is not null && dragOriginal is not null && !result.SequenceEqual(dragOriginal) && piece.Notches is not null && (dragSourceSnapshot is null || (dragVertex>=0 && !CanDragMarkedVertex(piece,dragVertex))))
        { ClearDrag();ReleaseMouseCapture();InvalidateVisual();owner.ShowCanvasError("İşaretli parça değiştirilemez; işlem uygulanmadı.");return; }
        if(piece is not null && result is not null && dragOriginal is not null && !result.SequenceEqual(dragOriginal))
        {
            if(owner.HasPropertyDraftFor(piece.Id))
            {
                ClearDrag();ReleaseMouseCapture();InvalidateVisual();
                owner.SetStatus("Sürükleme uygulanmadı · Bu parçaya ait ad veya konum taslağı sürükleme sırasında oluşturuldu. Taslak ve önceki geometri korundu.");
                return;
            }
            foreach(var p in result) Geometry.Validate(p);
            if(dragVertex>=0) ValidateClosingEdgePreserved(dragOriginal,result,piece.Closed);
            if(dragVertex>=0 && result.Count>SynchronousVertexLimit)
            {
                if(dragSourceSnapshot is not null && !DocumentSession.ContentEquals(new ProjectDocument { Pieces=[piece] },new ProjectDocument { Pieces=[dragSourceSnapshot] }))
                    throw new InvalidOperationException("Sürükleme sırasında kaynak veya işaretler değişti; işlem uygulanmadı.");
                StartLargeVertexValidation(piece.Id,piece.Closed,dragOriginal,result,dragVertex,dragRuleEligible && ReferenceEquals(dragRuleReference,owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==piece.Id)) && RuleStillMatches(dragRuleReference,dragRuleSnapshot));
                ClearDrag();ReleaseMouseCapture();InvalidateVisual();return;
            }
            List<NotchMark>? verifiedVertexMarks=null;
            if(dragVertex>=0)
            {
                if(piece.Notches is not null)
                {
                    var verified=PatternTools.MovePoint(piece,dragVertex,result[dragVertex],allowMarkedVertexMove:true);
                    if(!SamePointBits(verified.Points,result))throw new InvalidOperationException("Nokta önizlemesi doğrulanan konturla eşleşmiyor.");
                    verifiedVertexMarks=verified.Notches;
                }
                else ValidateDraggedVertex(result,piece.Closed);
            }
            if(dragSourceSnapshot is not null && !DocumentSession.ContentEquals(new ProjectDocument { Pieces=[piece] },new ProjectDocument { Pieces=[dragSourceSnapshot] }))
                throw new InvalidOperationException("Sürükleme sırasında kaynak veya işaretler değişti; işlem uygulanmadı.");
            var snapshot=result.ToList();
            List<NotchMark>? movedNotches=null;
            if(dragVertex<0)
            {
                var verified=MarkedPieceTranslation.Translate(piece,dragTranslation.X,dragTranslation.Y);
                if(!verified.Points.SequenceEqual(snapshot))throw new InvalidOperationException("Sürükleme önizlemesi doğrulanan ötelemeyle eşleşmiyor.");
                movedNotches=verified.Notches;
            }
            var newGrain=dragVertex>=0 ? dragOriginalGrainline?.Clone() : GrainlineTransform.Translate(dragOriginalGrainline,dragOriginal[0],snapshot[0],dragTranslation.X,dragTranslation.Y);
            if(dragVertex>=0 && newGrain is not null)newGrain.NeedsReview=true;
            var rule=owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==piece.Id);
            var translatedRule=dragVertex<0 ? rule?.TranslatedFor(piece,snapshot,dragTranslation.X,dragTranslation.Y) :
                dragRuleEligible && !owner.OwnedWindows.OfType<TextileToolsWindow>().Any() && ReferenceEquals(rule,dragRuleReference) && RuleStillMatches(rule,dragRuleSnapshot)
                    ? rule?.WithVertexMoveFor(piece,snapshot,dragVertex) : null;
            // Group members are validated against detached snapshots and then
            // applied inside the same commit, so the move is one undo step.
            List<(PatternPiece Live,List<Point2> Points,List<NotchMark>? Notches,Grainline? Grain,GradingRuleSet? Rule,GradingRuleSet? Translated)> groupMoves=[];
            if(dragVertex<0 && dragGroupSnapshots.Count>0)
            {
                foreach(var member in dragGroupSnapshots)
                {
                    var live=owner.Document.Pieces.FirstOrDefault(candidate=>candidate.Id==member.Id);
                    if(live is null || !DocumentSession.ContentEquals(new ProjectDocument { Pieces=[live] },new ProjectDocument { Pieces=[member] }))
                        throw new InvalidOperationException("Grup taşıması sırasında bir parça değişti; işlem uygulanmadı.");
                    if(owner.HasPropertyDraftFor(member.Id))
                        throw new InvalidOperationException("Grup taşıması uygulanmadı · Bir parçanın ad veya konum taslağı sürükleme sırasında oluşturuldu.");
                    var verified=MarkedPieceTranslation.Translate(member,dragTranslation.X,dragTranslation.Y);
                    if(!dragGroupPreviews.TryGetValue(member.Id,out var preview) || !verified.Points.SequenceEqual(preview))
                        throw new InvalidOperationException("Grup önizlemesi doğrulanan ötelemeyle eşleşmiyor.");
                    foreach(var point in verified.Points)Geometry.Validate(point);
                    var grain=GrainlineTransform.Translate(member.Grainline,member.Points[0],verified.Points[0],dragTranslation.X,dragTranslation.Y);
                    var memberRule=owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==member.Id);
                    groupMoves.Add((live,verified.Points,verified.Notches,grain,memberRule,memberRule?.TranslatedFor(member,verified.Points,dragTranslation.X,dragTranslation.Y)));
                }
            }
            owner.CommitObserved(groupMoves.Count>0 ? $"Grup taşındı ({groupMoves.Count+1} parça)" : dragVertex>=0 ? "Kontur noktası taşındı" : "Parça taşındı",()=> {
                piece.Points=snapshot;piece.Grainline=newGrain;if(dragVertex<0)piece.Notches=movedNotches;else if(verifiedVertexMarks is not null)piece.Notches=verifiedVertexMarks;
                if(translatedRule is not null)owner.Document.GradingRules[owner.Document.GradingRules.IndexOf(rule!)]=translatedRule;
                foreach(var move in groupMoves)
                {
                    move.Live.Points=move.Points;move.Live.Notches=move.Notches;move.Live.Grainline=move.Grain;
                    if(move.Translated is not null)owner.Document.GradingRules[owner.Document.GradingRules.IndexOf(move.Rule!)]=move.Translated;
                }
            },()=>observedCommits++);
            if(rule is not null && translatedRule is null || groupMoves.Any(move=>move.Rule is not null && move.Translated is null))
                owner.ShowCanvasError("Kontur değiştirildi; kayıtlı serileme kuralı önceki kontura ait. Serilemeden önce kuralı gözden geçirin.");
            else owner.ClearCanvasError();
        }
        var collapseId=collapseSelectionOnClick is { } pending && dragVertex<0 && dragTranslation.X==0 && dragTranslation.Y==0 ? pending : (Guid?)null;
        ClearDrag();ReleaseMouseCapture();InvalidateVisual();
        // Clear the drag first: selection changes are refused while a drag is active.
        if(collapseId is { } selectedId) owner.Select(selectedId);
    }

    /// <summary>Validates a detached large vertex proposal; no live geometry changes until the worker succeeds.</summary>
    internal void StartLargeVertexValidation(Guid id, bool closed, IReadOnlyList<Point2> original, IReadOnlyList<Point2> proposed,int vertexIndex=-1,bool mayMapFromDrag=true)
    {
        if(LargeVertexValidationRunning) { owner.SetStatus("Nokta değişikliği zaten doğrulanıyor; lütfen bekleyin.");return; }
        var piece=owner.Document.Pieces.FirstOrDefault(p=>p.Id==id);
        if(piece is null || piece.Closed!=closed || !SamePointBits(piece.Points,original) || owner.SelectedId!=id || owner.ActiveTool!="Seç")
            throw new InvalidOperationException("Parça veya seçim değişti; nokta taşımasını yeniden başlatın.");
        if(owner.HasPropertyDraftFor(id))
            throw new InvalidOperationException("Önce bu parçanın ad ve konum taslağını uygulayın veya temizleyin.");
        if(piece.Darts is not null)throw new InvalidOperationException("Pens işaretleri varken kontur köşesi taşınamaz.");
        if(piece.Notches is not null && (vertexIndex<0 || vertexIndex>=piece.Points.Count || !CanDragMarkedVertex(piece,vertexIndex)))
            throw new InvalidOperationException("İşaret koordinat bitleri kaynak köşeyle eşleşmiyor; işlem uygulanmadı.");
        if(proposed.Count!=original.Count || proposed.Count<=SynchronousVertexLimit || proposed.Count>LargeOpenPathValidator.MaximumStoredPoints)
            throw new ArgumentException("Büyük nokta değişikliği için nokta sayısı geçersiz.");
        ValidateClosingEdgePreserved(original,proposed,closed);
        var source=original.ToArray();var candidate=proposed.ToArray();var document=owner.Document;var originalGrain=piece.Grainline?.Clone();var sourcePiece=piece.Clone();var markedSource=piece.Notches is null ? null : sourcePiece;
        var rule=document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==id);var ruleSnapshot=rule?.Clone();var mayMapRule=mayMapFromDrag && !owner.OwnedWindows.OfType<TextileToolsWindow>().Any();
        var cancellation=new CancellationTokenSource();largeVertexCancellation=cancellation;
        LargeVertexValidationTask=ValidateLargeVertexAsync(id,closed,source,candidate,document,originalGrain,markedSource,sourcePiece,vertexIndex,rule,ruleSnapshot,mayMapRule,cancellation);
    }

    private async Task ValidateLargeVertexAsync(Guid id,bool closed,Point2[] source,Point2[] candidate,ProjectDocument document,Grainline? originalGrain,PatternPiece? markedSource,PatternPiece sourcePiece,int vertexIndex,GradingRuleSet? originalRule,GradingRuleSet? ruleSnapshot,bool mayMapRule,CancellationTokenSource cancellation)
    {
        owner.SetStatus("Büyük parçanın nokta değişikliği doğrulanıyor; ekranda kayıtlı geometri var. Bekleyin veya Esc ile iptal edin.");
        var committed=false;
        try
        {
            var before=BeforeLargeVertexValidationForVerification;
            var verifiedMarks=await Task.Run(()=> { before?.Invoke();cancellation.Token.ThrowIfCancellationRequested();if(markedSource is not null) { var verified=PatternTools.MovePoint(markedSource,vertexIndex,candidate[vertexIndex],cancellation.Token,allowMarkedVertexMove:true);if(!SamePointBits(verified.Points,candidate))throw new InvalidOperationException("Nokta önizlemesi doğrulanan konturla eşleşmiyor.");return verified.Notches; } if(candidate.Length<=Geometry.MaxValidatedContourVertices)ValidateDraggedVertex(candidate,closed,cancellation.Token);else if(closed)LargeContourValidator.Validate(candidate,cancellation.Token);else LargeOpenPathValidator.Validate(candidate,cancellation.Token);return null; },cancellation.Token);
            if(cancellation.IsCancellationRequested || owner.IsWindowClosed)return;
            if(owner.ActiveTool!="Seç" || owner.SelectedId!=id || !ReferenceEquals(owner.Document,document))
            { owner.SetStatus("Proje veya seçim değişti; doğrulanan nokta önerisi uygulanmadı. Önceki geometri korundu.");return; }
            if(owner.HasPropertyDraftFor(id))
            { owner.SetStatus("Nokta değişikliği uygulanmadı · Bu parçaya ait ad veya konum taslağı doğrulama sırasında oluşturuldu. Taslak ve önceki geometri korundu.");return; }
            var current=owner.Document.Pieces.FirstOrDefault(p=>p.Id==id);
            if(current is null || (markedSource is null ? current.Notches is not null : !DocumentSession.ContentEquals(new ProjectDocument { Pieces=[current] },new ProjectDocument { Pieces=[markedSource] })) || current.Closed!=closed || !SamePointBits(current.Points,source) || !GrainlineTransform.Same(current.Grainline,originalGrain))
            { owner.SetStatus("Parça değişti; doğrulanan nokta önerisi uygulanmadı. Önceki geometri korundu.");return; }
            var liveRule=owner.Document.GradingRules.FirstOrDefault(r=>r.SourcePieceId==id);
            var mappedRule=mayMapRule && !owner.OwnedWindows.OfType<TextileToolsWindow>().Any() && ReferenceEquals(liveRule,originalRule) && RuleStillMatches(liveRule,ruleSnapshot) && DocumentSession.ContentEquals(new ProjectDocument { Pieces=[current] },new ProjectDocument { Pieces=[sourcePiece] })
                ? liveRule?.WithVertexMoveFor(sourcePiece,candidate,vertexIndex) : null;
            // Check and commit without yielding to avoid applying a stale worker result.
            owner.CommitObserved("Büyük parçanın noktası taşındı",()=>
            {
                var target=owner.Document.Pieces.First(p=>p.Id==id);
                target.Points=candidate.ToList();if(verifiedMarks is not null)target.Notches=verifiedMarks;
                if(mappedRule is not null)owner.Document.GradingRules[owner.Document.GradingRules.IndexOf(liveRule!)]=mappedRule;
                if(target.Grainline is not null)target.Grainline.NeedsReview=true;
            },()=>committed=true);
            if(liveRule is not null && mappedRule is null)
                owner.ShowCanvasError("Büyük parçanın noktası taşındı; kayıtlı serileme kuralı önceki kontura ait. Serilemeden önce kuralı gözden geçirin.");
            else
            {
                owner.ClearCanvasError();
                owner.SetStatus("Büyük parçanın noktası taşındı · Geri al ile önceki duruma dönebilirsiniz.");
            }
        }
        catch(OperationCanceledException) when(cancellation.IsCancellationRequested && !committed) { }
        catch(OperationCanceledException ex) when(committed)
        { if(!owner.IsWindowClosed)owner.ShowCanvasError("Nokta değişikliği projeye uygulandı, ancak görünüm yenilenemedi. Ana çalışma alanını ve geri alma geçmişini kontrol edin: "+ex.Message); }
        catch(Exception ex) when((committed && IsNonFatal(ex)) ||
            ex is ArgumentException or InvalidOperationException or ArithmeticException or System.IO.InvalidDataException)
        { if(!owner.IsWindowClosed && (committed || !cancellation.IsCancellationRequested))owner.ShowCanvasError(committed
            ? "Nokta değişikliği projeye uygulandı, ancak görünüm yenilenemedi. Ana çalışma alanını ve geri alma geçmişini kontrol edin: "+ex.Message
            : "Nokta değişikliği uygulanmadı: "+ex.Message+" · Önceki geometri korundu."); }
        finally
        {
            if(ReferenceEquals(largeVertexCancellation,cancellation))largeVertexCancellation=null;
            cancellation.Dispose();InvalidateVisual();
        }
    }
    private static void ValidateClosingEdgePreserved(IReadOnlyList<Point2> original,IReadOnlyList<Point2> proposed,bool closed)
    {
        if(closed && original.Count>1 && proposed.Count==original.Count && original[0]!=original[^1] && proposed[0]==proposed[^1])
            throw new ArgumentException("Nokta taşıması kapanış kenarını sıfıra indiriyor; kontur değiştirilmedi.");
    }
    // An explicit closing point is the same geometric vertex as the first point.
    internal static List<Point2> PreviewVertexDrag(IReadOnlyList<Point2> original,int vertex,Point2 position,bool closed)
    {
        Geometry.Validate(position);
        if(vertex<0 || vertex>=original.Count)throw new ArgumentOutOfRangeException(nameof(vertex));
        var result=original.ToList();result[vertex]=position;
        if(closed && original.Count>1 && original[0]==original[^1] && (vertex==0 || vertex==original.Count-1))
        { result[0]=position;result[^1]=position; }
        return result;
    }
    // Persistence accepts draft geometry, so vertex editing must enforce the
    // same bounded open-path integrity checks as the pattern editing tools.
    internal static void ValidateDraggedVertex(IReadOnlyList<Point2> points,bool closed,CancellationToken cancellationToken=default)
    {
        if(closed) { Geometry.ValidateContour(points,cancellationToken); return; }
        if(points.Count<2 || points.Count>Geometry.MaxValidatedContourVertices)
            throw new ArgumentException($"Açık çizgi düzenlemesi 2–{Geometry.MaxValidatedContourVertices} nokta destekler.");
        if(Geometry.HasSelfIntersections(points,false,cancellationToken))
            throw new ArgumentException("Nokta taşınamadı: açık çizgi sıfır uzunluklu, üst üste binen veya kesişen bir kenar oluşturuyor.");
    }
    // Preserve mathematical centre/radius/angles instead of baking only the
    // old 64-segment visual approximation into the project file.
    private static CurveSegment.Arc ArcSource(Point2 center, Point2 start, Point2 end)
    {
        var radius = Geometry.Distance(center, start);
        if (radius < 0.001 || Geometry.Distance(center, end) < 0.001)
            throw new ArgumentException("Yay yarıçapı ve bitiş yönü sıfır olamaz.");
        var a = Math.Atan2(start.Y - center.Y, start.X - center.X);
        var b = Math.Atan2(end.Y - center.Y, end.X - center.X);
        var sweep = (b - a + 2 * Math.PI) % (2 * Math.PI);
        if (sweep < 1e-6)
            throw new ArgumentException("Yayın başlangıç ve bitiş yönleri farklı olmalıdır.");
        return new CurveSegment.Arc(center, radius, a, sweep);
    }

    private static List<Point2> Arc(Point2 center,Point2 start,Point2 end)
    {
        var radius=Geometry.Distance(center,start);
        if(radius<.001 || Geometry.Distance(center,end)<.001)throw new ArgumentException("Yay yarıçapı ve bitiş yönü sıfır olamaz.");
        var a=Math.Atan2(start.Y-center.Y,start.X-center.X);var b=Math.Atan2(end.Y-center.Y,end.X-center.X);
        var sweep=(b-a+2*Math.PI)%(2*Math.PI);
        if(sweep<1e-6)throw new ArgumentException("Yayın başlangıç ve bitiş yönleri farklı olmalıdır.");
        var points=Enumerable.Range(0,65).Select(i=>new Point2(center.X+radius*Math.Cos(a+sweep*i/64),center.Y+radius*Math.Sin(a+sweep*i/64))).ToList();
        // Reconstructing the first point through trigonometry can move the
        // selected start by an ulp, separating it from an adjoining contour.
        points[0]=start;
        // The last click specifies a direction, not necessarily a point on
        // the circle. Preserve it only when its radius is exactly the same in
        // the represented coordinates; rounded double distances can coincide
        // even when the actual radii differ.
        static System.Numerics.BigInteger Units(double value)
        {
            var bits=BitConverter.DoubleToInt64Bits(value);var exponent=(int)((bits>>52)&0x7ff);
            var fraction=bits&0x000f_ffff_ffff_ffffL;
            var mantissa=exponent==0 ? fraction : fraction|(1L<<52);
            var units=new System.Numerics.BigInteger(mantissa) << (exponent==0 ? 0 : exponent-1);
            return bits<0 ? -units : units;
        }
        var cx=Units(center.X);var cy=Units(center.Y);
        var sx=Units(start.X)-cx;var sy=Units(start.Y)-cy;
        var ex=Units(end.X)-cx;var ey=Units(end.Y)-cy;
        if(sx*sx+sy*sy==ex*ex+ey*ey)points[^1]=end;
        return points;
    }
    private void Wheel(object sender,MouseWheelEventArgs e) { ZoomAt(e.GetPosition(this),e.Delta);e.Handled=true; }
    internal void ZoomAt(Point p,int delta)
    {
        if(dragId is not null || panStart is not null)
        { owner.SetStatus("Önce sürüklemeyi tamamlayın veya Esc ile iptal edin.");return; }
        var w=World(p,false);scale=Math.Clamp(scale*Math.Pow(1.15,delta/120.0),.02,30);offset=new(p.X-w.X*scale,p.Y-w.Y*scale);InvalidateVisual();owner.CanvasViewChanged();
    }
    // Later pieces are drawn unselected, with opaque closed fills and 1.5-DIP
    // strokes. Use that footprint (plus half a DIP for antialiasing) only when
    // deciding whether a visible selected handle is covered. The ordinary
    // eight-DIP selection tolerance remains in Hit below.
    private bool HitVisibleOverlay(PatternPiece piece,Point2 point)
    {
        if(piece.Points.Count==0)return false;
        if(piece.Closed && Geometry.PointInPolygon(point,piece.Points))return true;
        var tolerance=1.25/scale;
        for(var i=0;i<piece.Points.Count-(piece.Closed?0:1);i++)
        {
            var a=piece.Points[i];var b=piece.Points[(i+1)%piece.Points.Count];
            var dx=b.X-a.X;var dy=b.Y-a.Y;var length=dx*dx+dy*dy;
            var t=length==0?0:Math.Clamp(((point.X-a.X)*dx+(point.Y-a.Y)*dy)/length,0,1);
            if(Geometry.Distance(point,new(a.X+t*dx,a.Y+t*dy))<=tolerance)return true;
        }
        return false;
    }
    private bool Hit(PatternPiece p,Point2 point) { if(p.Points.Count==0)return false; if(p.Closed && Geometry.PointInPolygon(point,p.Points))return true; for(var i=0;i<p.Points.Count-(p.Closed?0:1);i++) { var a=p.Points[i];var b=p.Points[(i+1)%p.Points.Count];var dx=b.X-a.X;var dy=b.Y-a.Y;var length=dx*dx+dy*dy;var t=length==0?0:Math.Clamp(((point.X-a.X)*dx+(point.Y-a.Y)*dy)/length,0,1);if(Geometry.Distance(point,new(a.X+t*dx,a.Y+t*dy))<8/scale)return true; } return false; }
    // Set only by the simple view while the project has no piece; null in the detailed view, so nothing extra is drawn there.
    internal string? EmptyStateTitle { get; set; }
    internal string? EmptyStateHint { get; set; }
    protected override void OnRender(DrawingContext dc)
    {
        FrameGhost();
        base.OnRender(dc);dc.DrawRectangle(StudioTheme.Canvas,null,new Rect(RenderSize));
        var step=GridStep();
        var gridPen=new Pen(StudioTheme.CanvasGrid,.5);var origin=World(new Point(0,0),false);var end=World(new Point(ActualWidth,ActualHeight),false);
        for(var gx=Math.Floor(origin.X/step)*step;gx<=end.X;gx+=step) {var sx=Screen(new(gx,0)).X;dc.DrawLine(gridPen,new(sx,0),new(sx,ActualHeight));}
        for(var gy=Math.Floor(origin.Y/step)*step;gy<=end.Y;gy+=step) {var sy=Screen(new(0,gy)).Y;dc.DrawLine(gridPen,new(0,sy),new(ActualWidth,sy));}
        var zero=Screen(new(0,0));var axes=new Pen(StudioTheme.CanvasAxis,1);dc.DrawLine(axes,new(zero.X,0),new(zero.X,ActualHeight));dc.DrawLine(axes,new(0,zero.Y),new(ActualWidth,zero.Y));
                Pen? selectedPen=null,normalPen=null;
        foreach(var p in owner.Document.Pieces)
        {
            if(p.Points.Count==0)continue;
            // Hidden layers keep their geometry in the document but are not drawn.
            if(!LayerTools.IsPieceVisible(owner.Document,p))continue;
            var selected=owner.SelectedIds.Contains(p.Id);
            var pen=selected ? (selectedPen ??= new Pen(StudioTheme.PieceSelected,2.3))
                : (normalPen ??= new Pen(StudioTheme.Piece,1.5));
            var isPrimaryDrag=p.Id==dragId && dragPreview is not null;
            var hasGroupPreview=dragGroupPreviews.TryGetValue(p.Id,out var groupPreview);
            var visible=isPrimaryDrag ? dragPreview! : hasGroupPreview ? groupPreview! : p.Points;
            var fill=p.Closed ? selected ? StudioTheme.PieceSelectedFill : StudioTheme.PieceFill : null;
            DrawContour(dc,visible,p.Closed,fill,pen);
            if(p.Darts is not null)
            {
                var dartBrush=StudioTheme.Notch;var dartPen=new Pen(dartBrush,1.8) { DashStyle=DashStyles.Dash };
                foreach(var dart in p.Darts)
                {
                    try
                    {
                        var drawPiece=p.Points.SequenceEqual(visible) ? p : p.Clone();
                        if(!ReferenceEquals(drawPiece,p))drawPiece.Points=visible.ToList();
                        var (start,apex,dartEnd)=DartTools.GetLegs(drawPiece,dart);
                        var a=Screen(start);var tip=Screen(apex);var b=Screen(dartEnd);
                        if(MarkerCanAffectViewport(a,RenderSize)||MarkerCanAffectViewport(tip,RenderSize)||MarkerCanAffectViewport(b,RenderSize))
                        { dc.DrawLine(dartPen,a,tip);dc.DrawLine(dartPen,tip,b); }
                    }
                    catch(ArgumentException) { /* Corrupt or stale marks are rejected at project load and remain invisible here. */ }
                }
                if(selected)Text(dc,$"Pens · {p.Darts.Count}",PieceLabelOrigin(visible),dartBrush,11);
            }
            if(p.Notches is not null)
            {
                var notchBrush=StudioTheme.Notch;var notchPen=new Pen(notchBrush,2);
                foreach(var notch in p.Notches)
                {
                    var followsVertices=notch.VertexIndex>=0 && notch.VertexIndex<visible.Count &&
                        (hasGroupPreview || isPrimaryDrag && (dragVertex<0 || notch.VertexIndex==dragVertex || (p.Closed && dragVertex==p.Points.Count-1 && notch.VertexIndex==0 && p.Points[0]==p.Points[^1])));
                    var notchPosition=followsVertices ? visible[notch.VertexIndex] : notch.Position;
                    var point=Screen(notchPosition);
                    if(!MarkerCanAffectViewport(point,RenderSize))continue;
                    dc.DrawEllipse(null,notchPen,point,7,7);
                    if(selected)Text(dc,$"İşaret {notch.VertexIndex}",new Point(point.X+8,point.Y-15),notchBrush,11);
                }
            }
            var grain=isPrimaryDrag ? dragPreviewGrainline
                : dragGroupPreviewGrainlines.TryGetValue(p.Id,out var groupGrain) ? groupGrain : p.Grainline;
            if(grain is not null)
            {
                var grainBrush=grain.NeedsReview ? StudioTheme.GrainReview : StudioTheme.GrainOk;
                var grainPen=new Pen(grainBrush,2) { DashStyle=grain.NeedsReview ? DashStyles.Dash : DashStyles.Solid };
                var a=Screen(grain.Start);var b=Screen(grain.End);dc.DrawLine(grainPen,a,b);
                dc.DrawEllipse(grainBrush,null,a,3,3);dc.DrawEllipse(grainBrush,null,b,3,3);
                if(selected)Text(dc,grain.NeedsReview ? "İplik yönü · incele" : "İplik yönü",new Point(a.X+5,a.Y+5),grainBrush,11);
            }
            Text(dc,CanvasPieceLabel(p.Name),PieceLabelOrigin(visible),selected ? StudioTheme.PieceLabelSelected : StudioTheme.PieceLabel,12);
            if(selected)
            {
                var handleBrush=StudioTheme.PieceSelected;
                foreach(var v in visible)dc.DrawEllipse(handleBrush,null,Screen(v),3.4,3.4);
            }
        }
        if(drawing.Count>0) { List<Point2> preview=owner.ActiveTool=="Dikdörtgen" ? [drawing[0],new(cursor.X,drawing[0].Y),cursor,new(drawing[0].X,cursor.Y)] : [..drawing,cursor]; DrawContour(dc,preview,owner.ActiveTool=="Dikdörtgen",null,new Pen(StudioTheme.DrawingPreview,1.8) { DashStyle=DashStyles.Dash }); }
        try
        {
            if(owner.ActiveTool=="Bézier" && drawing.Count==3)DrawContour(dc,Geometry.SampleCubicBezier(drawing[0],drawing[1],drawing[2],cursor,64),false,null,new Pen(StudioTheme.Piece,2));
            if(owner.ActiveTool=="Yay" && drawing.Count==2)DrawContour(dc,Arc(drawing[0],drawing[1],cursor),false,null,new Pen(StudioTheme.Piece,2));
        }
        catch(ArgumentException) { /* Incomplete preview is allowed; final input is validated. */ }
        if(ghost is not null)DrawGhost(dc,ghost);
        if(EmptyStateTitle is not null && ghost is null && drawing.Count==0 && !owner.Document.Pieces.Any(piece=>piece.Points.Count>0))
        {
            var title=Format(EmptyStateTitle,StudioTheme.Text,20);var hint=EmptyStateHint is null ? null : Format(EmptyStateHint,StudioTheme.Muted,16);
            var top=Math.Max(8,(ActualHeight-title.Height-(hint?.Height+8 ?? 0))/2);
            dc.DrawText(title,new Point(Math.Max(8,(ActualWidth-title.Width)/2),top));
            if(hint is not null)dc.DrawText(hint,new Point(Math.Max(8,(ActualWidth-hint.Width)/2),top+title.Height+8));
        }
        if(IsKeyboardFocused && ActualWidth>4 && ActualHeight>4)
            dc.DrawRectangle(null,new Pen(StudioTheme.Piece,2),new Rect(2,2,ActualWidth-4,ActualHeight-4));
    }
    // ---- command preview frame ("see, then apply"): dashed outline and measure labels, never part of the document ----
    private TekstilCAD.Core.Commands.GhostScene? ghost;
    /// <summary>The dashed frame currently shown, or null.</summary>
    internal TekstilCAD.Core.Commands.GhostScene? Ghost=>ghost;
    /// <summary>
    /// Shows (or, with null or an empty scene, clears) the preview frame. Changes only what is drawn: never the document,
    /// the selection or the undo history. Returns false when a frame exists but lies completely outside the visible area, in which
    /// case the status line tells the user how to bring it into view.
    /// </summary>
    internal bool SetGhost(TekstilCAD.Core.Commands.GhostScene? scene)
    {
        var next=scene is { IsEmpty:false } ? scene : null;
        if(ReferenceEquals(next,ghost))return true;
        if(next is null)
        {
            ghost=null;
            ReleaseGhostShift();
            if(ghostViewSaved)
            {
                scale=ghostPreviousScale;offset=ghostPreviousOffset;ghostViewSaved=false;
                owner.CanvasViewChanged();
            }
            InvalidateVisual();return true;
        }
        ghost=next;
        // Only the inline simple-view command card reserves a top inset. Keep
        // detailed-view command previews at the user's current zoom so the
        // existing off-screen guidance remains meaningful.
        if(GhostExceedsAvailableSpace(next))
        {
            if(!ghostViewSaved)
            {
                ghostPreviousScale=scale;ghostPreviousOffset=offset;ghostViewSaved=true;
            }
            FrameGhostInView(next);
        }
        InvalidateVisual();
        var inView=GhostIsInView(next);
        if(!inView)owner.SetStatus("Önizleme görünümün dışında; Tümünü göster düğmesine basın.");
        return inView;
    }
    private bool GhostExceedsAvailableSpace(TekstilCAD.Core.Commands.GhostScene scene)
    {
        if(scene.Bounds is not { } bounds || ActualWidth<1 || ActualHeight<1)return false;
        const double padding=56;
        var requestedInset=TopInset?.Invoke() ?? 0;
        if(requestedInset<=0)return false;
        var inset=Math.Clamp(requestedInset,0,Math.Max(0,ActualHeight-1));
        var extentX=bounds.MaxX-bounds.MinX;var extentY=bounds.MaxY-bounds.MinY;
        if(!double.IsFinite(extentX) || !double.IsFinite(extentY))return false;
        return extentX*scale>ActualWidth-padding*2 || extentY*scale>ActualHeight-inset-padding*2;
    }
    // Command previews can be much larger than the current zoom, especially
    // when a unitless command uses centimetres. Frame the temporary ghost in
    // the canvas area below the preview card, then restore the user's view
    // when the ghost is dismissed. This never changes document geometry.
    private void FrameGhostInView(TekstilCAD.Core.Commands.GhostScene scene)
    {
        if(scene.Bounds is not { } bounds || ActualWidth<1 || ActualHeight<1)return;
        var inset=Math.Clamp(TopInset?.Invoke() ?? 0,0,Math.Max(0,ActualHeight-1));
        var padding=56d;
        var usableWidth=ActualWidth-padding*2;
        var usableHeight=ActualHeight-inset-padding*2;
        if(usableWidth<1 || usableHeight<1)return;
        var extentX=bounds.MaxX-bounds.MinX;var extentY=bounds.MaxY-bounds.MinY;
        if(!double.IsFinite(extentX) || !double.IsFinite(extentY))return;
        var requested=Math.Min(extentX==0 ? double.PositiveInfinity : usableWidth/extentX,
            extentY==0 ? double.PositiveInfinity : usableHeight/extentY);
        var newScale=double.IsPositiveInfinity(requested) ? 30 : Math.Clamp(requested,.02,30);
        var centerX=bounds.MinX+extentX/2;var centerY=bounds.MinY+extentY/2;
        var newOffset=new Vector(ActualWidth/2-centerX*newScale,
            inset+(ActualHeight-inset)/2-centerY*newScale);
        if(!double.IsFinite(newScale) || !double.IsFinite(newOffset.X) || !double.IsFinite(newOffset.Y))return;
        scale=newScale;offset=newOffset;owner.CanvasViewChanged();
    }
    /// <summary>Height at the top of the canvas that a card drawn over it covers (the simple view's command preview); 0 when nothing covers it.</summary>
    internal Func<double>? TopInset { get; set; }
    // How far down the whole view is drawn while a preview frame would lie under the card; zero again when the preview ends.
    private double ghostShift;
    private void ReleaseGhostShift()=>ghostShift=0;
    private void FrameGhost()
    {
        ReleaseGhostShift();
        var inset=ghost is null ? 0 : TopInset?.Invoke() ?? 0;
        if(inset<=0 || GhostScreenBounds(false) is not { } box)return;
        // Just far enough that the frame and its labels clear the card, never so far that the frame's lower edge leaves the view.
        ghostShift=Math.Max(0,Math.Min(inset+8-box.Top,ActualHeight-8-box.Bottom));
    }
    /// <summary>The preview frame with its label plates in canvas coordinates, as drawn (null without a frame); unclamped, labels may lie outside the canvas.</summary>
    internal Rect? GhostScreenBounds(bool clampLabels=true)
    {
        if(ghost is null)return null;
        var box=Rect.Empty;
        foreach(var polygon in ghost.Polygons)foreach(var point in polygon.Points)box.Union(Screen(point));
        foreach(var line in ghost.Lines){box.Union(Screen(line.Start));box.Union(Screen(line.End));}
        foreach(var label in ghost.Labels)box.Union(LabelPlate(label,Format(label.Text,Brushes.White,13),clampLabels));
        return box.IsEmpty ? null : box;
    }
    private Rect LabelPlate(TekstilCAD.Core.Commands.GhostLabel label,FormattedText formatted,bool clamp)
    {
        var at=Screen(label.Anchor);
        double x=at.X,y=at.Y;
        switch(label.Placement)
        {
            case TekstilCAD.Core.Commands.GhostLabelPlacement.Above:x-=formatted.Width/2;y-=formatted.Height+4;break;
            case TekstilCAD.Core.Commands.GhostLabelPlacement.Below:x-=formatted.Width/2;y+=4;break;
            case TekstilCAD.Core.Commands.GhostLabelPlacement.Left:x-=formatted.Width+6;y-=formatted.Height/2;break;
            case TekstilCAD.Core.Commands.GhostLabelPlacement.Right:x+=6;y-=formatted.Height/2;break;
            default:x-=formatted.Width/2;y-=formatted.Height/2;break;
        }
        if(clamp) { x=Math.Clamp(x,2,Math.Max(2,ActualWidth-formatted.Width-2));y=Math.Clamp(y,2,Math.Max(2,ActualHeight-formatted.Height-2)); }
        return new Rect(x-3,y-1,formatted.Width+6,formatted.Height+2);
    }
    private bool GhostIsInView(TekstilCAD.Core.Commands.GhostScene scene)
    {
        if(scene.Bounds is not { } box || ActualWidth<1 || ActualHeight<1)return true;
        var a=Screen(new Point2(box.MinX,box.MinY));var b=Screen(new Point2(box.MaxX,box.MaxY));
        return new Rect(a,b).IntersectsWith(new Rect(0,0,ActualWidth,ActualHeight));
    }
    private void DrawGhost(DrawingContext dc,TekstilCAD.Core.Commands.GhostScene scene)
    {
        var danger=scene.Style==TekstilCAD.Core.Commands.GhostStyle.Danger;
        var color=danger ? Color.FromRgb(0xFF,0x8A,0x8A) : Color.FromRgb(0x7C,0xC4,0xFF);
        var pen=new Pen(new SolidColorBrush(color),2) { DashStyle=DashStyles.Dash,LineJoin=PenLineJoin.Round };
        var fill=new SolidColorBrush(Color.FromArgb(0x26,color.R,color.G,color.B));
        foreach(var polygon in scene.Polygons)
        {
            if(polygon.Points.Count<2)continue;
            var figure=new PathFigure(Screen(polygon.Points[0]),[new PolyLineSegment(polygon.Points.Skip(1).Select(Screen).ToList(),true)],polygon.Closed);
            dc.DrawGeometry(polygon.Closed ? fill : null,pen,new PathGeometry([figure]));
        }
        var internalPen=new Pen(new SolidColorBrush(color),2) { DashStyle=DashStyles.Dash };
        foreach(var line in scene.Lines)dc.DrawLine(internalPen,Screen(line.Start),Screen(line.End));
        var text=new SolidColorBrush(Color.FromRgb(0xEA,0xF4,0xFF));
        var plate=new SolidColorBrush(Color.FromArgb(0xD0,0x0D,0x18,0x27));
        foreach(var label in scene.Labels)
        {
            var formatted=Format(label.Text,text,13);var bounds=LabelPlate(label,formatted,true);
            dc.DrawRoundedRectangle(plate,null,bounds,3,3);
            dc.DrawText(formatted,new Point(bounds.X+3,bounds.Y+1));
        }
    }
    // The ring is 14 DIP across and the label starts 8 DIP to the right.
    // Leave ample room for the complete indexed label and font overhang so a
    // partially visible mark is never omitted while panning or zooming.
    internal static bool MarkerCanAffectViewport(Point point,Size viewport)
    {
        const double margin=256;
        return point.X>=-margin && point.X<=viewport.Width+margin &&
               point.Y>=-margin && point.Y<=viewport.Height+margin;
    }
    // A piece name sits just above the top-left corner of its contour bounds.
    private Point PieceLabelOrigin(IReadOnlyList<Point2> points)
    {
        var bounds=Geometry.Bounds(points);var corner=Screen(new(bounds.MinX,bounds.MinY));
        return new(corner.X+7,corner.Y-23);
    }
    /// <summary>Rectangles, in canvas coordinates, that the committed piece name labels occupy in the current view.</summary>
    internal IReadOnlyList<Rect> PieceLabelBounds()
    {
        var labels=new List<Rect>();
        foreach(var p in owner.Document.Pieces)
        {
            if(p.Points.Count==0 || !LayerTools.IsPieceVisible(owner.Document,p))continue;
            var text=Format(CanvasPieceLabel(p.Name),Brushes.Transparent,12);
            labels.Add(new Rect(PieceLabelOrigin(p.Points),new Size(text.Width,text.Height)));
        }
        return labels;
    }
    // Display only: preserve the project name while keeping canvas labels bounded
    // and preventing invisible direction controls or line breaks from misleading.
    internal static string CanvasPieceLabel(string name)
    {
        ArgumentNullException.ThrowIfNull(name);
        if(name.Length==0)return "(boş)";
        const int maxLength=80;
        var result=new StringBuilder(Math.Min(name.Length,maxLength));
        for(var i=0;i<name.Length;)
        {
            var first=name[i];
            var pair=char.IsHighSurrogate(first) && i+1<name.Length && char.IsLowSurrogate(name[i+1]);
            var count=pair ? 2 : 1;
            var category=pair ? CharUnicodeInfo.GetUnicodeCategory(name,i) : char.GetUnicodeCategory(first);
            var escaped=char.IsSurrogate(first) && !pair || category is UnicodeCategory.Control or UnicodeCategory.Format or UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator;
            var token=escaped ? $"\\u{(int)first:X4}"+(pair ? $"\\u{(int)name[i+1]:X4}" : "") : name.Substring(i,count);
            if(result.Length+token.Length>maxLength || (i+count<name.Length && result.Length+token.Length==maxLength))
            { result.Append('…');return result.ToString(); }
            result.Append(token);i+=count;
        }
        return result.ToString();
    }
    private void DrawContour(DrawingContext dc,IReadOnlyList<Point2> points,bool closed,Brush? fill,Pen pen)
    { if(points.Count==0)return;var geometry=new StreamGeometry();using(var ctx=geometry.Open()) {ctx.BeginFigure(Screen(points[0]),fill is not null,closed);ctx.PolyLineTo(points.Skip(1).Select(Screen).ToList(),true,false);}geometry.Freeze();dc.DrawGeometry(fill,pen,geometry); }
    private FormattedText Format(string value,Brush brush,int size) => new(value,CultureInfo.CurrentCulture,FlowDirection.LeftToRight,new Typeface("Segoe UI"),size,brush,VisualTreeHelper.GetDpi(this).PixelsPerDip);
    private void Text(DrawingContext dc,string value,Point pos,Brush brush,int size) => dc.DrawText(Format(value,brush,size),pos);
}
