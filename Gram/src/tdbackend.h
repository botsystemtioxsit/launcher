#pragma once
#include "backend.h"
#include <QLibrary>
#include <atomic>
#include <thread>

// Обёртка над tdjson (TDLib, JSON-интерфейс): td_create_client_id / td_send / td_receive / td_execute.
class TdBackend : public Backend {
    Q_OBJECT
public:
    explicit TdBackend(QObject *parent = nullptr);
    ~TdBackend() override;
    bool load(QString *error);        // найти и открыть tdjson рядом с программой или в системе
    void send(const QJsonObject &request) override;
    void shutdown() override;

private:
    typedef int (*CreateFn)();
    typedef void (*SendFn)(int, const char *);
    typedef const char *(*ReceiveFn)(double);
    typedef const char *(*ExecuteFn)(const char *);
    QLibrary lib_;
    void *handle_ = nullptr;          // Linux: открываем библиотеку через dlopen — так видна настоящая причина, если не открылась
    void *resolve(const char *name);
    CreateFn create_ = nullptr;
    SendFn send_ = nullptr;
    ReceiveFn receive_ = nullptr;
    ExecuteFn execute_ = nullptr;
    int client_ = 0;
    std::thread thread_;
    std::atomic<bool> stop_{false};
    std::atomic<bool> closed_{false};
    bool started_ = false;
    void loop();
};
