using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Effects;

namespace BattleLauncher;

// Плитки приложений: квадратный вид. На заднем фоне — значок приложения, чуть размытый; поверх — название, что это и что делает,
// сколько весит, какая версия и кнопки. Один и тот же вид у «Приложений», «Оформления», «Сети и защиты», «Игр» и «Расширений».
public partial class MainWindow
{
    const double TileW = 304, TileMinH = 258;

    // iconKey — значок из Icons; body — описание и пометки; actions — кнопки (может быть null)
    UIElement Tile(string iconKey, string title, UIElement body, UIElement? actions)
    {
        var root = new Border
        {
            Width = TileW, MinHeight = TileMinH, Margin = new Thickness(0, 0, 16, 16),
            Background = Res("Panel"), BorderBrush = Res("Line"), BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(8), ClipToBounds = true,
        }.WithSkin();
        var layers = new Grid();

        // фон: большой значок приложения, слегка размытый
        var logo = Icons.Make(iconKey, 150, null, false, false);
        logo.Opacity = 0.17;
        logo.Effect = new BlurEffect { Radius = 5 };
        logo.HorizontalAlignment = HorizontalAlignment.Right;
        logo.VerticalAlignment = VerticalAlignment.Top;
        logo.Margin = new Thickness(0, -8, -26, 0);
        logo.IsHitTestVisible = false;
        layers.Children.Add(logo);

        var col = new DockPanel { Margin = new Thickness(18, 16, 18, 14), LastChildFill = true };
        var head = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 8) };
        head.Children.Add(new Border { Margin = new Thickness(0, 0, 10, 0), Child = Icons.Make(iconKey, Icons.IsPicture(iconKey) ? 30 : 20, null, false, true), VerticalAlignment = VerticalAlignment.Center });
        head.Children.Add(new TextBlock { Text = title, FontSize = 17, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap, MaxWidth = 220 });
        DockPanel.SetDock(head, Dock.Top);
        col.Children.Add(head);
        if (actions != null)
        {
            TidyButtons(actions);
            actions.SetValue(FrameworkElement.MarginProperty, new Thickness(0, 12, 0, 0));
            DockPanel.SetDock(actions, Dock.Bottom);
            col.Children.Add(actions);
        }
        col.Children.Add(body);
        layers.Children.Add(col);
        root.Child = layers;
        return root;
    }

    // Что это и что делает — не больше пяти строк, чтобы плитки получались ровными
    static TextBlock DescText(string text) => new()
    {
        Text = text, Foreground = (Brush)Application.Current.FindResource("Muted"), TextWrapping = TextWrapping.Wrap,
        TextTrimming = TextTrimming.CharacterEllipsis, MaxHeight = 92, Margin = new Thickness(0, 0, 0, 8),
    };

    // «Размер 12,4 МБ · Версия 1.0.4» — мелким шрифтом под описанием; размер подтягивается сам (SizeProbe), пока он неизвестен, стоит «…»
    UIElement MetaLine(string? sizeUrl, string? version)
    {
        var t = new TextBlock { FontSize = 12, Foreground = Res("Muted"), Margin = new Thickness(0, 0, 0, 8), TextWrapping = TextWrapping.Wrap };
        t.Inlines.Add(new System.Windows.Documents.Run("Размер " + SizeProbe.Text(sizeUrl)));
        t.Inlines.Add(new System.Windows.Documents.Run("  ·  "));
        t.Inlines.Add(new System.Windows.Documents.Run("Версия " + (string.IsNullOrWhiteSpace(version) || version == "latest" ? "—" : version)));
        return t;
    }

    // Кнопки в плитке идут ровным рядом с одинаковыми отступами (в карточках-строках у них был свой отступ слева)
    static void TidyButtons(UIElement root)
    {
        if (root is Button b) { b.Margin = new Thickness(0, 0, 8, 8); return; }
        if (root is Panel p) foreach (UIElement c in p.Children) TidyButtons(c);
    }

    // Размер подтянулся — перерисовываем то, что открыто сейчас
    void SizeUpdated()
    {
        if (!Dispatcher.CheckAccess()) { Dispatcher.BeginInvoke(new Action(SizeUpdated)); return; }
        if (sizeRedraw) return;
        sizeRedraw = true;
        var t = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromMilliseconds(300) };
        t.Tick += (_, _) =>
        {
            t.Stop(); sizeRedraw = false;
            if (AppsView.Visibility == Visibility.Visible) RenderApps();
            else if (PluginsView.Visibility == Visibility.Visible) { if (currentView == "ext") RenderBrowserPlugins(); else RenderPlugins(); }
        };
        t.Start();
    }
    bool sizeRedraw;
}
