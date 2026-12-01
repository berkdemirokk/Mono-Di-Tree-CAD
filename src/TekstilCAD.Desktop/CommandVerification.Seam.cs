using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Patterns;
using static TekstilCAD.Desktop.DesktopVerification;

namespace TekstilCAD.Desktop;

// Stage 3.5 of docs/BITIRME_PLANI.md, written test-first by a different session than the one that implements it.
// "1 cm dikiş payı" must become a real command of the main window's own command box: Ctrl+K, type, Enter shows a preview
// (in the box and as the dashed frame on the canvas, never a window), Enter or Uygula adds exactly one seam-allowance piece as
// one undo step, Ctrl+Z / Ctrl+Y restore exactly, and unsupported pieces are refused with a Turkish reason. The expected
// outline is computed here independently with PatternTools.Offset (the engine the Tekstil araçları window already uses);
// these checks only observe the window, the box, the canvas, the document and the undo history, never new internals.
internal static partial class CommandVerification
{
    // 480 x 620 mm rectangle: closed, straight-edged, no notches, darts, grainline or grading rule; on the default (unlocked) layer.
    private static readonly Point2[] SeamSourcePoints=[new(20,20),new(500,20),new(500,640),new(20,640)];
    private static PatternPiece SeamSource()=>new() { Name="Ön beden",Closed=true,Points=[..SeamSourcePoints] };
    // A closed, straight-edged, valid contour whose 11° corner the offset engine refuses ("Dar köşe ..."): checked below.
    private static PatternPiece SeamSharpTriangle()=>new() { Name="Sivri",Closed=true,Points=[new(20,20),new(520,20),new(20,120)] };
    // The C52 coverage row uses the "plain" fixture rectangle (Plain("Düz",10) in PrepareCoverageWindow).
    private static readonly Point2[] SeamCoveragePoints=[new(10,10),new(110,10),new(110,90),new(10,90)];

    /// <summary>The preview sentence says the source piece stays as it is (any of the usual Turkish phrasings).</summary>
    private static bool SaysSourceUnchanged(string text)
        =>new[] { "değişmez","değişmeyecek","değişmeden","korun","aynen kal","olduğu gibi kal" }.Any(word=>text.Contains(word,StringComparison.Ordinal));

    /// <summary>A non-empty sentence in Turkish (at least one Turkish letter).</summary>
    private static bool LooksTurkish(string text)=>text.Trim().Length>0 && text.Any(c=>"çğıöşüÇĞİÖŞÜ".Contains(c));

    private sealed class SeamProbe { internal string? HandedKey; internal int Handoffs; }

    /// <summary>Ctrl+K on the main window (the real shortcut path), with every window hand-off recorded instead of opened.</summary>
    private static CommandBarView? SeamBox(MainWindow window,SeamProbe probe)
    {
        window.CommandBoxHostForVerification=()=>new RecordingHost();
        window.HandoffForVerification=(key,_)=> { probe.HandedKey=key;probe.Handoffs++; };
        if(!window.HandleCommandBoxShortcut(ModifierKeys.Control,Key.K))return null;
        var view=window.CommandBoxView;
        if(view is not null)view.AutoPreview=false;
        return view;
    }

    /// <summary>C52 coverage row: the typed command added exactly the engine's outline next to the unchanged source and selected it.</summary>
    private static bool SeamCoverageApplied(MainWindow window)
    {
        var expected=PatternTools.Offset(new PatternPiece { Name="Düz",Closed=true,Points=[..SeamCoveragePoints] },10);
        var source=window.Document.Pieces.Where(p=>p.Name=="Düz").ToList();
        var created=window.Document.Pieces.Where(p=>p.Name==expected.Name).ToList();
        return window.Document.Pieces.Count==2 && source.Count==1 && source[0].Points.SequenceEqual(SeamCoveragePoints)
            && created.Count==1 && created[0].Closed && created[0].Points.SequenceEqual(expected.Points) && window.Selected?.Id==created[0].Id;
    }

