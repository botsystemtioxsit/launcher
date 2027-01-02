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
/// Когда открывают «Аккаунт» (карточка справа) или уходят из него обратно к вкладке меню, перемычка «перелетает»:
/// прежняя вытягивается в жидкую перемычку во всю ширину прохода (того же вещества, что и остальные перемычки), она
/// течёт вверх по проходу между меню и содержимым, направо по проходу под верхней полосой и вниз по проходу между
/// содержимым и карточкой, склеивая острова на пути, а там вырастает новая перемычка.
/// Под карточкой аккаунта стоит ещё один остров (блок действий), он соединён с карточкой такой же шейкой, как верхняя полоса.
/// </summary>
sealed class MergedPanels
{
    const double Round = 12;        // скругление углов островов
    const double Fillet = 12;       // радиус изгиба у перемычки
    const double NeckHalf = 23;     // половина ширины верхних перемычек (полоса ↔ меню, полоса ↔ карточка)
    const double AnimMs = 560;
    const double FlightMs = 1100;   // перелёт между меню и карточкой аккаунта

    readonly Grid host;
    readonly Path path;
    readonly FrameworkElement bar, side, content, rail;
    readonly FrameworkElement? actions;      // остров под карточкой аккаунта
    FrameworkElement? tab;

    Geometry? staticGeo;
    string sig = "";
    bool haveBridge;
    double bridgeL, bridgeR, bridgeFillet;
    double y0 = double.NaN, y1 = double.NaN;      // где перемычка сейчас
    double from0, from1, to0, to1;                // откуда и куда она едет
    bool wantAnimate;
    bool railLinked;                              // открыта вкладка справа («Аккаунт» или «Настройки») — она соединена с содержимым
    bool railToActions;                           // перемычка справа стоит у «Настроек» (блок действий), а не у карточки аккаунта
    bool running;

    // проходы между островами, по которым может течь «трубка», и перемычка у карточки аккаунта
    enum Fl { None, ToRail, FromRail }
    Fl flightWanted;
    bool leftOk, topOk, railOk;
    double leftXL, leftXR, leftRad, leftLo, leftHi;   // проход между меню и содержимым
    double topY, tubeThick;                           // середина прохода под верхней полосой и толщина трубки
    double railXL, railXR, railRad, railA, railB;     // проход между содержимым и карточкой аккаунта
    Geometry? railBridgeGeo;
    // перелёт
    bool flying, flyToRail;
    double flA, flB;                                  // перемычка у меню, которая участвует в перелёте
    Point[] fp = Array.Empty<Point>();                // путь трубки
    double[] fc = Array.Empty<double>();              // накопленная длина до каждой точки пути
    double fS, flightT;
    readonly Stopwatch sw = new();

    public MergedPanels(Grid host, Path path, FrameworkElement bar, FrameworkElement side, FrameworkElement content, FrameworkElement rail, FrameworkElement? actions = null)
    {
        this.actions = actions;
        this.host = host; this.path = path;
        this.bar = bar; this.side = side; this.content = content; this.rail = rail;
    }

    /// <summary>
    /// Что показать: вкладка меню, напротив которой стоит перемычка, и открыта ли «Аккаунт» (карточка справа).
    /// animate — плавно перетечь: между вкладками меню — как жидкость, между меню и карточкой — «перелётом».
    /// </summary>
    public void SetState(FrameworkElement? btn, bool railOn, bool animate, bool toActions = false)
    {
        bool was = railLinked;
        railToActions = toActions;
        EndFlight();
        tab = btn;
        railLinked = railOn;
        wantAnimate = animate;
        flightWanted = animate && railOn != was ? (railOn ? Fl.ToRail : Fl.FromRail) : Fl.None;
        sig = "";          // цели поменялись — пересчитать
        Invalidate();
    }

