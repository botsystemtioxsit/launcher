using System.Runtime.InteropServices;
using System.Windows.Interop;
using System.Windows.Threading;

namespace BattleLauncher;

// Значок лаунчера в области уведомлений (трей) и системные уведомления Windows («пузырь» в углу экрана и в Центре уведомлений).
// Пока лаунчер работает в трее, значок стоит постоянно: нажатие открывает окно, правая кнопка — меню
// («Открыть», «Работать в трее», «Выйти»), а все уведомления (о новых версиях и от других программ Ghost Shell) идут отсюда.
// Ничего не ставит и не скачивает: только говорит. Если трей выключен — значок появляется на время уведомления и сам убирается.
static class SysNotify
{
    const int NIM_ADD = 0, NIM_MODIFY = 1, NIM_DELETE = 2;
    const uint NIF_MESSAGE = 1, NIF_ICON = 2, NIF_TIP = 4, NIF_INFO = 0x10;
    const uint NIIF_INFO = 1;
    const int WM_APP_NOTIFY = 0x8000 + 77, NIN_BALLOONUSERCLICK = 0x405;
    const int WM_LBUTTONUP = 0x202, WM_LBUTTONDBLCLK = 0x203, WM_RBUTTONUP = 0x205;
    const uint MF_STRING = 0, MF_CHECKED = 8, MF_SEPARATOR = 0x800;
    const uint TPM_RETURNCMD = 0x100, TPM_RIGHTBUTTON = 2, TPM_BOTTOMALIGN = 0x20;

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
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern bool Shell_NotifyIcon(int msg, ref NOTIFYICONDATA data);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern uint ExtractIconEx(string file, int index, IntPtr[]? large, IntPtr[]? small, uint count);
    [DllImport("user32.dll")] static extern IntPtr CreatePopupMenu();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool AppendMenu(IntPtr menu, uint flags, UIntPtr id, string? text);
    [DllImport("user32.dll")] static extern bool DestroyMenu(IntPtr menu);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern int TrackPopupMenu(IntPtr menu, uint flags, int x, int y, int reserved, IntPtr hwnd, IntPtr rc);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern uint RegisterWindowMessage(string name);

    static HwndSource? src;
    static IntPtr icon;
    static bool added;
    static DispatcherTimer? remove;
    static uint taskbarCreated;

    /// Трей включён: значок стоит постоянно и меню работает.
    public static bool TrayActive { get; private set; }

    /// Действия значка (задаёт окно лаунчера): открыть окно, узнать/переключить «Работать в трее», выйти совсем.
    public static Action? Open, Exit;
    public static Func<bool>? TrayOnLogin;
    public static Action<bool>? SetTrayOnLogin;

    /// Вызывается, когда человек нажал на уведомление без своего действия (по умолчанию — открыть окно).
    public static Action? Clicked;
    static Action? lastClick;

    static string Cut(string s, int n) => s.Length <= n ? s : s.Substring(0, n - 1) + "…";

    static void Ensure()
    {
        if (src != null) return;
        var p = new HwndSourceParameters("GhostShellLauncherNotify") { ParentWindow = new IntPtr(-3) /* HWND_MESSAGE */, Width = 0, Height = 0 };
        src = new HwndSource(p);
        taskbarCreated = RegisterWindowMessage("TaskbarCreated");
        src.AddHook((IntPtr h, int msg, IntPtr w, IntPtr l, ref bool handled) =>
        {
            if (taskbarCreated != 0 && (uint)msg == taskbarCreated)
            {
                // Проводник перезапустился — значок пропал вместе с ним, возвращаем
                added = false;
                if (TrayActive) AddIcon("Ghost Shell Launcher");
            }
            else if (msg == WM_APP_NOTIFY)
            {
                var ev = (int)(l.ToInt64() & 0xFFFF);
                if (ev == NIN_BALLOONUSERCLICK) { handled = true; Run(lastClick ?? Clicked ?? Open); lastClick = null; }
                else if (TrayActive && (ev == WM_LBUTTONUP || ev == WM_LBUTTONDBLCLK)) { handled = true; Run(Open); }
                else if (TrayActive && ev == WM_RBUTTONUP) { handled = true; ShowMenu(); }
            }
            return IntPtr.Zero;
        });
        var small = new IntPtr[1];
        if (!string.IsNullOrEmpty(Environment.ProcessPath) && ExtractIconEx(Environment.ProcessPath, 0, null, small, 1) > 0) icon = small[0];
    }

