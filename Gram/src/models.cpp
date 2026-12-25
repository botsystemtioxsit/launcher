#include "models.h"
#include <QTimer>
#include "prefs.h"
#include <algorithm>

ChatModel::ChatModel(QObject *parent) : QAbstractListModel(parent) {
    timer_.setSingleShot(true);
    timer_.setInterval(120);
    connect(&timer_, &QTimer::timeout, this, &ChatModel::rebuild);
    qRegisterMetaType<ChatInfo>();
    qRegisterMetaType<MsgInfo>();
}

QVariant ChatModel::data(const QModelIndex &index, int role) const {
    if (!index.isValid() || index.row() >= visible_.size()) return {};
    const ChatInfo c = all_.value(visible_[index.row()]);
    if (role == InfoRole) return QVariant::fromValue(c);
    if (role == TitleRole || role == Qt::DisplayRole) return c.title;
    if (role == Qt::ToolTipRole) return c.title + (c.lastText.isEmpty() ? QString() : "\n" + (c.lastOut ? QString("Вы: ") : QString()) + c.lastText.left(120));
    return {};
}

ChatInfo *ChatModel::find(qint64 id) {
    auto it = all_.find(id);
    return it == all_.end() ? nullptr : &it.value();
}

ChatInfo &ChatModel::ensure(qint64 id) {
    auto it = all_.find(id);
    if (it == all_.end()) {
        ChatInfo c;
        c.id = id;
        it = all_.insert(id, c);
    }
    return it.value();
}

void ChatModel::touch() { if (!timer_.isActive()) timer_.start(); }

void ChatModel::clear() {
    beginResetModel();
    all_.clear();
    visible_.clear();
    endResetModel();
}

void ChatModel::rebuild() {
    QVector<qint64> ids;
    for (auto it = all_.constBegin(); it != all_.constEnd(); ++it)
        if (it->order > 0) ids.push_back(it.key());
    std::sort(ids.begin(), ids.end(), [this](qint64 a, qint64 b) {
        const qint64 oa = all_[a].order, ob = all_[b].order;
        return oa != ob ? oa > ob : a > b;
    });
    if (ids == visible_) {
        if (!visible_.isEmpty()) emit dataChanged(index(0), index(visible_.size() - 1));
        return;
    }
    emit layoutAboutToBeChanged();
    const QModelIndexList old = persistentIndexList();
    QVector<qint64> oldIds;
    for (const QModelIndex &i : old) oldIds.push_back(i.row() < visible_.size() ? visible_[i.row()] : 0);
    visible_ = ids;
    QModelIndexList now;
    for (qint64 id : oldIds) {
        const int r = ids.indexOf(id);
        now << (r >= 0 ? index(r) : QModelIndex());
    }
    changePersistentIndexList(old, now);
    emit layoutChanged();
}

QVector<ChatInfo> ChatModel::snapshot() const {
    QVector<ChatInfo> v;
    for (qint64 id : visible_) if (Prefs::i().chatVisible(id)) v.push_back(all_.value(id));
    return v;
}

int ChatModel::rowOf(qint64 id) const { return visible_.indexOf(id); }

int ChatModel::totalUnread() const {
    int n = 0;
    for (const ChatInfo &c : all_) if (c.order > 0 && !c.muted && !Prefs::i().isHidden(c.id)) n += c.unread;
    return n;
}

void ChatModel::photoReady(int fileId, const QString &path) {
    bool any = false;
    for (ChatInfo &c : all_) if (c.photoId == fileId) { c.photoPath = path; any = true; }
    if (any) touch();
}

// ---------------------------------------------------------------------------

MessageModel::MessageModel(QObject *parent) : QAbstractListModel(parent) {}

QVariant MessageModel::data(const QModelIndex &index, int role) const {
    if (!index.isValid() || index.row() >= list_.size()) return {};
    if (role == InfoRole) {
        MsgInfo m = list_[index.row()];
        if (m.senderName.isEmpty() && m.senderUser && nameOf) m.senderName = nameOf(m.senderUser);
        return QVariant::fromValue(m);
    }
    return {};
}

