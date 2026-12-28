using System.Text.RegularExpressions;

namespace BattleLauncher;

// Какие выпуски (версии) есть у программы на GitHub. Лента releases.atom отдаётся без лимита запросов (у API он 60 в час),
// поэтому «Выбрать версию» не упирается в лимит. Названия выпусков проверяются шаблоном — они потом попадают в адрес для скачивания.
static class Versions
{
    static readonly Regex TagRe = new("^[A-Za-z0-9._+-]{1,64}$", RegexOptions.Compiled);
    static readonly Regex InFeed = new("/releases/tag/([A-Za-z0-9._+%-]{1,80})", RegexOptions.Compiled);
    static readonly Dictionary<string, (DateTime At, List<string> Tags)> cache = new();

    public static bool IsSafeTag(string tag) => TagRe.IsMatch(tag);

    // Разбор ленты: названия выпусков в порядке «новые сверху», без повторов и без странных знаков
    public static List<string> ParseTags(string atom, int max = 25)
    {
        var res = new List<string>();
        foreach (Match m in InFeed.Matches(atom ?? ""))
        {
            var tag = Uri.UnescapeDataString(m.Groups[1].Value);
            if (!TagRe.IsMatch(tag) || res.Contains(tag)) continue;
            res.Add(tag);
            if (res.Count >= max) break;
        }
        return res;
    }

    // Лента отдаёт по 10 выпусков на страницу, а у лаунчера кроме версий v1.x.x лежат ещё десятки «вечных» выпусков (gram-latest и т. п.),
    // поэтому одной страницы хватает на 8 версий. Берём до 10 страниц сразу (?page=N), а если лента страниц не даёт — один запрос к API
    // (только по нажатию «Выбрать версию», до лимита далеко).
    const int MaxPages = 10;

    public static async Task<List<string>> Tags(string repo, bool force = false, CancellationToken ct = default)
    {
        if (!Net.SafeId.IsMatch(repo)) return new List<string>();
        if (!force && cache.TryGetValue(repo, out var c) && DateTime.UtcNow - c.At < TimeSpan.FromMinutes(10)) return c.Tags;
        var jobs = Enumerable.Range(1, MaxPages).Select(async n =>
        {
            try { return await Net.GetText($"https://github.com/{Catalog.Owner}/{repo}/releases.atom?page={n}", ct); }
            catch (OperationCanceledException) { throw; }
            catch { return ""; }
        }).ToList();
        var tags = new List<string>();
        foreach (var text in await Task.WhenAll(jobs))
            foreach (var t in ParseTags(text, 100)) if (!tags.Contains(t)) tags.Add(t);
        if (tags.Count <= 10)
        {
            var viaApi = await ViaApi(repo, ct);
            if (viaApi.Count > tags.Count) tags = viaApi;
        }
        cache[repo] = (DateTime.UtcNow, tags);
        return tags;
    }

    static async Task<List<string>> ViaApi(string repo, CancellationToken ct)
    {
        var res = new List<string>();
        try
        {
            var json = await Net.GetText($"https://api.github.com/repos/{Catalog.Owner}/{repo}/releases?per_page=100", ct);
            foreach (Match m in Regex.Matches(json, "\"tag_name\"\\s*:\\s*\"([^\"]{1,64})\""))
                if (TagRe.IsMatch(m.Groups[1].Value) && !res.Contains(m.Groups[1].Value)) res.Add(m.Groups[1].Value);
        }
        catch (OperationCanceledException) { throw; }
        catch { }
        return res;
    }

    // «v1.80.1» и «1.80.1» — одна и та же версия
    public static bool Same(string? a, string? b) =>
        a != null && b != null && string.Equals(a.TrimStart('v', 'V'), b.TrimStart('v', 'V'), StringComparison.OrdinalIgnoreCase);
}
