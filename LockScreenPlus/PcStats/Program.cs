using System.Globalization;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Drawing;
using System.Windows.Forms;
using LibreHardwareMonitor.Hardware;

namespace PcStats;

internal static class Program
{
    private const int Port = 47821;

    // ---------- работа в трее (как «голосовой режим»: запускается сам вместе с Windows, окна нет) ----------
    private static readonly object LogLock = new();
    private static readonly List<string> Recent = new();
    private static string status = "Запускаюсь…";
    private static string LogDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GhostShell", "PcStats");
    private static string LogFile => Path.Combine(LogDir, "log.txt");
    private const string TaskName = "Ghost Shell Lock Screen PC Stats";

    /// Строка в журнал (раньше — в окно консоли). Файл не растёт бесконечно.
    internal static void Log(string line = "")
    {
        if (line.Length == 0) return;
        lock (LogLock)
        {
            Recent.Add(DateTime.Now.ToString("HH:mm:ss") + "  " + line);
            if (Recent.Count > 200) Recent.RemoveAt(0);
            try
            {
                Directory.CreateDirectory(LogDir);
                if (File.Exists(LogFile) && new FileInfo(LogFile).Length > 200_000) File.Delete(LogFile);
                File.AppendAllText(LogFile, Recent[^1] + Environment.NewLine);
            }
            catch { /* журнал — приятное дополнение */ }
        }
    }

    // Уведомления идут через Ghost Shell Launcher (он работает в трее и показывает их одним значком).
    // Нет запущенного лаунчера — показываем своё, как раньше.
    private static void Notify(string title, string text, ToolTipIcon icon)
    {
        try
        {
            if (Mutex.TryOpenExisting("BattleLauncher.SingleInstance", out var m))
            {
                m.Dispose();
                string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher", "notify");
                Directory.CreateDirectory(dir);
                string tmp = Path.Combine(dir, Guid.NewGuid().ToString("N") + ".tmp");
                File.WriteAllText(tmp, System.Text.Json.JsonSerializer.Serialize(new { app = "pcstats", title, text }));
                File.Move(tmp, Path.ChangeExtension(tmp, ".json"));
                return;
            }
        }
        catch { /* не вышло передать лаунчеру — покажем сами */ }
        tray?.ShowBalloonTip(8000, title, text, icon);
    }

    // ---------- связь с Ghost Shell Launcher ----------
    // Программа работает с правами администратора (датчики), а лаунчер — обычный процесс: события и мьютексы друг другу они не видят.
    // Поэтому через папку %APPDATA%\BattleLauncher: раз в секунду пишем «я жив» (pcstats-alive.txt), а лаунчер перед обновлением
    // кладёт pcstats-quit.txt — увидев его, программа выходит.
    private static string LinkDir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher");
    private static System.Threading.Timer? linkTimer;

    private static void StartLauncherLink()
    {
        string alive = Path.Combine(LinkDir, "pcstats-alive.txt");
        string quit = Path.Combine(LinkDir, "pcstats-quit.txt");
        try { Directory.CreateDirectory(LinkDir); File.Delete(quit); } catch { }
        linkTimer = new System.Threading.Timer(_ =>
        {
            try
            {
                File.WriteAllText(alive, DateTime.UtcNow.Ticks.ToString());
                if (File.Exists(quit))
                {
                    File.Delete(quit);
                    try { File.Delete(alive); } catch { }
                    ui?.Send(__ => { if (tray != null) tray.Visible = false; }, null);
                    Environment.Exit(0);
                }
            }
            catch { /* нет папки или доступа — лаунчер просто не увидит, что мы работаем */ }
        }, null, 0, 1000);
    }

    private static Icon AppIcon()
    {
        try { return Icon.ExtractAssociatedIcon(Environment.ProcessPath ?? Application.ExecutablePath) ?? SystemIcons.Application; }
        catch { return SystemIcons.Application; }
    }

