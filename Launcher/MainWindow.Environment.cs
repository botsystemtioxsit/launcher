using System.Windows;
using System.Windows.Controls;

namespace BattleLauncher;

// «Окружение»: что запускать при включении компьютера. Лаунчер стартует сам, показывает плашку подтверждения
// и экран загрузки, затем тихо запускает выбранные плагины. Изменения сохраняются сразу.
public partial class MainWindow
{
    Boot.Config envCfg = new();
    bool envLoading;

    // Полоса вкладок раздела «Настройки»: то, что не нужно каждый день, собрано здесь
    UIElement SettingsTabs(string active)
    {
        var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 14) };
        foreach (var (id, text) in new[] { ("env", "Окружение"), ("feedback", "Написать нам") })
        {
            var b = new Button { Content = text, Style = (Style)FindResource(active == id ? "Primary" : "Ghost"), Margin = new Thickness(0, 0, 8, 0) };
            var target = id;
            b.Click += (_, _) => ShowView(target);
            row.Children.Add(b);
        }
        return row;
    }

    void OpenEnv()
    {
        envCfg = Boot.Load();
        envCfg.Autostart = envCfg.Autostart && (App.ScreenshotDir != null || Boot.AutostartEnabled());
        BuildEnv();
    }

    void BuildEnv()
    {
        envLoading = true;
        EnvBody.Children.Clear();
        EnvBody.Children.Add(SettingsTabs("env"));
        EnvBody.Children.Add(new TextBlock
        {
            Text = "Выберите плагины, которые должны включаться сами при старте компьютера. Лаунчер запустится вместе с Windows, покажет плашку «Нажмите подтвердить», " +
                   "затем экран загрузки — и всё включится без вашей помощи. Окна плагинов при этом не открываются.",
            Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 16, 16),
        });

        var st = new StackPanel();
        var tray = new CheckBox { Content = "Работать в трее: запускать вместе с Windows без окна и присылать уведомления (об обновлениях, от Gram и других программ Ghost Shell)", IsChecked = envCfg.Tray, Margin = new Thickness(0, 0, 0, 10) };
        tray.Click += (_, _) => { if (App.ScreenshotDir == null) SetTrayMode(tray.IsChecked == true); else envCfg.Tray = tray.IsChecked == true; };
        st.Children.Add(tray);
        var auto = new CheckBox { Content = "Запускать лаунчер вместе с Windows и предлагать включить окружение", IsChecked = envCfg.Autostart, Margin = new Thickness(0, 0, 0, 14) };
        auto.Click += (_, _) => { envCfg.Autostart = auto.IsChecked == true; SaveEnv(); };
        st.Children.Add(auto);
        st.Children.Add(FbLabel("Что включать"));

        foreach (var def in Catalog.Plugins.Where(p => Boot.BackgroundIds.Contains(p.Id)))
        {
            var installed = App.ScreenshotDir != null || NativeInstaller.Find(def) != null;
            var cb = new CheckBox
            {
                Content = def.Name + (installed ? "" : " — не установлен (поставьте во вкладке «Плагины»)"),
                IsChecked = envCfg.Items.Contains(def.Id), IsEnabled = installed, Margin = new Thickness(0, 3, 0, 3),
            };
            var id = def.Id;
            cb.Click += (_, _) =>
            {
                envCfg.Items.Remove(id);
                if (cb.IsChecked == true) envCfg.Items.Add(id);
                SaveEnv();
            };
            st.Children.Add(cb);
        }

        st.Children.Add(new TextBlock
        {
            Text = "Здесь только плагины, которые умеют работать в фоне. Остальные (DNS Plus, Gateway Plus, Icon Plus, Skin Loader) запускаются из своего окна.",
            Foreground = Res("Muted"), FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 12, 0, 14),
        });
        var preview = new Button { Content = "Показать, как это выглядит", Style = (Style)FindResource("Ghost"), HorizontalAlignment = HorizontalAlignment.Left };
        preview.Click += (_, _) =>
        {
            var list = Boot.Resolve(envCfg);
            if (list.Count == 0) { Toast("Отметьте хотя бы один установленный плагин"); return; }
            new BootWindow(list, demo: true).Show();   // только показ: ничего не запускает; закроется само или по Esc
        };
        st.Children.Add(preview);
        EnvBody.Children.Add(FbCard(st));
        EnvBody.Children.Add(FbCard(BuildInstallDrive()));
        EnvBody.Children.Add(FbCard(BuildWindowLook()));
        envLoading = false;
    }

    // «Куда устанавливать»: диск для новых программ и игр. Уже установленное остаётся на своём месте.
    StackPanel BuildInstallDrive()
    {
        var p = new StackPanel();
        p.Children.Add(new TextBlock { Text = "Куда устанавливать", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 4) });
        p.Children.Add(new TextBlock
        {
            Text = "Диск для новых игр и плагинов. Уже установленное остаётся там, где стоит; обновления идут в ту же папку.",
            Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 8),
        });
        var box = new ComboBox { Width = 380, HorizontalAlignment = HorizontalAlignment.Left };
        var current = NativeInstaller.InstallRoot;
        var def = NativeInstaller.DefaultRoot;
        var items = new List<(string Label, string? Root)> { ("Системный диск (по умолчанию) — " + FreeText(def), null) };
        try
        {
            foreach (var dr in System.IO.DriveInfo.GetDrives().Where(x => x.DriveType == System.IO.DriveType.Fixed && x.IsReady))
            {
                var root = System.IO.Path.Combine(dr.RootDirectory.FullName, "GhostShell");
                items.Add(($"Диск {dr.Name.TrimEnd('\\')} — {dr.VolumeLabel} · свободно {dr.AvailableFreeSpace / 1024 / 1024 / 1024} ГБ", root));
            }
        }
        catch { }
        var sel = 0;
        for (var i = 0; i < items.Count; i++)
            if ((items[i].Root ?? def).Equals(current, StringComparison.OrdinalIgnoreCase)) sel = i;
        foreach (var it in items) box.Items.Add(it.Label);
        box.SelectedIndex = sel;
        box.SelectionChanged += (_, _) =>
        {
            if (envLoading || box.SelectedIndex < 0) return;
            try { NativeInstaller.SetInstallRoot(items[box.SelectedIndex].Root); Toast("Новые программы будут ставиться сюда"); }
            catch (Exception ex) { Toast("Не получилось сохранить: " + ex.Message); }
        };
        p.Children.Add(box);
        return p;
    }

    static string FreeText(string path)
    {
        try { var d = new System.IO.DriveInfo(System.IO.Path.GetPathRoot(path)!); return $"{d.Name.TrimEnd('\\')} · свободно {d.AvailableFreeSpace / 1024 / 1024 / 1024} ГБ"; }
        catch { return ""; }
    }

    // «Вид окон»: прозрачная подложка (слюда / акрил Windows 11) — общая для лаунчера, плагинов и Ghost Style.
    StackPanel BuildWindowLook()
    {
        var look = GhostShellUi.WindowFx.Load();
        var p = new StackPanel();
        p.Children.Add(new TextBlock { Text = "Вид окон", FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 0, 4) });
        p.Children.Add(new TextBlock
        {
            Text = GhostShellUi.WindowFx.Supported
                ? "Прозрачный фон окон, как в Windows 11: сквозь окно виден рабочий стол и обои. Относится к лаунчеру, плагинам и Ghost Style."
                : "Прозрачный фон работает в Windows 11 (22H2 и новее). На этом компьютере окна остаются обычными тёмными.",
            Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10),
        });
        var combo = new ComboBox { Width = 260, HorizontalAlignment = HorizontalAlignment.Left, IsEnabled = GhostShellUi.WindowFx.Supported };
        string[] names = { "Слюда (Mica)", "Акрил (размытие)", "Без прозрачности" };
        string[] keys = { "mica", "acrylic", "none" };
        foreach (var n in names) combo.Items.Add(new ComboBoxItem { Content = n });
        combo.SelectedIndex = Math.Max(0, Array.IndexOf(keys, look.Backdrop));
        var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 12, 0, 0), IsEnabled = GhostShellUi.WindowFx.Supported };
        row.Children.Add(new TextBlock { Text = "Плотность окна", VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 12, 0) });
        var slider = new Slider { Minimum = 40, Maximum = 100, Width = 220, Value = look.Opacity, VerticalAlignment = VerticalAlignment.Center, IsMoveToPointEnabled = true };
        var val = new TextBlock { Text = look.Opacity + "%", Margin = new Thickness(10, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center, Foreground = Res("Muted") };
        row.Children.Add(slider); row.Children.Add(val);
        void Push()
        {
            if (envLoading) return;
            var c = new GhostShellUi.WindowFx.Config { Backdrop = keys[Math.Max(0, combo.SelectedIndex)], Opacity = (int)Math.Round(slider.Value) };
            val.Text = c.Opacity + "%";
            GhostShellUi.WindowFx.Save(c);
            GhostShellUi.WindowFx.ApplyAll();
        }
        combo.SelectionChanged += (_, _) => Push();
        slider.ValueChanged += (_, _) => Push();
        p.Children.Add(combo); p.Children.Add(row);
        p.Children.Add(new TextBlock { Text = "Чем меньше плотность, тем сильнее виден фон. Ghost Style подхватит настройку при следующем запуске.", Foreground = Res("Muted"), FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 0) });
        return p;
    }

    void SaveEnv()
    {
        if (envLoading || App.ScreenshotDir != null) return;
        try { Boot.Save(envCfg); Toast("Сохранено"); }
        catch (Exception ex) { Toast("Не удалось сохранить: " + ex.Message); }
    }
}
