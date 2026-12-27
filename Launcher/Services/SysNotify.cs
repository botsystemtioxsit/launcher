using System.Runtime.InteropServices;
using System.Windows.Interop;
using System.Windows.Threading;

namespace BattleLauncher;

// Системное уведомление Windows («пузырь» в углу экрана и в Центре уведомлений) о том, что вышло обновление.
// Ничего не ставит и не скачивает: только говорит. Нажатие на уведомление открывает лаунчер.
// Значок в трее появляется на время уведомления и сам убирается (Windows показывает «пузырь» только от значка).
static class SysNotify
{
    const int NIM_ADD = 0, NIM_MODIFY = 1, NIM_DELETE = 2;
    const uint NIF_MESSAGE = 1, NIF_ICON = 2, NIF_TIP = 4, NIF_INFO = 0x10;
    const uint NIIF_INFO = 1;
    const int WM_APP_NOTIFY = 0x8000 + 77, NIN_BALLOONUSERCLICK = 0x405;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct NOTIFYICONDATA
    {
        public int cbSize; public IntPtr hWnd; public uint uID; public uint uFlags; public uint uCallbackMessage; public IntPtr hIcon;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)] public string szTip;
        public uint dwState; public uint dwStateMask;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string szInfo;
        public uint uTimeoutOrVersion;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string szInfoTitle;
        public uint dwInfoFlags; public Guid guidItem; public IntPtr hBalloonIcon;
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern bool Shell_NotifyIcon(int msg, ref NOTIFYICONDATA data);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern uint ExtractIconEx(string file, int index, IntPtr[]? large, IntPtr[]? small, uint count);

    static HwndSource? src;
    static IntPtr icon;
    static bool added;
    static DispatcherTimer? remove;

    /// Вызывается, когда человек нажал на уведомление.
    public static Action? Clicked;

    static string Cut(string s, int n) => s.Length <= n ? s : s.Substring(0, n - 1) + "…";

    public static void Show(string title, string text)
    {
        try
        {
            if (src == null)
            {
                var p = new HwndSourceParameters("GhostShellLauncherNotify") { ParentWindow = new IntPtr(-3) /* HWND_MESSAGE */, Width = 0, Height = 0 };
                src = new HwndSource(p);
                src.AddHook((IntPtr h, int msg, IntPtr w, IntPtr l, ref bool handled) =>
                {
                    if (msg == WM_APP_NOTIFY && (l.ToInt64() & 0xFFFF) == NIN_BALLOONUSERCLICK) { handled = true; try { Clicked?.Invoke(); } catch { } }
                    return IntPtr.Zero;
                });
                var small = new IntPtr[1];
                if (!string.IsNullOrEmpty(Environment.ProcessPath) && ExtractIconEx(Environment.ProcessPath, 0, null, small, 1) > 0) icon = small[0];
            }
            var d = new NOTIFYICONDATA
            {
                hWnd = src.Handle, uID = 1, uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO, uCallbackMessage = WM_APP_NOTIFY, hIcon = icon,
                szTip = "Ghost Shell Launcher", szInfo = Cut(text, 250), szInfoTitle = Cut(title, 60), dwInfoFlags = NIIF_INFO,
            };
            d.cbSize = Marshal.SizeOf(d);
            if (!Shell_NotifyIcon(added ? NIM_MODIFY : NIM_ADD, ref d)) { added = false; if (!Shell_NotifyIcon(NIM_ADD, ref d)) return; }
            added = true;
            remove ??= new DispatcherTimer { Interval = TimeSpan.FromSeconds(25) };
            remove.Tick -= RemoveIcon;
            remove.Tick += RemoveIcon;
            remove.Stop();
            remove.Start();
        }
        catch { /* уведомление — приятное дополнение: нет его, остаётся сообщение в окне лаунчера */ }
    }

    static void RemoveIcon(object? s, EventArgs e)
    {
        remove?.Stop();
        try
        {
            if (src == null || !added) return;
            var d = new NOTIFYICONDATA { hWnd = src.Handle, uID = 1, szTip = "", szInfo = "", szInfoTitle = "" };
            d.cbSize = Marshal.SizeOf(d);
            Shell_NotifyIcon(NIM_DELETE, ref d);
        }
        catch { }
        added = false;
    }
}
