#pragma once
#include "emoji.h"
#include <QAbstractListModel>
#include <QMetaType>
#include <QSortFilterProxyModel>
#include <QSet>
#include <QTimer>
#include <QVector>
#include <functional>

struct ChatInfo {
    qint64 id = 0;
    QString title;
    QString kind;               // user | group | channel | secret
    QString lastText;
    qint64 lastDate = 0;
    bool lastOut = false;
    int unread = 0;
    qint64 order = 0;           // положение в главном списке (чем больше, тем выше)
    bool pinned = false;
    bool muted = false;
    bool online = false;        // у личного чата: собеседник сейчас в сети
    int photoId = 0;
    QString photoPath;
    int callId = 0;             // у группы: номер идущего видеочата (0 — нет)
    QSet<int> folderIds;        // в каких папках с чатами лежит
};

struct MsgInfo {
    qint64 id = 0;
    qint64 chatId = 0;
    bool out = false;
    qint64 date = 0;
    qint64 senderUser = 0;
    QString senderName;         // для сообщений от канала/чата, когда это не пользователь
    QString text;
    int photoId = 0;
    QString photoPath;
    int photoW = 0, photoH = 0;
    bool pending = false;
    bool failed = false;
    bool edited = false;
    bool photoManual = false;   // фото не загружено само (экономия трафика) — ждёт нажатия
    QString reactions;          // «👍 2  [❤ 1]» — реакции под сообщением ([…] — ваша)
    QVector<CustomEm> ems;      // кастомные эмодзи (Premium) в тексте
    qint64 replyTo = 0;         // на какое сообщение это ответ (0 — не ответ)
};
Q_DECLARE_METATYPE(MsgInfo)
Q_DECLARE_METATYPE(ChatInfo)

class ChatModel : public QAbstractListModel {
    Q_OBJECT
public:
    enum Roles { InfoRole = Qt::UserRole + 1, TitleRole };
    explicit ChatModel(QObject *parent = nullptr);
    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : visible_.size(); }
    QVariant data(const QModelIndex &index, int role) const override;
    ChatInfo *find(qint64 id);
    ChatInfo &ensure(qint64 id);
    void touch();                                  // порядок или содержимое изменились — перерисовать (с задержкой, пачкой)
    void clear();
    int rowOf(qint64 id) const;
    int totalUnread() const;
    QVector<ChatInfo> snapshot() const;           // чаты в порядке списка (скрытые — по правилам Prefs)
    void photoReady(int fileId, const QString &path);
private:
    QHash<qint64, ChatInfo> all_;
    QVector<qint64> visible_;
    QTimer timer_;
    void rebuild();
};

class MessageModel : public QAbstractListModel {
    Q_OBJECT
public:
    enum Roles { InfoRole = Qt::UserRole + 1 };
    explicit MessageModel(QObject *parent = nullptr);
    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : list_.size(); }
    QVariant data(const QModelIndex &index, int role) const override;
    std::function<QString(qint64)> nameOf;         // имя по номеру пользователя
    qint64 chatId() const { return chatId_; }
    void reset(qint64 chatId);
    void addOrReplace(const MsgInfo &m, qint64 replaceId = 0);
    void prepend(const QVector<MsgInfo> &olderFirstAscending);
    void setContent(qint64 id, const QString &text, bool edited, const QVector<CustomEm> &ems = {});
    void setReactions(qint64 id, const QString &text);
    void remove(const QVector<qint64> &ids);
    void markFailed(qint64 id);
    void photoReady(int fileId, const QString &path);
    void photoLoading(int fileId);
    void refreshAll();                              // картинки эмодзи подгрузились — перерисовать (пачкой)
    void namesChanged();
    qint64 oldestId() const { return list_.isEmpty() ? 0 : list_.first().id; }
    qint64 newestId() const { return list_.isEmpty() ? 0 : list_.last().id; }
    qint64 newestIncomingId() const;
    const MsgInfo *byRow(int row) const { return row >= 0 && row < list_.size() ? &list_[row] : nullptr; }
    int count() const { return list_.size(); }
    int rowOf(qint64 id) const { return rowOfId(id); }
private:
    qint64 chatId_ = 0;
    bool refreshQueued_ = false;
    QVector<MsgInfo> list_;
    int rowOfId(qint64 id) const;
};
