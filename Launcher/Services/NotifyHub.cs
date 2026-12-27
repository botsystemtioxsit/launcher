using System.IO;
using System.Text.Json;
using System.Windows.Threading;

namespace BattleLauncher;

// Общий почтовый ящик уведомлений Ghost Shell. Другие программы (Gram, Lock Screen PC Stats…) не показывают свои «пузыри»,
// а кладут маленький файл в папку %APPDATA%\BattleLauncher\notify — лаунчер, который работает в трее, подбирает его и показывает
// одним значком. Так все уведомления приходят из одного места, а настроить или выключить их можно в одном месте.
// Файл: {"app":"gram","title":"…","text":"…","launch":"gram"}  (launch — код программы из каталога, которую открыть по нажатию).
// Лишнее отбрасывается: размер, длина строк, частота; из файла ничего не исполняется — только показывается текст.
static class NotifyHub
{
    public static string Dir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher", "notify");

    static readonly Dictionary<string, string> Names = new()
    {
        ["gram"] = "Ghost Shell Gram",
        ["pcstats"] = "Lock Screen PC Stats",
        ["ghost-style"] = "Ghost Style",
        ["lockscreen"] = "Lock Screen Plus",
    };

    static DispatcherTimer? timer;
    static readonly Dictionary<string, List<DateTime>> recent = new();
    static Action<string>? launcher;

    /// Начинает слушать папку (раз в 2 секунды). openApp — открыть программу по коду из каталога.
    public static void Start(Action<string> openApp)
    {
        if (timer != null || AccountStore.NoDisk) return;
        launcher = openApp;
        try { Directory.CreateDirectory(Dir); } catch { return; }
        timer = new DispatcherTimer { Interval = TimeSpan.FromSeconds(2) };
        timer.Tick += (_, _) => Poll();
        timer.Start();
        Poll();
    }

    static string Clean(string? s, int max)
    {
        if (string.IsNullOrEmpty(s)) return "";
        var sb = new System.Text.StringBuilder(s.Length);
        foreach (var ch in s) if (!char.IsControl(ch) || ch == ' ') sb.Append(ch); else if (ch == '\n') sb.Append(' ');
        var t = sb.ToString().Trim();
        return t.Length <= max ? t : t.Substring(0, max - 1) + "…";
    }

    static bool IdOk(string s) => s.Length is >= 1 and <= 24 && s.All(c => c is >= 'a' and <= 'z' or >= '0' and <= '9' or '-');

    static void Poll()
    {
        string[] files;
        try { files = Directory.GetFiles(Dir, "*.json"); } catch { return; }
        foreach (var f in files.OrderBy(x => File.GetCreationTimeUtc(x)).Take(10))
        {
            try
            {
                var fi = new FileInfo(f);
                var old = DateTime.UtcNow - fi.CreationTimeUtc > TimeSpan.FromMinutes(10);
                string? json = null;
                if (!old && fi.Length <= 8192) json = File.ReadAllText(f);
                File.Delete(f);
                if (json == null) continue;
                using var doc = JsonDocument.Parse(json);
                var r = doc.RootElement;
                var app = Clean(r.TryGetProperty("app", out var a) ? a.GetString() : "", 24).ToLowerInvariant();
                if (!IdOk(app)) continue;
                var title = Clean(r.TryGetProperty("title", out var t) ? t.GetString() : "", 60);
                var text = Clean(r.TryGetProperty("text", out var x) ? x.GetString() : "", 250);
                var launch = Clean(r.TryGetProperty("launch", out var l) ? l.GetString() : "", 24).ToLowerInvariant();
                if (title.Length == 0 && text.Length == 0) continue;
                if (!Allowed(app)) continue;
                var head = Names.TryGetValue(app, out var nm) ? nm : app;
                var show = title.Length > 0 ? head + " · " + title : head;
                var open = IdOk(launch) ? launch : app;
                SysNotify.Show(show, text.Length > 0 ? text : title, () => launcher?.Invoke(open));
            }
            catch { try { File.Delete(f); } catch { } }
        }
    }

    // не больше 6 уведомлений в минуту от одной программы
    static bool Allowed(string app)
    {
        var now = DateTime.UtcNow;
        if (!recent.TryGetValue(app, out var l)) recent[app] = l = new List<DateTime>();
        l.RemoveAll(d => now - d > TimeSpan.FromMinutes(1));
        if (l.Count >= 6) return false;
        l.Add(now);
        return true;
    }
}
