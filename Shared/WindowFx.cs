using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;

namespace GhostShellUi;

// Прозрачный фон окон «как в Windows 11»: слюда (Mica) или акрил под тёмной подложкой окна.
// Настройка общая для лаунчера, плагинов и Ghost Style: %APPDATA%\BattleLauncher\appearance.json
// { "Backdrop": "mica" | "acrylic" | "none", "Opacity": 40..100 }  (Opacity — насколько плотна подложка окна: 100 = сплошная).
// Работает на Windows 11 22H2 (сборка 22621) и новее; на старых системах и при любом сбое окно остаётся обычным тёмным.
public static class WindowFx
{
    public sealed class Config { public string Backdrop { get; set; } = "mica"; public int Opacity { get; set; } = 82; }

    static readonly string FilePath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher", "appearance.json");
    static readonly List<WeakReference<Window>> windows = new();
    static Color baseBg = Color.FromRgb(0x20, 0x20, 0x20);
    static bool baseCaptured;

    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
    [DllImport("dwmapi.dll")] static extern int DwmExtendFrameIntoClientArea(IntPtr hwnd, ref Margins m);
    [StructLayout(LayoutKind.Sequential)] struct Margins { public int L, R, T, B; }

    public static bool Supported => Environment.OSVersion.Version.Build >= 22621;

    public static Config Load()
    {
        try
        {
            if (File.Exists(FilePath))
            {
                var c = JsonSerializer.Deserialize<Config>(File.ReadAllText(FilePath)) ?? new Config();
                c.Backdrop = c.Backdrop is "mica" or "acrylic" or "none" ? c.Backdrop : "mica";
                c.Opacity = Math.Clamp(c.Opacity, 40, 100);
                return c;
            }
        }
        catch { }
        return new Config();
    }

    public static void Save(Config c)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
            var tmp = FilePath + ".tmp";
            File.WriteAllText(tmp, JsonSerializer.Serialize(c));
            File.Move(tmp, FilePath, true);
        }
        catch { }
    }

    // Подключить окно: подложка применяется, когда у окна появился настоящий HWND, и при каждой смене настройки.
    public static void Attach(Window w)
    {
        windows.Add(new WeakReference<Window>(w));
        w.SourceInitialized += (_, _) => Apply(w);
        if (new WindowInteropHelper(w).Handle != IntPtr.Zero) Apply(w);
    }

    public static void ApplyAll()
    {
        foreach (var r in windows.ToList()) { if (r.TryGetTarget(out var w)) Apply(w); else windows.Remove(r); }
    }

    static void Apply(Window w)
    {
        try
        {
            var hwnd = new WindowInteropHelper(w).Handle;
            if (hwnd == IntPtr.Zero) return;
            var cfg = Load();
            if (!baseCaptured && Application.Current?.TryFindResource("BgSolid") is SolidColorBrush b0) { baseBg = b0.Color; baseCaptured = true; }
            int dark = 1; DwmSetWindowAttribute(hwnd, 20, ref dark, sizeof(int));          // тёмная рамка
            bool on = Supported && cfg.Backdrop != "none";
            var src = HwndSource.FromHwnd(hwnd);
            if (on)
            {
                int type = cfg.Backdrop == "acrylic" ? 3 : 2;                              // DWMWA_SYSTEMBACKDROP_TYPE: 2 слюда, 3 акрил
                DwmSetWindowAttribute(hwnd, 38, ref type, sizeof(int));
                var m = new Margins { L = -1, R = -1, T = -1, B = -1 };
                DwmExtendFrameIntoClientArea(hwnd, ref m);
                if (src?.CompositionTarget != null) src.CompositionTarget.BackgroundColor = Colors.Transparent;
                SetBg(Color.FromArgb((byte)Math.Round(255 * cfg.Opacity / 100.0), baseBg.R, baseBg.G, baseBg.B));
            }
            else
            {
                int none = 1; DwmSetWindowAttribute(hwnd, 38, ref none, sizeof(int));
                var m = new Margins(); DwmExtendFrameIntoClientArea(hwnd, ref m);
                if (src?.CompositionTarget != null) src.CompositionTarget.BackgroundColor = baseBg;
                SetBg(baseBg);
            }
        }
        catch { }
    }

    static void SetBg(Color c)
    {
        if (Application.Current == null) return;
        Application.Current.Resources["Bg"] = new SolidColorBrush(c);
    }
}
