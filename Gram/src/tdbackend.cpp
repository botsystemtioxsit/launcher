#include "tdbackend.h"
#include <QCoreApplication>
#include <QDir>
#include <QJsonDocument>
#include <chrono>
#ifndef Q_OS_WIN
#include <dlfcn.h>
#endif

TdBackend::TdBackend(QObject *parent) : Backend(parent) {}

TdBackend::~TdBackend() { shutdown(); }

void *TdBackend::resolve(const char *name) {
#ifdef Q_OS_WIN
    return reinterpret_cast<void *>(lib_.resolve(name));
#else
    return handle_ ? dlsym(handle_, name) : nullptr;
#endif
}

bool TdBackend::load(QString *error) {
#ifdef Q_OS_WIN
    const QStringList names = {"tdjson.dll"};
#else
    const QStringList names = {"libtdjson.so"};
#endif
    QStringList tried;
    const QString dir = QCoreApplication::applicationDirPath();
    QStringList candidates;
    for (const QString &n : names) {
        candidates << dir + "/" + n << dir + "/lib/" + n << dir + "/../lib/" + n << n;
    }
    for (const QString &c : candidates) {
#ifdef Q_OS_WIN
        lib_.setFileName(c);
        if (lib_.load()) break;
        tried << c + ": " + lib_.errorString();
#else
        handle_ = dlopen(c.toUtf8().constData(), RTLD_NOW | RTLD_LOCAL);
        if (handle_) break;
        const char *e = dlerror();
        tried << c + ": " + (e ? QString::fromUtf8(e) : QString("не открылась"));
#endif
    }
#ifdef Q_OS_WIN
    const bool opened = lib_.isLoaded();
#else
    const bool opened = handle_ != nullptr;
#endif
    if (!opened) {
        if (error) *error = "Не найдена библиотека Telegram (tdjson). Переустановите программу.\n" + tried.join("\n");
        return false;
    }
    create_ = reinterpret_cast<CreateFn>(resolve("td_create_client_id"));
    send_ = reinterpret_cast<SendFn>(resolve("td_send"));
    receive_ = reinterpret_cast<ReceiveFn>(resolve("td_receive"));
    execute_ = reinterpret_cast<ExecuteFn>(resolve("td_execute"));
    if (!create_ || !send_ || !receive_) {
        if (error) *error = "Библиотека tdjson слишком старая: нет td_create_client_id.";
        return false;
    }
    if (execute_) execute_("{\"@type\":\"setLogVerbosityLevel\",\"new_verbosity_level\":1}");
    client_ = create_();
    // TDLib начинает присылать события только после первого запроса — без него «ждём вечно»
    send_(client_, "{\"@type\":\"getOption\",\"name\":\"version\"}");
    started_ = true;
    thread_ = std::thread([this] { loop(); });
    return true;
}

void TdBackend::loop() {
    while (!stop_) {
        const char *res = receive_(1.0);
        if (!res) continue;
        QJsonParseError pe;
        const QJsonDocument doc = QJsonDocument::fromJson(QByteArray(res), &pe);
        if (pe.error != QJsonParseError::NoError || !doc.isObject()) continue;
        const QJsonObject o = doc.object();
        if (o.value("@type").toString() == "updateAuthorizationState" &&
            o.value("authorization_state").toObject().value("@type").toString() == "authorizationStateClosed")
            closed_ = true;
        QMetaObject::invokeMethod(this, [this, o] { emit received(o); }, Qt::QueuedConnection);
        if (closed_) break;
    }
}

void TdBackend::send(const QJsonObject &request) {
    if (!started_) return;
    const QByteArray b = QJsonDocument(request).toJson(QJsonDocument::Compact);
    send_(client_, b.constData());
}

void TdBackend::shutdown() {
    if (!started_) return;
    started_ = false;
    // просим TDLib закрыться и ждём «закрыто» (до 4 секунд), чтобы база на диске не осталась повреждённой
    const QByteArray b("{\"@type\":\"close\"}");
    send_(client_, b.constData());
    for (int i = 0; i < 40 && !closed_; ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    stop_ = true;
    if (thread_.joinable()) thread_.join();
}
