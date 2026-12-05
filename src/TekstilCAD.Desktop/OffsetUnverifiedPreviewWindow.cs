using System.Windows;
using System.Windows.Controls;
using System.Windows.Automation;
using System.Windows.Input;
using System.Windows.Media;
using TekstilCAD.Core;

namespace TekstilCAD.Desktop;

/// <summary>Ephemeral visualization only; it has no document or export reference.</summary>
internal sealed class OffsetUnverifiedPreviewWindow : Window
{
    internal static Point MapPoint(Point2 p,double cx,double cy,double scale,double width,double height,double panX,double panY)
        => new(width/2+panX+(p.X-cx)*scale,height/2+panY+(p.Y-cy)*scale);

    internal OffsetUnverifiedPreviewWindow(Window owner, IReadOnlyList<Point2> source, IReadOnlyList<Point2> candidate,
        IReadOnlyList<double>? requestedEdgeWidths = null)
    {
        Owner=owner; Title=requestedEdgeWidths is null ? "Doğrulanmamış dikiş payı önizlemesi" : "Kenar bazında dikiş payı · deneysel önizleme";
        Width=900; Height=700; MinWidth=requestedEdgeWidths is null ? 450 : 640; MinHeight=350;
        WindowStartupLocation=WindowStartupLocation.CenterOwner;
        var panel=new DockPanel { Margin=new Thickness(12) };
        var warning=new TextBlock { TextWrapping=TextWrapping.Wrap, Focusable=true, Margin=new Thickness(0,0,0,10),
            Text="DOĞRULANMAMIŞ ÖNİZLEME — Kaynak: mavi; aday: turuncu. Bu görüntü ölçü veya çentik korunumu kanıtı değildir. Projeye eklenmez, kaydedilmez ve dışa aktarılmaz. Yakınlaştırmak için fare tekerleğini, görüntüyü taşımak için sürüklemeyi kullanın." };
        if (requestedEdgeWidths is not null)
            warning.Text="Mavi çizgi net kalıbı, turuncu çizgi girilen paylarla hesaplanan aday kesim konturunu gösterir. Bu deneysel önizleme salt okunurdur. Tekerlekle yakınlaştırın, sürükleyerek gezin.";
        AutomationProperties.SetName(warning,warning.Text);
        DockPanel.SetDock(warning,Dock.Top); panel.Children.Add(warning);
        var sourceSnapshot=source.ToArray();var candidateSnapshot=candidate.ToArray();
        var actions=new WrapPanel { HorizontalAlignment=HorizontalAlignment.Right,Margin=new Thickness(0,10,0,0) };
        if (requestedEdgeWidths is null)
        {
            var measure=new Button { Content="Seçili noktaları ölç…",MinWidth=160,Margin=new Thickness(0,0,8,0) };
            AutomationProperties.SetName(measure,"Doğrulanmamış adayın seçili noktalarını ölç");
            measure.Click+=(_,_)=>new OffsetPreviewMeasurementWindow(this,sourceSnapshot,candidateSnapshot).ShowDialog();actions.Children.Add(measure);
        }
        var close=new Button { Content="Kapat", IsCancel=true, MinWidth=90 };
        close.Click += (_,_) => Close();actions.Children.Add(close);DockPanel.SetDock(actions,Dock.Bottom);panel.Children.Add(actions);
        var drawing=new PreviewDrawing(sourceSnapshot,candidateSnapshot);
        AutomationProperties.SetName(drawing,"Doğrulanmamış kaynak ve aday kontur görseli");
        AutomationProperties.SetHelpText(drawing,"Artı ve eksi ile yakınlaştırın; ok tuşlarıyla taşıyın, Home ile ilk görünüme dönün. Renk: kaynak mavi, aday turuncu. Bu görüntü güvenlik kanıtı değildir.");
        if (requestedEdgeWidths is not null)
        {
            var sidebar = new DockPanel { Width=270, Margin=new Thickness(0,0,10,0) };
            var header = new TextBlock { Text="Kenar sırası ve girilen paylar", FontWeight=FontWeights.SemiBold };
            DockPanel.SetDock(header,Dock.Top); sidebar.Children.Add(header);
            var hint = new TextBlock { Text="Koordinatlar (X; Y) mm cinsindedir. Listeden bir kenar seçin. Mor ok kaynak kenarı ve nokta sırasını gösterir.",
                TextWrapping=TextWrapping.Wrap, Margin=new Thickness(0,4,0,8) };
            DockPanel.SetDock(hint,Dock.Top); sidebar.Children.Add(hint);
            var edges = new ListBox();
            AutomationProperties.SetName(edges,"Kenar sırası ve dikiş payları");
            AutomationProperties.SetHelpText(edges,hint.Text);
            ScrollViewer.SetHorizontalScrollBarVisibility(edges,ScrollBarVisibility.Auto);
            string Coordinates(Point2 p) => $"({MeasurementInput.Format(p.X)}; {MeasurementInput.Format(p.Y)})";
            var labels = new string[requestedEdgeWidths.Count];
            for (var i=0; i<labels.Length; i++)
            {
                var next = (i+1)%labels.Length;
                labels[i] = $"{i+1}. kenar · nokta {i} → {next}\n{Coordinates(sourceSnapshot[i])} → {Coordinates(sourceSnapshot[next])}  ·  {MeasurementInput.Format(requestedEdgeWidths[i])} mm";
            }
            edges.ItemsSource=labels;
            edges.SelectionChanged+=(_,_)=>drawing.SelectEdge(edges.SelectedIndex);
            edges.SelectedIndex=0;
            sidebar.Children.Add(edges);
            DockPanel.SetDock(sidebar,Dock.Left); panel.Children.Add(sidebar);
        }
        panel.Children.Add(drawing); Content=panel;
    }

