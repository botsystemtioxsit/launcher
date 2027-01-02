using System;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;

namespace BattleLauncher;

/// <summary>
/// Острова окна (верхняя полоса, меню, содержимое, карточка аккаунта) рисуются ОДНОЙ фигурой: заливка и тонкая
/// линия идут только по внешнему краю, а в местах соединений линий нет — острова сливаются, как одна капля.
/// Перемычка между меню и содержимым стоит напротив выбранной вкладки и «перетекает» к новой, как жидкость:
/// сначала край тянется к цели, потом второй край подтягивается следом.
/// Фигура — объединение (Union) простых частей: скруглённые прямоугольники островов, прямоугольники перемычек и
/// четыре вогнутых изгиба у каждой перемычки. Линия обводит только внешний контур объединения.
/// </summary>
sealed class MergedPanels
{
    const double Round = 12;        // скругление углов островов
    const double Fillet = 12;       // радиус изгиба у перемычки
    const double NeckHalf = 23;     // половина ширины верхних перемычек (полоса ↔ меню, полоса ↔ карточка)
    const double AnimMs = 560;

    readonly Grid host;
    readonly Path path;
    readonly FrameworkElement bar, side, content, rail;
    FrameworkElement? tab;

    Geometry? staticGeo;
    string sig = "";
    bool haveBridge;
    double bridgeL, bridgeR, bridgeFillet;
    double y0 = double.NaN, y1 = double.NaN;      // где перемычка сейчас
    double from0, from1, to0, to1;                // откуда и куда она едет
    bool wantAnimate;
    bool railLinked;                              // открыта вкладка «Аккаунт» — карточка аккаунта соединена с содержимым
    bool running;
    readonly Stopwatch sw = new();

    public MergedPanels(Grid host, Path path, FrameworkElement bar, FrameworkElement side, FrameworkElement content, FrameworkElement rail)
    {
        this.host = host; this.path = path;
        this.bar = bar; this.side = side; this.content = content; this.rail = rail;
    }

    /// <summary>Вкладка меню, напротив которой стоит перемычка. animate — плавно перетечь от прежней.</summary>
    public void SetTab(FrameworkElement? btn, bool animate)
    {
        tab = btn;
        wantAnimate = animate;
        sig = "";          // цели поменялись — пересчитать
        Invalidate();
    }

    /// <summary>Карточка аккаунта справа (если она видна) соединяется с содержимым перемычкой — это её «вкладка».</summary>
    public void SetRailLinked(bool on)
    {
        if (railLinked == on) return;
        railLinked = on;
        sig = "";
        Invalidate();
    }

