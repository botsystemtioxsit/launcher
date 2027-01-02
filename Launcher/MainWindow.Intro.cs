using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Animation;

namespace BattleLauncher;

// Запуск окна: сначала узкое — только верхняя полоса с кнопками и меню, потом оно раскрывается вправо:
// появляется содержимое, а когда окно дорастает до ширины, где есть карточка аккаунта, из правого края выезжает и она.
public partial class MainWindow
{
    const double IntroStartWidth = 230;        // узкое окно: полоса и меню
    bool introPlanned, introRunning, railRevealed;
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
    }

    void PlayIntro()
    {
        if (!introPlanned) return;
        introPlanned = false;
        if (WindowState != WindowState.Normal) { FinishIntro(); return; }
        introRunning = true;
        railRevealed = false;
        var ease = new CubicEase { EasingMode = EasingMode.EaseInOut };
        var grow = new DoubleAnimation(IntroStartWidth, introFinalWidth, TimeSpan.FromMilliseconds(950))
        {
            BeginTime = TimeSpan.FromMilliseconds(420),      // сначала узкое окно постоит — чтобы было видно, с чего оно раскрывается
            EasingFunction = ease,
            FillBehavior = FillBehavior.HoldEnd
        };
        grow.Completed += (_, _) => FinishIntro();
        BeginAnimation(WidthProperty, grow);
        var fade = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(500)) { BeginTime = TimeSpan.FromMilliseconds(720) };
        ContentIsland.BeginAnimation(OpacityProperty, fade);
        var title = new DoubleAnimation(0, 1, TimeSpan.FromMilliseconds(400)) { BeginTime = TimeSpan.FromMilliseconds(1100) };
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
        introRunning = false;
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