    static void Run(Action? a) { try { a?.Invoke(); } catch { } }

    static bool AddIcon(string tip)
    {
        var d = new NOTIFYICONDATA { hWnd = src!.Handle, uID = 1, uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP, uCallbackMessage = WM_APP_NOTIFY, hIcon = icon, szTip = Cut(tip, 120), szInfo = "", szInfoTitle = "" };
        d.cbSize = Marshal.SizeOf(d);
        added = Shell_NotifyIcon(NIM_ADD, ref d);
        return added;
    }

    /// Ставит постоянный значок в трей (окно можно закрывать — лаунчер останется работать и присылать уведомления).
    public static void StartTray()
    {
        try
        {
            Ensure();
            remove?.Stop();
            TrayActive = true;
            if (!added) AddIcon("Ghost Shell Launcher");
        }
        catch { TrayActive = false; }
    }

    /// Убирает постоянный значок (трей выключили или лаунчер закрывается).
    public static void StopTray()
    {
        TrayActive = false;
        RemoveIcon(null, EventArgs.Empty);
    }

    static void ShowMenu()
    {
        var menu = CreatePopupMenu();
        try
        {
            AppendMenu(menu, MF_STRING, new UIntPtr(1u), Loc.T("Открыть Ghost Shell Launcher"));
            AppendMenu(menu, MF_SEPARATOR, UIntPtr.Zero, null);
            AppendMenu(menu, MF_STRING | ((TrayOnLogin?.Invoke() ?? true) ? MF_CHECKED : 0), new UIntPtr(2u), Loc.T("Работать в трее (запускать вместе с Windows)"));
            AppendMenu(menu, MF_SEPARATOR, UIntPtr.Zero, null);
            AppendMenu(menu, MF_STRING, new UIntPtr(3u), Loc.T("Закрыть лаунчер совсем"));
            GetCursorPos(out var pt);
            SetForegroundWindow(src!.Handle);   // иначе меню не закроется нажатием мимо
            var cmd = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN, pt.X, pt.Y, 0, src.Handle, IntPtr.Zero);
            if (cmd == 1) Run(Open);
            else if (cmd == 2) Run(() => SetTrayOnLogin?.Invoke(!(TrayOnLogin?.Invoke() ?? true)));
            else if (cmd == 3) Run(Exit);
        }
        finally { DestroyMenu(menu); }
    }

    /// Показывает системное уведомление. onClick — что сделать при нажатии на него (по умолчанию открывается окно лаунчера).
    public static void Show(string title, string text, Action? onClick = null)
    {
        try
        {
            Ensure();
            lastClick = onClick;
            var d = new NOTIFYICONDATA
            {
                hWnd = src!.Handle, uID = 1, uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO, uCallbackMessage = WM_APP_NOTIFY, hIcon = icon,
                szTip = "Ghost Shell Launcher", szInfo = Cut(text, 250), szInfoTitle = Cut(title, 60), dwInfoFlags = NIIF_INFO,
            };
            d.cbSize = Marshal.SizeOf(d);
            if (!Shell_NotifyIcon(added ? NIM_MODIFY : NIM_ADD, ref d)) { added = false; if (!Shell_NotifyIcon(NIM_ADD, ref d)) return; }
            added = true;
            if (TrayActive) return;   // значок постоянный — убирать не нужно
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
            if (src == null || !added || TrayActive && s is DispatcherTimer) return;
            var d = new NOTIFYICONDATA { hWnd = src.Handle, uID = 1, szTip = "", szInfo = "", szInfoTitle = "" };
            d.cbSize = Marshal.SizeOf(d);
            Shell_NotifyIcon(NIM_DELETE, ref d);
        }
        catch { }
        added = false;
    }
}