    private sealed class PreviewDrawing : FrameworkElement
    {
        private readonly Point2[] source, candidate;
        private readonly double cx,cy,span;
        private double zoom=1, panX,panY;
        private Point? drag;
        private int selectedEdge = -1;
        internal void SelectEdge(int index)
        {
            selectedEdge=index;
            InvalidateVisual();
        }
        internal PreviewDrawing(IReadOnlyList<Point2> source,IReadOnlyList<Point2> candidate)
        {
            this.source=source.ToArray(); this.candidate=candidate.ToArray();
            var all=this.source.Concat(this.candidate).ToArray();
            double minX=all.Min(p=>p.X),maxX=all.Max(p=>p.X),minY=all.Min(p=>p.Y),maxY=all.Max(p=>p.Y);
            cx=(minX+maxX)/2; cy=(minY+maxY)/2; span=Math.Max(Math.Max(maxX-minX,maxY-minY),1e-9);
            ClipToBounds=true; Focusable=true;
            MouseWheel += (_,e)=> { var old=zoom; zoom=Math.Clamp(zoom*(e.Delta>0?1.25:0.8),1,10000);
                var p=e.GetPosition(this); double factor=zoom/old;
                panX=p.X-ActualWidth/2-(p.X-ActualWidth/2-panX)*factor;
                panY=p.Y-ActualHeight/2-(p.Y-ActualHeight/2-panY)*factor; InvalidateVisual(); e.Handled=true; };
            MouseLeftButtonDown += (_,e)=> { drag=e.GetPosition(this); CaptureMouse(); };
            MouseMove += (_,e)=> { if(drag is not Point old) return; var p=e.GetPosition(this); panX+=p.X-old.X; panY+=p.Y-old.Y; drag=p; InvalidateVisual(); };
            MouseLeftButtonUp += (_,_)=> { drag=null; ReleaseMouseCapture(); };
            LostMouseCapture += (_,_)=>drag=null;
            KeyDown += (_,e)=> {
                switch(e.Key)
                {
                    case Key.Add: case Key.OemPlus: zoom=Math.Min(10000,zoom*1.25); break;
                    case Key.Subtract: case Key.OemMinus: zoom=Math.Max(1,zoom/1.25); break;
                    case Key.Left: panX+=30; break; case Key.Right: panX-=30; break;
                    case Key.Up: panY+=30; break; case Key.Down: panY-=30; break;
                    case Key.Home: zoom=1;panX=panY=0;break;
                    default: return;
                }
                InvalidateVisual(); e.Handled=true;
            };
        }
        protected override void OnRender(DrawingContext dc)
        {
            base.OnRender(dc); dc.DrawRectangle(Brushes.White,null,new Rect(RenderSize));
            double scale=Math.Max(1,Math.Min(ActualWidth,ActualHeight)-30)/span*zoom;
            Point Map(Point2 p)=>MapPoint(p,cx,cy,scale,ActualWidth,ActualHeight,panX,panY);
            void Draw(Point2[] points,Brush brush,double thickness)
            {
                if(points.Length<2)return;
                var geometry=new StreamGeometry(); using(var c=geometry.Open())
                { c.BeginFigure(Map(points[0]),false,true); for(int i=1;i<points.Length;i++)c.LineTo(Map(points[i]),true,false); }
                geometry.Freeze(); dc.DrawGeometry(null,new Pen(brush,thickness),geometry);
            }
            Draw(source,Brushes.SteelBlue,1.5); Draw(candidate,Brushes.DarkOrange,1.5);
            if (selectedEdge >= 0)
            {
                // A closing duplicate in the source has the same position as its first vertex.
                var start=Map(source[selectedEdge]);
                var end=Map(source[(selectedEdge+1)%source.Length]);
                var direction=end-start;
                double length=direction.Length;
                if (length>0)
                {
                    direction/=length;
                    var normal=new Vector(-direction.Y,direction.X);
                    var middle=start+direction*(length/2);
                    var head=Math.Min(9,length/3);
                    var tail=middle-direction*head;
                    var pen=new Pen(Brushes.DarkViolet,2.5);
                    dc.DrawLine(pen,start,end);
                    dc.DrawLine(pen,middle,tail+normal*(head/2));
                    dc.DrawLine(pen,middle,tail-normal*(head/2));
                }
            }
        }
    }
}


