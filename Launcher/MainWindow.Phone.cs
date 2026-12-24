using System.Windows;
using System.Windows.Controls;

namespace BattleLauncher;

// «Телефон»: установка и обновление Android-приложений проекта по кабелю (отладка по USB). Всё делает сам лаунчер:
// когда телефон подключён, он смотрит версии, спрашивает «Обновить?» и ставит приложения через очередь (менеджер обновлений).
public partial class MainWindow
{
    string? phoneSerial, phoneStatus;
    List<PhoneState> phoneStates = new();
    readonly HashSet<string> phoneAsked = new();   // для каких телефонов в этом запуске уже спрашивали — чтобы не надоедать
    bool phoneChecking, phoneAdbFetching;
    string phoneTab = "apps";   // apps — приложения, cable — подключение по кабелю, help — как это работает

    void OpenPhone()
    {
        BuildPhone();
        _ = RefreshPhoneList();
        _ = CheckPhone(false);
    }

    // Свежий список Android-приложений из catalog.json (новое приложение появляется без обновления лаунчера)
    async Task RefreshPhoneList()
    {
        try { await PhoneApps.Refresh(CancellationToken.None); } catch { }
        if (currentView == "phone") BuildPhone();
    }

    // Следит за кабелем: раз в 8 секунд спрашивает adb, не подключён ли телефон. Работает, только если adb уже есть на компьютере.
    async Task PhoneWatchLoop()
    {
        await Task.Delay(TimeSpan.FromSeconds(20));
        while (true)
        {
            try
            {
                if (!phoneChecking && !ops.Snapshot().Any(v => v.State is OpState.Queued or OpState.Running))
                {
                    var adb = PhoneApps.FindAdb();
                    if (adb != null)
                    {
                        var dev = (await PhoneApps.Devices(adb, CancellationToken.None)).FirstOrDefault(d => d.State == "device");
                        if (dev != null && phoneAsked.Add(dev.Serial)) await CheckPhone(true);
                        else if (dev == null) phoneAsked.Clear();   // отключили кабель — в следующий раз спросим снова
                    }
                }
            }
            catch { /* нет связи или adb занят — попробуем в следующий раз */ }
            await Task.Delay(TimeSpan.FromSeconds(8));
        }
    }