    /// <summary>Вызывается после каждой раскладки окна; пересчитывает фигуру, только если что-то сдвинулось.</summary>
    public void Invalidate()
    {
        if (!host.IsLoaded || host.ActualWidth < 10 || host.ActualHeight < 10) return;
        var scale = VisualTreeHelper.GetDpi(host).DpiScaleX;
        var b = Bounds(bar); var s = Bounds(side); var c = Bounds(content);
        if (b == null || s == null || c == null || s.Value.Width < 10 || c.Value.Width < 10) { path.Data = null; staticGeo = null; sig = ""; return; }
        Rect? r = rail.IsVisible ? Bounds(rail) : null;
        Rect? t = tab != null && tab.IsVisible ? Bounds(tab) : null;

        var key = string.Join("|", scale, b, s, c, r?.ToString() ?? "-", t?.ToString() ?? "-", railLinked && r.HasValue);
        if (key == sig) return;
        sig = key;

        var barR = Inset(b.Value, scale); var sideR = Inset(s.Value, scale); var contentR = Inset(c.Value, scale);
        Rect? railR = r.HasValue ? Inset(r.Value, scale) : null;

        Geometry g = Rounded(barR);
        g = U(g, Rounded(sideR));
        g = U(g, Rounded(contentR));
        g = Neck(g, barR, sideR, sideR.Left + 67);                    // полоса ↔ меню
        if (railR != null)
        {
            g = U(g, Rounded(railR.Value));
            g = Neck(g, barR, railR.Value, railR.Value.Left + railR.Value.Width / 2);   // полоса ↔ карточка аккаунта
            if (railLinked)
            {
                // содержимое ↔ карточка аккаунта: перемычка по прямому краю карточки (она одна, ездить ей некуда)
                double rg = railR.Value.Left - contentR.Right;
                double rr = Math.Min(Fillet, rg / 2);
                double ra = railR.Value.Top + Round + rr, rb = railR.Value.Bottom - Round - rr;
                if (rg >= 4 && rg <= 60 && rb - ra >= 8) g = U(g, Bridge(contentR.Right, railR.Value.Left, ra, rb, rr));
            }
        }
        g.Freeze();
        staticGeo = g;

        // перемычка между меню и содержимым
        double gap = contentR.Left - sideR.Right;
        haveBridge = t != null && gap >= 4 && gap <= 60;
        if (haveBridge)
        {
            bridgeL = sideR.Right; bridgeR = contentR.Left; bridgeFillet = Math.Min(Fillet, gap / 2);
            double lo = sideR.Top + Round + bridgeFillet, hi = sideR.Bottom - Round - bridgeFillet;
            double t0 = Math.Max(lo, t.Value.Top), t1 = Math.Min(hi, t.Value.Bottom);
            if (t1 - t0 < 8) haveBridge = false;
            else
            {
                if (double.IsNaN(y0) || (!wantAnimate && !running)) { Stop(); y0 = t0; y1 = t1; }
                else if (wantAnimate || running) StartAnim(t0, t1);
            }
        }
        wantAnimate = false;
        Apply();
    }

    // ---------- анимация «жидкости» ----------
    void StartAnim(double t0, double t1)
    {
        if (Math.Abs(t0 - y0) < 0.5 && Math.Abs(t1 - y1) < 0.5 && !running) { y0 = t0; y1 = t1; return; }
        from0 = y0; from1 = y1; to0 = t0; to1 = t1;
        sw.Restart();
        if (!running) { running = true; CompositionTarget.Rendering += Tick; }
    }

    void Stop()
    {
        if (!running) return;
        running = false;
        CompositionTarget.Rendering -= Tick;
    }

    void Tick(object? sender, EventArgs e)
    {
        double t = sw.Elapsed.TotalMilliseconds / AnimMs;
        if (t >= 1) { y0 = to0; y1 = to1; Stop(); }
        else
        {
            bool down = (to0 + to1) >= (from0 + from1);
            // ведущий край быстро едет к цели, ведомый трогается позже и подтягивается: перемычка на ходу растягивается
            double lead = EaseOut(Clamp01(t / 0.60));
            double trail = EaseInOut(Clamp01((t - 0.18) / 0.82));
            y0 = from0 + (to0 - from0) * (down ? trail : lead);
            y1 = from1 + (to1 - from1) * (down ? lead : trail);
        }
        Apply();
    }

    static double Clamp01(double v) => v < 0 ? 0 : v > 1 ? 1 : v;
    static double EaseOut(double p) => 1 - Math.Pow(1 - p, 3);
    static double EaseInOut(double p) => p < 0.5 ? 4 * p * p * p : 1 - Math.Pow(-2 * p + 2, 3) / 2;

    void Apply()
    {
        if (staticGeo == null) return;
        Geometry g = staticGeo;
        if (haveBridge && !double.IsNaN(y0) && y1 > y0)
        {
            var bridge = Bridge(bridgeL, bridgeR, y0, y1, bridgeFillet);
            g = U(g, bridge);
        }
        if (g.CanFreeze) g.Freeze();
        path.Data = g;
    }

    // ---------- геометрия ----------
    Rect? Bounds(FrameworkElement e)
    {
        try
        {
            if (e.ActualWidth <= 0 || e.ActualHeight <= 0) return null;
            return e.TransformToAncestor(host).TransformBounds(new Rect(0, 0, e.ActualWidth, e.ActualHeight));
        }
        catch { return null; }
    }

