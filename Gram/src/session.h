#pragma once
#include "backend.h"
#include "models.h"
#include <QHash>
#include <QSet>
#include <QJsonObject>
#include <QTimer>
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
    void markRead();                       // само, если разрешено (не «Призрак» и не «прочитаю сам»)
    void markReadNow();                    // по просьбе человека — всегда
    void setActive(bool active);
    void sendTextAt(const QString &text, qint64 when);            // отправить позже (запланированное сообщение)
    void sendReplyText(qint64 replyTo, const QString &text);      // ответ на сообщение (так админ-инструменты шлют команды боту)
    void loadPinned();                     // последнее закреплённое — в полосу над перепиской
    void loadPinnedAll();                  // весь список закреплённых
    void downloadPhoto(int fileId);        // фото по нажатию (экономия трафика)
    struct CallInfo { qint64 chatId = 0; bool active = false; int people = 0; bool recording = false; qint64 recSince = 0; };
    CallInfo call() const { return call_; }
    int unreadHere() const;
    void shutdown() { be_->shutdown(); }
    // Любой запрос к Telegram (TDLib) с ответом — для страниц «Настройки»
    void ask(const QJsonObject &req, std::function<void(const QJsonObject &)> cb) { request(req, std::move(cb)); }

signals:
    void authChanged(int state, const QString &info);
    void authError(const QString &text);
    void connectionText(const QString &text);
    void infoMessage(const QString &text);
    void chatOpened(qint64 id);
    void chatTitleChanged(qint64 id);
    void historyLoaded(bool initial);
    void unreadChanged(int total);
    void pinnedBar(qint64 chat, const QString &text);
    void pinnedList(const QVector<MsgInfo> &list);
    void callChanged();
    void incoming(qint64 chatId, const QString &title, const QString &text, bool muted);   // новое чужое сообщение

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
    CallInfo call_;
    QTimer callTimer_;
    void pollCall();
    void applyOnline();
    void sendWithOptions(const QJsonObject &content, const QJsonObject &opts, qint64 replyTo, std::function<void(const QJsonObject &)> cb);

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
    void wantFile(const QJsonObject &file, int *idOut, QString *pathOut, bool fetch = true);
    void fileUpdated(const QJsonObject &file);
    void emitUnread();
};
