using System.IO;
using System.Windows;
using System.Windows.Controls;

namespace BattleLauncher;

// При первой установке спрашиваем, на какой диск ставить (если дисков несколько).
// Выбор запоминается как «диск по умолчанию» (то же, что в «Окружение» → «Куда устанавливать»).
public partial class MainWindow
{
    bool AskInstallDrive(AppDef def)
    {
        if (App.ScreenshotDir != null || NativeInstaller.Find(def) != null) return true;   // обновление идёт на прежнее место
        var drives = new List<(string Label, string? Root)>();
        try
        {
            var defRoot = NativeInstaller.DefaultRoot;
            drives.Add(("Системный диск — " + FreeText(defRoot), null));
            foreach (var dr in DriveInfo.GetDrives().Where(x => x.DriveType == DriveType.Fixed && x.IsReady))
            {
                var sys = Path.GetPathRoot(defRoot);
                if (string.Equals(dr.RootDirectory.FullName, sys, StringComparison.OrdinalIgnoreCase)) continue;
                drives.Add(($"Диск {dr.Name.TrimEnd('\\')} — {dr.VolumeLabel} · свободно {dr.AvailableFreeSpace / 1024 / 1024 / 1024} ГБ", Path.Combine(dr.RootDirectory.FullName, "GhostShell")));
            }
        }
        catch { return true; }
        if (drives.Count < 2) return true;

        var cur = NativeInstaller.InstallRoot;
        var sel = 0;
        for (var i = 0; i < drives.Count; i++)
            if ((drives[i].Root ?? NativeInstaller.DefaultRoot).Equals(cur, StringComparison.OrdinalIgnoreCase)) sel = i;

        var win = new Window
        {
            Title = "Куда установить?", Owner = this, WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Width = 520, SizeToContent = SizeToContent.Height, ResizeMode = ResizeMode.NoResize, Background = Res("Panel"),
        };
        var st = new StackPanel { Margin = new Thickness(22) };
        st.Children.Add(new TextBlock { Text = "«" + (def.NativeName ?? def.Name) + "» — куда установить?", FontSize = 16, FontWeight = FontWeights.SemiBold, Foreground = Res("Text"), TextWrapping = TextWrapping.Wrap });
        st.Children.Add(new TextBlock { Text = "Выберите диск. Дальше новые программы будут ставиться туда же (поменять можно в «Окружение»).", Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 12) });
        var box = new ComboBox();
        foreach (var d in drives) box.Items.Add(d.Label);
        box.SelectedIndex = sel;
        st.Children.Add(box);
        var row = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
        var ok = new Button { Content = "Установить", Style = (Style)FindResource("Primary"), Margin = new Thickness(0, 0, 8, 0) };
        var cancel = new Button { Content = "Отмена", Style = (Style)FindResource("Ghost") };
        var result = false;
        ok.Click += (_, _) => { result = true; win.Close(); };
        cancel.Click += (_, _) => win.Close();
        row.Children.Add(ok); row.Children.Add(cancel);
        st.Children.Add(row);
        win.Content = st;
        win.ShowDialog();
        if (!result) return false;
        try { NativeInstaller.SetInstallRoot(drives[Math.Max(0, box.SelectedIndex)].Root); }
        catch (Exception ex) { Toast("Не получилось запомнить диск: " + ex.Message); }
        return true;
    }
}
