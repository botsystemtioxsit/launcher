using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;

namespace BattleLauncher;

/// <summary>
/// Поле светящихся точек внутри кнопки «Обновить» (стиль DotBtn в DotButton.xaml): плывущие потоки света из точек,
/// лупа по краям, свет под курсором, бегущая полоса, пока идёт загрузка (кнопка недоступна), и волна от нажатия.
/// Сверху — тёмная вуаль под текстом и тонкая переливающаяся рамка. Рисуется вручную, по ~30 кадров в секунду,
/// и только пока кнопка видна; все поля делят один таймер.
/// </summary>
public sealed class DotField : FrameworkElement
{
    const int LV = 14;
    const double Cell = 5;
    static readonly Brush[] Levels = MakeLevels();
    static readonly Brush Veil = MakeVeil();
    static readonly HashSet<DotField> Active = new();
    static readonly Stopwatch Clock = Stopwatch.StartNew();
    static double lastFrame, lastDt;
    static bool hooked;

    Button? owner;
    double phase, hover, flash;
    readonly List<(double X, double Y, double T0, double Amp)> waves = new();

    public DotField()
    {
        IsHitTestVisible = false;
        Loaded += (_, _) => { owner = TemplatedParent as Button; if (owner != null) owner.PreviewMouseDown += OnDown; Sync(); };
        Unloaded += (_, _) => { if (owner != null) owner.PreviewMouseDown -= OnDown; Active.Remove(this); Unhook(); };
        IsVisibleChanged += (_, _) => Sync();
    }

    static Brush[] MakeLevels()
    {
        var a = new Brush[LV];
        for (int i = 0; i < LV; i++)
        {
            double k = i / (double)(LV - 1);
            var b = new SolidColorBrush(Color.FromRgb((byte)Math.Round(45 + Math.Pow(k, 1.6) * 185), (byte)Math.Round(8 + Math.Pow(k, 2.4) * 150), (byte)Math.Round(115 + k * 125)));
            b.Freeze(); a[i] = b;
        }
        return a;
    }

    static Brush MakeVeil()
    {
        var b = new RadialGradientBrush { Center = new Point(.5, .5), GradientOrigin = new Point(.5, .5), RadiusX = .62, RadiusY = 1.2 };
        b.GradientStops.Add(new GradientStop(Color.FromArgb(0xD0, 7, 3, 14), 0));
        b.GradientStops.Add(new GradientStop(Color.FromArgb(0x88, 7, 3, 14), .45));
        b.GradientStops.Add(new GradientStop(Color.FromArgb(0x00, 7, 3, 14), .78));
        b.Freeze();
        return b;
    }

    void OnDown(object? s, MouseButtonEventArgs e)
    {
        var p = e.GetPosition(this);
        waves.Add((p.X, p.Y, Clock.Elapsed.TotalSeconds, 1.1));
        flash = .5;
    }

    void Sync()
    {
        if (IsLoaded && IsVisible) { Active.Add(this); if (!hooked) { hooked = true; CompositionTarget.Rendering += OnFrame; } }
        else { Active.Remove(this); Unhook(); }
    }

    static void Unhook()
    {
        if (Active.Count == 0 && hooked) { hooked = false; CompositionTarget.Rendering -= OnFrame; }
    }

    static void OnFrame(object? s, EventArgs e)
    {
        double now = Clock.Elapsed.TotalSeconds;
        if (now - lastFrame < 0.033) return;     // ~30 кадров в секунду — точкам этого хватает
        lastDt = Math.Min(0.1, now - lastFrame); lastFrame = now;
        foreach (var f in Active.ToArray()) f.Step(lastDt);
    }

    void Step(double dt)
    {
        bool loading = owner != null && !owner.IsEnabled;
        bool over = owner != null && owner.IsEnabled && owner.IsMouseOver;
        phase += dt * .55 * (loading ? 3.2 : 1);
        hover += ((over ? 1 : 0) - hover) * .2;
        flash *= .9;
        InvalidateVisual();
    }

    protected override void OnRenderSizeChanged(SizeChangedInfo info)
    {
        base.OnRenderSizeChanged(info);
        double r = Math.Min(16, Math.Min(ActualWidth, ActualHeight) / 2);
        Clip = new RectangleGeometry(new Rect(0, 0, ActualWidth, ActualHeight), r, r);
    }

