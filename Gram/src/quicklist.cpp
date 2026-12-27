#ifdef GSG_QUICK_LIST
#include "quicklist.h"
#include "models.h"
#include "prefs.h"
#include "theme.h"
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QIdentityProxyModel>
#include <QPixmap>
#include <QPixmapCache>
#include <QQmlContext>
#include <QQmlEngine>
#include <QQuickImageProvider>
#include <QQuickItem>
#include <QQuickWidget>
#include <QApplication>

namespace {
// Столбец чатов для QML: роли с понятными именами вместо одной «InfoRole».
class Rows : public QIdentityProxyModel {
public:
    enum R { Id = Qt::UserRole + 40, Title, Last, Time, Unread, Muted, Online, PhotoKey };
    using QIdentityProxyModel::QIdentityProxyModel;
    QHash<int, QByteArray> roleNames() const override {
        return {{Id, "chatId"}, {Title, "title"}, {Last, "last"}, {Time, "time"}, {Unread, "unread"}, {Muted, "muted"}, {Online, "online"}, {PhotoKey, "photoKey"}};
    }
    QVariant data(const QModelIndex &idx, int role) const override {
        if (role < Id || role > PhotoKey) return QIdentityProxyModel::data(idx, role);
        const ChatInfo c = QIdentityProxyModel::data(idx, ChatModel::InfoRole).value<ChatInfo>();
        switch (role) {
        case Id: return QString::number(c.id);
        case Title: return (c.kind == "channel" ? "📢 " : c.kind == "group" ? "👥 " : "") + c.title;
        case Last: return (c.lastOut ? "Вы: " : "") + c.lastText;
        case Time: return Theme::timeText(c.lastDate);
        case Unread: return c.unread;
        case Muted: return c.muted;
        case Online: return c.online;
        case PhotoKey: return QString::number(c.online) + "_" + QString::number(qHash(c.photoPath)) + "_" + QString::number(qHash(c.title)) + "_" + QString::number(Theme::roundK() * 100);
        }
        return {};
    }
    ChatInfo infoOf(qint64 id) const {
        for (int r = 0; r < rowCount(); ++r) {
            const ChatInfo c = QIdentityProxyModel::data(index(r, 0), ChatModel::InfoRole).value<ChatInfo>();
            if (c.id == id) return c;
        }
        return {};
    }
};

// Аватарки для QML: те же, что рисует список из виджетов (Theme::avatar), поэтому вид и кэш общие. Запросы идут в потоке окна.
class AvatarProvider : public QQuickImageProvider {
public:
    explicit AvatarProvider(Rows *rows) : QQuickImageProvider(QQuickImageProvider::Pixmap), rows_(rows) {}
    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &) override {
        const qint64 chat = id.section('/', 0, 0).toLongLong();
        const ChatInfo c = rows_ ? rows_->infoOf(chat) : ChatInfo();
        QPixmap photo;
        if (!c.photoPath.isEmpty() && !QPixmapCache::find(c.photoPath, &photo)) {
            photo.load(c.photoPath);
            if (!photo.isNull()) QPixmapCache::insert(c.photoPath, photo);
        }
        const QPixmap pm = Theme::avatar(c.title, c.id, Prefs::i().density() == 1 ? 36 : 46, photo, c.online);
        if (size) *size = pm.size();
        return pm;
    }
private:
    QPointer<Rows> rows_;
};
}   // namespace

class QuickRows : public Rows { using Rows::Rows; };

QuickChatList::QuickChatList(QWidget *parent) : QWidget(parent) {
    setObjectName("quickChatList");
    auto *lay = new QHBoxLayout(this);
    lay->setContentsMargins(0, 0, 0, 0);
    q_ = new QQuickWidget;
    q_->setResizeMode(QQuickWidget::SizeRootObjectToView);
    q_->setClearColor(Qt::transparent);
    lay->addWidget(q_);
    rows_ = new QuickRows(this);
    q_->engine()->addImageProvider("gsav", new AvatarProvider(rows_));
    q_->rootContext()->setContextProperty("rows", rows_);
    pushTheme();
    q_->setSource(QUrl("qrc:/qml/PhoneChats.qml"));
    if (q_->status() != QQuickWidget::Ready || !q_->rootObject()) {
        QStringList e;
        for (const auto &er : q_->errors()) e << er.toString();
        err_ = e.join("; ");
        if (err_.isEmpty()) err_ = "QML не загрузился";
        return;
    }
    connect(q_->rootObject(), SIGNAL(tapped(int)), this, SLOT(onTapped(int)));
    connect(q_->rootObject(), SIGNAL(held(int, int)), this, SLOT(onHeld(int, int)));
    connect(&Prefs::i(), &Prefs::changed, this, [this] { pushTheme(); });
    ok_ = true;
}

void QuickChatList::pushTheme() {
    QVariantMap m;
    auto hex = [](const QColor &c) { return c.name(QColor::HexArgb); };
    m["field"] = hex(Theme::bg().darker(260));
    m["text"] = hex(Theme::text());
    m["muted"] = hex(Theme::muted());
    m["accent"] = hex(Theme::accent());
    m["line"] = hex(Theme::line());
    m["bg"] = hex(Theme::bg());
    m["press"] = hex(QColor(255, 255, 255, 22));
    m["family"] = QApplication::font().family();
    m["base"] = 15;
    m["small"] = 13;
    m["rowH"] = Prefs::i().density() == 1 ? 54 : 68;
    m["round"] = Theme::rad(28);
    m["rad12"] = Theme::rad(12);
    m["rad6"] = Theme::rad(6);
    q_->rootContext()->setContextProperty("gs", m);
}

void QuickChatList::setModel(QAbstractItemModel *m) { rows_->setSourceModel(m); }

QModelIndex QuickChatList::indexAt(const QPoint &p) const {
    if (!ok_) return {};
    QVariant ret;
    QMetaObject::invokeMethod(q_->rootObject(), "rowAt", Q_RETURN_ARG(QVariant, ret), Q_ARG(QVariant, p.x()), Q_ARG(QVariant, p.y()));
    const int r = ret.toInt();
    return r >= 0 && r < rows_->rowCount() ? rows_->mapToSource(rows_->index(r, 0)) : QModelIndex();
}

void QuickChatList::onTapped(int row) {
    if (row >= 0 && row < rows_->rowCount()) emit clicked(rows_->mapToSource(rows_->index(row, 0)));
}

void QuickChatList::onHeld(int x, int y) { emit customContextMenuRequested(QPoint(x, y)); }
#endif