    // Контур должен лежать ровно на пикселе: линию толщиной 1 DIP рисуем по середине внешнего пикселя
    static Rect Inset(Rect r, double scale)
    {
        double h = 0.5;
        double l = Math.Round(r.Left * scale) / scale + h, t = Math.Round(r.Top * scale) / scale + h;
        double rr = Math.Round(r.Right * scale) / scale - h, bb = Math.Round(r.Bottom * scale) / scale - h;
        return new Rect(l, t, Math.Max(0, rr - l), Math.Max(0, bb - t));
    }

    static Geometry Rounded(Rect r) => new RectangleGeometry(r, Round, Round);
    static Geometry U(Geometry a, Geometry b) => Geometry.Combine(a, b, GeometryCombineMode.Union, null);

    // Вертикальная перемычка между нижним краем верхнего острова и верхним краем нижнего, по центру cx
    static Geometry Neck(Geometry g, Rect upper, Rect lower, double cx)
    {
        double yA = upper.Bottom, yB = lower.Top, d = yB - yA;
        if (d < 2 || d > 40) return g;              // остров, не лежащий рядом (например, видна полоса «вышло обновление»)
        double r = Math.Min(Fillet, d / 2);
        double xl = cx - NeckHalf, xr = cx + NeckHalf;
        g = U(g, new RectangleGeometry(new Rect(xl, yA - 1, xr - xl, d + 2)));
        g = U(g, FilletGeo(new Point(xl, yA), new Vector(-1, 0), new Vector(0, 1), r));
        g = U(g, FilletGeo(new Point(xr, yA), new Vector(1, 0), new Vector(0, 1), r));
        g = U(g, FilletGeo(new Point(xl, yB), new Vector(-1, 0), new Vector(0, -1), r));
        g = U(g, FilletGeo(new Point(xr, yB), new Vector(1, 0), new Vector(0, -1), r));
        return g;
    }

    // Горизонтальная перемычка между меню (справа от него xL) и содержимым (слева от него xR), от y0 до y1
    static Geometry Bridge(double xL, double xR, double y0, double y1, double r)
    {
        Geometry g = new RectangleGeometry(new Rect(xL - 1, y0, xR - xL + 2, y1 - y0));
        g = U(g, FilletGeo(new Point(xL, y0), new Vector(0, -1), new Vector(1, 0), r));
        g = U(g, FilletGeo(new Point(xR, y0), new Vector(0, -1), new Vector(-1, 0), r));
        g = U(g, FilletGeo(new Point(xL, y1), new Vector(0, 1), new Vector(1, 0), r));
        g = U(g, FilletGeo(new Point(xR, y1), new Vector(0, 1), new Vector(-1, 0), r));
        return g;
    }

    // Вогнутый изгиб в углу c, где край острова (идёт от угла по e1) встречается с краем перемычки (идёт от угла по e2):
    // квадрат r×r у угла без круга радиуса r с центром c + r·e1 + r·e2. Края заходят на 1 px в соседние части, чтобы не было шва.
    static Geometry FilletGeo(Point c, Vector e1, Vector e2, double r)
    {
        var a0 = c + e1 * r - e2;
        var a1 = c + e1 * r;
        var a2 = c + e2 * r;
        var a3 = c + e2 * r - e1;
        var a4 = c - e1 - e2;
        double cross = e1.X * e2.Y - e1.Y * e2.X;
        var dir = cross > 0 ? SweepDirection.Counterclockwise : SweepDirection.Clockwise;
        var fig = new PathFigure { StartPoint = a0, IsClosed = true, IsFilled = true };
        fig.Segments.Add(new LineSegment(a1, true));
        fig.Segments.Add(new ArcSegment(a2, new Size(r, r), 0, false, dir, true));
        fig.Segments.Add(new LineSegment(a3, true));
        fig.Segments.Add(new LineSegment(a4, true));
        var pg = new PathGeometry();
        pg.Figures.Add(fig);
        return pg;
    }
}