    private static NotifyIcon? tray;
    private static ToolStripMenuItem? statusItem;

    private static SynchronizationContext? ui;

    private static void SetStatus(string text)
    {
        if (text == status) return;
        status = text;
        Log(text);
        // значок и меню живут в потоке окна, а состояние меняет рабочий поток — передаём в поток окна
        ui?.Post(_ =>
        {
            try
            {
                if (statusItem != null) statusItem.Text = text;
                string tip = "Lock Screen PC Stats — " + text;
                if (tray != null) tray.Text = tip.Length > 127 ? tip[..126] : tip;
            }
            catch { }
        }, null);
    }

    // Запуск вместе с Windows: задача планировщика «при входе» с наивысшими правами — датчикам нужен администратор,
    // а такой запуск идёт без окна «Разрешить?» при каждом входе. Включается сам при первом запуске; выключить можно в меню значка.
    private static bool AutostartOn()
    {
        try { return Schtasks("/Query /TN \"" + TaskName + "\"") == 0; } catch { return false; }
    }

    private static void SetAutostart(bool on)
    {
        try
        {
            if (on)
            {
                string exe = Environment.ProcessPath ?? Application.ExecutablePath;
                Schtasks("/Create /TN \"" + TaskName + "\" /TR \"\\\"" + exe + "\\\" --no-update\" /SC ONLOGON /RL HIGHEST /F");
            }
            else Schtasks("/Delete /TN \"" + TaskName + "\" /F");
        }
        catch (Exception e) { Log("Не удалось изменить автозапуск: " + e.Message); }
    }

    private static int Schtasks(string args)
    {
        var psi = new System.Diagnostics.ProcessStartInfo("schtasks.exe", args) { CreateNoWindow = true, UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true };
        using var p = System.Diagnostics.Process.Start(psi)!;
        p.StandardOutput.ReadToEnd(); p.StandardError.ReadToEnd();
        p.WaitForExit(15000);
        return p.ExitCode;
    }

    private static void Crash(string where, Exception? e)
    {
        try
        {
            Directory.CreateDirectory(LogDir);
            File.AppendAllText(Path.Combine(LogDir, "crash.txt"), DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + where + Environment.NewLine + e + Environment.NewLine + Environment.NewLine);
            Log("Ошибка (" + where + "): " + (e?.Message ?? "?"));
        }
        catch { }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        AppDomain.CurrentDomain.UnhandledException += (_, ev) => Crash("неперехваченная ошибка", ev.ExceptionObject as Exception);
        TaskScheduler.UnobservedTaskException += (_, ev) => { Crash("ошибка в фоновой задаче", ev.Exception); ev.SetObserved(); };
        try { return Run(args); }
        catch (Exception e)
        {
            Crash("запуск", e);
            return 2;
        }
    }

    private static int Run(string[] args)
    {
        // одна копия: второй запуск молча выходит (значок в трее уже есть)
        using var single = new Mutex(true, "Local\\GhostShellLockScreenPcStats", out bool first);
        if (!first) return 0;
        SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        statusItem = new ToolStripMenuItem(status) { Enabled = false };
        var autostart = new ToolStripMenuItem("Запускать вместе с Windows") { CheckOnClick = true };
        var showLog = new ToolStripMenuItem("Открыть журнал");
        var exit = new ToolStripMenuItem("Выйти");
        var menu = new ContextMenuStrip();
        menu.Items.AddRange(new ToolStripItem[] { statusItem, new ToolStripSeparator(), autostart, showLog, new ToolStripSeparator(), exit });
        tray = new NotifyIcon { Icon = AppIcon(), Text = "Lock Screen PC Stats", ContextMenuStrip = menu, Visible = true };
        ui = SynchronizationContext.Current;
        autostart.Checked = AutostartOn();
        autostart.Click += (_, _) =>
        {
            SetAutostart(autostart.Checked);
            try { Directory.CreateDirectory(LogDir); string offf = Path.Combine(LogDir, "autostart-off"); if (autostart.Checked) File.Delete(offf); else File.WriteAllText(offf, "1"); } catch { }
        };
        showLog.Click += (_, _) =>
        {
            try { Directory.CreateDirectory(LogDir); if (!File.Exists(LogFile)) File.WriteAllText(LogFile, "Журнал пуст."); System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(LogFile) { UseShellExecute = true }); }
            catch (Exception e) { MessageBox.Show(e.Message, "Lock Screen PC Stats"); }
        };
        exit.Click += (_, _) => { tray.Visible = false; Environment.Exit(0); };
        tray.DoubleClick += (_, _) => showLog.PerformClick();

