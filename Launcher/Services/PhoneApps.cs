using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace BattleLauncher;

// Android-приложения проекта, которые лаунчер ставит и обновляет на телефоне по кабелю (отладка по USB, adb).
// Новое приложение = одна строка в списке All (пакет, где лежит релиз и где в репозитории лежит build.gradle с версией).
// Kind: "apk" — приложение Android (ставится по кабелю), "web" — страница-приложение (файл .html, открывается в браузере телефона).
// Category — раздел во вкладке «Телефон»: net / screen / ai / launcher / game / other.
record PhoneApp(string Id, string Name, string Package, string Repo, string Tag, string Asset, string GradlePath,
    string Desc = "", string Category = "other", string Kind = "apk");

record PhoneState(PhoneApp App, string Installed, string Latest)
{
    public bool IsInstalled => Installed.Length > 0;
    // Стоит на телефоне, а какая версия новее — узнать нельзя (у приложения нет файла версии в репозитории)
    public bool Unknown => IsInstalled && Latest.Length == 0;
    public bool HasUpdate => Latest.Length > 0 && (!IsInstalled || Net.CompareVersions(Installed, Latest) < 0);
}

record PhoneDevice(string Serial, string State);

record PhoneInstall(bool Ok, string Text, bool SignatureMismatch);

static class PhoneApps
{
    static readonly PhoneApp[] Defaults =
    {
        new("troll-battle", "Тролль-Баттл", "com.tioxsit.trollbattle.icontest", "index.html", "android-latest", "troll-battle.apk", "android/app/build.gradle",
            "Голосовые баттлы — та же игра, что в Telegram, отдельным приложением.", "game", "apk"),
        new("world-domination-phone", "Мировое господство", "", "launcher", "world-domination-latest", "world-domination.html", "",
            "Стратегия в реальном времени: страны, регионы, политика. Один файл — откройте его в браузере телефона.", "game", "web"),
        new("gram-android", "Ghost Shell Gram (Android)", "com.tioxsit.ghostshellgram", "launcher", "gram-android-latest", "GhostShellGram.apk", "Gram/CMakeLists.txt",
            "Свой клиент Telegram: темы, фон, профили, настройки. Новая программа — возможны ошибки, пишите, что не работает.", "net", "apk"),
        new("gateway-plus-android", "Gateway Plus (Android)", "com.tioxsit.gatewayplus", "launcher", "android-gateway-latest", "GatewayPlus.apk", "AndroidGateway/app/build.gradle",
            "Личный VPN на вашем сервере для телефона. Вход по нику и паролю, профили из QR с компьютера. Нужен свой сервер WireGuard.", "net", "apk"),
        new("lockscreen-plus", "Lock Screen Plus", "com.tioxsit.lockscreenplus", "launcher", "lockscreen-plus-latest", "LockScreenPlus.apk", "LockScreenPlus/app/build.gradle",
            "Живые обои для экрана блокировки, режим «на боку», «Режим часов» поверх экрана Samsung и данные компьютера (вместе с плагином Lock Screen PC Stats).", "screen", "apk"),
        new("ai-plus", "AI Plus (чат с нейросетью)", "com.tioxsit.aiplus", "launcher", "ai-plus-latest", "AiPlus.apk", "AiPlus/app/build.gradle",
            "Чат с нейросетью, которую вы ставите на свой сервер (имя, характер и свой промпт). Работает при включённом Gateway Plus.", "ai", "apk"),
        new("launcher-android", "Ghost Shell Launcher (Android)", "com.tioxsit.launcher", "launcher", "android-latest", "TIOXSITLauncher.apk", "Android/app/build.gradle",
            "Лаунчер на телефоне: ставит и обновляет приложения проекта.", "launcher", "apk"),
        new("battle-admin", "Ghost Shell Terminal (Android)", "com.tioxsit.battleadmin.icontest", "battle-admin-bot", "android-latest", "battle-admin.apk", "android/app/build.gradle",
            "Админ-панель на телефоне. Нужны права администратора.", "launcher", "apk"),
    };

