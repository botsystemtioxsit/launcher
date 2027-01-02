using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Animation;

namespace BattleLauncher;

// Запуск окна: сначала узкое — только верхняя полоса с кнопками и меню (шесть вкладок) и так и стоит, пока человек не выберет вкладку.
// Нажал вкладку — окно раскрывается вправо: появляется содержимое, а когда окно дорастает до ширины, где есть карточка аккаунта,
// из правого края выезжает и она.
public partial class MainWindow
{
    const double IntroStartWidth = 230;        // узкое окно: полоса и меню
    bool introPlanned, introWaiting, introRunning, railRevealed;
    bool IntroHold => introWaiting || introRunning;       // пока окно узкое или раскрывается, нижний блок и «Аккаунт» в меню не показываем
    double introFinalWidth;

    // Вызывается из конструктора ДО показа окна: ставим узкую ширину и середину экрана для будущей полной ширины
    void PrepareIntro()
    {
        if (App.ScreenshotDir != null || App.StartInTray) return;
        introPlanned = true;
        introFinalWidth = Width;
        var wa = SystemParameters.WorkArea;
        WindowStartupLocation = WindowStartupLocation.Manual;
        Left = wa.Left + Math.Max(0, (wa.Width - introFinalWidth) / 2);
        Top = wa.Top + Math.Max(0, (wa.Height - Height) / 2);
        MinWidth = 200;
        Width = IntroStartWidth;
        ContentIsland.Opacity = 0;
        BarTitle.Opacity = 0;
        StateChanged += (_, _) => { if (introWaiting && WindowState != WindowState.Normal) FinishIntro(); };
    }

    // Окно остаётся узким: показан только список вкладок. Раскрывается оно, когда человек выберет вкладку.
    void PlayIntro()
    {
        if (!introPlanned) return;
        introPlanned = false;
        if (WindowState != WindowState.Normal) { FinishIntro(); return; }
        introWaiting = true;
        UpdateRail();
        AddHandler(System.Windows.Controls.Primitives.ButtonBase.ClickEvent, new RoutedEventHandler(OnIntroClick));
    }

    // Нажатие на вкладку меню (кнопки окна и прочее раскрытие не запускают)
    void OnIntroClick(object sender, RoutedEventArgs e)
    {
        if (!introWaiting) return;
        if (e.OriginalSource is FrameworkElement b && (b == NavApps || b == NavStyle || b == NavNet || b == NavGames || b == NavExt || b == NavPhone))
            ExpandIntro();
    }

    void ExpandIntro()
    {
        introWaiting = false;
        if (WindowState != WindowState.Normal) { FinishIntro(); return; }
        introRunning = true;
        railRevealed = false;
        var ease = new CubicEase { EasingMode = EasingMode.EaseInOut };
        var grow = new DoubleAnimation(IntroStartWidth, introFinalWidth, TimeSpan.FromMilliseconds(900))
        {
            BeginTime = TimeSpan.FromMilliseconds(60),
            EasingFunction = ease,
            FillBehavior = FillBehavior.HoldEnd
        };
        grow.Completed += (_, _) => FinishIntro();
        BeginAnimation(WidthProperty, grow);
        var fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(450)) { BeginTime = TimeSpan.FromMilliseconds(260) };
        ContentIsland.BeginAnimation(OpacityProperty, fade);
        var title = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(400)) { BeginTime = TimeSpan.FromMilliseconds(700) };
        BarTitle.BeginAnimation(OpacityProperty, title);
    }

    void FinishIntro()
    {
        BeginAnimation(WidthProperty, null);
        ContentIsland.BeginAnimation(OpacityProperty, null);
        BarTitle.BeginAnimation(OpacityProperty, null);
        if (WindowState == WindowState.Normal) Width = introFinalWidth;
        ContentIsland.Opacity = 1; BarTitle.Opacity = 1;
        MinWidth = 760;
        introWaiting = false;
        introRunning = false;
        RemoveHandler(System.Windows.Controls.Primitives.ButtonBase.ClickEvent, new RoutedEventHandler(OnIntroClick));
        UpdateRail();
    }

    // Правая колонка (карточка аккаунта и блок действий) выезжает из правого края, пока окно ещё раскрывается
    void StartRailReveal()
    {
        if (!introRunning || railRevealed) return;
        railRevealed = true;
        var scale = new ScaleTransform(0.55, 1);
        RailColumn.RenderTransformOrigin = new Point(0, 0);
        RailColumn.RenderTransform = scale;
        var ease = new CubicEase { EasingMode = EasingMode.EaseOut };
        var d = new DoubleAnimation(0.55, 1, TimeSpan.FromMilliseconds(420)) { EasingFunction = ease };
        d.Completed += (_, _) =>
        {
            CompositionTarget.Rendering -= RailRevealTick;
            scale.BeginAnimation(ScaleTransform.ScaleXProperty, null);
            RailColumn.RenderTransform = null;
            panels.Invalidate();
        };
        scale.BeginAnimation(ScaleTransform.ScaleXProperty, d);
        RailColumn.BeginAnimation(OpacityProperty, new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(320)) { FillBehavior = FillBehavior.Stop });
        CompositionTarget.Rendering += RailRevealTick;
    }

    // Сдвиг через RenderTransform раскладку не меняет, поэтому общую фигуру островов пересчитываем сами на каждом кадре
    void RailRevealTick(object? s, EventArgs e) => panels.Invalidate();
}
