#pragma once
#include "backend.h"
#include "models.h"
#include <QHash>
#include <QSet>
#include <QJsonObject>
#include <functional>

// Вся «умная» часть: разбирает ответы TDLib, ведёт списки чатов и сообщений, отправляет запросы.
class Session : public QObject {
    Q_OBJECT
public:
    enum Auth { Starting, NeedKeys, WaitPhone, WaitCode, WaitPassword, WaitOther, Ready, Closed };
    struct Proxy { QString type; QString server; int port = 0; QString secret; QString user; QString pass; };   // type: "" | mtproto | socks5

    explicit Session(Backend *backend, QObject *parent = nullptr);
    ChatModel chats;
    MessageModel msgs;

    static QString dataDir();
    static bool apiKeys(int *id, QString *hash);
    static Proxy savedProxy();
    static void saveProxy(const Proxy &p);

    Auth auth() const { return auth_; }
    qint64 currentChat() const { return current_; }
    QString userName(qint64 id) const { return names_.value(id); }
    QString myName() const { return myName_; }
    bool isMock() const { return be_->isMock(); }

    void setPhone(const QString &phone);
    void submitCode(const QString &code);
    void submitPassword(const QString &password);
    void logOut();
    void applyProxy(const Proxy &p);

    void openChat(qint64 chatId);
    void closeChat();
    void loadOlder();
    void sendText(const QString &text);
    void sendFile(const QString &path);
    void markRead();
    void setActive(bool active) { active_ = active; if (active) markRead(); }
    void shutdown() { be_->shutdown(); }

signals:
    void authChanged(int state, const QString &info);
    void authError(const QString &text);
    void connectionText(const QString &text);
    void infoMessage(const QString &text);
    void chatOpened(qint64 id);
    void chatTitleChanged(qint64 id);
    void historyLoaded(bool initial);
    void unreadChanged(int total);

private:
    Backend *be_;
    Auth auth_ = Starting;
    qint64 current_ = 0;
    qint64 myId_ = 0;
    QString myName_;
    bool active_ = true;
    bool loadingOlder_ = false;
    int emptyOlder_ = 0;
    qint64 extra_ = 1;
    QHash<qint64, std::function<void(const QJsonObject &)>> callbacks_;
    QHash<qint64, QString> names_;
    QHash<int, QString> filePaths_;
    QSet<int> downloading_;

    void request(QJsonObject obj, std::function<void(const QJsonObject &)> cb = nullptr);
    void handle(const QJsonObject &o);
    void handleAuth(const QJsonObject &state);
    void sendParameters();
    void afterReady();
    void parseChat(const QJsonObject &chat);
    void applyPositions(ChatInfo &c, const QJsonArray &positions);
    void applyLast(ChatInfo &c, const QJsonObject &last);
    MsgInfo parseMessage(const QJsonObject &m);
    QString describe(const QJsonObject &content, MsgInfo *into);
    void learnUser(const QJsonObject &user);
    void wantFile(const QJsonObject &file, int *idOut, QString *pathOut);
    void fileUpdated(const QJsonObject &file);
    void emitUnread();
};