    // Живой список — раздел "phoneApps" файла catalog.json (читается при открытии вкладки «Телефон»): новое Android-приложение
    // появляется без обновления лаунчера. Если сети нет или раздела нет — встроенный список выше.
    static PhoneApp[]? fresh;
    static DateTime lastFetch = DateTime.MinValue;
    public static PhoneApp[] All => fresh ?? Defaults;

    public static async Task Refresh(CancellationToken ct)
    {
        if (DateTime.UtcNow - lastFetch < TimeSpan.FromMinutes(5)) return;
        try
        {
            var text = await Net.GetText($"https://raw.githubusercontent.com/{Catalog.Owner}/launcher/main/catalog.json", ct);
            var list = Parse(text);
            if (list.Length > 0) fresh = list;
            lastFetch = DateTime.UtcNow;
        }
        catch (OperationCanceledException) { throw; }
        catch { /* нет сети или файл повреждён — остаётся прежний список */ }
    }

    static readonly Regex SafeName = new(@"^[A-Za-z0-9._-]{1,100}$", RegexOptions.Compiled);
    static readonly Regex PackageRe = new(@"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$", RegexOptions.Compiled);

    // Всё из файла проверяется: имена репозиториев/файлов — только безопасные символы, пакет — по форме имени пакета Android.
    public static PhoneApp[] Parse(string json)
    {
        var list = new List<PhoneApp>();
        try
        {
            using var doc = System.Text.Json.JsonDocument.Parse(json);
            if (!doc.RootElement.TryGetProperty("phoneApps", out var arr) || arr.ValueKind != System.Text.Json.JsonValueKind.Array) return Array.Empty<PhoneApp>();
            foreach (var a in arr.EnumerateArray())
            {
                try
                {
                    string? S(string k) => a.ValueKind == System.Text.Json.JsonValueKind.Object && a.TryGetProperty(k, out var v) && v.ValueKind == System.Text.Json.JsonValueKind.String ? v.GetString() : null;
                    var id = S("id"); var name = S("name"); var repo = S("repo"); var tag = S("tag"); var asset = S("asset");
                    if (id == null || name == null || repo == null || tag == null || asset == null) continue;
                    if (!Net.SafeId.IsMatch(id) || !SafeName.IsMatch(repo) || !SafeName.IsMatch(tag) || !SafeName.IsMatch(asset)) continue;
                    var kind = S("kind") == "web" ? "web" : "apk";
                    var pkg = S("package") ?? "";
                    var gradle = S("gradle") ?? "";
                    if (kind == "apk" && (!PackageRe.IsMatch(pkg) || (gradle.Length > 0 && (!Regex.IsMatch(gradle, @"^[A-Za-z0-9._/-]{1,120}$") || gradle.Contains(".."))))) continue;
                    var desc = S("desc") ?? "";
                    var cat = S("category") ?? "other";
                    list.Add(new PhoneApp(id, name[..Math.Min(name.Length, 60)], pkg, repo, tag, asset, gradle,
                        desc[..Math.Min(desc.Length, 400)], SafeName.IsMatch(cat) ? cat : "other", kind));
                }
                catch { /* одну битую запись пропускаем */ }
            }
        }
        catch { /* битый раздел — остаётся встроенный список */ }
        return list.ToArray();
    }


    static readonly Regex SerialRe = new("^[A-Za-z0-9._:-]{1,64}$", RegexOptions.Compiled);
    const string PlatformToolsUrl = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip";

