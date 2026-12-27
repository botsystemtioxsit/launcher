#pragma once
#include "backend.h"
#include "models.h"
#include <QColor>
#include <QHash>
#include <QPair>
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
    qint64 myId() const { return myId_; }
    struct FolderInfo { int id = 0; QString name; qint64 emojiId = 0; };   // emojiId — кастомный эмодзи в названии (рисуется значком вкладки)
    QVector<FolderInfo> folders;           // папки с чатами (обновляет Telegram)
    // Истории (короткие ролики и картинки): у кого они сейчас есть, в порядке показа — ваши, потом непросмотренные, потом остальные
    struct StoryChat {
        qint64 chatId = 0;
        qint64 order = 0;
        qint64 maxRead = 0;                // самая новая из просмотренных
        QVector<qint64> ids;               // номера историй по возрастанию
        bool unread() const { return !ids.isEmpty() && ids.last() > maxRead; }
    };
    QVector<StoryChat> stories;
    void openStory(qint64 chatId, qint64 storyId);                // «просмотрено» (в режиме «Призрак» ничего не уходит)
    QString userName(qint64 id) const { return names_.value(id); }
    void requestEmoji(const QVector<qint64> &ids) { wantCustomEmoji(ids); }
    QPair<QColor, QColor> profileColors(int id) const { return profileColors_.value(id); }
    QString userPhoto(qint64 id) const { return userPhotoPath_.value(id); }   // скачанное фото профиля (маленькое) или пусто
    QString myName() const { return myName_; }
    QString myPhone() const { return myPhone_; }
    QString myUsername() const { return myUsername_; }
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
    // --- обычные действия Telegram
    void editMessage(qint64 id, const QString &text);
    void deleteMessage(qint64 id, bool revoke);
    void forwardMessage(qint64 toChat, qint64 id);
    void pinMessage(qint64 id, bool pin);
    void react(qint64 id, const QString &emoji, bool remove);
    void sendTyping();
    void setChatPinned(qint64 chat, bool pin);
    void setChatMuted(qint64 chat, bool mute);
    void archiveChat(qint64 chat);
    void markChatUnread(qint64 chat, bool unread);
    void clearHistory(qint64 chat);
    void leaveChat(qint64 chat);           // группа и канал — выйти, личный чат — удалить переписку
    void findChat(const QString &text);    // @имя, t.me/имя или ссылка-приглашение → откроем чат
    void openSaved();                      // «Избранное»
    void openUser(qint64 userId);
    void loadContacts(std::function<void(const QVector<QPair<qint64, QString>> &)> cb);
    void createGroup(const QString &title, const QVector<qint64> &users);
    void createChannel(const QString &title);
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
    void foldersChanged();
    void storiesChanged();                                      // список историй изменился
    void userPhotoChanged(qint64 userId);                        // фото профиля скачалось (аватарка у сообщений, своя аватарка)
    void emojiReady();                                           // картинка кастомного эмодзи скачалась
    void profileColorsReady();                                   // пришёл список цветов профиля (updateProfileAccentColors)
    void openRequested(qint64 chat);                             // чат нашли или создали — показать
    void typingChanged(qint64 chat, const QString &text);        // «печатает…» (пусто — перестал)
    void incoming(qint64 chatId, const QString &title, const QString &text, bool muted);   // новое чужое сообщение

private:
    Backend *be_;
    Auth auth_ = Starting;
    qint64 current_ = 0;
    qint64 myId_ = 0;
    QHash<qint64, QString> userPhotoPath_;
    QSet<int> msgPhotoFiles_;                // фото из переписки: при скачивании копируются в выбранную папку (Prefs::photoDir)
    QHash<int, qint64> userPhotoFile_;       // номер файла фото → чей он
    QSet<int> folderLoaded_;                  // папки, чаты которых уже запрошены
    void loadChatList(const QJsonObject &list, int round = 0);
    void loadStories(int round = 0);
    void sortStories();
    QString myName_, myPhone_, myUsername_;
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
    QHash<qint64, QString> typing_;
    qint64 lastTypingSent_ = 0;
    QString reactionText(const QJsonObject &info) const;
    void openFromChatObject(const QJsonObject &chat);
    void wantCustomEmoji(const QVector<qint64> &ids);       // скачать картинки кастомных эмодзи, которых ещё нет
    QHash<int, QPair<QColor, QColor>> profileColors_;        // номер цвета профиля → два цвета шапки (тёмная тема)
    QSet<qint64> emojiAsked_;
    QHash<int, qint64> emojiFile_;                           // номер файла → номер эмодзи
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