        // первый запуск: сразу включаем автозапуск (человек один раз запустил — дальше работает сам), но только один раз:
        // если потом выключили в меню, обратно само не включится
        string marker = Path.Combine(LogDir, "autostart-decided");
        string off = Path.Combine(LogDir, "autostart-off");
        if (!File.Exists(marker))
        {
            try { Directory.CreateDirectory(LogDir); File.WriteAllText(marker, "1"); } catch { }
            Notify("Lock Screen PC Stats работает", "Значок в трее. Запускается сам вместе с Windows; выключить — правой кнопкой по значку.", ToolTipIcon.Info);
        }
        // Задача «при входе» создаётся (и чинится: пропала или указывает на другую копию программы), пока человек сам её не выключил.
        // Запускаем в фоне: вызов планировщика занимает доли секунды. Так же лаунчер запускает программу без окна «Разрешить?».
        if (!File.Exists(off) && !args.Contains("--no-autostart"))
            Task.Run(() => { SetAutostart(true); ui?.Post(_ => autostart.Checked = AutostartOn(), null); });

        StartLauncherLink();
        var worker = new Thread(() => { try { Work(args); } catch (Exception e) { Crash("рабочий поток", e); SetStatus("ошибка — смотрите журнал"); } }) { IsBackground = true, Name = "pcstats" };
        worker.Start();
        Application.Run();
        return 0;
    }

    private static void Work(string[] args)
    {
        Log("Lock Screen PC Stats — данные компьютера на экран телефона");
        Log("Телефон — кабелем: «USB-модем» или «Отладка по USB».");

        IPAddress? fixedTarget = null;
        if (args.Length > 0 && IPAddress.TryParse(args[0], out var ip))
        {
            fixedTarget = ip;
            Log("Адрес телефона задан вручную: " + ip);
        }

        var pc = new Computer { IsCpuEnabled = true, IsGpuEnabled = true, IsMemoryEnabled = true, IsMotherboardEnabled = true, IsStorageEnabled = true };
        try
        {
            pc.Open();
        }
        catch (Exception e)
        {
            Log("Не удалось открыть датчики: " + e.Message + " (нужен запуск от имени администратора)");
            SetStatus("не открылись датчики — запустите от имени администратора");
            Notify("Lock Screen PC Stats", "Не удалось открыть датчики. Запустите программу от имени администратора.", ToolTipIcon.Error);
            return;
        }

        var fpsMeter = new FpsMeter();
        if (!fpsMeter.Start() && fpsMeter.Status.Length > 0)
        {
            Log(fpsMeter.Status);
        }
        var net = new NetMeter();
        using var udp = new UdpClient();
        string host = Sanitize(Environment.MachineName, 40);
        bool waitingShown = false;
        string lastMode = "";
        var adb = new Adb();
        if (!args.Contains("--no-update"))
        {
            Task.Run(() => Updater.RunOnce(adb));
        }
        SetStatus("жду телефон (кабель + «USB-модем» или «Отладка по USB»)");

        while (true)
        {
            try
            {
                var s = Read(pc);
                s.Net = net.Sample();
                var f = fpsMeter.Snapshot();
                if (f != null)
                {
                    s.Fps = f.Value.Fps;
                    s.Fps1 = f.Value.Low;
                    s.Ft = f.Value.Ft;
                    s.Game = f.Value.Game;
                }
                byte[] b = Encoding.UTF8.GetBytes(ToJson(host, s));
                var target = fixedTarget ?? FindPhone();
                string mode;
                if (target != null)
                {
                    udp.Send(b, b.Length, new IPEndPoint(target, Port));
                    mode = "USB-модем, " + target;
                }
                else if (adb.TrySend(b))
                {
                    mode = "отладка по USB";
                }
                else
                {
                    if (!waitingShown)
                    {
                        Log(adb.Status);
                        waitingShown = true;
                    }
                    if (lastMode.Length > 0) SetStatus("телефон отключён — жду");
                    lastMode = "";
                    Thread.Sleep(2000);
                    continue;
                }
                waitingShown = false;
                if (mode != lastMode)
                {
                    SetStatus("телефон подключён: " + mode);
                    lastMode = mode;
                }
            }
            catch (SocketException)
            {
                lastMode = "";
            }
            catch (Exception e)
            {
                Log("Ошибка: " + e.Message);
            }
            Thread.Sleep(1000);
        }
    }

    // Телефон в режиме «USB-модем» — это шлюз сети, созданной кабелем (у Android обычно 192.168.42.129).
    private static IPAddress? FindPhone()
    {
        IPAddress? any = null;
        foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
        {
            if (nic.OperationalStatus != OperationalStatus.Up || nic.NetworkInterfaceType == NetworkInterfaceType.Loopback)
            {
                continue;
            }
            string d = (nic.Description + " " + nic.Name).ToLowerInvariant();
            bool rndis = d.Contains("rndis") || d.Contains("remote ndis") || d.Contains("android") || d.Contains("usb") || d.Contains("samsung");
            foreach (var gw in nic.GetIPProperties().GatewayAddresses)
            {
                if (gw.Address.AddressFamily != AddressFamily.InterNetwork || gw.Address.Equals(IPAddress.Any))
                {
                    continue;
                }
                var bytes = gw.Address.GetAddressBytes();
                bool tether = bytes[0] == 192 && bytes[1] == 168 && bytes[2] == 42;
                if (rndis || tether)
                {
                    return gw.Address;
                }
            }
        }
        return any;
    }

    private sealed class Snap
    {
        public string CpuName = "", GpuName = "";
        public double? CpuT, CpuL, GpuT, GpuL, RamU, RamT, CpuW;
        public double? CpuClk, GpuW, GpuClk, VramU, VramT, Fan, DiskT, DiskU, Fps, Fps1, Ft;
        public (double Down, double Up)? Net;
        public string Game = "";
    }

    private static Snap Read(Computer pc)
    {
        var s = new Snap();
        double? coreMax = null, coreAvg = null, pkg = null;
        double clkSum = 0;
        int clkN = 0;
        double? fan = null;
        foreach (var hw in pc.Hardware)
        {
            hw.Update();
            foreach (var sub in hw.SubHardware)
            {
                sub.Update();
            }
            switch (hw.HardwareType)
            {
                case HardwareType.Cpu:
                    s.CpuName = Sanitize(hw.Name, 60);
                    foreach (var x in hw.Sensors)
                    {
                        if (x.Value is not float v || float.IsNaN(v)) continue;
                        string n = x.Name;
                        if (x.SensorType == SensorType.Temperature)
                        {
                            if (n.Contains("Package", StringComparison.OrdinalIgnoreCase) || n.Contains("Tctl", StringComparison.OrdinalIgnoreCase) || n.Contains("Tdie", StringComparison.OrdinalIgnoreCase)) pkg ??= v;
                            else if (n.Contains("Max", StringComparison.OrdinalIgnoreCase)) coreMax ??= v;
                            else if (n.Contains("Average", StringComparison.OrdinalIgnoreCase)) coreAvg ??= v;
                            else if (n.StartsWith("Core", StringComparison.OrdinalIgnoreCase)) coreMax = Math.Max(coreMax ?? v, v);
                        }
                        else if (x.SensorType == SensorType.Load && n.Equals("CPU Total", StringComparison.OrdinalIgnoreCase))
                        {
                            s.CpuL = v;
                        }
                        else if (x.SensorType == SensorType.Power && n.Contains("Package", StringComparison.OrdinalIgnoreCase))
                        {
                            s.CpuW = v;
                        }
                        else if (x.SensorType == SensorType.Clock && n.StartsWith("Core #", StringComparison.OrdinalIgnoreCase) && v > 100)
                        {
                            clkSum += v;
                            clkN++;
                        }
                    }
                    break;
                case HardwareType.GpuNvidia:
                case HardwareType.GpuAmd:
                case HardwareType.GpuIntel:
                    if (s.GpuName.Length > 0 && hw.HardwareType == HardwareType.GpuIntel) break; // встроенную видеокарту не показываем, если есть дискретная
                    s.GpuName = Sanitize(hw.Name, 60);
                    s.GpuT = null;
                    s.GpuL = null;
                    foreach (var x in hw.Sensors)
                    {
                        if (x.Value is not float v || float.IsNaN(v)) continue;
                        if (x.SensorType == SensorType.Temperature && s.GpuT == null && x.Name.Contains("Core", StringComparison.OrdinalIgnoreCase)) s.GpuT = v;
                        else if (x.SensorType == SensorType.Temperature && s.GpuT == null) s.GpuT = v;
                        else if (x.SensorType == SensorType.Load && x.Name.Equals("GPU Core", StringComparison.OrdinalIgnoreCase)) s.GpuL = v;
                        else if (x.SensorType == SensorType.Power && s.GpuW == null) s.GpuW = v;
                        else if (x.SensorType == SensorType.Clock && x.Name.Equals("GPU Core", StringComparison.OrdinalIgnoreCase)) s.GpuClk = v;
                        else if (x.SensorType == SensorType.SmallData && x.Name.Equals("GPU Memory Used", StringComparison.OrdinalIgnoreCase)) s.VramU = v / 1024.0;
                        else if (x.SensorType == SensorType.SmallData && x.Name.Equals("GPU Memory Total", StringComparison.OrdinalIgnoreCase)) s.VramT = v / 1024.0;
                        else if (x.SensorType == SensorType.Fan && fan == null && v > 0) fan = v;
                    }
                    break;
                case HardwareType.Storage:
                    if (s.DiskT == null)
                    {
                        foreach (var x in hw.Sensors)
                        {
                            if (x.SensorType == SensorType.Temperature && x.Value is float v && !float.IsNaN(v))
                            {
                                s.DiskT = v;
                                break;
                            }
                        }
                    }
                    break;
                case HardwareType.Motherboard:
                    foreach (var sub in hw.SubHardware)
                    {
                        foreach (var x in sub.Sensors)
                        {
                            if (x.SensorType == SensorType.Fan && fan == null && x.Value is float v && !float.IsNaN(v) && v > 0) fan = v;
                        }
                    }
                    break;
                case HardwareType.Memory:
                    double? used = null, avail = null;
                    foreach (var x in hw.Sensors)
                    {
                        if (x.Value is not float v || float.IsNaN(v) || x.SensorType != SensorType.Data) continue;
                        if (x.Name.Equals("Memory Used", StringComparison.OrdinalIgnoreCase)) used = v;
                        else if (x.Name.Equals("Memory Available", StringComparison.OrdinalIgnoreCase)) avail = v;
                    }
                    if (used != null && avail != null)
                    {
                        s.RamU = used;
                        s.RamT = used + avail;
                    }
                    break;
            }
        }
        s.CpuT = pkg ?? coreMax ?? coreAvg;
        if (clkN > 0) s.CpuClk = clkSum / clkN;
        s.Fan = fan;
        try
        {
            var d = new DriveInfo(Path.GetPathRoot(Environment.SystemDirectory)!);
            s.DiskU = 100.0 * (d.TotalSize - d.TotalFreeSpace) / d.TotalSize;
        }
        catch
        {
        }
        return s;
    }

    private static string ToJson(string host, Snap s)
    {
        var sb = new StringBuilder("{\"v\":1");
        sb.Append(",\"host\":\"").Append(Esc(host)).Append('"');
        sb.Append(",\"cpuName\":\"").Append(Esc(s.CpuName)).Append('"');
        sb.Append(",\"gpuName\":\"").Append(Esc(s.GpuName)).Append('"');
        Num(sb, "cpuT", s.CpuT); Num(sb, "cpuL", s.CpuL); Num(sb, "cpuW", s.CpuW);
        Num(sb, "gpuT", s.GpuT); Num(sb, "gpuL", s.GpuL);
        Num(sb, "ramU", s.RamU); Num(sb, "ramT", s.RamT);
        Num(sb, "cpuClk", s.CpuClk); Num(sb, "gpuW", s.GpuW); Num(sb, "gpuClk", s.GpuClk);
        Num(sb, "vramU", s.VramU); Num(sb, "vramT", s.VramT); Num(sb, "fan", s.Fan);
        Num(sb, "diskT", s.DiskT); Num(sb, "diskU", s.DiskU);
        if (s.Net != null) { Num(sb, "netD", s.Net.Value.Down); Num(sb, "netU", s.Net.Value.Up); }
        Num(sb, "fps", s.Fps); Num(sb, "fps1", s.Fps1); Num(sb, "ft", s.Ft);
        if (s.Game.Length > 0) sb.Append(",\"game\":\"").Append(Esc(Sanitize(s.Game, 40))).Append('"');
        long up = Environment.TickCount64 / 60000;
        sb.Append(",\"uptime\":\"").Append(up / 60).Append(" ч ").Append(up % 60).Append(" мин\"");
        return sb.Append('}').ToString();
    }

    private static void Num(StringBuilder sb, string k, double? v)
    {
        if (v == null || double.IsNaN(v.Value)) return;
        sb.Append(",\"").Append(k).Append("\":").Append(v.Value.ToString("0.#", CultureInfo.InvariantCulture));
    }

    private sealed class NetMeter
    {
        private long lastIn, lastOut;
        private DateTime lastAt = DateTime.MinValue;

        public (double Down, double Up)? Sample()
        {
            long i = 0, o = 0;
            foreach (var nic in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (nic.OperationalStatus != OperationalStatus.Up || nic.NetworkInterfaceType == NetworkInterfaceType.Loopback || nic.NetworkInterfaceType == NetworkInterfaceType.Tunnel) continue;
                try
                {
                    var st = nic.GetIPv4Statistics();
                    i += st.BytesReceived;
                    o += st.BytesSent;
                }
                catch
                {
                }
            }
            var now = DateTime.UtcNow;
            (double, double)? r = null;
            if (lastAt != DateTime.MinValue && i >= lastIn && o >= lastOut)
            {
                double sec = Math.Max(0.2, (now - lastAt).TotalSeconds);
                r = ((i - lastIn) * 8 / 1e6 / sec, (o - lastOut) * 8 / 1e6 / sec);
            }
            lastIn = i;
            lastOut = o;
            lastAt = now;
            return r;
        }
    }

    private static string Fmt(double? v) => v == null ? "—" : v.Value.ToString("0.#", CultureInfo.InvariantCulture);

    private static string Esc(string s) => s.Replace("\\", "").Replace("\"", "");

    private static string Sanitize(string s, int max)
    {
        var sb = new StringBuilder();
        foreach (char c in s)
        {
            if (sb.Length >= max) break;
            sb.Append(c < 32 || c == 127 ? ' ' : c);
        }
        return sb.ToString().Trim();
    }
}
