using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using GhostShellUi;

namespace BattleLauncher;

// Окно «приложение открывается»: кольцо с процентами (концепт владельца) + логотип и название запускаемого приложения.
// Проценты — по настоящим шагам: файл найден (5%) → процесс запущен (20%) → ждём, пока приложение покажет своё окно (20–95%,
// плавно: сколько оно грузится, заранее неизвестно) → окно появилось (100%). Внутрь приложения мы не заглядываем.
sealed class LaunchWindow : Window
{
    readonly RingProgress ring = new(104) { VerticalAlignment = VerticalAlignment.Center };
    readonly TextBlock stage;

    static Brush Res(string k) => (Brush)Application.Current.FindResource(k);

    public LaunchWindow(string name, string iconKey)
    {
        WindowStyle = WindowStyle.None; ResizeMode = ResizeMode.NoResize; ShowInTaskbar = false; Topmost = true;
        Width = 400; Height = 168; WindowStartupLocation = WindowStartupLocation.CenterScreen;
        Background = Res("BgSolid"); Title = "Ghost Shell · Запуск";

        var card = new Border { Margin = new Thickness(0), Padding = new Thickness(20), BorderThickness = new Thickness(1) };
        card.SetResourceReference(Border.BackgroundProperty, "Panel");
        card.SetResourceReference(Border.BorderBrushProperty, "Line");
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        g.ColumnDefinitions.Add(new ColumnDefinition());
        g.Children.Add(ring);

        var right = new StackPanel { Margin = new Thickness(20, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
        Grid.SetColumn(right, 1);
        var head = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 8) };
        var logo = Icons.Make(iconKey, 36, null, false, false);
        logo.VerticalAlignment = VerticalAlignment.Center;
        head.Children.Add(logo);
        var title = new TextBlock { Text = name, FontSize = 17, FontWeight = FontWeights.SemiBold, Margin = new Thickness(10, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 200 };
        title.SetResourceReference(TextBlock.ForegroundProperty, "Text");
        head.Children.Add(title);
        right.Children.Add(head);
        stage = new TextBlock { Text = "Приложение открывается…", FontSize = 13 };
        stage.SetResourceReference(TextBlock.ForegroundProperty, "Muted");
        right.Children.Add(stage);
        g.Children.Add(right);
        card.Child = g;
        Content = card;
        ring.Set(0);
    }

    public void Set(int percent, string text) { ring.Set(percent); stage.Text = text; }
}

static class LaunchRing
{
    const double LimitSec = 40;     // дольше не ждём: окно просто убирается, само приложение продолжает запускаться

    // Запускает приложение (start) и показывает кольцо, пока оно не покажет своё окно. false — не дождались.
    public static async Task<bool> Run(Window? owner, string name, string iconKey, string exe, Action start)
    {
        var w = new LaunchWindow(name, iconKey);
        if (owner != null && owner.IsVisible) { w.Owner = owner; w.WindowStartupLocation = WindowStartupLocation.CenterOwner; }
        w.Show();
        try
        {
            w.Set(5, "Проверяю файлы");
            if (!File.Exists(exe)) throw new FileNotFoundException("Файл приложения не найден", exe);
            await Task.Delay(120);
            w.Set(20, "Запускаю");
            start();

            var sw = Stopwatch.StartNew();
            var pname = Path.GetFileNameWithoutExtension(exe);
            var seen = false;
            while (sw.Elapsed.TotalSeconds < LimitSec)
            {
                await Task.Delay(150);
                var (alive, window) = await Task.Run(() => Probe(pname));
                seen |= alive;
                if (window)
                {
                    w.Set(100, "Готово");
                    await Task.Delay(450);
                    return true;
                }
                // процесса нет и не появлялся: приложение передало запуск уже работающему экземпляру (или стартует без окна)
                if (!alive && !seen && sw.Elapsed.TotalSeconds > 3.5) { w.Set(100, "Готово"); await Task.Delay(350); return true; }
                if (!alive && seen) { w.Set(100, "Готово"); await Task.Delay(350); return true; }   // завершился сам (фоновый запуск)
                var t = sw.Elapsed.TotalSeconds;
                var pct = (int)Math.Round(20 + 75 * (1 - Math.Exp(-t / 4.0)));
                w.Set(Math.Min(pct, 95), t < 1.2 ? "Запускаю" : "Жду окно приложения");
            }
            return false;
        }
        finally { w.Close(); }
    }

    // (процесс есть, у него появилось окно)
    static (bool alive, bool window) Probe(string pname)
    {
        try
        {
            var alive = false;
            foreach (var p in Process.GetProcessesByName(pname))
            {
                try
                {
                    if (p.HasExited) continue;
                    alive = true;
                    p.Refresh();
                    if (p.MainWindowHandle != IntPtr.Zero) return (true, true);
                }
                catch { }
                finally { p.Dispose(); }
            }
            return (alive, false);
        }
        catch { return (false, false); }
    }
}