    private static void VerifySeamAllowanceCommand(List<string> checks)
    {
        windowsStable=true;
        // A + B + C: preview, apply (Enter, and Uygula for the second phrasing), no second piece, exact undo and redo.
        foreach(var (text,useButton) in new[] { ("1 cm dikiş payı",false),("dikiş payı 10 mm",true) })
            Scenario(window=>
            {
                var label=$"Seam allowance “{text}”";
                var source=SeamSource();
                var other=new PatternPiece { Name="Kol",Closed=true,Points=[new(600,20),new(800,20),new(800,320),new(600,320)] };
                window.LoadDocument(new ProjectDocument { Pieces=[source,other] });
                window.Select(source.Id);
                var probe=new SeamProbe();
                var view=SeamBox(window,probe);
                Check(view is not null,$"{label}: Ctrl+K opens the main window command box",checks);
                if(view is null)return;
                var session=SessionOf(window);
                var canvas=Field<CadCanvas>(window,"canvas");
                var before=window.Document.Clone();var undoBefore=session.UndoCount;
                var expected=PatternTools.Offset(before.Pieces[0].Clone(),10);
                var windowsBefore=Application.Current.Windows.Count;

                Type(view,text);Enter(view);
                var plan=view.ShownPlan;
                var previewed=view.State==CommandBarState.Preview && plan is not null && probe.Handoffs==0
                    && Application.Current.Windows.Count==windowsBefore
                    && view.ApplyButton.Visibility==Visibility.Visible && Equals(view.ApplyButton.Content,"Uygula")
                    && view.RowText.Contains("10 mm",StringComparison.Ordinal) && SaysSourceUnchanged(view.RowText)
                    && DocumentSession.ContentEquals(before,window.Document) && session.UndoCount==undoBefore && window.Selected?.Id==source.Id;
                Check(previewed,$"{label}: Enter shows a preview in the command box, not a window; it states 10 mm and that the source piece stays unchanged, and the document is untouched"
                    +(previewed ? "" : $" [state={view.State} handoff={probe.HandedKey ?? "none"} apply={view.ApplyButton.Content} row=\"{view.RowText}\"]"),checks);
                var ghost=canvas.Ghost;
                var ghostShowsResult=ghost is not null && ghost.Polygons.Any(p=>p.Closed && p.Points.SequenceEqual(expected.Points));
                Check(ghostShowsResult,$"{label}: the canvas preview frame draws exactly the outline that will be added",checks);
                if(!previewed)return;

                if(useButton)view.ApplyButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));else Enter(view);
                var added=window.Document.Pieces.Where(p=>p.Id!=source.Id && p.Id!=other.Id).ToList();
                var created=added.Count==1 ? added[0] : null;
                var rest=window.Document.Clone();
                if(created is not null)rest.Pieces.RemoveAll(p=>p.Id==created.Id);
                var applied=view.State==CommandBarState.Result && probe.Handoffs==0 && created is not null
                    && window.Document.Pieces.Count==before.Pieces.Count+1
                    && created.Closed && created.Points.SequenceEqual(expected.Points)
                    && created.Name==expected.Name && created.Name.StartsWith(source.Name+" · dikiş payı",StringComparison.Ordinal)
                    && DocumentSession.ContentEquals(before,rest)
                    && window.Selected?.Id==created.Id && session.UndoCount==undoBefore+1;
                Check(applied,$"{label}: {(useButton ? "Uygula" : "Enter")} adds exactly one piece equal point by point to PatternTools.Offset(source, 10 mm) with the window's name pattern, keeps the source bit-identical, selects the new piece, one undo step"
                    +(applied ? "" : $" [state={view.State} added={added.Count} name=\"{created?.Name}\" expected=\"{expected.Name}\" undo={session.UndoCount - undoBefore} selected={window.Selected?.Name}]"),checks);
                if(!applied)return;

                var afterApply=window.Document.Clone();
                Enter(view);
                var again=plan is null ? CommandResult.Refused : window.ApplyCommand(plan).Result;
                Check(again is not (CommandResult.Applied or CommandResult.Done) && DocumentSession.ContentEquals(afterApply,window.Document) && session.UndoCount==undoBefore+1,
                    $"{label}: a second Enter and re-applying the shown plan add no second piece",checks);

                view.SetText("");
                var undone=view.HandleKey(Key.Z,ModifierKeys.Control) && DocumentSession.ContentEquals(before,window.Document) && session.UndoCount==undoBefore;
                Check(undone,$"{label}: Ctrl+Z in the command box restores the exact document from before the command",checks);
                var redone=view.HandleKey(Key.Y,ModifierKeys.Control) && DocumentSession.ContentEquals(afterApply,window.Document) && session.UndoCount==undoBefore+1;
                Check(redone,$"{label}: Ctrl+Y re-applies an identical seam-allowance piece",checks);
            });

        // D: refusals change nothing and say why in Turkish. An engine refusal still offers a way to Tekstil araçları.
        foreach(var fixture in new[] { "no selection","open piece","locked layer","engine rejects" })
            Scenario(window=>
            {
                var label=$"Seam allowance refusal ({fixture})";
                var piece=fixture switch
                {
                    "open piece"=>new PatternPiece { Name="Çizgi",Closed=false,Points=[new(20,20),new(170,20)] },
                    "engine rejects"=>SeamSharpTriangle(),
                    _=>SeamSource(),
                };
                var document=new ProjectDocument { Pieces=[piece] };
                if(fixture=="locked layer")document.Layers=[new Layer { Id=Layer.DefaultId,Name="Kilitli",Locked=true }];
                window.LoadDocument(document);
                if(fixture!="no selection")window.Select(piece.Id);
                string? engineReason=null;
                if(fixture=="engine rejects")
                {
                    try { PatternTools.Offset(piece.Clone(),10); }
                    catch(ArgumentException ex) { engineReason=ex.Message; }
                    Check(engineReason is not null,$"{label}: setup, the offset engine itself rejects the sharp closed triangle",checks);
                }
                var probe=new SeamProbe();
                var view=SeamBox(window,probe);
                Check(view is not null,$"{label}: Ctrl+K opens the main window command box",checks);
                if(view is null)return;
                var session=SessionOf(window);
                var before=window.Document.Clone();var undoBefore=session.UndoCount;var selectedBefore=window.Selected?.Id;

                Type(view,"1 cm dikiş payı");Enter(view);
                var reasonFits=fixture switch
                {
                    "no selection"=>view.RowText.Contains("seçin",StringComparison.Ordinal),
                    "open piece"=>view.RowText.Contains("kapalı",StringComparison.Ordinal) || view.RowText.Contains("açık",StringComparison.Ordinal),
                    "locked layer"=>view.RowText.Contains("kilit",StringComparison.Ordinal),
                    _=>engineReason is not null && view.RowText.Contains(engineReason,StringComparison.Ordinal),
                };
                var refused=view.State==CommandBarState.Refusal && probe.Handoffs==0 && LooksTurkish(view.RowText) && reasonFits;
                Enter(view);
                var unchanged=probe.Handoffs==0 && DocumentSession.ContentEquals(before,window.Document) && session.UndoCount==undoBefore && window.Selected?.Id==selectedBefore;
                Check(refused && unchanged,$"{label}: the command box refuses with a Turkish reason, opens no window and leaves the document, selection and history unchanged"
                    +(refused && unchanged ? "" : $" [state={view.State} handoff={probe.HandedKey ?? "none"} row=\"{view.RowText}\" unchanged={unchanged}]"),checks);
                if(fixture!="engine rejects" || !refused)return;

                // The engine's own refusal keeps the existing window path one click away (label not prescribed).
                var buttonCount=view.AlternativeButtons.Count(b=>b.Visibility==Visibility.Visible && b.IsEnabled);
                Check(buttonCount>0,$"{label}: the refusal offers a button",checks);
                HandoffCommand? windowCommand=null;
                for(var i=0;i<buttonCount && probe.HandedKey is null;i++)
                {
                    Type(view,"1 cm dikiş payı");Enter(view);
                    var button=view.AlternativeButtons.Where(b=>b.Visibility==Visibility.Visible && b.IsEnabled).ElementAtOrDefault(i);
                    if(button is null)break;
                    button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    if(probe.HandedKey is null && view.State==CommandBarState.Preview && view.ShownPlan?.Command is HandoffCommand { Target:HandoffTarget.TextileTools } hand)
                    {
                        windowCommand=hand;
                        Enter(view);
                    }
                }
                var opened=probe.HandedKey=="Handoff.TextileTools" && (windowCommand is null || windowCommand.Tab==2)
                    && DocumentSession.ContentEquals(before,window.Document) && session.UndoCount==undoBefore;
                Check(opened,$"{label}: a refusal button opens Tekstil araçları on the seam tab through the existing guarded hand-off, without changing the document"
                    +(opened ? "" : $" [handoff={probe.HandedKey ?? "none"} tab={windowCommand?.Tab}]"),checks);
            });
        Check(windowsStable,"Seam allowance command checks open no window and no message box",checks);
    }
}
