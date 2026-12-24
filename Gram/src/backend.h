#pragma once
#include <QJsonObject>
#include <QObject>

// Что-то, что умеет принимать запросы TDLib (JSON) и присылать ответы и обновления (тоже JSON).
// Настоящий — TdBackend (библиотека tdjson), для проверки интерфейса без Telegram — MockBackend (ключ --mock).
class Backend : public QObject {
    Q_OBJECT
public:
    explicit Backend(QObject *parent = nullptr) : QObject(parent) {}
    virtual void send(const QJsonObject &request) = 0;
    virtual void shutdown() {}
    virtual bool isMock() const { return false; }
signals:
    void received(const QJsonObject &event);
};