    /// <summary>Вызывается после каждой раскладки окна; пересчитывает фигуру, только если что-то сдвинулось.</summary>
    public void Invalidate()
    {
        if (!host.IsLoaded || host.ActualWidth < 10 || host.ActualHeight < 10) return;
        var scale = VisualTreeHelper.GetDpi(host).DpiScaleX;
        var b = Bounds(bar); var s = Bounds(side); var c = Bounds(content);
        if (b == null || s == null || s.Value.Width < 10) { path.Data = null; staticGeo = null; sig = ""; return; }
        bool haveContent = c != null && c.Value.Width >= 10;       // при запуске окно узкое: видны только полоса и меню
        Rect? r = haveContent && rail.IsVisible ? Bounds(rail) : null;
        Rect? actB = r.HasValue && actions != null && actions.IsVisible ? Bounds(actions) : null;
        Rect? t = haveContent && tab != null && tab.IsVisible ? Bounds(tab) : null;

        var key = string.Join("|", scale, b, s, haveContent ? c!.Value.ToString() : "-", r?.ToString() ?? "-", actB?.ToString() ?? "-", t?.ToString() ?? "-", railLinked && r.HasValue, railToActions);
        if (key == sig) return;
        sig = key;
        EndFlight();       // окно перестроилось посреди перелёта — дальше без него

        if (!haveContent)
        {
            Geometry g0 = U(Rounded(Inset(b.Value, scale)), Rounded(Inset(s.Value, scale)));
            g0 = Neck(g0, Inset(b.Value, scale), Inset(s.Value, scale), Inset(s.Value, scale).Left + 67);
            g0.Freeze();
            staticGeo = g0;
            leftOk = topOk = railOk = haveBridge = false;
            railBridgeGeo = null;
            wantAnimate = false; flightWanted = Fl.None;
            Apply();
            return;
        }

        var barR = Inset(b.Value, scale); var sideR = Inset(s.Value, scale); var contentR = Inset(c!.Value, scale);
        Rect? railR = r.HasValue ? Inset(r.Value, scale) : null;
        Rect? actionsR = actB.HasValue ? Inset(actB.Value, scale) : null;

        Geometry g = Rounded(barR);
        g = U(g, Rounded(sideR));
        g = U(g, Rounded(contentR));
        g = Neck(g, barR, sideR, sideR.Left + 67);                    // полоса ↔ меню
        if (railR != null)
        {
            g = U(g, Rounded(railR.Value));
            g = Neck(g, barR, railR.Value, railR.Value.Left + railR.Value.Width / 2);   // полоса ↔ карточка аккаунта
            if (actionsR != null)
            {
                g = U(g, Rounded(actionsR.Value));
                g = Neck(g, railR.Value, actionsR.Value, railR.Value.Left + railR.Value.Width / 2);   // карточка ↔ блок действий
            }
        }
        g.Freeze();
        staticGeo = g;

        // проходы, по которым может течь «трубка»: левый (меню | содержимое), верхний (под полосой), правый (содержимое | карточка)
        double gap = contentR.Left - sideR.Right;
        leftOk = gap >= 4 && gap <= 60;
        if (leftOk)
        {
            leftXL = sideR.Right; leftXR = contentR.Left; leftRad = Math.Min(Fillet, gap / 2);
            leftLo = sideR.Top + Round + leftRad; leftHi = sideR.Bottom - Round - leftRad;
        }
        double gapTop = Math.Min(sideR.Top, contentR.Top) - barR.Bottom;
        topOk = gapTop >= 4 && gapTop <= 60;
        topY = barR.Bottom + gapTop / 2;
        railOk = false; railBridgeGeo = null;
        double maxGap = Math.Max(gap, gapTop);
        if (railR != null)
        {
            double rg = railR.Value.Left - contentR.Right;
            double rr = Math.Min(Fillet, rg / 2);
            // справа перемычка стоит у карточки аккаунта, а для «Настроек» — у их кнопки в блоке действий (тот же проход)
            bool toAct = railToActions && actionsR != null && t != null;
            Rect tgt = toAct ? actionsR!.Value : railR.Value;
            double ra = tgt.Top + Round + rr, rb = tgt.Bottom - Round - rr;
            if (toAct) { ra = Math.Max(ra, t!.Value.Top); rb = Math.Min(rb, t.Value.Bottom); }
            maxGap = Math.Max(maxGap, rg);
            if (rg >= 4 && rg <= 60 && rb - ra >= 8)
            {
                railOk = true; railXL = contentR.Right; railXR = railR.Value.Left; railRad = rr; railA = ra; railB = rb;
                railBridgeGeo = Bridge(railXL, railXR, ra, rb, rr);     // по прямому краю карточки (она одна, ездить ей некуда)
                railBridgeGeo.Freeze();
            }
        }
        tubeThick = Math.Max(8, Math.Min(42, maxGap + 2));     // во всю ширину самого широкого прохода: края уходят под острова той же заливки, швов нет

        // перемычка между меню и содержимым (у выбранной вкладки)
        haveBridge = t != null && leftOk && !(railLinked && r.HasValue && railToActions);      // «Настройки» справа: перемычки у меню нет
        double tA = double.NaN, tB = double.NaN;
        if (haveBridge)
        {
            bridgeL = leftXL; bridgeR = leftXR; bridgeFillet = leftRad;
            tA = Math.Max(leftLo, t.Value.Top); tB = Math.Min(leftHi, t.Value.Bottom);
            if (tB - tA < 8) haveBridge = false;
        }

        // перелёт между меню и карточкой аккаунта
        bool flightStarted = false;
        var want = flightWanted; flightWanted = Fl.None;
        if (want == Fl.ToRail && railLinked && leftOk && topOk && railOk && !double.IsNaN(y0) && y1 > y0)
        {
            double fa = Math.Max(leftLo, y0), fb = Math.Min(leftHi, y1);
            if (fb - fa >= 8) { BeginFlight(true, fa, fb); flightStarted = true; }
        }
        else if (want == Fl.FromRail && !railLinked && leftOk && topOk && railOk && haveBridge)
        {
            y0 = tA; y1 = tB;
            BeginFlight(false, tA, tB); flightStarted = true;
        }

        if (haveBridge && !flightStarted)
        {
            if (double.IsNaN(y0) || (!wantAnimate && !running)) { Stop(); y0 = tA; y1 = tB; }
            else if (wantAnimate || running) StartAnim(tA, tB);
        }
        wantAnimate = false;
        Apply();
    }

