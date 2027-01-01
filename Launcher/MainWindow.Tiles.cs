using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;

namespace BattleLauncher;

// Плитки приложений: компактные. Название и значок, что это (две строки), версия — и внизу одна широкая кнопка:
// «Установить», пока программы нет, и «Открыть» + шестерёнка, когда она стоит. В шестерёнке всё остальное: информация,
// выбор версии, удаление и прочее. Один и тот же вид у «Приложений», «Оформления», «Сети и защиты», «Игр», «Телефона» и «Расширений».
public partial class MainWindow
{
    const double TileW = 214;

    // Что известно о карточке — для пунктов «Информация» и «Выбрать версию» в меню шестерёнки.
    // Def и InstallVersion заполнены только у программ с отдельной EXE-версией в релизах: у остальных выбирать версию не из чего.
    record CardInfo(string Name, string Desc, string? Installed, string? Latest, string? Where, string? Repo, AppDef? Def, Func<string, Task>? InstallVersion);

    // iconKey — значок из Icons; body — описание и пометки; actions — кнопки (может быть null)
    UIElement Tile(string iconKey, string title, UIElement body, UIElement? actions, CardInfo? info = null)
    {
        var root = new Border
        {
            Width = TileW, Margin = new Thickness(0, 0, 12, 12),
            Background = Res("Panel2"), BorderBrush = Res("Line"), BorderThickness = new Thickness(1),
            CornerRadius = new CornerRadius(10),
        }.WithSkin();
        var col = new StackPanel { Margin = new Thickness(14, 12, 14, 12) };
        var head = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 6) };
        head.Children.Add(new Border { Margin = new Thickness(0, 0, 10, 0), Child = Icons.Make(iconKey, Icons.IsPicture(iconKey) ? 34 : 22, null, false, true), VerticalAlignment = VerticalAlignment.Center });
        head.Children.Add(new TextBlock { Text = title, FontSize = 15, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center, TextWrapping = TextWrapping.Wrap, MaxWidth = 130 });
        col.Children.Add(head);
        // Описание, версии и пометки в плитке не показываем — они в меню шестерёнки («Информация…»); на виду остаются только ошибки (красным)
        if (info == null) col.Children.Add(body);
        else { var errs = ErrorsOnly(body); if (errs != null) col.Children.Add(errs); }
        if (actions != null) col.Children.Add(ActionBar(actions, info));
        root.Child = col;
        return root;
    }

    // Из тела карточки оставляем только красные строки (причина сбоя): всё остальное ушло в «Информацию»
    UIElement? ErrorsOnly(UIElement body)
    {
        var red = (Res("Red") as SolidColorBrush)?.Color;
        var found = new List<TextBlock>();
        void Walk(DependencyObject d)
        {
            if (d is TextBlock tb && red != null && tb.Foreground is SolidColorBrush sb && sb.Color == red && !string.IsNullOrWhiteSpace(tb.Text)) { found.Add(tb); return; }
            if (d is Panel p) foreach (var c in p.Children.Cast<UIElement>().ToList()) Walk(c);
            else if (d is Border b && b.Child != null) Walk(b.Child);
        }
        Walk(body);
        if (found.Count == 0) return null;
        var box = new StackPanel { Margin = new Thickness(0, 0, 0, 4) };
        foreach (var tb in found)
        {
            (VisualTreeHelper.GetParent(tb) as Panel)?.Children.Remove(tb);
            if (tb.Parent is Border pb) pb.Child = null;
            tb.TextWrapping = TextWrapping.Wrap; tb.FontSize = 12;
            box.Children.Add(tb);
        }
        return box;
    }

    // Нижняя строка плитки. Карточки собирают кнопки как раньше (список кнопок), а здесь они раскладываются по-новому:
    // главная кнопка — на всю ширину («Обновить» занимает её место, пока есть новая версия); всё остальное, информация и описание — в меню шестерёнки.
    // Кнопки узнаём по Tag (его ставит MakeButton: стиль или role), а не по надписи — надписи переводятся.
    UIElement ActionBar(UIElement actions, CardInfo? info)
    {
        var buttons = new List<Button>();
        var busyBits = new List<UIElement>();
        CollectParts(actions, buttons, busyBits);
        if (busyBits.Any(x => x is ProgressBar))
        {
            // идёт установка или обновление: вместо кнопок — «Скачиваю 40%» и полоска
            var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 8, 0, 0) };
            foreach (var el in busyBits)
            {
                (VisualTreeHelper.GetParent(el) as Panel)?.Children.Remove(el);
                row.Children.Add(el);
            }
            return row;
        }
        if (buttons.Count == 0) { actions.SetValue(FrameworkElement.MarginProperty, new Thickness(0, 8, 0, 0)); return actions; }

        static string Role(Button b) => b.Tag as string ?? "";
        var primary = buttons.FirstOrDefault(b => Role(b) == "Primary") ?? buttons[0];
        var update = buttons.FirstOrDefault(b => Role(b) == "update" && b != primary);
        var extra = buttons.Where(b => b != primary && b != update && Role(b) != "Ghost").ToList();

        // Вышла новая версия — «Обновить» ЗАНИМАЕТ место главной кнопки, а «Открыть» уходит в шестерёнку; после установки плитка перерисуется, и снова будет «Открыть»
        var main = primary;
        if (update != null) { main = update; extra.Insert(0, primary); }

        var bar = new StackPanel { Margin = new Thickness(0, 8, 0, 0) };
        var line = new Grid();
        line.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var big = Proxy(main);
        if (update != null) { big.Content = "▲ " + update.Content; big.Style = (Style)FindResource("Warn"); }
        big.Padding = new Thickness(12, 9, 12, 9);
        line.Children.Add(big);
        if (extra.Count > 0 || info != null)   // описание и версии лежат в шестерёнке, поэтому она есть и у ещё не установленных
        {
            line.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var gear = GearButton(extra, info);
            Grid.SetColumn(gear, 1);
            line.Children.Add(gear);
        }
        bar.Children.Add(line);
        return bar;
    }

    // Новая кнопка с тем же видом и тем же действием (настоящая кнопка остаётся в списке и просто «нажимается»)
    static Button Proxy(Button src)
    {
        var b = new Button { Content = src.Content, Style = src.Style, IsEnabled = src.IsEnabled, ToolTip = src.ToolTip, Margin = new Thickness(0), HorizontalAlignment = HorizontalAlignment.Stretch };
        ToolTipService.SetShowOnDisabled(b, true);
        b.Click += (_, _) => src.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        return b;
    }

    static void CollectParts(UIElement root, List<Button> buttons, List<UIElement> busyBits)
    {
        if (root is Button b) { buttons.Add(b); return; }
        if (root is ProgressBar || root is TextBlock) { busyBits.Add(root); return; }
        if (root is Panel p) foreach (UIElement c in p.Children.Cast<UIElement>().ToList()) CollectParts(c, buttons, busyBits);
    }

    // Шестерёнка: по нажатию над ней всплывает меню — остальные действия, информация, выбор версии и (красным, внизу) удаление
    Button GearButton(List<Button> extra, CardInfo? info)
    {
        var icons = TryFindResource("Icons") as FontFamily ?? new FontFamily("Segoe MDL2 Assets");
        var gear = new Button
        {
            Style = (Style)FindResource("Ghost"), Margin = new Thickness(8, 0, 0, 0), Padding = new Thickness(11, 9, 11, 9), ToolTip = "Настройки",
            Content = new TextBlock { Text = "\uE713", FontFamily = icons, FontSize = 16 },
        };
        const double MenuW = 236;
        var menu = new StackPanel { Width = MenuW };
        var pop = new Popup { PlacementTarget = gear, Placement = PlacementMode.Top, StaysOpen = false, AllowsTransparency = true };
        pop.Child = new Border
        {
            Background = Res("Panel2"), BorderBrush = Res("Line"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(8),
            Padding = new Thickness(4), Margin = new Thickness(8), Child = menu,
            Effect = new DropShadowEffect { BlurRadius = 14, ShadowDepth = 2, Opacity = 0.5, Color = Colors.Black },
        };

        void Item(string text, Action act, bool danger = false, bool enabled = true, string? tip = null)
        {
            var tb = new TextBlock { Text = Loc.T(text), Foreground = danger ? Res("Red") : Res("Text"), Margin = new Thickness(10, 7, 10, 7), TextTrimming = TextTrimming.CharacterEllipsis };
            var it = new Border { Child = tb, CornerRadius = new CornerRadius(5), Background = Brushes.Transparent, Cursor = enabled ? Cursors.Hand : Cursors.Arrow, Opacity = enabled ? 1 : 0.45 };
            if (tip != null) it.ToolTip = Loc.T(tip);
            if (enabled)
            {
                it.MouseEnter += (_, _) => it.Background = Res("Line");
                it.MouseLeave += (_, _) => it.Background = Brushes.Transparent;
                it.MouseLeftButtonUp += (_, _) => { pop.IsOpen = false; act(); };
            }
            menu.Children.Add(it);
        }
        void Sep() => menu.Children.Add(new Border { Height = 1, Background = Res("Line"), Margin = new Thickness(6, 4, 6, 4) });
        void Run(Button src) => src.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));

        foreach (var b in extra.Where(x => (x.Tag as string) != "Danger"))
        {
            var src = b;
            Item(src.Content?.ToString() ?? "", () => Run(src), enabled: src.IsEnabled, tip: src.ToolTip as string);
        }
        if (info != null)
        {
            Item("Информация…", () => ShowCardInfo(info));
            if (info.Def?.NativeExe != null && info.InstallVersion != null) Item("Выбрать версию…", () => _ = ChooseVersion(info));
            else Item("Выбор версии недоступен", () => { }, enabled: false, tip: "У этой программы нет отдельных версий для выбора: ставится последняя.");
        }
        var dangerBtns = extra.Where(x => (x.Tag as string) == "Danger").ToList();
        if (dangerBtns.Count > 0 && menu.Children.Count > 0) Sep();
        foreach (var b in dangerBtns) { var src = b; Item(src.Content?.ToString() ?? "", () => Run(src), danger: true, enabled: src.IsEnabled); }

        // нажатие на шестерёнку при открытом меню сначала закрывает его (клик мимо), а потом приходит как «нажатие» — второй раз не открываем
        long closedAt = 0;
        pop.Closed += (_, _) => closedAt = Environment.TickCount64;
        gear.Click += (_, _) =>
        {
            if (Environment.TickCount64 - closedAt < 250) return;
            pop.HorizontalOffset = gear.ActualWidth - MenuW - 16;
            pop.IsOpen = true;
        };
        return gear;
    }

    void ShowCardInfo(CardInfo i)
    {
        var sb = new System.Text.StringBuilder();
        sb.AppendLine(i.Name).AppendLine();
        if (!string.IsNullOrWhiteSpace(i.Desc)) sb.AppendLine(i.Desc).AppendLine();
        sb.AppendLine(Loc.T("Установлена: ") + (string.IsNullOrWhiteSpace(i.Installed) ? Loc.T("нет") : i.Installed));
        if (!string.IsNullOrWhiteSpace(i.Latest)) sb.AppendLine(Loc.T("Последняя: ") + i.Latest);
        if (!string.IsNullOrWhiteSpace(i.Where)) sb.AppendLine(Loc.T("Папка: ") + i.Where);
        if (!string.IsNullOrWhiteSpace(i.Repo)) sb.AppendLine(Loc.T("Выпуски: ") + $"https://github.com/{Catalog.Owner}/{i.Repo}/releases");
        Loc.Box(this, sb.ToString().TrimEnd(), "Информация");
    }

    // «Выбрать версию»: окно со списком выпусков с GitHub. Ставится выбранная (старую можно вернуть, новую — поставить заново).
    async Task ChooseVersion(CardInfo i)
    {
        if (i.Def == null || i.InstallVersion == null) return;
        var def = i.Def;
        var win = new Window
        {
            Title = Loc.T("Версия") + ": " + i.Name, Owner = this, WindowStartupLocation = WindowStartupLocation.CenterOwner,
            SizeToContent = SizeToContent.Height, Width = 380, ResizeMode = ResizeMode.NoResize, ShowInTaskbar = false,
            Background = Res("Panel"), Foreground = Res("Text"),
        };
        var root = new StackPanel { Margin = new Thickness(18) };
        var status = new TextBlock { Text = "Ищу выпуски…", Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10) };
        var list = new ListBox { MaxHeight = 230, Visibility = Visibility.Collapsed, Margin = new Thickness(0, 0, 0, 12) };
        var go = new Button { Content = "Поставить эту версию", Style = (Style)FindResource("Primary"), IsEnabled = false, Padding = new Thickness(12, 9, 12, 9) };
        root.Children.Add(status);
        root.Children.Add(list);
        root.Children.Add(go);
        win.Content = root;
        Loc.ApplyTree(win);
        list.SelectionChanged += (_, _) => go.IsEnabled = list.SelectedItem != null;
        go.Click += async (_, _) =>
        {
            if (list.SelectedItem is ListBoxItem it && it.Tag is string tag) { win.Close(); await i.InstallVersion(tag); }
        };
        win.Show();
        try
        {
            // у программ из общего релиза лаунчера версии — выпуски вида v1.80.1; у остальных выпуск один, с постоянным названием (gram-latest и т. п.):
            // его в ленте искать не нужно — она показывает только свежие выпуски, и «вечный» из неё выпадает
            var tags = def.NativeTag == "latest"
                ? (await Versions.Tags(def.NativeRepo)).Where(t => Regex.IsMatch(t, @"^v?\d+(\.\d+)+$")).Take(80).ToList()
                : new List<string> { def.NativeTag };
            if (tags.Count == 0) { status.Text = "Список выпусков не получен: нет связи с GitHub или выпусков пока нет."; return; }
            for (var n = 0; n < tags.Count; n++)
            {
                var label = tags[n] + (n == 0 && def.NativeTag == "latest" ? "  ·  последняя" : "") + (Versions.Same(tags[n], i.Installed) ? "  ·  установлена" : "");
                list.Items.Add(new ListBoxItem { Content = Loc.T(label), Tag = tags[n] });
            }
            list.Visibility = Visibility.Visible;
            status.Text = tags.Count == 1
                ? "У этой программы один выпуск, старых версий нет. Можно поставить её заново."
                : "Выберите версию. Файл берётся из выпуска на GitHub; если в нём нет файла для Windows, лаунчер так и скажет.";
            Loc.ApplyTree(win);
        }
        catch (Exception ex) { status.Text = "Не получилось получить список: " + BrowserInstaller.Explain(ex); }
    }

    // Что это и что делает — не больше двух строк, чтобы плитки получались небольшими и ровными (полностью — в «Информации»)
    static TextBlock DescText(string text) => new()
    {
        Text = text, Foreground = (Brush)Application.Current.FindResource("Muted"), TextWrapping = TextWrapping.Wrap, FontSize = 12.5,
        TextTrimming = TextTrimming.CharacterEllipsis, MaxHeight = 36, Margin = new Thickness(0, 0, 0, 6), ToolTip = text,
    };

    // «Размер 12,4 МБ · Версия 1.0.4» — мелким шрифтом под описанием; размер подтягивается сам (SizeProbe), пока он неизвестен, стоит «…»
    UIElement MetaLine(string? sizeUrl, string? version)
    {
        var t = new TextBlock { FontSize = 12, Foreground = Res("Muted"), Margin = new Thickness(0, 0, 0, 6), TextWrapping = TextWrapping.Wrap };
        t.Inlines.Add(new System.Windows.Documents.Run("Размер " + SizeProbe.Text(sizeUrl)));
        t.Inlines.Add(new System.Windows.Documents.Run("  ·  "));
        t.Inlines.Add(new System.Windows.Documents.Run("Версия " + (string.IsNullOrWhiteSpace(version) || version == "latest" ? "—" : version)));
        return t;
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