    // Читает, что подключено и какие версии. auto = пришло само при подключении кабеля: тогда задаём вопрос «Обновить?».
    async Task CheckPhone(bool auto)
    {
        if (phoneChecking) return;
        phoneChecking = true;
        try
        {
            var adb = PhoneApps.FindAdb();
            if (adb == null) { phoneStatus = null; phoneSerial = null; phoneStates = new(); if (currentView == "phone") BuildPhone(); return; }
            phoneStatus = "Ищу телефон…";
            if (currentView == "phone") BuildPhone();
            var devs = await PhoneApps.Devices(adb, CancellationToken.None);
            var ready = devs.FirstOrDefault(d => d.State == "device");
            if (ready == null)
            {
                phoneSerial = null; phoneStates = new();
                phoneStatus = devs.Any(d => d.State == "unauthorized")
                    ? "Телефон виден, но на нём нужно нажать «Разрешить отладку по USB»."
                    : "Телефон по кабелю не найден. Подключите его и включите «Отладку по USB» (Параметры разработчика).";
                if (currentView == "phone") BuildPhone();
                return;
            }
            phoneSerial = ready.Serial;
            phoneStatus = "Проверяю версии…";
            if (currentView == "phone") BuildPhone();
            phoneStates = await PhoneApps.Check(adb, ready.Serial, CancellationToken.None);
            phoneStatus = "Телефон подключён.";
            if (currentView == "phone") BuildPhone();
            if (auto)
            {
                var upd = phoneStates.Where(s => s.IsInstalled && s.HasUpdate).ToList();
                if (upd.Count > 0)
                {
                    var text = "К компьютеру подключён телефон. Есть обновления:\n\n" +
                               string.Join("\n", upd.Select(s => $"• {s.App.Name}: {s.Installed} → {s.Latest}")) +
                               "\n\nОбновить по кабелю?";
                    if (Loc.Box(this, text, "Телефон", MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes)
                        foreach (var s in upd) _ = UpdatePhoneApp(s);
                }
            }
        }
        catch (Exception ex)
        {
            phoneStatus = "Не получилось проверить телефон: " + ex.Message;
            if (currentView == "phone") BuildPhone();
        }
        finally { phoneChecking = false; }
    }

    Task UpdatePhoneApp(PhoneState s)
    {
        var key = "phone:" + s.App.Id;
        var verb = s.IsInstalled ? "Обновление" : "Установка";
        return RunOp(key, s.App.Name + " (телефон)", verb, () => { if (currentView == "phone") BuildPhone(); }, async (item, ct) =>
        {
            var adb = PhoneApps.FindAdb();
            var serial = phoneSerial;
            if (adb == null || serial == null) { item.Fail("телефон не подключён"); return false; }
            try
            {
                item.SetPhase("Проверяю телефон…");
                var devs = await PhoneApps.Devices(adb, ct);
                if (!devs.Any(d => d.Serial == serial && d.State == "device")) { item.Fail("телефон отключился или не разрешил отладку"); return false; }
                var progress = new Progress<int?>(p => item.SetPercent(p));
                var apk = await PhoneApps.DownloadApk(s.App, progress, ct);
                item.SetPhase("Ставлю на телефон…");
                var r = await PhoneApps.Install(adb, serial, apk, ct);
                if (!r.Ok && r.SignatureMismatch)
                {
                    var yes = await Dispatcher.InvokeAsync(() => Loc.Box(this,
                        $"«{s.App.Name}» на телефоне подписано другим ключом (старая сборка), поверх новая не ставится.\n\nУдалить старое и поставить новое? Настройки этого приложения на телефоне пропадут.",
                        "Телефон", MessageBoxButton.YesNo, MessageBoxImage.Warning) == MessageBoxResult.Yes);
                    if (!yes) { item.Fail("отменено: подпись на телефоне другая"); return false; }
                    item.SetPhase("Удаляю старое…");
                    await PhoneApps.Uninstall(adb, serial, s.App, ct);
                    item.SetPhase("Ставлю на телефон…");
                    r = await PhoneApps.Install(adb, serial, apk, ct);
                }
                if (!r.Ok) { item.Fail(r.Text); Toast("Не получилось: " + r.Text); return false; }
                item.SetNote("установлено на телефон");
                Toast($"На телефоне: {s.App.Name}{(s.Latest.Length > 0 ? " " + s.Latest : "")}");
                return true;
            }
            catch (OperationCanceledException) { throw; }
            catch (Exception ex) { item.Fail(ex.Message); Toast("Не получилось: " + ex.Message); return false; }
        });
    }

    // ——— Файл на компьютер («Загрузки») и страницы-игры на телефон ———

    Task DownloadPhoneFile(PhoneApp app)
        => RunOp("phonefile:" + app.Id, app.Name + " (файл)", "Скачивание", () => { if (currentView == "phone") BuildPhone(); }, async (item, ct) =>
        {
            try
            {
                item.SetPhase("Скачиваю и проверяю…");
                var progress = new Progress<int?>(p => item.SetPercent(p));
                var path = await PhoneApps.SaveToDownloads(app, progress, ct);
                item.SetNote("сохранено в «Загрузки»");
                Toast("Файл сохранён: " + path);
                try { System.Diagnostics.Process.Start("explorer.exe", "/select,\"" + path + "\""); } catch { }
                return true;
            }
            catch (OperationCanceledException) { throw; }
            catch (Exception ex) { item.Fail(ex.Message); Toast("Не получилось: " + ex.Message); return false; }
        });

    Task PushPhoneFile(PhoneApp app)
        => RunOp("phonepush:" + app.Id, app.Name + " (на телефон)", "Отправка", () => { if (currentView == "phone") BuildPhone(); }, async (item, ct) =>
        {
            var adb = PhoneApps.FindAdb();
            var serial = phoneSerial;
            if (adb == null || serial == null) { item.Fail("телефон не подключён"); return false; }
            try
            {
                item.SetPhase("Скачиваю и проверяю…");
                var progress = new Progress<int?>(p => item.SetPercent(p));
                var file = await PhoneApps.DownloadApk(app, progress, ct);
                item.SetPhase("Кладу в «Загрузки» на телефоне…");
                var r = await PhoneApps.Push(adb, serial, file, app.Asset, ct);
                if (!r.Ok) { item.Fail(r.Text); Toast("Не получилось: " + r.Text); return false; }
                item.SetNote("файл на телефоне");
                Toast("Файл на телефоне: «Загрузки» → " + app.Asset + ". Откройте его в «Файлах».");
                return true;
            }
            catch (OperationCanceledException) { throw; }
            catch (Exception ex) { item.Fail(ex.Message); Toast("Не получилось: " + ex.Message); return false; }
        });

    // ——— Вкладка «Телефон» ———

    static readonly (string Id, string Title)[] PhoneCats =
    {
        ("game", "Игры"), ("net", "Сеть и связь"), ("screen", "Экран телефона"), ("ai", "Нейросеть"), ("launcher", "Лаунчер и панели"), ("other", "Другое"),
    };

    void BuildPhone()
    {
        PhoneBody.Children.Clear();
        PhoneBody.Children.Add(new TextBlock { Text = "Телефон", FontSize = 22, FontWeight = FontWeights.SemiBold });
        PhoneBody.Children.Add(new TextBlock
        {
            Text = "Все Android-приложения проекта в одном месте: ставятся и обновляются на телефоне по кабелю или скачиваются файлом.",
            Foreground = Res("Muted"), TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 16, 12),
        });

        var tabs = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 0, 0, 14) };
        foreach (var (id, text) in new[] { ("apps", "Приложения"), ("cable", "Подключение по кабелю"), ("help", "Как это работает") })
        {
            var b = new Button { Content = text, Style = (Style)FindResource(phoneTab == id ? "Primary" : "Ghost"), Margin = new Thickness(0, 0, 8, 0) };
            var tid = id;
            b.Click += (_, _) => { phoneTab = tid; BuildPhone(); };
            tabs.Children.Add(b);
        }
        PhoneBody.Children.Add(tabs);

        if (phoneTab == "cable") BuildPhoneCable();
        else if (phoneTab == "help") BuildPhoneHelp();
        else BuildPhoneApps();
    }

    void BuildPhoneApps()
    {
        var head = new StackPanel { Margin = new Thickness(0, 0, 0, 4) };
        head.Children.Add(new TextBlock
        {
            Text = phoneSerial != null
                ? "Телефон подключён по кабелю — приложения можно ставить кнопкой."
                : "Телефон по кабелю не подключён. Приложение можно скачать файлом («Скачать файл») и перенести на телефон самому. Кабель настраивается во вкладке «Подключение по кабелю».",
            TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 8),
        });
        var row = new StackPanel { Orientation = Orientation.Horizontal };
        if (PhoneApps.FindAdb() != null)
        {
            var check = new Button { Content = "Проверить телефон", Style = (Style)FindResource("Ghost"), Margin = new Thickness(0, 0, 8, 0), IsEnabled = !phoneChecking };
            check.Click += (_, _) => _ = CheckPhone(false);
            row.Children.Add(check);
            var upd = phoneStates.Where(x => x.IsInstalled && x.HasUpdate && !ops.IsActive("phone:" + x.App.Id)).ToList();
            if (phoneSerial != null && upd.Count > 0)
            {
                var all = new Button { Content = $"Обновить всё ({upd.Count})", Style = (Style)FindResource("Primary") };
                all.Click += (_, _) => { foreach (var x in upd) _ = UpdatePhoneApp(x); };
                row.Children.Add(all);
            }
        }
        head.Children.Add(row);
        PhoneBody.Children.Add(head);

        var apps = PhoneApps.All;
        foreach (var (cat, title) in PhoneCats)
        {
            var list = apps.Where(a => (PhoneCats.Any(c => c.Id == a.Category) ? a.Category : "other") == cat).OrderBy(a => a.Name).ToList();
            if (list.Count == 0) continue;
            PhoneBody.Children.Add(new TextBlock { Text = title, FontSize = 16, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 10, 0, 8) });
            foreach (var a in list) PhoneBody.Children.Add(FbCard(PhoneAppCard(a)));
        }
        PhoneBody.Children.Add(new TextBlock
        {
            Text = "Файлы берутся только из наших релизов на GitHub, перед установкой проверяется контрольная сумма. Приложения не из Google Play — телефон может предупредить об этом, это нормально.",
            Foreground = Res("Muted"), FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 16, 0),
        });
    }

    UIElement PhoneAppCard(PhoneApp app)
    {
        var s = phoneStates.FirstOrDefault(x => x.App.Id == app.Id);
        var col = new StackPanel();
        var head = new StackPanel { Orientation = Orientation.Horizontal };
        head.Children.Add(new TextBlock { Text = app.Name, FontWeight = FontWeights.SemiBold, FontSize = 15 });
        head.Children.Add(new TextBlock
        {
            Text = app.Kind == "web" ? "Страница (открывается в браузере телефона)" : "Приложение Android",
            Foreground = Res("Muted"), FontSize = 12, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(10, 1, 0, 0),
        });
        col.Children.Add(head);
        if (app.Desc.Length > 0)
            col.Children.Add(new TextBlock { Text = app.Desc, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 0, 6) });

        string? info = null;
        if (app.Kind == "apk" && phoneSerial != null && s != null)
            info = !s.IsInstalled ? "На телефоне не установлено" + (s.Latest.Length > 0 ? ", в релизе " + s.Latest : "")
                 : s.HasUpdate ? $"На телефоне {s.Installed}, вышла {s.Latest}"
                 : s.Unknown ? $"На телефоне {s.Installed} (какая версия новее — узнать нельзя)"
                 : $"{s.Installed} — самая свежая";
        if (info != null) col.Children.Add(new TextBlock { Text = info, Foreground = Res("Muted"), FontSize = 12, Margin = new Thickness(0, 0, 0, 6) });

        var row = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 2, 0, 0) };
        if (phoneSerial != null && app.Kind == "apk" && s != null)
        {
            var st2 = s;
            var busy = ops.IsActive("phone:" + app.Id);
            var b = new Button
            {
                Content = busy ? "Идёт…" : !s.IsInstalled ? "Установить по кабелю" : s.HasUpdate ? "Обновить" : "Поставить заново",
                Style = (Style)FindResource(!s.IsInstalled || s.HasUpdate ? "Primary" : "Ghost"), Margin = new Thickness(0, 0, 8, 0), IsEnabled = !busy,
            };
            b.Click += (_, _) => _ = UpdatePhoneApp(st2);
            row.Children.Add(b);
        }
        if (phoneSerial != null && app.Kind == "web")
        {
            var busy = ops.IsActive("phonepush:" + app.Id);
            var b = new Button { Content = busy ? "Идёт…" : "Отправить на телефон", Style = (Style)FindResource("Primary"), Margin = new Thickness(0, 0, 8, 0), IsEnabled = !busy };
            b.Click += (_, _) => _ = PushPhoneFile(app);
            row.Children.Add(b);
        }
        var busyFile = ops.IsActive("phonefile:" + app.Id);
        var f = new Button
        {
            Content = busyFile ? "Скачиваю…" : "Скачать файл",
            Style = (Style)FindResource(phoneSerial == null ? "Primary" : "Ghost"), IsEnabled = !busyFile,
        };
        f.Click += (_, _) => _ = DownloadPhoneFile(app);
        row.Children.Add(f);
        col.Children.Add(row);
        return col;
    }

    void BuildPhoneCable()
    {
        var st = new StackPanel();
        var adb = PhoneApps.FindAdb();
        if (adb == null)
        {
            st.Children.Add(new TextBlock
            {
                Text = "Для работы с телефоном по кабелю нужна маленькая программа adb от Google (около 7 МБ). Лаунчер скачает её сам, только с сайта Google, и положит в свою папку — ничего не устанавливается в систему.",
                TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10),
            });
            var get = new Button { Content = phoneAdbFetching ? "Скачиваю…" : "Скачать adb", Style = (Style)FindResource("Primary"), HorizontalAlignment = HorizontalAlignment.Left, IsEnabled = !phoneAdbFetching };
            get.Click += async (_, _) =>
            {
                phoneAdbFetching = true; BuildPhone();
                try { await PhoneApps.FetchAdb(null, CancellationToken.None); Toast("adb скачан"); }
                catch (Exception ex) { Toast("Не получилось скачать adb: " + ex.Message); }
                phoneAdbFetching = false;
                BuildPhone();
                _ = CheckPhone(false);
            };
            st.Children.Add(get);
        }
        else
        {
            st.Children.Add(new TextBlock { Text = phoneStatus ?? "Нажмите «Проверить телефон».", TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 10) });
            var check = new Button { Content = "Проверить телефон", Style = (Style)FindResource("Primary"), HorizontalAlignment = HorizontalAlignment.Left, IsEnabled = !phoneChecking };
            check.Click += (_, _) => _ = CheckPhone(false);
            st.Children.Add(check);
            st.Children.Add(new TextBlock
            {
                Text = "Подключили телефон, а он не находится? Откройте «Как это работает» — там по шагам, как включить отладку по USB.",
                Foreground = Res("Muted"), FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 10, 0, 0),
            });
        }
        PhoneBody.Children.Add(FbCard(st));
    }

    static TextBlock PhoneH(string t) => new() { Text = t, FontWeight = FontWeights.SemiBold, FontSize = 15, Margin = new Thickness(0, 0, 0, 6) };
    static TextBlock PhoneP(string t) => new() { Text = t, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 0, 0, 4) };

    void BuildPhoneHelp()
    {
        var a = new StackPanel();
        a.Children.Add(PhoneH("Способ 1 — по кабелю (быстрее всего)"));
        a.Children.Add(PhoneP("1. На телефоне: Параметры → О телефоне → семь раз нажмите «Номер сборки» (появится «Режим разработчика»)."));
        a.Children.Add(PhoneP("2. Параметры → Для разработчиков → включите «Отладка по USB»."));
        a.Children.Add(PhoneP("3. Подключите телефон кабелем к компьютеру и на экране телефона нажмите «Разрешить отладку по USB»."));
        a.Children.Add(PhoneP("4. Во вкладке «Подключение по кабелю» нажмите «Проверить телефон». Дальше в «Приложениях» — «Установить по кабелю» или «Обновить»."));
        a.Children.Add(PhoneP("Когда телефон подключён, лаунчер сам спросит про обновления установленных приложений."));
        PhoneBody.Children.Add(FbCard(a));

        var b = new StackPanel();
        b.Children.Add(PhoneH("Способ 2 — файлом, без кабеля"));
        b.Children.Add(PhoneP("1. В «Приложениях» нажмите «Скачать файл»: он сохранится в папку «Загрузки» на компьютере, лаунчер проверит контрольную сумму."));
        b.Children.Add(PhoneP("2. Перенесите файл на телефон: по кабелю как обычный файл, через Telegram себе в «Избранное» или через облако."));
        b.Children.Add(PhoneP("3. На телефоне откройте файл. Если Android спросит — разрешите установку из этого источника."));
        b.Children.Add(PhoneP("4. Чтобы обновить, скачайте файл ещё раз и откройте его: новая версия встанет поверх старой."));
        PhoneBody.Children.Add(FbCard(b));

        var c = new StackPanel();
        c.Children.Add(PhoneH("Игры-страницы (например, «Мировое господство»)"));
        c.Children.Add(PhoneP("Это один файл .html, ставить его не нужно. Нажмите «Отправить на телефон» (по кабелю) или скачайте файл и перенесите сами, потом откройте его в «Файлах» → «Открыть в Chrome»."));
        PhoneBody.Children.Add(FbCard(c));

        var d = new StackPanel();
        d.Children.Add(PhoneH("Если что-то не получилось"));
        d.Children.Add(PhoneP("«Подписано другим ключом» — приложение на телефоне собрано по-другому (старая сборка). Поверх оно не ставится: лаунчер спросит, можно ли удалить старое. Данные приложения на телефоне при этом пропадут."));
        d.Children.Add(PhoneP("«Телефон запретил установку по кабелю» — в «Параметрах разработчика» включите «Установка по USB» (на некоторых телефонах нужно войти в аккаунт производителя)."));
        d.Children.Add(PhoneP("Телефон не находится — попробуйте другой кабель (бывают кабели только для зарядки) и режим USB «Передача файлов»."));
        PhoneBody.Children.Add(FbCard(d));
    }
}