void MessageModel::reset(qint64 chatId) {
    beginResetModel();
    chatId_ = chatId;
    list_.clear();
    endResetModel();
}

int MessageModel::rowOfId(qint64 id) const {
    for (int i = list_.size() - 1; i >= 0; --i) if (list_[i].id == id) return i;
    return -1;
}

void MessageModel::addOrReplace(const MsgInfo &m, qint64 replaceId) {
    if (m.chatId != chatId_) return;
    int r = rowOfId(replaceId ? replaceId : m.id);
    if (r < 0 && replaceId) r = rowOfId(m.id);
    if (r >= 0) {
        if (replaceId && replaceId != m.id) {   // «отправляется» → «отправлено»: у сообщения новый номер, переставляем по порядку
            beginRemoveRows({}, r, r);
            list_.removeAt(r);
            endRemoveRows();
        } else {
            list_[r] = m;
            emit dataChanged(index(r), index(r));
            return;
        }
    }
    int pos = list_.size();
    while (pos > 0 && list_[pos - 1].id > m.id) --pos;
    beginInsertRows({}, pos, pos);
    list_.insert(pos, m);
    endInsertRows();
}

void MessageModel::prepend(const QVector<MsgInfo> &older) {
    QVector<MsgInfo> add;
    for (const MsgInfo &m : older) if (m.chatId == chatId_ && rowOfId(m.id) < 0) add.push_back(m);
    if (add.isEmpty()) return;
    std::sort(add.begin(), add.end(), [](const MsgInfo &a, const MsgInfo &b) { return a.id < b.id; });
    // сообщения приходят пачкой: вставляем в нужные места (обычно — все в начало)
    if (list_.isEmpty() || add.last().id < list_.first().id) {
        beginInsertRows({}, 0, add.size() - 1);
        for (int i = 0; i < add.size(); ++i) list_.insert(i, add[i]);
        endInsertRows();
    } else {
        for (const MsgInfo &m : add) addOrReplace(m);
    }
}

void MessageModel::setContent(qint64 id, const QString &text, bool edited, const QVector<CustomEm> &ems) {
    const int r = rowOfId(id);
    if (r < 0) return;
    list_[r].text = text;
    list_[r].ems = ems;
    list_[r].edited = edited;
    emit dataChanged(index(r), index(r));
}

void MessageModel::setReactions(qint64 id, const QString &text) {
    const int r = rowOfId(id);
    if (r < 0) return;
    list_[r].reactions = text;
    emit dataChanged(index(r), index(r));
}

void MessageModel::remove(const QVector<qint64> &ids) {
    for (qint64 id : ids) {
        const int r = rowOfId(id);
        if (r < 0) continue;
        beginRemoveRows({}, r, r);
        list_.removeAt(r);
        endRemoveRows();
    }
}

void MessageModel::markFailed(qint64 id) {
    const int r = rowOfId(id);
    if (r < 0) return;
    list_[r].failed = true;
    list_[r].pending = false;
    emit dataChanged(index(r), index(r));
}

void MessageModel::photoReady(int fileId, const QString &path) {
    for (int i = 0; i < list_.size(); ++i)
        if (list_[i].photoId == fileId) { list_[i].photoPath = path; emit dataChanged(index(i), index(i)); }
}

void MessageModel::photoLoading(int fileId) {
    for (int i = 0; i < list_.size(); ++i)
        if (list_[i].photoId == fileId && list_[i].photoManual) { list_[i].photoManual = false; emit dataChanged(index(i), index(i)); }
}

void MessageModel::refreshAll() {
    if (refreshQueued_ || list_.isEmpty()) return;
    refreshQueued_ = true;
    QTimer::singleShot(80, this, [this] {
        refreshQueued_ = false;
        if (!list_.isEmpty()) emit dataChanged(index(0), index(list_.size() - 1));
    });
}

void MessageModel::namesChanged() { if (!list_.isEmpty()) emit dataChanged(index(0), index(list_.size() - 1)); }

qint64 MessageModel::newestIncomingId() const {
    for (int i = list_.size() - 1; i >= 0; --i) if (!list_[i].out && !list_[i].pending) return list_[i].id;
    return 0;
}
