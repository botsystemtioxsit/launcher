using System.Threading;
using System.Windows;

namespace BattleLauncher;

public partial class App : Application
{
    Mutex? single;
    EventWaitHandle? showEvent;

    /// Лаунчер запущен сам вместе с Windows: главное окно создаётся, но не показывается (живёт в трее).
    public static bool StartInTray;
    /// Человек выбрал «Выйти» (или завершается сеанс Windows): тогда закрытие окна не прячет его в трей.
    public static bool Quitting;
    const string ShowEventName = "BattleLauncher.Show";
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);

    // --screenshot=<папка>: служебный режим, лаунчер сам сохраняет свои окна (с выдуманными данными) в PNG и выходит.
    // Нужен, чтобы сделать честные скриншоты для Microsoft Store на настоящей Windows (см. build-windows.yml).
    public static string? ScreenshotDir;

    protected override void OnStartup(StartupEventArgs e)
    {
        Loc.Start(e.Args);   // язык интерфейса: русский / English / Deutsch
        ShutdownMode = ShutdownMode.OnExplicitShutdown;   // закрыть окно — не значит выйти: лаунчер может жить в трее (выход — MainWindow.Closed и пункт «Выйти»)
        SessionEnding += (_, _) => Quitting = true;
        // Программа удаления из списка «Установленные приложения»
        if (e.Args.Contains("--uninstall")) { SelfInstall.Uninstall(); Shutdown(); return; }
        var un = e.Args.FirstOrDefault(a => a.StartsWith("--uninstall-native=", StringComparison.Ordinal));
        if (un != null) { NativeInstaller.UninstallById(un["--uninstall-native=".Length..]); Shutdown(); return; }

        // --selftest-browser=<папка>: служебная проверка установщика расширений для браузера (Windows-раннер GitHub)
        var bt = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-browser=", StringComparison.Ordinal));
        if (bt != null) { Task.Run(() => BrowserInstaller.SelfTest(bt["--selftest-browser=".Length..])).GetAwaiter().GetResult(); Shutdown(); return; }

        // --selftest-update=<папка>: служебная проверка «обновление плагина не выключает его» на настоящем релизе (Windows-раннер GitHub)
        var ut = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-update=", StringComparison.Ordinal));
        if (ut != null) { NativeInstaller.SelfTestUpdate(ut["--selftest-update=".Length..]); Shutdown(); return; }

        // --selftest-ops=<папка>: служебная проверка очереди менеджера обновлений (порядок «по одной», отмена, ошибки)
        var ot = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-ops=", StringComparison.Ordinal));
        if (ot != null) { Task.Run(() => OpsSelfTest.Run(ot["--selftest-ops=".Length..])).GetAwaiter().GetResult(); var code = Environment.ExitCode; Shutdown(code); return; }

        // --selftest-zip=<папка>: служебная проверка установки программы из архива (хороший, обновление, архивы с подвохом)
        var zt = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-zip=", StringComparison.Ordinal));
        if (zt != null) { ZipSelfTest.Run(zt["--selftest-zip=".Length..].Trim('"')); var zcode = Environment.ExitCode; Shutdown(zcode); return; }

        // --selftest-selfupdate=<папка>: служебная проверка «лаунчер находит свой новый выпуск прямыми адресами» на настоящем релизе
        var st = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-selfupdate=", StringComparison.Ordinal));
        if (st != null) { Task.Run(() => SelfUpdate.SelfTest(st["--selftest-selfupdate=".Length..].Trim('"'))).GetAwaiter().GetResult(); var scode = Environment.ExitCode; Shutdown(scode); return; }

        // --selftest-loc=<папка>: проверка модуля перевода (английский / немецкий / возврат на русский)
        var lt = e.Args.FirstOrDefault(a => a.StartsWith("--selftest-loc=", StringComparison.Ordinal));
        if (lt != null)
        {
            var ldir = lt["--selftest-loc=".Length..].Trim('"');
            try { System.IO.Directory.CreateDirectory(ldir); var rep = Loc.SelfTest(); System.IO.File.WriteAllText(System.IO.Path.Combine(ldir, "loc-selftest.txt"), rep); Shutdown(rep.Contains("НЕ ПРОШЛО") ? 1 : 0); }
            catch (Exception ex) { try { System.IO.File.WriteAllText(System.IO.Path.Combine(ldir, "loc-selftest.txt"), "упало: " + ex); } catch { } Shutdown(2); }
            return;
        }

        var shot = e.Args.FirstOrDefault(a => a.StartsWith("--screenshot=", StringComparison.Ordinal));
        if (shot != null)
        {
            ScreenshotDir = shot["--screenshot=".Length..];
            AccountStore.NoDisk = true;
            base.OnStartup(e);
            return;
        }

        // Одно окно лаунчера. Короткое ожидание нужно после установки и самообновления:
        // прежний процесс ещё может секунду-другую держать замок.
        single = new Mutex(false, "BattleLauncher.SingleInstance");
        bool got;
        try { got = single.WaitOne(4000); }
        catch (AbandonedMutexException) { got = true; }
        if (!got)
        {
            // Лаунчер уже работает (возможно, спрятан в трее): просим его показать окно и выходим
            try { using var ev = EventWaitHandle.OpenExisting(ShowEventName); AllowSetForegroundWindow(-1); ev.Set(); } catch { }
            Shutdown(); return;
        }
        try
        {
            showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, ShowEventName);
            var th = new Thread(() =>
            {
                while (showEvent.WaitOne())
                    Dispatcher.BeginInvoke(new Action(() => (this.MainWindow as BattleLauncher.MainWindow)?.ShowFromTray()));
            }) { IsBackground = true, Name = "show-window" };
            th.Start();
        }
        catch { /* без этого второй запуск просто ничего не покажет */ }

        // Остатки прошлой версии после самообновления — убираем при следующем запуске.
        SelfUpdate.CleanupLeftovers();
        _ = Task.Run(() => NativeInstaller.RemoveRetired());   // убранные плагины (Color Plus) удаляются сами

        // Скачанный файл предлагает поставить себя на компьютер (ярлыки, список приложений).
        // Из Microsoft Store это не нужно: там всё делает сам Store.
        if (!Packaged.IsPackaged)
        {
            if (SelfInstall.OfferInstall()) { Shutdown(); return; }
            SelfInstall.RefreshRegistry();
        }

        Boot.DecideTrayOnce();

        // --boot: запуск вместе с Windows. Если включено «Окружение» — плашка и экран загрузки, затем лаунчер остаётся в трее
        // (если трей включён) или выходит. Без «Окружения» — просто тихо встаёт в трей, окна нет.
        if (e.Args.Contains(Boot.Arg))
        {
            var cfg = Boot.Load();
            var list = Boot.Resolve(cfg);
            if (!cfg.Autostart || list.Count == 0)
            {
                if (!cfg.Tray) { Shutdown(); return; }
                StartInTray = true;
                base.OnStartup(e);
                return;
            }
            StartupUri = null!;
            base.OnStartup(e);
            var w = new BootWindow(list);
            w.Closed += (_, _) =>
            {
                if (!cfg.Tray) { Shutdown(); return; }
                StartInTray = true;
                var mw = new MainWindow();
                MainWindow = mw;
                mw.Show();   // окно спрячется само, как только загрузится
            };
            w.Show();
            return;
        }
        base.OnStartup(e);
    }
}
