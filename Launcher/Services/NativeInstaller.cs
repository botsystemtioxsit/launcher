using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using Microsoft.Win32;

namespace BattleLauncher;

record NativeInfo(string Version, string Exe, string? Sha);
record NativeRelease(string Tag, string Url, string Sha);

// EXE-версии приложений (настоящие Windows-программы без браузера). Сейчас такая есть только у админ-панели —
// Desktop-версия приложения: файл .exe + .sha256 в релизе репозитория, указанного в catalog.json (сейчас — «Терминал» в релизе лаунчера).
// Ставится в %LOCALAPPDATA%\Programs\<имя>, с ярлыками и записью в «Установленные приложения».
static class NativeInstaller
{
    const string RegBase = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\";
    const string Publisher = "TIOXSIT";
    static readonly Dictionary<string, (DateTime At, NativeRelease? Value)> cache = new();
    static readonly TimeSpan CacheFor = TimeSpan.FromMinutes(5);

    static string FolderName(AppDef d) => d.NativeExe != null ? Path.GetFileNameWithoutExtension(d.NativeExe) : (d.NativeName ?? d.Name).Replace(" ", "");
    // Куда ставить новые программы: по умолчанию %LOCALAPPDATA%\Programs, а если человек выбрал диск («Окружение») — <диск>:\GhostShell.
    // Уже установленное остаётся там, где стоит (обновление идёт в ту же папку).
    static string RootFile => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher", "install-root.txt");
    public static string DefaultRoot => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs");
    public static string InstallRoot
    {
        get
        {
            try
            {
                var t = File.Exists(RootFile) ? File.ReadAllText(RootFile).Trim() : "";
                if (t.Length >= 3 && Path.IsPathRooted(t) && !t.Contains("..") && Directory.Exists(Path.GetPathRoot(t))) return t;
            }
            catch { }
            return DefaultRoot;
        }
    }
    public static void SetInstallRoot(string? root)
    {
        if (AccountStore.NoDisk) return;
        Directory.CreateDirectory(Path.GetDirectoryName(RootFile)!);
        File.WriteAllText(RootFile, root ?? "");
    }
    public static string DirFor(AppDef d)
    {
        try
        {
            using var k = Registry.CurrentUser.OpenSubKey(RegKey(d));
            if (k?.GetValue("InstallLocation") is string loc && loc.Length > 3 && Path.IsPathRooted(loc)) return loc;
        }
        catch { }
        return Path.Combine(InstallRoot, FolderName(d));
    }
    static string RegKey(AppDef d) => RegBase + "TIOXSIT_" + d.Id;
    static string StartLink(AppDef d) => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), (d.NativeName ?? d.Name) + ".lnk");
    static string DesktopLink(AppDef d) => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), (d.NativeName ?? d.Name) + ".lnk");

    // Пересоздаёт ярлыки установленных Terminal и плагинов (значок берётся из их .exe заново)
    public static void RefreshShortcuts()
    {
        foreach (var d in Catalog.Apps.Concat(Catalog.Plugins))
        {
            try
            {
                var info = Find(d);
                if (info == null) continue;
                if (File.Exists(StartLink(d))) MakeShortcut(StartLink(d), info.Exe, d.NativeName ?? d.Name);
                if (!d.IsPlugin && File.Exists(DesktopLink(d))) MakeShortcut(DesktopLink(d), info.Exe, d.NativeName ?? d.Name);
            }
            catch { }
        }
    }

    public static NativeInfo? Find(AppDef d)
    {
        if (d.NativeExe == null) return null;
        try
        {
            using var k = Registry.CurrentUser.OpenSubKey(RegKey(d));
            var loc = k?.GetValue("InstallLocation") as string;
            if (string.IsNullOrEmpty(loc)) return null;
            var exe = Path.Combine(loc, d.NativeExe);
            if (!File.Exists(exe)) return null;
            var v = FileVersionInfo.GetVersionInfo(exe).ProductVersion ?? "";
            var plus = v.IndexOf('+');
            return new NativeInfo(plus > 0 ? v[..plus] : v, exe, k!.GetValue("LauncherSha256") as string);
        }
        catch { return null; }
    }

    // Последний релиз: в нём лежит и сам EXE, и его контрольная сумма.
    // Берём прямые адреса файлов релиза, а не API GitHub: у API лимит 60 запросов в час на адрес, и при проверке нескольких
    // плагинов подряд он быстро кончается — кнопка «Скачать» тогда гасла без объяснений. У прямых адресов лимита нет.
    public static async Task<NativeRelease?> Latest(AppDef d, bool force = false, CancellationToken ct = default)
    {
        if (d.NativeExe == null) return null;
        if (!force && cache.TryGetValue(d.Id, out var c) && DateTime.UtcNow - c.At < CacheFor) return c.Value;
        var baseUrl = d.NativeTag == "latest"
            ? $"https://github.com/{Catalog.Owner}/{d.NativeRepo}/releases/latest/download/"
            : $"https://github.com/{Catalog.Owner}/{d.NativeRepo}/releases/download/{d.NativeTag}/";
        var exeUrl = baseUrl + (d.NativeAsset ?? d.NativeExe);   // у программы из архива качаем архив, а exe лежит внутри
        string text;
        try { text = await Net.GetText(exeUrl + ".sha256", ct); }
        catch (HttpRequestException ex) when (ex.StatusCode == System.Net.HttpStatusCode.NotFound)
        {
            // релиза (или файла в нём) пока нет — Desktop-версия ещё не вышла; кнопка просто остаётся закрытой
            cache[d.Id] = (DateTime.UtcNow, null);
            return null;
        }
        var sha = text.Trim().Split(' ', '\t', '\r', '\n')[0].ToLowerInvariant();
        NativeRelease? rel = null;
        if (Net.IsTrustedDownload(exeUrl, d.NativeRepo) && Regex.IsMatch(sha, "^[0-9a-f]{64}$"))
            rel = new NativeRelease(d.NativeTag == "latest" ? "latest" : d.NativeTag.TrimStart('v'), exeUrl, sha);
        cache[d.Id] = (DateTime.UtcNow, rel);
        return rel;
    }

    // Выпуск с названием tag (старая версия, выбранная человеком). Тот же путь проверки, что у Latest: файл и сумма из того выпуска.
    public static async Task<NativeRelease?> ForTag(AppDef d, string tag, CancellationToken ct = default)
    {
        if (d.NativeExe == null || !Versions.IsSafeTag(tag)) return null;
        var exeUrl = $"https://github.com/{Catalog.Owner}/{d.NativeRepo}/releases/download/{tag}/" + (d.NativeAsset ?? d.NativeExe);
        string text;
        try { text = await Net.GetText(exeUrl + ".sha256", ct); }
        catch (HttpRequestException ex) when (ex.StatusCode == System.Net.HttpStatusCode.NotFound) { return null; }   // в этом выпуске файла нет
        var sha = text.Trim().Split(' ', '\t', '\r', '\n')[0].ToLowerInvariant();
        if (!Net.IsTrustedDownload(exeUrl, d.NativeRepo) || !Regex.IsMatch(sha, "^[0-9a-f]{64}$")) return null;
        return new NativeRelease(tag.TrimStart('v'), exeUrl, sha);
    }

    // Плагин может работать в фоне без окна: вежливо просим его выйти (он сам вернёт всё, что менял) и ждём.
    // Событие выхода создаёт сам плагин при старте: только что запущенный его ещё не создал, а плагину, занятому возвратом
    // панели или обоев, нужно время — поэтому просим повторно (как Skin Loader), пока он не закроется, но не дольше 20 секунд.
    static void AskPluginToQuit(AppDef d, string exe)
    {
        if (PcStatsLink.Is(exe)) { PcStatsLink.AskQuit(TimeSpan.FromSeconds(20)); return; }   // работает от администратора — просим через файл
        if (!d.IsPlugin || !IsRunning(exe)) return;
        var until = DateTime.UtcNow.AddSeconds(20);
        while (IsRunning(exe) && DateTime.UtcNow < until)
        {
            try
            {
                using var ev = EventWaitHandle.OpenExisting("GhostShell.Plugin.Quit." + d.Id);
                ev.Set();
            }
            catch { /* события ещё нет (плагин только запускается) или это старая версия без него — повторим, потом попросим закрыть вручную */ }
            var step = DateTime.UtcNow.AddMilliseconds(1500);
            while (DateTime.UtcNow < step && IsRunning(exe)) Thread.Sleep(100);
        }
    }

    internal static bool IsRunning(string exe)
    {
        if (PcStatsLink.Is(exe) && PcStatsLink.Alive()) return true;
        try
        {
            return Process.GetProcessesByName(Path.GetFileNameWithoutExtension(exe)).Any(p =>
            {
                try { return string.Equals(p.MainModule?.FileName, exe, StringComparison.OrdinalIgnoreCase); }
                catch { return false; }
            });
        }
        catch { return false; }
    }

    // Запускает плагин после обновления так же, как он работал до него. Плагины с фоновым режимом (панель, обои, курсор, цвет) — тихо, с --background:
    // они сами применят сохранённое и, если делать нечего, сразу выйдут; плагины только с окном — открываем окно, которое было открыто.
    public static string[] RelaunchArgs(AppDef d) => Boot.BackgroundIds.Contains(d.Id) ? new[] { "--background" } : Array.Empty<string>();

    public static void Relaunch(AppDef d, string exe)
    {
        if (PcStatsLink.Is(exe) && PcStatsLink.TryRunTask()) return;   // запуск от администратора без окна «Разрешить?»
        var psi = new ProcessStartInfo(exe) { UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(exe)! };
        foreach (var a in RelaunchArgs(d)) psi.ArgumentList.Add(a);
        Process.Start(psi);
    }

    // true — плагин работал до обновления и запущен снова (иначе после обновления он оставался бы выключенным, пока человек не запустит его сам)
    public static async Task<bool> Install(AppDef d, NativeRelease rel, IProgress<int?> progress, CancellationToken ct = default, Action<string>? phase = null)
    {
        if (d.NativeExe == null) throw new InvalidOperationException("У этого приложения нет EXE-версии");
        if (!Net.IsTrustedDownload(rel.Url, d.NativeRepo)) throw new InvalidOperationException("Недоверенный адрес загрузки");
        var dir = DirFor(d);
        var exe = Path.Combine(dir, d.NativeExe);
        try
        {
            var drive = new DriveInfo(Path.GetPathRoot(dir)!);
            if (drive.AvailableFreeSpace < 600L * 1024 * 1024)
                throw new InvalidOperationException($"На диске {drive.Name.TrimEnd('\\')} мало места (свободно {drive.AvailableFreeSpace / 1024 / 1024} МБ). Выберите другой диск: «Окружение» → «Куда устанавливать».");
        }
        catch (ArgumentException) { }
        catch (IOException) { }
        var wasRunning = d.IsPlugin && IsRunning(exe);
        if (wasRunning) phase?.Invoke("Останавливаю плагин…");
        await Task.Run(() => AskPluginToQuit(d, exe));   // не в потоке окна: ожидание может занять секунды
        if (IsRunning(exe)) throw new InvalidOperationException($"Закрой «{d.NativeName}» и повтори.");
        phase?.Invoke("Скачиваю…");
        var isZip = rel.Url.EndsWith(".zip", StringComparison.OrdinalIgnoreCase);
        var tmp = Path.Combine(Path.GetTempPath(), "battle-launcher-" + Guid.NewGuid().ToString("N") + (isZip ? ".zip" : ".exe"));
        try
        {
            // Обрыв связи посреди скачивания (бывает у больших файлов) — до 4 попыток с нуля, а не сразу ошибка
            for (var attempt = 1; ; attempt++)
            {
                try
                {
                using (var res = await Net.Http.GetAsync(rel.Url, HttpCompletionOption.ResponseHeadersRead, ct))
                {
                    res.EnsureSuccessStatusCode();
                    var total = res.Content.Headers.ContentLength ?? 0;
                    DownloadMeter.Begin(total);
                    using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
                    await using var src = await res.Content.ReadAsStreamAsync(ct);
                    await using var dst = File.Create(tmp);
                    var buf = new byte[81920];
                    long got = 0; int n;
                    while ((n = await src.ReadAsync(buf, ct)) > 0)
                    {
                        await dst.WriteAsync(buf.AsMemory(0, n), ct);
                        hash.AppendData(buf, 0, n);
                        got += n;
                        DownloadMeter.Add(n);
                        if (total > 0) progress.Report((int)Math.Min(99, got * 100 / total));
                    }
                    if (Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant() != rel.Sha)
                        throw new InvalidDataException("Контрольная сумма не совпала — файл повреждён");
                }
                    break;
                }
                catch (Exception ex) when (attempt < 4 && !ct.IsCancellationRequested && ex is HttpRequestException or IOException or TaskCanceledException)
                {
                    progress.Report(null);
                    phase?.Invoke($"Связь оборвалась, пробую ещё раз ({attempt + 1} из 4)…");
                    await Task.Delay(1500 * attempt, ct);
                }
            }
            progress.Report(null);
            if (isZip)
            {
                phase?.Invoke("Распаковываю…");
                ReplaceFromZip(tmp, dir, d.NativeExe);
            }
            else
            {
                phase?.Invoke("Заменяю файл…");
                Directory.CreateDirectory(dir);
                File.Move(tmp, exe, true);
            }
        }
        finally
        {
            try { File.Delete(tmp); } catch { }
        }
        // старые названия ярлыка («TIOXSIT Terminal», «Терминал») убираем, чтобы не было двух значков
        foreach (var old in new[] { "TIOXSIT Terminal", "Терминал" })
        {
            if (old == (d.NativeName ?? d.Name)) continue;
            try { File.Delete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), old + ".lnk")); } catch { }
            try { File.Delete(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), old + ".lnk")); } catch { }
        }
        phase?.Invoke("Записываю ярлыки и версию…");
        MakeShortcut(StartLink(d), exe, d.NativeName ?? d.Name);
        if (!d.IsPlugin) MakeShortcut(DesktopLink(d), exe, d.NativeName ?? d.Name); // плагин — только в меню «Пуск»
        SelfInstall.RefreshShellIcons();   // значок у нового .exe другой — Windows надо сказать забыть старый
        var version = FileVersionInfo.GetVersionInfo(exe).ProductVersion ?? "";
        var plus = version.IndexOf('+');
        using var k = Registry.CurrentUser.CreateSubKey(RegKey(d));
        k.SetValue("DisplayName", d.NativeName ?? d.Name);
        k.SetValue("DisplayVersion", plus > 0 ? version[..plus] : version);
        k.SetValue("Publisher", Publisher);
        k.SetValue("InstallLocation", dir);
        k.SetValue("DisplayIcon", exe);
        k.SetValue("UninstallString", $"\"{Environment.ProcessPath}\" --uninstall-native={d.Id}");
        k.SetValue("NoModify", 1, RegistryValueKind.DWord);
        k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        k.SetValue("LauncherSha256", rel.Sha);
        if (!wasRunning) return false;
        phase?.Invoke("Запускаю снова…");
        try { Relaunch(d, exe); return true; }
        catch { return false; }   // не вышло запустить — обновление всё равно удалось; человек запустит из лаунчера
    }

    // Программа из нескольких файлов (Qt и т. п.): архив проверяется, раскладывается во временную папку рядом и подменяет старую целиком.
    // Берутся только обычные файлы нужных видов, пути строго внутри папки; единственный .exe — сама программа.
    static readonly HashSet<string> ZipExts = new(StringComparer.OrdinalIgnoreCase) { ".exe", ".dll", ".qm", ".json", ".txt", ".png", ".ico", ".conf", ".qss", ".pak", ".dat", ".svg",
        ".pyd", ".pyi", ".py", ".yml", ".yaml", ".ttf", ".bmp", ".typed", ".rst", ".zip", ".dylib", "" };
    // Документация и сценарии установки, которые лежат в архиве для людей: лаунчеру они не нужны, не распаковываются (и не запускаются).
    // Серверная часть scrcpy для Phonecast лежит в архиве файлом без своего расширения, но с номером версии в имени
    // (scrcpy-server-v3.3.4): «расширением» такое имя не считается. Разрешено только это имя и только данные (лаунчер файл не запускает).
    static readonly System.Text.RegularExpressions.Regex ScrcpyServerName = new(@"^scrcpy-server-v[0-9]+(\.[0-9]+){1,3}$", System.Text.RegularExpressions.RegexOptions.CultureInvariant);
    static readonly HashSet<string> ZipSkip = new(StringComparer.OrdinalIgnoreCase) { ".md", ".ps1", ".cmd", ".bat" };
    // Вторая программа внутри архива допускается только по точному пути (adb у Phonecast).
    static readonly HashSet<string> ZipExtraExe = new(StringComparer.OrdinalIgnoreCase) { "platform-tools/adb.exe" };
    internal static void ReplaceFromZip(string zipPath, string dir, string exeName)
    {
        var stage = dir + ".new-" + Guid.NewGuid().ToString("N")[..8];
        try
        {
            Directory.CreateDirectory(stage);
            var root = Path.GetFullPath(stage) + Path.DirectorySeparatorChar;
            int files = 0; long total = 0;
            using (var z = ZipFile.OpenRead(zipPath))
            {
                foreach (var e in z.Entries)
                {
                    if (string.IsNullOrEmpty(e.Name)) continue;   // папка
                    var rel = e.FullName.Replace('\\', '/');
                    if (rel.StartsWith('/') || rel.Contains("../") || rel.Contains(':') || rel.Contains("//")) throw new InvalidDataException("В архиве недопустимый путь к файлу");
                    var ext = Path.GetExtension(rel);
                    if (ZipSkip.Contains(ext)) continue;
                    if (!ZipExts.Contains(ext) && !ScrcpyServerName.IsMatch(Path.GetFileName(rel))) throw new InvalidDataException("В архиве файл недопустимого вида: " + Path.GetFileName(rel));
                    if (ext.Equals(".exe", StringComparison.OrdinalIgnoreCase) && !Path.GetFileName(rel).Equals(exeName, StringComparison.OrdinalIgnoreCase)
                        && !ZipExtraExe.Any(x => rel.EndsWith("/" + x, StringComparison.OrdinalIgnoreCase) || rel.Equals(x, StringComparison.OrdinalIgnoreCase)))
                        throw new InvalidDataException("В архиве лишняя программа: " + Path.GetFileName(rel));
                    if (++files > 3000 || e.Length > 400L * 1024 * 1024 || (total += e.Length) > 800L * 1024 * 1024) throw new InvalidDataException("Архив слишком большой");
                    var target = Path.GetFullPath(Path.Combine(stage, rel));
                    if (!target.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("В архиве недопустимый путь к файлу");
                    Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                    e.ExtractToFile(target, true);
                }
            }
            // архив сделан папкой верхнего уровня («GhostShellGram\...») — берём её содержимое
            var src = stage;
            if (!File.Exists(Path.Combine(src, exeName)))
            {
                var subs = Directory.GetDirectories(stage);
                if (subs.Length == 1 && File.Exists(Path.Combine(subs[0], exeName))) src = subs[0];
                else throw new InvalidDataException("В архиве нет " + exeName);
            }
            var old = dir + ".old";
            try
            {
                if (Directory.Exists(old)) Directory.Delete(old, true);
                if (Directory.Exists(dir)) Directory.Move(dir, old);
                Directory.CreateDirectory(Path.GetDirectoryName(dir)!);
                Directory.Move(src, dir);
            }
            catch
            {
                if (!Directory.Exists(dir) && Directory.Exists(old)) { try { Directory.Move(old, dir); } catch { } }   // вернуть как было
                throw;
            }
            try { Directory.Delete(old, true); } catch { }
        }
        finally { try { Directory.Delete(stage, true); } catch { } }
    }

    // Ярлык через IShellLink (юникод): WScript.Shell на компьютерах с не-русской кодовой страницей превращал русское имя
    // ярлыка в «???????» и падал («Не удаётся сохранить ярлык»).
    static void MakeShortcut(string path, string target, string description)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var link = (IShellLinkW)new ShellLinkCoClass();
        try
        {
            link.SetPath(target);
            link.SetWorkingDirectory(Path.GetDirectoryName(target)!);
            link.SetIconLocation(target, 0);
            link.SetDescription(description);
            ((System.Runtime.InteropServices.ComTypes.IPersistFile)link).Save(path, true);
        }
        finally { System.Runtime.InteropServices.Marshal.FinalReleaseComObject(link); }
    }

    [System.Runtime.InteropServices.ComImport, System.Runtime.InteropServices.Guid("00021401-0000-0000-C000-000000000046")]
    class ShellLinkCoClass { }

    [System.Runtime.InteropServices.ComImport, System.Runtime.InteropServices.InterfaceType(System.Runtime.InteropServices.ComInterfaceType.InterfaceIsIUnknown),
     System.Runtime.InteropServices.Guid("000214F9-0000-0000-C000-000000000046")]
    interface IShellLinkW
    {
        void GetPath([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder f, int cch, IntPtr pfd, uint flags);
        void GetIDList(out IntPtr pidl);
        void SetIDList(IntPtr pidl);
        void GetDescription([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder f, int cch);
        void SetDescription([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string d);
        void GetWorkingDirectory([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder f, int cch);
        void SetWorkingDirectory([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string d);
        void GetArguments([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder f, int cch);
        void SetArguments([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string a);
        void GetHotkey(out short h);
        void SetHotkey(short h);
        void GetShowCmd(out int c);
        void SetShowCmd(int c);
        void GetIconLocation([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder f, int cch, out int i);
        void SetIconLocation([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string f, int i);
        void SetRelativePath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string f, uint r);
        void Resolve(IntPtr hwnd, uint flags);
        void SetPath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string f);
    }

    public static void Launch(NativeInfo n)
    {
        if (PcStatsLink.Is(n.Exe) && PcStatsLink.TryRunTask()) return;
        LaunchPlain(n);
    }

    static void LaunchPlain(NativeInfo n) =>
        Process.Start(new ProcessStartInfo(n.Exe) { UseShellExecute = true, WorkingDirectory = Path.GetDirectoryName(n.Exe)! });

    public static void Uninstall(AppDef d, Action<string>? phase = null)
    {
        var info = Find(d);
        if (info != null && d.IsPlugin && IsRunning(info.Exe)) phase?.Invoke("Останавливаю плагин…");
        if (info != null) AskPluginToQuit(d, info.Exe);
        if (info != null && IsRunning(info.Exe)) throw new InvalidOperationException($"Закрой «{d.NativeName}» и повтори.");
        phase?.Invoke("Убираю файлы и ярлыки…");
        try { File.Delete(StartLink(d)); } catch { }
        try { File.Delete(DesktopLink(d)); } catch { }
        try { Registry.CurrentUser.DeleteSubKeyTree(RegKey(d), false); } catch { }
        try { Directory.Delete(DirFor(d), true); } catch { }
    }

    // Убранные плагины (Catalog.Retired): остановить, стереть файлы, ярлыки, запись в «Установленные приложения» и автозапуск.
    // Если плагин сейчас не закрылся, попробуем при следующем запуске лаунчера.
    public static void RemoveRetired()
    {
        foreach (var d in Catalog.Retired)
        {
            try
            {
                if (Find(d) != null || Directory.Exists(DirFor(d))) Uninstall(d);
                using var run = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true);
                run?.DeleteValue(FolderName(d), false);
            }
            catch { }
        }
    }

    // Из списка «Установленные приложения»: BattleLauncher.exe --uninstall-native=<id>
    public static void UninstallById(string id)
    {
        var d = Catalog.ById(id);
        if (d?.NativeExe == null) return;
        if (Loc.Box($"Удалить «{d.NativeName}» с этого компьютера?", "Ghost Shell Launcher", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes) return;
        try { Uninstall(d); }
        catch (Exception ex) { Loc.Box(ex.Message, "Ghost Shell Launcher", MessageBoxButton.OK, MessageBoxImage.Warning); }
    }

    // BattleLauncher.exe --selftest-update=<папка>: служебная проверка «обновление не выключает плагин» на Windows-раннере GitHub.
    // Берёт настоящий релиз плагина DNS Plus (у него есть окно и выход по событию), ставит, запускает, обновляет поверх работающего и смотрит,
    // что он запущен снова новым процессом; обновление НЕработающего плагина его не запускает.
    public static void SelfTestUpdate(string outDir)
    {
        Directory.CreateDirectory(outDir);
        var log = Path.Combine(outDir, "report.txt");
        void Say(string t) => File.AppendAllText(log, t + Environment.NewLine);
        var bad = 0;
        void Check(string name, bool ok, string extra = "") { Say((ok ? "ok     " : "ПЛОХО  ") + name + (ok ? "" : "  → " + extra)); if (!ok) bad++; }
        var thread = new Thread(() =>
        {
            try
            {
                var def = Catalog.Plugins.FirstOrDefault(p => p.Id == "dns-plus") ?? throw new InvalidOperationException("в каталоге нет dns-plus");
                var progress = new Progress<int?>(_ => { });
                var pname = Path.GetFileNameWithoutExtension(def.NativeExe!);
                static void KillAll(string name) { foreach (var p in Process.GetProcessesByName(name)) { try { p.Kill(true); p.WaitForExit(5000); } catch { } } }
                int[] Pids(string exe) => Process.GetProcessesByName(pname).Where(p => { try { return string.Equals(p.MainModule?.FileName, exe, StringComparison.OrdinalIgnoreCase); } catch { return false; } }).Select(p => p.Id).ToArray();
                bool WaitFor(Func<bool> cond, int seconds) { for (var i = 0; i < seconds * 10; i++) { if (cond()) return true; Thread.Sleep(100); } return cond(); }

                try { if (Find(def) != null || Directory.Exists(DirFor(def))) { KillAll(pname); Uninstall(def); } } catch { }
                var rel = Latest(def, true).GetAwaiter().GetResult();
                Check("релиз плагина найден", rel != null, "в последнем релизе нет " + def.NativeExe);
                if (rel == null) return;

                var first = Install(def, rel, progress).GetAwaiter().GetResult();
                var info = Find(def);
                Check("первая установка: плагин не работал — запускать нечего (Install вернул false)", !first && info != null, "вернул " + first);
                if (info == null) return;

                Launch(info);
                var up = WaitFor(() => Pids(info.Exe).Length > 0, 30);
                Check("плагин запущен (окно открыто, как после «Запустить»)", up);
                var before = Pids(info.Exe);
                Say("  процесс до обновления: " + string.Join(",", before));

                var second = Install(def, rel, progress).GetAwaiter().GetResult();
                Check("обновление поверх работающего: Install вернул true (запущен снова)", second);
                var back = WaitFor(() => { var n = Pids(info.Exe); return n.Length > 0 && !n.Intersect(before).Any(); }, 30);
                Check("после обновления работает НОВЫЙ процесс плагина", back, "до: " + string.Join(",", before) + "; сейчас: " + string.Join(",", Pids(info.Exe)));

                // выходим по просьбе (как перед обновлением) и обновляем уже выключенный плагин
                AskPluginToQuit(def, info.Exe);
                Check("плагин вышел по событию выхода", !IsRunning(info.Exe));
                var third = Install(def, rel, progress).GetAwaiter().GetResult();
                Thread.Sleep(3000);
                Check("обновление выключенного плагина его не запускает", !third && Pids(info.Exe).Length == 0, "вернул " + third + "; процессы: " + string.Join(",", Pids(info.Exe)));

                // как запускаются после обновления разные плагины
                Check("плагины с фоновым режимом возвращаются с --background", Boot.BackgroundIds.All(id => { var d = Catalog.Plugins.FirstOrDefault(p => p.Id == id); return d != null && RelaunchArgs(d).SequenceEqual(new[] { "--background" }); }));
                Check("плагин только с окном возвращается без аргументов", RelaunchArgs(def).Length == 0);

                KillAll(pname);
                Uninstall(def);
                Check("после проверки плагин удалён", Find(def) == null && !Directory.Exists(DirFor(def)));
            }
            catch (Exception ex) { Check("самопроверка не упала", false, ex.ToString()); }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        if (!thread.Join(TimeSpan.FromMinutes(4))) { Say("ПЛОХО  самопроверка не завершилась за 4 минуты"); bad++; }
        Say(bad == 0 ? "ВСЕ ПРОВЕРКИ ПРОШЛИ" : "НЕ ПРОШЛО ПРОВЕРОК: " + bad);
    }
}


// Проверка установки из архива без сети: хороший архив, обновление поверх, архивы с подвохом (Windows-раннер GitHub, сценарий browser).
static class ZipSelfTest
{
    public static void Run(string dir)
    {
        Directory.CreateDirectory(dir);
        var report = new System.Text.StringBuilder();
        var bad = 0;
        void Check(string name, bool ok, string extra = "")
        {
            report.AppendLine((ok ? "OK    " : "ОШИБКА ") + name + (extra.Length > 0 ? " — " + extra : ""));
            if (!ok) bad++;
        }
        try
        {
            var work = Path.Combine(dir, "w-" + Guid.NewGuid().ToString("N")[..6]);
            Directory.CreateDirectory(work);
            string MakeZip(string name, params (string path, string text)[] items)
            {
                var f = Path.Combine(work, name);
                using var fs = File.Create(f);
                using var z = new ZipArchive(fs, ZipArchiveMode.Create);
                foreach (var (path, text) in items)
                {
                    var en = z.CreateEntry(path);
                    using var w = new StreamWriter(en.Open());
                    w.Write(text);
                }
                return f;
            }
            const string exe = "GhostShellGram.exe";
            var target = Path.Combine(work, "Programs", "GhostShellGram");

            NativeInstaller.ReplaceFromZip(MakeZip("good.zip", ("GhostShellGram/" + exe, "exe1"), ("GhostShellGram/Qt6Core.dll", "dll"), ("GhostShellGram/plugins/platforms/q.dll", "p")), target, exe);
            Check("архив с папкой верхнего уровня раскладывается", File.Exists(Path.Combine(target, exe)) && File.Exists(Path.Combine(target, "plugins", "platforms", "q.dll")));
            Check("содержимое файла верное", File.ReadAllText(Path.Combine(target, exe)) == "exe1");

            NativeInstaller.ReplaceFromZip(MakeZip("flat.zip", (exe, "exe2"), ("new.dll", "n")), target, exe);
            Check("обновление поверх: новое на месте, старого нет", File.ReadAllText(Path.Combine(target, exe)) == "exe2" && File.Exists(Path.Combine(target, "new.dll")) && !File.Exists(Path.Combine(target, "Qt6Core.dll")));

            // Программа с большим набором файлов (Phonecast): вторая программа adb.exe только из platform-tools, документация и сценарии установки не распаковываются
            {
                var big = MakeZip("big.zip", ("Phonecast/" + exe, "exe3"), ("Phonecast/_internal/a.pyd", "p"), ("Phonecast/_internal/LICENSE", "l"), ("Phonecast/_internal/phonecast/scrcpy-server-v3.3.4", "srv"),
                    ("Phonecast/platform-tools/adb.exe", "adb"), ("Phonecast/install.ps1", "ps"), ("Phonecast/Установить.cmd", "cmd"), ("Phonecast/README.md", "md"));
                NativeInstaller.ReplaceFromZip(big, target, exe);
                Check("большой архив: adb и файлы без расширения на месте", File.Exists(Path.Combine(target, "platform-tools", "adb.exe")) && File.Exists(Path.Combine(target, "_internal", "LICENSE")) && File.Exists(Path.Combine(target, "_internal", "a.pyd")));
                Check("большой архив: файл scrcpy-server-v3.3.4 на месте", File.Exists(Path.Combine(target, "_internal", "phonecast", "scrcpy-server-v3.3.4")));
                Check("большой архив: сценарии установки и документация не распакованы", !File.Exists(Path.Combine(target, "install.ps1")) && !File.Exists(Path.Combine(target, "Установить.cmd")) && !File.Exists(Path.Combine(target, "README.md")));
                NativeInstaller.ReplaceFromZip(MakeZip("back.zip", (exe, "exe2")), target, exe);   // вернуть как для проверок ниже
            }

            void Hostile(string title, string zip)
            {
                var threw = false;
                try { NativeInstaller.ReplaceFromZip(zip, target, exe); }
                catch (InvalidDataException) { threw = true; }
                var intact = File.Exists(Path.Combine(target, exe)) && File.ReadAllText(Path.Combine(target, exe)) == "exe2";
                var leftovers = Directory.GetDirectories(Path.GetDirectoryName(target)!).Count(d => d.Contains(".new-") || d.EndsWith(".old"));
                Check("отказ: " + title, threw && intact && leftovers == 0, $"threw={threw} intact={intact} остатков={leftovers}");
            }
            Hostile("выход за папку (../)", MakeZip("h1.zip", (exe, "x"), ("../evil.dll", "e")));
            Hostile("полный путь (C:)", MakeZip("h2.zip", (exe, "x"), ("C:/Windows/evil.dll", "e")));
            Hostile("запускаемый скрипт .vbs", MakeZip("h3.zip", (exe, "x"), ("run.vbs", "calc")));
            Hostile("adb.exe не из папки platform-tools", MakeZip("h3b.zip", (exe, "x"), ("other/adb.exe", "e")));
            Hostile("файл с чужим именем и номером версии", MakeZip("h3c.zip", (exe, "x"), ("payload-v1.2.3", "e")));
            Hostile("лишняя программа .exe", MakeZip("h4.zip", (exe, "x"), ("other.exe", "e")));
            Hostile("нет самой программы", MakeZip("h5.zip", ("readme.txt", "x")));
            var items = Enumerable.Range(0, 3100).Select(i => ("f" + i + ".txt", "x")).Append((exe, "x")).ToArray();
            Hostile("слишком много файлов", MakeZip("h6.zip", items));
            try { Directory.Delete(work, true); } catch { }
        }
        catch (Exception ex) { Check("самопроверка не упала", false, ex.ToString()); }
        report.AppendLine(bad == 0 ? "ВСЁ В ПОРЯДКЕ" : $"ОШИБОК: {bad}");
        File.WriteAllText(Path.Combine(dir, "report.txt"), report.ToString());
        Environment.ExitCode = bad == 0 ? 0 : 1;
    }
}
