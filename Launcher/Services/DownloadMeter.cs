using System.Net.Http;

namespace BattleLauncher;

// Счётчик скачивания для окна загрузок: сколько байт уже пришло и сколько всего. Очередь работает строго по одной операции,
// поэтому один общий счётчик на весь лаунчер достаточен: скачивающий цикл вызывает Begin (когда известен размер) и Add (на каждую порцию).
static class DownloadMeter
{
    static long done, total;
    static int active;

    public static long Done => Interlocked.Read(ref done);
    public static long Total => Interlocked.Read(ref total);
    public static bool Active => Volatile.Read(ref active) != 0;

    public static void Begin(long totalBytes)
    {
        Interlocked.Exchange(ref done, 0);
        Interlocked.Exchange(ref total, Math.Max(0, totalBytes));
        Volatile.Write(ref active, 1);
    }

    public static void Add(int n) => Interlocked.Add(ref done, n);

    public static void End() => Volatile.Write(ref active, 0);

    // 1,5 КБ / 12,4 МБ — коротко и понятно
    public static string Bytes(long b)
    {
        if (b < 1024) return b + " Б";
        if (b < 1024 * 1024) return (b / 1024.0).ToString("0.#") + " КБ";
        if (b < 1024L * 1024 * 1024) return (b / 1048576.0).ToString("0.#") + " МБ";
        return (b / 1073741824.0).ToString("0.##") + " ГБ";
    }

    public static string Speed(double bytesPerSecond) => Bytes((long)bytesPerSecond) + "/с";

    // Сколько осталось: «1 мин 20 с», «45 с», «—», если скорость пока неизвестна
    public static string Left(long remaining, double bytesPerSecond)
    {
        if (remaining <= 0 || bytesPerSecond < 1) return "—";
        var s = (int)Math.Ceiling(remaining / bytesPerSecond);
        if (s >= 3600) return $"{s / 3600} ч {s % 3600 / 60} мин";
        if (s >= 60) return $"{s / 60} мин {s % 60} с";
        return s + " с";
    }
}

// Размер файла в релизе: узнаём лёгким запросом (HEAD) и запоминаем. Пока ответа нет, в плитке стоит «…». Когда пришёл новый размер, окно перерисуется.
static class SizeProbe
{
    static readonly Dictionary<string, long> known = new();
    static readonly HashSet<string> asked = new();
    static readonly object gate = new();
    public static event Action? Updated;

    // Текст для плитки: «12,4 МБ», «…» (ещё спрашиваем) или «—» (размер узнать не удалось / адреса нет)
    public static string Text(string? url)
    {
        if (string.IsNullOrWhiteSpace(url) || !url.StartsWith("https://", StringComparison.OrdinalIgnoreCase)) return "—";
        lock (gate)
        {
            if (known.TryGetValue(url, out var v)) return v > 0 ? DownloadMeter.Bytes(v) : "—";
            if (asked.Add(url)) _ = Ask(url);
        }
        return "…";
    }

    static async Task Ask(string url)
    {
        long size = 0;
        try
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(15));
            using var req = new HttpRequestMessage(HttpMethod.Head, url);
            using var res = await Net.Http.SendAsync(req, HttpCompletionOption.ResponseHeadersRead, cts.Token);
            if (res.IsSuccessStatusCode) size = res.Content.Headers.ContentLength ?? 0;
        }
        catch { /* нет связи — размер просто не покажем */ }
        lock (gate) known[url] = size;
        Updated?.Invoke();
    }
}
