#include "singleinstance.h"
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QLocalServer>
#include <QLocalSocket>
#include <QPointer>
#include <QThread>
#include <QWidget>
#include <atomic>

namespace {
QLocalServer *g_server = nullptr;
QPointer<QWidget> g_window;
std::atomic<bool> g_closing{false};

QString serverName(const QString &profile) {
    QString user = qEnvironmentVariable("USERNAME");
    if (user.isEmpty()) user = qEnvironmentVariable("USER");
    QString raw = "GhostShellGram-" + user + "-" + profile;
    for (QChar &c : raw) if (!c.isLetterOrNumber() && c != '-') c = '_';
    return raw;
}

void raiseWindow() {
    if (!g_window) return;
    g_window->setWindowState((g_window->windowState() & ~Qt::WindowMinimized) | Qt::WindowActive);
    g_window->show();
    g_window->raise();
    g_window->activateWindow();
}
}

namespace SingleInstance {

bool acquire(const QString &profile) {
    const QString name = serverName(profile);
    QElapsedTimer waited;
    waited.start();
    for (;;) {
        QLocalSocket probe;
        probe.connectToServer(name);
        if (!probe.waitForConnected(300)) break;                 // никого нет — мы первые
        probe.write("show\n");
        probe.flush();
        if (!probe.waitForReadyRead(1500)) break;                // отозвался, но молчит (завис): не ждём вечно, стартуем сами
        const QByteArray reply = probe.readAll().trimmed();
        if (reply == "ok") return false;                         // окно первого поднято — этот запуск не нужен
        if (reply != "closing" || waited.elapsed() > 10000) break;
        probe.disconnectFromServer();
        QThread::msleep(300);                                    // первый ещё закрывается — ждём, пока отпустит файлы TDLib
    }
    QLocalServer::removeServer(name);                            // остаток после аварийного закрытия (на Linux — файл)
    g_server = new QLocalServer(qApp);
    g_server->setSocketOptions(QLocalServer::UserAccessOption);
    if (!g_server->listen(name)) { delete g_server; g_server = nullptr; return true; }   // не вышло — работаем без защиты
    QObject::connect(g_server, &QLocalServer::newConnection, g_server, [] {
        while (QLocalSocket *c = g_server->nextPendingConnection()) {
            QObject::connect(c, &QLocalSocket::readyRead, c, [c] {
                c->readAll();
                const bool closing = g_closing.load();
                c->write(closing ? "closing\n" : "ok\n");
                c->flush();
                if (!closing) raiseWindow();
                c->disconnectFromServer();
            });
            QObject::connect(c, &QLocalSocket::disconnected, c, &QObject::deleteLater);
        }
    });
    return true;
}

void attach(QWidget *window) { g_window = window; }
void closing() { g_closing = true; }

}
