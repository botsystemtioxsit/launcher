using System.Diagnostics;
using System.IO;

namespace BattleLauncher;

// Lock Screen PC Stats работает с правами администратора (читает датчики), а лаунчер — обычный процесс. Поэтому:
//  • запуск: программа сама заводит задачу планировщика «при входе» (наивысшие права) — лаунчер запускает её командой
//    schtasks /Run, и окно «Разрешить?» не появляется; пока задачи нет, запуск обычный (один раз спросит Windows);
//  • «жива ли»: программа раз в секунду пишет метку времени в pcstats-alive.txt (процесс администратора не отдаёт обычному
//    свой путь и не отвечает на события);
//  • «закройся» (перед обновлением): лаунчер кладёт pcstats-quit.txt — программа видит его и выходит.
static class PcStatsLink
{
    public const string ExeName = "LockScreenPcStats.exe";
    const string TaskName = "Ghost Shell Lock Screen PC Stats";

    static string Dir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "BattleLauncher");
    static string AliveFile => Path.Combine(Dir, "pcstats-alive.txt");
    static string QuitFile => Path.Combine(Dir, "pcstats-quit.txt");

    public static bool Is(string exe) => string.Equals(Path.GetFileName(exe), ExeName, StringComparison.OrdinalIgnoreCase);

    /// Программа работает (метка свежее 5 секунд).
    public static bool Alive()
    {
        try
        {
            if (!File.Exists(AliveFile)) return false;
            return long.TryParse(File.ReadAllText(AliveFile).Trim(), out var ticks)
                && DateTime.UtcNow - new DateTime(ticks, DateTimeKind.Utc) < TimeSpan.FromSeconds(5);
        }
        catch { return false; }
    }

    /// Просит программу закрыться и ждёт до timeout.
    public static void AskQuit(TimeSpan timeout)
    {
        if (!Alive()) return;
        try { Directory.CreateDirectory(Dir); File.WriteAllText(QuitFile, "1"); } catch { return; }
        var until = DateTime.UtcNow + timeout;
        while (Alive() && DateTime.UtcNow < until) Thread.Sleep(200);
        try { File.Delete(QuitFile); } catch { }
    }

    static int Schtasks(string args)
    {
        var psi = new ProcessStartInfo("schtasks.exe", args) { CreateNoWindow = true, UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true };
        using var p = Process.Start(psi)!;
        p.StandardOutput.ReadToEnd(); p.StandardError.ReadToEnd();
        p.WaitForExit(15000);
        return p.ExitCode;
    }

    /// Запускает через задачу планировщика (без окна «Разрешить?»). false — задачи нет, запускать надо обычным способом.
    public static bool TryRunTask()
    {
        try { return Schtasks("/Query /TN \"" + TaskName + "\"") == 0 && Schtasks("/Run /TN \"" + TaskName + "\"") == 0; }
        catch { return false; }
    }
}