    static double Field(double u, double v, double T)
    {
        double a = .5 + .5 * Math.Sin(u * 3.2 + T * .55 + Math.Sin(v * 2.6 - T * .42) * 1.7);
        double c = .5 + .5 * Math.Sin(v * 3.6 - T * .38 + Math.Sin(u * 2.1 + T * .33) * 1.5);
        return Math.Pow(a * c, 1.9) * 1.25;
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth, h = ActualHeight;
        if (w < 12 || h < 12) return;
        double t = Clock.Elapsed.TotalSeconds, T = phase;
        bool loading = owner != null && !owner.IsEnabled;
        var mouse = hover > .02 ? Mouse.GetPosition(this) : new Point(w / 2, h / 2);
        int nx = Math.Max(5, (int)Math.Round(w / Cell)), ny = Math.Max(4, (int)Math.Round(h / Cell));
        double cw = w / nx, ch = h / ny, cm = Math.Min(cw, ch);
        double sw = loading ? ((t * .85) % 1.6) * 1.5 - .25 : -9;
        double pu = .5 + .22 * Math.Sin(T * .3), pv = .5 + .18 * Math.Cos(T * .24);
        waves.RemoveAll(x => t - x.T0 > 1);
        for (int j = 0; j < ny; j++)
        {
            double py = (j + .5) * ch;
            for (int i = 0; i < nx; i++)
            {
                double px = (i + .5) * cw;
                double f = Field(pu + (px - w / 2) / w * .75, pv + (py - h / 2) / h * .5, T);
                double v = .28 + f * 1.6 + .2 * (.5 + .5 * Math.Sin(px / w * 7 - T * 1.3 + py / h * 2));
                if (hover > .02) { double dx = px - mouse.X, dy = py - mouse.Y; v += hover * .75 * Math.Exp(-(dx * dx + dy * dy) / 5200); }
                if (loading) { double q = (px / w - sw) / .09; v += .85 * Math.Exp(-q * q); }
                foreach (var wv in waves)
                {
                    double age = t - wv.T0, d = Math.Sqrt((px - wv.X) * (px - wv.X) + (py - wv.Y) * (py - wv.Y)), z = (d - age * 300) / 15;
                    v += wv.Amp * .9 * Math.Exp(-z * z) * Math.Max(0, 1 - age / .9);
                }
                v += flash * .8;
                double ex = Math.Abs(px - w / 2) / (w / 2), ey = Math.Abs(py - h / 2) / (h / 2), edge = Math.Max(ex, ey), lens = 1 - .3 * edge * edge * edge;
                v = Math.Min(1, v) * lens;
                if (v < .05) continue;
                int L = Math.Min(LV - 1, (int)(v * LV));
                double r = cm * .5 * Math.Pow(v, .75) * (1.12 - .22 * edge * edge);
                dc.DrawEllipse(Levels[L], null, new Point(px, py), r, r);
            }
        }
        double rad = Math.Min(16, Math.Min(w, h) / 2);
        dc.DrawRoundedRectangle(Veil, null, new Rect(0, 0, w, h), rad, rad);
        // тонкая рамка, по которой бежит блик
        double ang = t * .8;
        var rim = new LinearGradientBrush { StartPoint = new Point(.5 + .5 * Math.Cos(ang), .5 + .5 * Math.Sin(ang)), EndPoint = new Point(.5 - .5 * Math.Cos(ang), .5 - .5 * Math.Sin(ang)) };
        rim.GradientStops.Add(new GradientStop(Color.FromArgb(0, 255, 255, 255), 0));
        rim.GradientStops.Add(new GradientStop(Color.FromArgb(0xCC, 0xE9, 0xD5, 0xFF), .3));
        rim.GradientStops.Add(new GradientStop(Color.FromArgb(0, 255, 255, 255), .55));
        rim.GradientStops.Add(new GradientStop(Color.FromArgb(0xCC, 0xA7, 0x8B, 0xFA), .8));
        rim.GradientStops.Add(new GradientStop(Color.FromArgb(0, 255, 255, 255), 1));
        dc.DrawRoundedRectangle(null, new Pen(rim, 1.5), new Rect(.75, .75, w - 1.5, h - 1.5), rad, rad);
    }
}
