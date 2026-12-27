#include "notifyhub.h"
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>
#include <QUuid>
#include <QProcessEnvironment>
#ifdef Q_OS_WIN
#include <windows.h>
#endif

namespace {
QString hubDir() {
#ifdef Q_OS_WIN
    const QString base = qEnvironmentVariable("APPDATA");
    if (base.isEmpty()) return {};
    return base + "/BattleLauncher/notify";
#else
    const QString env = qEnvironmentVariable("GSL_HOME");
    if (!env.isEmpty()) return env + "/notify";
    QString xdg = qEnvironmentVariable("XDG_DATA_HOME");
    if (xdg.isEmpty()) xdg = QDir::homePath() + "/.local/share";
    return xdg + "/ghost-shell-launcher/notify";
#endif
}
}

namespace NotifyHub {

bool launcherRunning() {
#ifdef Q_OS_ANDROID
    return false;
#elif defined(Q_OS_WIN)
    HANDLE h = OpenMutexW(SYNCHRONIZE, FALSE, L"BattleLauncher.SingleInstance");
    if (!h) return false;
    CloseHandle(h);
    return true;
#else
    // Лаунчер для Linux пишет свой номер процесса в hub.pid, пока слушает папку уведомлений
    QFile f(QFileInfo(hubDir()).absolutePath() + "/hub.pid");
    if (!f.open(QIODevice::ReadOnly)) return false;
    const QString pid = QString::fromUtf8(f.readAll()).trimmed();
    bool ok = false;
    const int n = pid.toInt(&ok);
    if (!ok || n <= 1) return false;
    QFile cmd(QString("/proc/%1/cmdline").arg(n));
    if (!cmd.open(QIODevice::ReadOnly)) return false;
    return cmd.readAll().contains("ghost-shell-launcher");
#endif
}

bool send(const QString &app, const QString &title, const QString &text, const QString &launch) {
    if (!launcherRunning()) return false;
    const QString dir = hubDir();
    if (dir.isEmpty() || !QDir().mkpath(dir)) return false;
    QJsonObject o;
    o["app"] = app;
    o["title"] = title.left(60);
    o["text"] = text.left(250);
    o["launch"] = launch;
    const QString base = dir + "/" + QUuid::createUuid().toString(QUuid::Id128);
    QFile f(base + ".tmp");
    if (!f.open(QIODevice::WriteOnly)) return false;
    f.write(QJsonDocument(o).toJson(QJsonDocument::Compact));
    f.close();
    return QFile::rename(base + ".tmp", base + ".json");   // сначала .tmp, потом переименование: лаунчер никогда не прочтёт недописанный файл
}

}
