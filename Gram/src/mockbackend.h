#pragma once
#include "backend.h"
#include <QHash>

// Подставной «Telegram» для проверки интерфейса без сети и без ключей: ключ --mock.
// Код входа 12345 (верный), 11111 (потребует облачный пароль «pass»), остальное — «неверный код».
class MockBackend : public Backend {
    Q_OBJECT
public:
    explicit MockBackend(QObject *parent = nullptr);
    void send(const QJsonObject &request) override;
    bool isMock() const override { return true; }
    const QVector<QJsonObject> &requests() const { return log_; }     // что просили у «Telegram» (для проверок)
private:
    qint64 nextId_ = 9000LL * 1048576;
    QString photoPath_;
    bool storiesSent_ = false;
    QVector<QJsonObject> log_;
    void later(int ms, const QJsonObject &o);
    void reply(const QJsonObject &req, QJsonObject res);
    QJsonObject chat(qint64 id, const QString &title, const QString &type, const QString &last, qint64 date, int unread, qint64 order, bool out = false);
    QJsonObject message(qint64 chatId, qint64 id, bool out, qint64 date, const QString &text, qint64 user = 1);
    QJsonArray folderPositions(qint64 id, qint64 order);
    QJsonObject history(qint64 chatId);
};