    // ---------- перелёт: перемычка стекает в трубку, трубка бежит по проходам, на другом конце вырастает перемычка ----------
    void BeginFlight(bool toRail, double a, double b)
    {
        Stop();                                     // обычное перетекание между вкладками здесь не нужно
        double xl = (leftXL + leftXR) / 2, xr = (railXL + railXR) / 2;
        flA = a; flB = b; flyToRail = toRail;
        var pts = toRail
            ? new[] { new Point(xl, a + 4), new Point(xl, topY), new Point(xr, topY), new Point(xr, railA + 4) }
            : new[] { new Point(xr, railA + 4), new Point(xr, topY), new Point(xl, topY), new Point(xl, a + 4) };
        fp = pts;
        fc = new double[pts.Length];
        for (int i = 1; i < pts.Length; i++) fc[i] = fc[i - 1] + (pts[i] - pts[i - 1]).Length;
        fS = fc[pts.Length - 1];
        flightT = 0;
        flying = true;
        sw.Restart();
        running = true; CompositionTarget.Rendering += Tick;
    }

    void EndFlight()
    {
        if (!flying) return;
        flying = false;
        Stop();
    }

    Point At(double s)
    {
        if (s <= 0) return fp[0];
        for (int i = 1; i < fp.Length; i++)
            if (s <= fc[i])
            {
                double k = fc[i] > fc[i - 1] ? (s - fc[i - 1]) / (fc[i] - fc[i - 1]) : 0;
                return fp[i - 1] + (fp[i] - fp[i - 1]) * k;
            }
        return fp[fp.Length - 1];
    }

    // Жидкая перемычка от sT до sH вдоль пути: во всю ширину прохода, с круглыми концами и углами (склеивает острова по пути)
    Geometry? Tube(double sT, double sH)
    {
        if (sH - sT < 0.5) return null;
        var pts = new System.Collections.Generic.List<Point>();
        for (int i = 1; i < fp.Length - 1; i++)
            if (fc[i] > sT + 0.01 && fc[i] < sH - 0.01) pts.Add(fp[i]);
        pts.Add(At(sH));
        var fig = new PathFigure { StartPoint = At(sT), IsClosed = false, IsFilled = false };
        fig.Segments.Add(new PolyLineSegment(pts, true));
        var pg = new PathGeometry();
        pg.Figures.Add(fig);
        var pen = new Pen(Brushes.Black, tubeThick) { StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round, LineJoin = PenLineJoin.Round };
        return pg.GetWidenedPathGeometry(pen);
    }

    // Перемычка длиной len от верхнего края a (на короткой длине изгибы уменьшаются, и она исчезает без рывка)
    static Geometry? Piece(double xL, double xR, double a, double len, double r)
    {
        if (len < 1) return null;
        return Bridge(xL, xR, a, a + len, Math.Min(r, len / 2));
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
        if (flying)
        {
            double f = sw.Elapsed.TotalMilliseconds / FlightMs;
            if (f >= 1) { flying = false; Stop(); }
            else flightT = f;
            Apply();
            return;
        }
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
        Geometry? dyn = null;
        void Add(Geometry? x) { if (x != null) dyn = dyn == null ? x : U(dyn, x); }

        if (flying)
        {
            double t = flightT;
            double ps = EaseInOut(Clamp01(t / 0.40));              // прежняя перемычка стекает в трубку
            double ph = EaseInOut(Clamp01(t / 0.60));              // голова трубки бежит по проходам
            double pt = EaseInOut(Clamp01((t - 0.40) / 0.60));     // хвост подтягивается, когда источник опустел
            double pd = EaseInOut(Clamp01((t - 0.55) / 0.40));     // новая перемычка вырастает у цели
            double lenL = flB - flA, lenR = railB - railA;
            if (flyToRail)
            {
                Add(Piece(leftXL, leftXR, flA, lenL * (1 - ps), leftRad));
                Add(Piece(railXL, railXR, railA, lenR * pd, railRad));
            }
            else
            {
                Add(Piece(railXL, railXR, railA, lenR * (1 - ps), railRad));
                Add(Piece(leftXL, leftXR, flA, lenL * pd, leftRad));
            }
            Add(Tube(pt * fS, ph * fS));
        }
        else
        {
            if (haveBridge && !double.IsNaN(y0) && y1 > y0) Add(Bridge(bridgeL, bridgeR, y0, y1, bridgeFillet));
            if (railLinked && railBridgeGeo != null) Add(railBridgeGeo);
        }
        if (dyn != null) g = U(g, dyn);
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
