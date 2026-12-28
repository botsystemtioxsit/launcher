#include "mainwindow.h"
#include "mockbackend.h"
#include "prefs.h"
#include "singleinstance.h"
#include "tdbackend.h"
#include "theme.h"
#include <QApplication>
#include "mobile.h"
#include <QDir>
#include <QSettings>
#include <QTemporaryDir>
#include <QFont>
#include <QPixmapCache>
#include <QTimer>
#include <thread>
#ifdef Q_OS_WIN
#include <windows.h>
#include <QWinEventNotifier>
#endif

int runLogicSelfTest();

int main(int argc, char **argv) {
    for (int i = 1; i < argc; ++i)
        if (QByteArray(argv[i]) == "--version") { printf("%s\n", GSG_VERSION); return 0; }      // без окна и без QApplication
    for (int i = 1; i < argc; ++i) {
        const QByteArray a(argv[i]);
#ifndef Q_OS_WIN   // на Windows плагина offscreen в поставке нет — без экрана проверки идут на обычной платформе (иначе окно ошибки висит вечно)
        if ((a == "--selftest-td" || a == "--selftest-logic") && qEnvironmentVariableIsEmpty("QT_QPA_PLATFORM")) qputenv("QT_QPA_PLATFORM", "offscreen");
#endif
    }
    {   // телефон: весь интерфейс на ~13% мельче (QT_SCALE_FACTOR должен быть задан до создания QApplication); GSG_UI_SCALE — для проверок
        const QByteArray sc = qgetenv("GSG_UI_SCALE");
        if (!sc.isEmpty()) qputenv("QT_SCALE_FACTOR", sc);
#ifdef Q_OS_ANDROID
        else if (qEnvironmentVariableIsEmpty("QT_SCALE_FACTOR")) qputenv("QT_SCALE_FACTOR", "0.87");
#endif
    }
    QApplication app(argc, argv);
    app.setOrganizationName("GhostShell");
    app.setApplicationName("GhostShellGram");
    app.setApplicationVersion(GSG_VERSION);
    bool mock = false, selftestTd = false, selftestLogic = false, embed = false;
    QString shots;
    bool bench = false;
    const QStringList args = app.arguments();
    for (int i = 1; i < args.size(); ++i) {
        if (args[i] == "--profile" && i + 1 < args.size()) Prefs::setProfile(args[++i]);       // дополнительный аккаунт: свои данные и настройки
        if (args[i] == "--selftest-logic") selftestLogic = true;
        if (args[i] == "--version") { printf("%s\n", GSG_VERSION); return 0; }
        if (args[i] == "--mock") mock = true;
        if (args[i] == "--bench") { bench = true; mock = true; }
        if (args[i] == "--embed") embed = true;
        if (args[i] == "--selftest-td") selftestTd = true;
        if (args[i] == "--shots" && i + 1 < args.size()) { shots = args[++i]; mock = true; }
    }
    if (selftestLogic) {   // проверка без окна и сети: настройки и данные кладём во временную папку
        static QTemporaryDir tmp;
        qputenv("GSG_DATA", tmp.path().toUtf8());
        QSettings::setDefaultFormat(QSettings::IniFormat);
        QSettings::setPath(QSettings::IniFormat, QSettings::UserScope, tmp.path());
        const int rc = runLogicSelfTest();
        return rc;
    }
    app.setStyleSheet(Theme::styleSheet());
    if (uiMobile()) { QApplication::setStartDragDistance(24); installTouchFilter(); }      // палец дрожит: короткий сдвиг — нажатие, а не перетаскивание
    Theme::installMenuStyle(&app);
    QString err;
    if (selftestTd) {   // проверка сборки: tdjson находится, открывается и TDLib доходит до «введите номер» (сеть не нужна)
        TdBackend td;
        if (!td.load(&err)) { fprintf(stderr, "tdjson: %s\n", qPrintable(err)); return 2; }
        Session probe(&td);
        int rc = 3;
        QObject::connect(&probe, &Session::authChanged, &app, [&](int a, const QString &) {
            if (a == Session::WaitPhone) { printf("TDLib отвечает: ждёт номер телефона\n"); rc = 0; app.quit(); }
            if (a == Session::NeedKeys) { printf("TDLib загружен, но ключей api_id/api_hash нет\n"); rc = 0; app.quit(); }
        });
        QTimer::singleShot(40000, &app, [&] { fprintf(stderr, "TDLib не ответил за 40 секунд\n"); app.quit(); });
        app.exec();
        td.shutdown();
        return rc;
    }
#ifndef Q_OS_ANDROID
    // Уже работает такой же Gram (свёрнут в трей, не успел закрыться): поднимаем его окно, вторую копию TDLib не запускаем
    if ((!mock || qEnvironmentVariableIsSet("GSG_FORCE_SINGLE")) && shots.isEmpty() && !bench && qEnvironmentVariableIsEmpty("GSG_EMBED_TEST") && !SingleInstance::acquire(Prefs::profile())) return 0;
#endif
    QPixmapCache::setCacheLimit(48 * 1024);   // фото чатов и сообщений: стандартных 10 МБ не хватает на длинный список, и их декодировали бы заново при каждой прокрутке
    Backend *be = nullptr;
    if (mock) {
        be = new MockBackend;
    } else {
        auto *td = new TdBackend;
        if (!td->load(&err)) { delete td; td = nullptr; }
        be = td;
    }
    Session *session = new Session(be ? be : static_cast<Backend *>(new MockBackend));
    MainWindow w(session, be ? QString() : err);
    if (embed) w.setEmbedded();
    w.show();
    SingleInstance::attach(&w);
    if (embed) {   // этот Gram — вкладка другого окна: сообщаем номер своего окна и ждём команды закрыться (или конца ввода, если главное окно пропало)
        printf("GSG_WID %llu\n", static_cast<unsigned long long>(w.winId()));
        fflush(stdout);
        std::thread([&w] {
            int c;
            while ((c = fgetc(stdin)) != EOF) if (c == 'q') break;
            QMetaObject::invokeMethod(&w, [&w] { w.close(); QCoreApplication::quit(); }, Qt::QueuedConnection);
        }).detach();
    }
    if (const QByteArray et = qgetenv("GSG_EMBED_TEST"); !et.isEmpty() && !embed) w.runEmbedTest(QString::fromUtf8(et));
#ifdef Q_OS_WIN
    // Лаунчер просит программу выйти перед обновлением: событие «GhostShell.Plugin.Quit.<номер>» (так же делают остальные программы Ghost Shell)
    if (Prefs::profile() == "main") {
        HANDLE quitEvent = CreateEventW(nullptr, FALSE, FALSE, L"GhostShell.Plugin.Quit.gram");
        if (quitEvent) {
            auto *n = new QWinEventNotifier(quitEvent, &app);
            QObject::connect(n, &QWinEventNotifier::activated, &app, [&w] { w.close(); });
        }
    }
#endif
    if (!shots.isEmpty()) { QDir().mkpath(shots); w.runShots(shots); }
    if (bench) w.runBench();
    const int rc = app.exec();
    return rc;
}