    public static string Dir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "GhostShell", "phone");

    // adb уже есть: у нас в папке, рядом с программой или в PATH
    public static string? FindAdb()
    {
        var local = Path.Combine(Dir, "platform-tools", "adb.exe");
        if (File.Exists(local)) return local;
        foreach (var d in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'))
        {
            try
            {
                var f = Path.Combine(d.Trim(), "adb.exe");
                if (d.Trim().Length > 0 && File.Exists(f)) return f;
            }
            catch { /* странный путь в PATH */ }
        }
        return null;
    }

    // Официальный набор platform-tools от Google (около 7 МБ). Скачивается только по согласию человека.
    public static async Task<string> FetchAdb(IProgress<int?>? progress, CancellationToken ct)
    {
        Directory.CreateDirectory(Dir);
        var zip = Path.Combine(Dir, "platform-tools.zip");
        using (var resp = await Net.Http.GetAsync(PlatformToolsUrl, HttpCompletionOption.ResponseHeadersRead, ct))
        {
            resp.EnsureSuccessStatusCode();
            var total = resp.Content.Headers.ContentLength;
            await using var src = await resp.Content.ReadAsStreamAsync(ct);
            await using var dst = File.Create(zip);
            var buf = new byte[81920];
            long done = 0;
            int n;
            while ((n = await src.ReadAsync(buf, ct)) > 0)
            {
                await dst.WriteAsync(buf.AsMemory(0, n), ct);
                done += n;
                if (total > 0) progress?.Report((int)(done * 100 / total.Value));
            }
        }
        ZipFile.ExtractToDirectory(zip, Dir, true);   // .NET сам не даёт выйти за папку (../)
        File.Delete(zip);
        var adb = Path.Combine(Dir, "platform-tools", "adb.exe");
        if (!File.Exists(adb)) throw new InvalidOperationException("в скачанном наборе нет adb.exe");
        return adb;
    }

    // Запуск adb: вывод и ошибки вместе. По таймауту процесс убивается.
    public static async Task<string> Run(string adb, string args, int timeoutMs, CancellationToken ct)
    {
        var psi = new ProcessStartInfo(adb, args) { RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true };
        using var p = Process.Start(psi) ?? throw new InvalidOperationException("adb не запустился");
        var o = p.StandardOutput.ReadToEndAsync();
        var e = p.StandardError.ReadToEndAsync();
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        cts.CancelAfter(timeoutMs);
        try { await p.WaitForExitAsync(cts.Token); }
        catch (OperationCanceledException)
        {
            try { p.Kill(true); } catch { }
            ct.ThrowIfCancellationRequested();
            throw new TimeoutException("adb не ответил вовремя");
        }
        return await o + "\n" + await e;
    }

    public static async Task<List<PhoneDevice>> Devices(string adb, CancellationToken ct)
    {
        var text = await Run(adb, "devices", 15000, ct);
        var list = new List<PhoneDevice>();
        foreach (var raw in text.Split('\n'))
        {
            var l = raw.Trim();
            if (l.Length == 0 || l.StartsWith("List of") || l.StartsWith("*")) continue;
            var parts = l.Split(new[] { '\t', ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 2 && SerialRe.IsMatch(parts[0])) list.Add(new PhoneDevice(parts[0], parts[1]));
        }
        return list;
    }

    static string S(string serial)
    {
        if (!SerialRe.IsMatch(serial)) throw new ArgumentException("странный номер устройства");
        return "-s " + serial + " ";
    }

    public static async Task<string> InstalledVersion(string adb, string serial, PhoneApp app, CancellationToken ct)
    {
        var o = await Run(adb, S(serial) + "shell dumpsys package " + app.Package, 20000, ct);
        var m = Regex.Match(o, @"versionName=([0-9][0-9.]*)");
        return m.Success ? m.Groups[1].Value : "";
    }

    public static async Task<string> LatestVersion(PhoneApp app, CancellationToken ct)
    {
        if (app.GradlePath.Length == 0) return "";   // у приложения нет файла версии — новее узнать нельзя
        try
        {
            var g = await Net.GetText($"https://raw.githubusercontent.com/{Catalog.Owner}/{app.Repo}/main/{app.GradlePath}", ct);
            var m = Regex.Match(g, "versionName \"([0-9][0-9.]*)\"");
            if (!m.Success) m = Regex.Match(g, @"project\([A-Za-z0-9_]+\s+VERSION\s+([0-9][0-9.]*)");   // программы на CMake (Gram): версия в project(... VERSION x.y.z)
            return m.Success ? m.Groups[1].Value : "";
        }
        catch (OperationCanceledException) { throw; }
        catch { return ""; }
    }

    // Что стоит на телефоне и что вышло: по каждому приложению проекта
    public static async Task<List<PhoneState>> Check(string adb, string serial, CancellationToken ct)
    {
        var res = new List<PhoneState>();
        foreach (var app in All)
        {
            if (app.Kind != "apk") { res.Add(new PhoneState(app, "", "")); continue; }   // страница-приложение: на телефон «ставить» нечего
            var inst = await InstalledVersion(adb, serial, app, ct);
            var latest = await LatestVersion(app, ct);
            res.Add(new PhoneState(app, inst, latest));
        }
        return res;
    }

    // Какая контрольная сумма должна быть у файла: сначала <файл>.sha256 из релиза, а если его там нет — сумма, которую GitHub сам
    // посчитал при загрузке файла в релиз (поле digest). Без суммы файл не ставим.
    static async Task<string> ExpectedSha(PhoneApp app, string baseUrl, CancellationToken ct)
    {
        try
        {
            var t = (await Net.GetText(baseUrl + app.Asset + ".sha256", ct)).Trim().ToLowerInvariant();
            if (t.Length >= 64) t = t[..64];
            if (Regex.IsMatch(t, "^[0-9a-f]{64}$")) return t;
        }
        catch (OperationCanceledException) { throw; }
        catch { /* файла с суммой нет — пробуем сумму от GitHub */ }
        try
        {
            var json = await Net.GetText($"https://api.github.com/repos/{Catalog.Owner}/{app.Repo}/releases/tags/{app.Tag}", ct);
            using var doc = System.Text.Json.JsonDocument.Parse(json);
            if (doc.RootElement.TryGetProperty("assets", out var assets) && assets.ValueKind == System.Text.Json.JsonValueKind.Array)
                foreach (var a in assets.EnumerateArray())
                {
                    if (!a.TryGetProperty("name", out var n) || n.GetString() != app.Asset) continue;
                    var d = a.TryGetProperty("digest", out var dv) && dv.ValueKind == System.Text.Json.JsonValueKind.String ? dv.GetString() ?? "" : "";
                    if (d.StartsWith("sha256:", StringComparison.Ordinal))
                    {
                        var hex = d[7..].ToLowerInvariant();
                        if (Regex.IsMatch(hex, "^[0-9a-f]{64}$")) return hex;
                    }
                }
        }
        catch (OperationCanceledException) { throw; }
        catch { /* нет связи с GitHub API */ }
        throw new InvalidOperationException("в релизе нет контрольной суммы приложения");
    }

    // Скачивает APK из релиза и сверяет контрольную сумму из <файл>.sha256. Не совпало — ничего не ставим.
    public static async Task<string> DownloadApk(PhoneApp app, IProgress<int?>? progress, CancellationToken ct)
    {
        Directory.CreateDirectory(Dir);
        var baseUrl = $"https://github.com/{Catalog.Owner}/{app.Repo}/releases/download/{app.Tag}/";
        if (!Net.IsTrustedDownload(baseUrl + app.Asset, app.Repo)) throw new InvalidOperationException("адрес файла не из нашего репозитория");
        var want = await ExpectedSha(app, baseUrl, ct);
        var file = Path.Combine(Dir, app.Asset);
        using (var resp = await Net.Http.GetAsync(baseUrl + app.Asset, HttpCompletionOption.ResponseHeadersRead, ct))
        {
            resp.EnsureSuccessStatusCode();
            var total = resp.Content.Headers.ContentLength;
            await using var src = await resp.Content.ReadAsStreamAsync(ct);
            await using var dst = File.Create(file);
            var buf = new byte[81920];
            long done = 0;
            int n;
            while ((n = await src.ReadAsync(buf, ct)) > 0)
            {
                await dst.WriteAsync(buf.AsMemory(0, n), ct);
                done += n;
                if (total > 0) progress?.Report((int)(done * 100 / total.Value));
            }
        }
        string got;
        await using (var fs = File.OpenRead(file)) got = Convert.ToHexString(await SHA256.HashDataAsync(fs, ct)).ToLowerInvariant();
        if (got != want)
        {
            try { File.Delete(file); } catch { }
            throw new InvalidOperationException("скачанный файл не совпал с контрольной суммой — установку отменил");
        }
        return file;
    }

    // Скачивает файл (с проверкой суммы) и кладёт копию в «Загрузки» — чтобы перенести на телефон самому, без кабеля.
    public static async Task<string> SaveToDownloads(PhoneApp app, IProgress<int?>? progress, CancellationToken ct)
    {
        var file = await DownloadApk(app, progress, ct);
        var dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads");
        Directory.CreateDirectory(dir);
        var dest = Path.Combine(dir, app.Asset);
        if (File.Exists(dest))
        {
            var stem = Path.GetFileNameWithoutExtension(app.Asset);
            var ext = Path.GetExtension(app.Asset);
            for (var i = 2; i < 100 && File.Exists(dest); i++) dest = Path.Combine(dir, $"{stem} ({i}){ext}");
        }
        File.Copy(file, dest, false);
        return dest;
    }

    // Кладёт файл в «Загрузки» на телефоне (для страниц-игр, которые открываются в браузере телефона)
    public static async Task<PhoneInstall> Push(string adb, string serial, string file, string remoteName, CancellationToken ct)
    {
        if (!SafeName.IsMatch(remoteName)) throw new ArgumentException("странное имя файла");
        var o = await Run(adb, S(serial) + $"push \"{file}\" \"/sdcard/Download/{remoteName}\"", 300000, ct);
        if (o.Contains("pushed")) return new PhoneInstall(true, "", false);
        return new PhoneInstall(false, Explain(o), false);
    }

    public static async Task<PhoneInstall> Install(string adb, string serial, string apk, CancellationToken ct)
    {
        var o = await Run(adb, S(serial) + $"install -r \"{apk}\"", 300000, ct);
        if (o.Contains("Success")) return new PhoneInstall(true, "", false);
        var mismatch = o.Contains("INSTALL_FAILED_UPDATE_INCOMPATIBLE") || o.Contains("signatures do not match");
        return new PhoneInstall(false, Explain(o), mismatch);
    }

    public static async Task Uninstall(string adb, string serial, PhoneApp app, CancellationToken ct)
        => await Run(adb, S(serial) + "uninstall " + app.Package, 60000, ct);

    // Что значит ответ adb — простыми словами
    public static string Explain(string o)
    {
        if (o.Contains("INSTALL_FAILED_USER_RESTRICTED")) return "телефон запретил установку по кабелю: в «Параметрах разработчика» включите «Установка через USB» и подтвердите окно на экране телефона";
        if (o.Contains("INSTALL_FAILED_INSUFFICIENT_STORAGE")) return "на телефоне не хватает места";
        if (o.Contains("INSTALL_FAILED_VERSION_DOWNGRADE")) return "на телефоне уже стоит более новая версия";
        if (o.Contains("INSTALL_FAILED_UPDATE_INCOMPATIBLE") || o.Contains("signatures do not match")) return "подпись приложения на телефоне другая — поверх оно не ставится";
        if (o.Contains("unauthorized")) return "на телефоне не нажато «Разрешить отладку по USB»";
        if (o.Contains("offline") || o.Contains("no devices")) return "телефон отключился";
        var line = o.Split('\n').Select(x => x.Trim()).FirstOrDefault(x => x.Length > 0) ?? "неизвестная ошибка";
        return line.Length > 160 ? line[..160] : line;
    }
}
