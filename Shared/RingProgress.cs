using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;

namespace GhostShellUi;

// Круговой индикатор загрузки по концепту владельца: тёмное кольцо, фиолетовый круг внутри, жёлтая дуга от верха по часовой стрелке
// (с переходом от бледного к жёлтому) и крупные проценты по центру. Процент неизвестен (null) — дуга крутится, в центре «…».
public sealed class RingProgress : Grid
{
    static readonly Color Dark = Color.FromRgb(0x12, 0x07, 0x1F);
    static readonly Color Purple = Color.FromRgb(0x8B, 0x5C, 0xF6);
    static readonly Color Yellow = Color.FromRgb(0xF5, 0xC5, 0x42);

    readonly Ellipse outer, inner;
    readonly Path arc;
    readonly TextBlock label;
    readonly RotateTransform spin = new(0);
    int? percent = -1;   // -1 — ещё ни разу не задавали
    bool spinning;

    public RingProgress(double size)
    {
        Width = Height = size;
        outer = new Ellipse { Fill = new SolidColorBrush(Dark) };
        inner = new Ellipse { Fill = new SolidColorBrush(Purple), Margin = new Thickness(size * 0.09) };
        arc = new Path
        {
            Stroke = new LinearGradientBrush(Color.FromRgb(0xC0, 0x92, 0x9F), Yellow, 0),
            StrokeThickness = size * 0.1,
            StrokeStartLineCap = PenLineCap.Flat, StrokeEndLineCap = PenLineCap.Flat,
            RenderTransformOrigin = new Point(0.5, 0.5), RenderTransform = spin,
        };
        label = new TextBlock
        {
            FontWeight = FontWeights.ExtraBold, FontSize = size * 0.27, Foreground = new SolidColorBrush(Yellow),
            HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
        };
        Children.Add(outer); Children.Add(inner); Children.Add(arc); Children.Add(label);
        Set(null);
    }

    public void Set(int? value)
    {
        if (percent == value) return;
        percent = value;
        var size = Width;
        var r = size / 2 - size * 0.05;            // середина дуги: между внешним краем и фиолетовым кругом
        var c = size / 2;
        double frac = value == null ? 0.25 : Math.Clamp(value.Value, 0, 100) / 100.0;
        label.Text = value == null ? "…" : value + "%";
        if (frac <= 0) { arc.Data = Geometry.Empty; StopSpin(); return; }
        if (frac >= 0.9999)
        {
            arc.Data = new EllipseGeometry(new Point(c, c), r, r);
        }
        else
        {
            var a = frac * 2 * Math.PI;
            var end = new Point(c + r * Math.Sin(a), c - r * Math.Cos(a));
            var fig = new PathFigure { StartPoint = new Point(c, c - r), IsClosed = false };
            fig.Segments.Add(new ArcSegment(end, new Size(r, r), 0, frac > 0.5, SweepDirection.Clockwise, true));
            arc.Data = new PathGeometry(new[] { fig });
        }
        arc.Width = arc.Height = size; arc.HorizontalAlignment = HorizontalAlignment.Left; arc.VerticalAlignment = VerticalAlignment.Top;
        if (value == null) StartSpin(); else StopSpin();
    }

    void StartSpin()
    {
        if (spinning) return;
        spinning = true;
        spin.BeginAnimation(RotateTransform.AngleProperty, new DoubleAnimation(0, 360, TimeSpan.FromSeconds(1.2)) { RepeatBehavior = RepeatBehavior.Forever });
    }

    void StopSpin()
    {
        if (!spinning) return;
        spinning = false;
        spin.BeginAnimation(RotateTransform.AngleProperty, null);
        spin.Angle = 0;
    }
}
