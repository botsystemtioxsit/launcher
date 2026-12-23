using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Shell;
using System.Windows.Threading;
using GhostShellUi;

namespace BattleLauncher;

// Окно загрузок — отдельное окно, как в Steam. Сверху то, что скачивается прямо сейчас: значок, график скорости, «осталось» и скорость.
// Ниже — очередь: у каждой операции значок и кнопка «Поднять» (поставить следующей). Ещё ниже — что закончилось и чем.
sealed class DownloadsWindow : Window
{
    const int MaxSamples = 60;

    readonly OpQueue ops;
    readonly Func<OpView, string> iconOf;
    readonly StackPanel body = new();
    readonly List<double> samples = new();
    readonly DispatcherTimer redrawTimer = new() { Interval = TimeSpan.FromMilliseconds(200) };
    readonly DispatcherTimer sampleTimer = new() { Interval = TimeSpan.FromSeconds(1) };
    Canvas? graph;
    GhostShellUi.RingProgress? ring;
    TextBlock? leftText, speedText;
    bool dirty = true;
    int runningSeq = -1;
    long lastDone;
    DateTime lastAt = DateTime.UtcNow;
    double speed;
    bool demo;

    public DownloadsWindow(OpQueue ops, Func<OpView, string> iconOf)
    {
        this.ops = ops; this.iconOf = iconOf;
        Title = "Загрузки — Ghost Shell Launcher";
        Width = 760; Height = 640; MinWidth = 560; MinHeight = 420;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        FontFamily = new FontFamily("Segoe UI Variable Text, Segoe UI");
        FontSize = 14;
        SetResourceReference(BackgroundProperty, "Bg");
        SetResourceReference(ForegroundProperty, "Text");
        WindowChrome.SetWindowChrome(this, new WindowChrome { CaptionHeight = 44, ResizeBorderThickness = new Thickness(6), GlassFrameThickness = new Thickness(0), CornerRadius = new CornerRadius(8), UseAeroCaptionButtons = false });
        GhostShellUi.WindowFx.Attach(this);

        var root = new Border { CornerRadius = new CornerRadius(8), BorderThickness = new Thickness(1), ClipToBounds = true };
        root.SetResourceReference(Border.BackgroundProperty, "Bg");
        root.SetResourceReference(Border.BorderBrushProperty, "Line");
        var grid = new Grid();
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(44) });
        grid.RowDefinitions.Add(new RowDefinition());
        grid.Children.Add(TopBar());
        var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Content = body, Padding = new Thickness(18, 14, 18, 18) };
        Grid.SetRow(scroll, 1);
        grid.Children.Add(scroll);
        root.Child = grid;
        Content = root;

        StateChanged += (_, _) => root.Margin = WindowState == WindowState.Maximized ? new Thickness(7) : new Thickness(0);
        ops.Changed += OnChanged;
        redrawTimer.Tick += (_, _) => { if (dirty) { dirty = false; Build(); } };
        sampleTimer.Tick += (_, _) => Sample();
        Loaded += (_, _) => { redrawTimer.Start(); sampleTimer.Start(); Build(); };
        Closed += (_, _) => { ops.Changed -= OnChanged; redrawTimer.Stop(); sampleTimer.Stop(); };
    }

    void OnChanged() { dirty = true; }

    // Верхняя полоса: круглый значок и название слева, свернуть / развернуть / закрыть справа (как в главном окне)
    UIElement TopBar()
    {
        var bar = new Grid { Background = new SolidColorBrush(Color.FromRgb(0x0D, 0x05, 0x16)) };
        var left = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(12, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
        var circle = new Border { Width = 26, Height = 26, CornerRadius = new CornerRadius(13), Margin = new Thickness(0, 0, 10, 0), Child = Icons.Make("update", 15, null, false, false) };
        circle.SetResourceReference(Border.BackgroundProperty, "Panel2");
        left.Children.Add(circle);
        left.Children.Add(new TextBlock { Text = "Загрузки", FontSize = 12, VerticalAlignment = VerticalAlignment.Center });
        bar.Children.Add(left);
        var caps = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 0, 6, 0) };
        WindowChrome.SetIsHitTestVisibleInChrome(caps, true);
        Button Cap(string glyph, string tip, Action act, bool close = false)
        {
            var b = new Button { Content = glyph, ToolTip = tip };
            b.SetResourceReference(StyleProperty, "CapBtn");
            if (close) b.Tag = "close";
            b.Click += (_, _) => act();
            return b;
        }
        caps.Children.Add(Cap("", "Свернуть", () => WindowState = WindowState.Minimized));
        caps.Children.Add(Cap("", "Развернуть", () => WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized));
        caps.Children.Add(Cap("", "Закрыть", Close, true));
        bar.Children.Add(caps);
        return bar;
    }

    // Раз в секунду: сколько байт пришло с прошлого замера — это скорость. График хранит последние 60 секунд.
    void Sample()
    {
        if (demo) return;
        var snap = ops.Snapshot();
        var run = snap.FirstOrDefault(v => v.State == OpState.Running);
        var now = DateTime.UtcNow;
        var dt = Math.Max(0.2, (now - lastAt).TotalSeconds);
        lastAt = now;
        if (run == null) { runningSeq = -1; speed = 0; lastDone = DownloadMeter.Done; }
        else
        {
            if (run.Seq != runningSeq) { runningSeq = run.Seq; samples.Clear(); lastDone = DownloadMeter.Done; }
            var d = DownloadMeter.Done;
            var downloading = run.Percent != null;
            speed = downloading ? Math.Max(0, (d - lastDone) / dt) : 0;
            lastDone = d;
            samples.Add(speed);
            while (samples.Count > MaxSamples) samples.RemoveAt(0);
        }
        UpdateTexts(run);
        DrawGraph();
    }

    void UpdateTexts(OpView? run)
    {
        ring?.Set(run?.Percent);
        if (speedText == null || leftText == null) return;
        if (run?.Percent != null)
        {
            var total = DownloadMeter.Total; var done = DownloadMeter.Done;
            leftText.Text = "Осталось: " + (total > 0 ? DownloadMeter.Left(total - done, speed) : "—");
            speedText.Text = "Скорость: " + DownloadMeter.Speed(speed);
        }
        else
        {
            leftText.Text = "Осталось: —";
            speedText.Text = "Скорость: —";
        }
    }

    // Перестраивает всё окно (очередь поменялась)
    void Build()
    {
        body.Children.Clear();
        graph = null; leftText = null; speedText = null; ring = null;
        var snap = ops.Snapshot();
        var run = snap.FirstOrDefault(v => v.State == OpState.Running);
        var queued = snap.Where(v => v.State == OpState.Queued).ToList();
        var finished = snap.Where(v => v.State is OpState.Done or OpState.Failed or OpState.Cancelled).Reverse().Take(8).ToList();

        if (run != null) body.Children.Add(Current(run));
        else if (queued.Count == 0)
        {
            var empty = new TextBlock { Text = "Сейчас ничего не скачивается и не обновляется.", HorizontalAlignment = HorizontalAlignment.Center, Margin = new Thickness(0, 60, 0, 0) };
            empty.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
            body.Children.Add(empty);
        }

        if (queued.Count > 0)
        {
            body.Children.Add(Section("В очереди · " + queued.Count));
            for (var i = 0; i < queued.Count; i++) body.Children.Add(QueueCard(queued[i], i == 0));
        }
        if (finished.Count > 0)
        {
            body.Children.Add(Section("Готово"));
            foreach (var v in finished) body.Children.Add(FinishedRow(v));
            var clear = new Button { Content = "Очистить список", HorizontalAlignment = HorizontalAlignment.Left, Margin = new Thickness(0, 6, 0, 0) };
            clear.SetResourceReference(StyleProperty, "Ghost");
            clear.Click += (_, _) => ops.ClearFinished();
            body.Children.Add(clear);
        }
        UpdateTexts(run);
        DrawGraph();
    }

    TextBlock Section(string text)
    {
        var t = new TextBlock { Text = text, FontWeight = FontWeights.SemiBold, FontSize = 12, Margin = new Thickness(2, 18, 0, 8) };
        t.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
        return t;
    }

    // Белая «таблетка»: либо надпись (click == null), либо кнопка
    Border Pill(string text, Action? click, bool enabled = true)
    {
        var b = new Border
        {
            CornerRadius = new CornerRadius(12), Padding = new Thickness(12, 4, 12, 4), Margin = new Thickness(0, 2, 0, 2),
            Background = new SolidColorBrush(enabled ? Color.FromRgb(0xF5, 0xC5, 0x42) : Color.FromRgb(0x5A, 0x4A, 0x7A)),
            Child = new TextBlock { Text = text, FontSize = 12, FontWeight = FontWeights.SemiBold, Foreground = new SolidColorBrush(Color.FromRgb(0x12, 0x07, 0x1F)), TextAlignment = TextAlignment.Center },
        };
        if (click != null && enabled)
        {
            b.Cursor = Cursors.Hand;
            b.MouseLeftButtonUp += (_, _) => click();
        }
        return b;
    }

    Border LogoSquare(OpView v, double size)
    {
        var sq = new Border { Width = size, Height = size, CornerRadius = new CornerRadius(8), Child = Icons.Make(iconOf(v), Icons.IsPicture(iconOf(v)) ? size * 0.8 : size * 0.42, null, false, false), VerticalAlignment = VerticalAlignment.Center };
        sq.SetResourceReference(Border.BackgroundProperty, "Panel2");
        return sq;
    }

    // Верхняя карточка: то, что идёт сейчас
    UIElement Current(OpView v)
    {
        var card = new Border { CornerRadius = new CornerRadius(8), BorderThickness = new Thickness(1), Padding = new Thickness(14) };
        card.SetResourceReference(Border.BackgroundProperty, "Panel");
        card.SetResourceReference(Border.BorderBrushProperty, "Line");
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        g.ColumnDefinitions.Add(new ColumnDefinition());
        ring = new RingProgress(112) { VerticalAlignment = VerticalAlignment.Center };
        ring.Set(v.Percent);
        g.Children.Add(ring);

        var dark = new Border { CornerRadius = new CornerRadius(8), Margin = new Thickness(14, 0, 0, 0), Padding = new Thickness(12, 8, 12, 8), Background = new SolidColorBrush(Color.FromRgb(0x26, 0x16, 0x40)) };
        Grid.SetColumn(dark, 1);
        var inner = new Grid();
        inner.ColumnDefinitions.Add(new ColumnDefinition());
        inner.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var left = new Grid();
        left.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        left.RowDefinitions.Add(new RowDefinition { Height = new GridLength(80) });
        var title = new TextBlock { Text = v.Title + " · " + v.Phase, FontSize = 12, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis, Margin = new Thickness(0, 0, 8, 4) };
        title.SetResourceReference(TextBlock.ForegroundProperty, "Text");
        left.Children.Add(title);
        graph = new Canvas { ClipToBounds = true, Margin = new Thickness(0, 0, 8, 0) };
        graph.SizeChanged += (_, _) => DrawGraph();
        Grid.SetRow(graph, 1);
        left.Children.Add(graph);
        inner.Children.Add(left);

        var pills = new StackPanel { VerticalAlignment = VerticalAlignment.Center, MinWidth = 170 };
        Grid.SetColumn(pills, 1);
        var lp = Pill("Осталось: —", null);
        var sp = Pill("Скорость: —", null);
        leftText = (TextBlock)lp.Child; speedText = (TextBlock)sp.Child;
        pills.Children.Add(lp); pills.Children.Add(sp);
        inner.Children.Add(pills);
        dark.Child = inner;
        g.Children.Add(dark);
        card.Child = g;
        return card;
    }

    void DrawGraph()
    {
        if (graph == null) return;
        graph.Children.Clear();
        double w = graph.ActualWidth, h = graph.ActualHeight;
        if (w < 20 || h < 20) return;
        for (var i = 1; i < 4; i++)
            graph.Children.Add(new Line { X1 = 0, X2 = w, Y1 = h * i / 4, Y2 = h * i / 4, Stroke = new SolidColorBrush(Color.FromRgb(0x3B, 0x2A, 0x5C)), StrokeThickness = 1 });
        if (samples.Count < 2) return;
        var max = Math.Max(samples.Max(), 1_000_000.0);                   // шкала не меньше 1 МБ/с, чтобы тонкая струйка не растягивалась на всё окно
        var step = w / (MaxSamples - 1);
        var line = new PointCollection();
        for (var i = 0; i < samples.Count; i++)
            line.Add(new Point(w - (samples.Count - 1 - i) * step, h - 4 - (h - 8) * samples[i] / max));
        var accent = (Application.Current.FindResource("Accent") as SolidColorBrush)?.Color ?? Color.FromRgb(0xF5, 0xC5, 0x42);
        var fill = new PointCollection(line) { new Point(line[line.Count - 1].X, h), new Point(line[0].X, h) };
        graph.Children.Add(new Polygon { Points = fill, Fill = new SolidColorBrush(Color.FromArgb(0x40, accent.R, accent.G, accent.B)) });
        graph.Children.Add(new Polyline { Points = line, Stroke = new SolidColorBrush(accent), StrokeThickness = 2, StrokeLineJoin = PenLineJoin.Round });
        var peak = new TextBlock { Text = DownloadMeter.Speed(max), FontSize = 10, Foreground = new SolidColorBrush(Color.FromRgb(0xB8, 0xA8, 0xD8)) };
        Canvas.SetLeft(peak, 2); Canvas.SetTop(peak, 0);
        graph.Children.Add(peak);
    }

    // Карточка в очереди: значок, название, что будет, кнопки «Поднять» и «Убрать»
    UIElement QueueCard(OpView v, bool first)
    {
        var card = new Border { CornerRadius = new CornerRadius(8), BorderThickness = new Thickness(1), Padding = new Thickness(12), Margin = new Thickness(0, 0, 0, 10) };
        card.SetResourceReference(Border.BackgroundProperty, "Panel");
        card.SetResourceReference(Border.BorderBrushProperty, "Line");
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        g.ColumnDefinitions.Add(new ColumnDefinition());
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        g.Children.Add(LogoSquare(v, 64));
        var texts = new StackPanel { Margin = new Thickness(14, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center };
        Grid.SetColumn(texts, 1);
        texts.Children.Add(new TextBlock { Text = v.Title, FontWeight = FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
        var sub = new TextBlock { Text = v.Kind + " · " + (first ? "следующая" : "ждёт"), FontSize = 12, Margin = new Thickness(0, 2, 0, 0) };
        sub.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
        texts.Children.Add(sub);
        g.Children.Add(texts);
        var btns = new StackPanel { VerticalAlignment = VerticalAlignment.Center, MinWidth = 120 };
        Grid.SetColumn(btns, 2);
        var seq = v.Seq;
        btns.Children.Add(Pill("▲ Поднять", () => ops.MoveToFront(seq), !first));
        btns.Children.Add(Pill("Убрать", () => ops.Cancel(seq)));
        g.Children.Add(btns);
        card.Child = g;
        return card;
    }

    UIElement FinishedRow(OpView v)
    {
        var ok = v.State == OpState.Done;
        var row = new Grid { Margin = new Thickness(2, 0, 0, 6) };
        row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(150) });
        row.ColumnDefinitions.Add(new ColumnDefinition());
        var name = new TextBlock { Text = v.Title, TextTrimming = TextTrimming.CharacterEllipsis };
        row.Children.Add(name);
        var what = new TextBlock { Text = (ok ? v.Phase : (v.State == OpState.Cancelled ? "Отменено" : "Не вышло: " + (v.Error ?? v.Phase))), FontSize = 12, TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center };
        what.SetResourceReference(TextBlock.ForegroundProperty, ok ? "Green" : (v.State == OpState.Cancelled ? "Muted" : "Red"));
        Grid.SetColumn(what, 1);
        row.Children.Add(what);
        return row;
    }

    // Для снимка окна в самопроверке: рисует демо-данные
    internal void FeedDemo(IEnumerable<double> demoSamples, double demoSpeed)
    {
        demo = true; samples.Clear(); samples.AddRange(demoSamples); speed = demoSpeed;
    }
}
