#include "stories.h"
#include "kinetic.h"
#include "mobile.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include "emoji.h"
#include <QApplication>
#include <QDateTime>
#include <QDesktopServices>
#include <QJsonArray>
#include <QKeyEvent>
#include <QLabel>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPointer>
#include <QPushButton>
#include <QScreen>
#include <QUrl>
#include <QVBoxLayout>
#include <QWheelEvent>

namespace {
// Полоса кружков: нарисована вручную и прокручивается пальцем по горизонтали (Kinetic) — без QListView/QScroller.
class StoryStrip : public QWidget {
public:
    struct Item { qint64 chat = 0; QString title, photo; bool unread = false; };
    std::function<void(qint64)> onOpen;
    StoryStrip() {
        kin_ = new Kinetic(Qt::Horizontal, this);
        QObject::connect(kin_, &Kinetic::changed, this, [this] { if (QWidget *w = window()) w->update(); else update(); });
        QObject::connect(kin_, &Kinetic::settled, this, [this] { update(); if (QWidget *w = window()) w->update(); });
    }
    void setItems(const QVector<Item> &v) { items_ = v; relayout(); update(); }
    int count() const { return items_.size(); }
protected:
    void resizeEvent(QResizeEvent *) override { relayout(); }
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const int d = 46, cell = 58;
        const int off = qRound(kin_->offset());
        for (int i = 0; i < items_.size(); ++i) {
            const int x = i * cell - off;
            if (x + cell < 0 || x > width()) continue;
            const QRectF ring(x + (cell - d) / 2.0 - 3, (height() - d) / 2.0 - 3, d + 6, d + 6);
            if (items_[i].unread) {
                QLinearGradient g(ring.topLeft(), ring.bottomRight());
                g.setColorAt(0, Theme::accent());
                g.setColorAt(1, Theme::purple());
                p.setPen(QPen(QBrush(g), 3));
            } else p.setPen(QPen(QColor(255, 255, 255, 70), 2));
            p.setBrush(Qt::NoBrush);
            const qreal k = Theme::roundK();
            p.drawRoundedRect(ring.adjusted(1.5, 1.5, -1.5, -1.5), ring.width() / 2 * k, ring.width() / 2 * k);
            QPixmap ph;
            if (!items_[i].photo.isEmpty()) ph.load(items_[i].photo);
            p.drawPixmap(QPointF(ring.center().x() - d / 2.0, ring.center().y() - d / 2.0), Theme::avatar(items_[i].title, items_[i].chat, d, ph, false));
        }
    }
    void mousePressEvent(QMouseEvent *e) override { kin_->press(e->position().toPoint()); }
    void mouseMoveEvent(QMouseEvent *e) override { kin_->move(e->position().toPoint()); }
    void mouseReleaseEvent(QMouseEvent *e) override {
        const QPoint pt = e->position().toPoint();
        if (!kin_->release(pt)) return;
        const int i = (pt.x() + qRound(kin_->offset())) / 58;
        if (i >= 0 && i < items_.size() && onOpen) onOpen(items_[i].chat);
    }
    void wheelEvent(QWheelEvent *e) override { kin_->wheel(e->angleDelta().y() / 120.0 * 60); }
private:
    Kinetic *kin_;
    QVector<Item> items_;
    void relayout() { kin_->setMax(items_.size() * 58 - width()); }
};
}

StoriesBar::StoriesBar(Session *s, QWidget *parent) : QFrame(parent), s_(s) {
    setObjectName("storyShelf");
    setFixedHeight(66);
    auto *l = new QVBoxLayout(this);
    l->setContentsMargins(8, 3, 8, 3);
    auto *strip = new StoryStrip;
    strip->onOpen = [this](qint64 chat) { if (onOpen) onOpen(chat); };
    strip_ = strip;
    l->addWidget(strip_);
    empty_ = new QLabel("Здесь появятся истории ваших контактов и каналов");
    empty_->setObjectName("muted");
    empty_->setAlignment(Qt::AlignCenter);
    empty_->setWordWrap(true);
    l->addWidget(empty_);
    connect(s_, &Session::storiesChanged, this, &StoriesBar::refresh);
    connect(s_, &Session::userPhotoChanged, this, &StoriesBar::refresh);
    // чат с историей и его фото могут появиться в списке позже самого обновления об историях — перерисовываем (не чаще раза в 120 мс)
    auto *later = new QTimer(this);
    later->setSingleShot(true);
    later->setInterval(120);
    connect(later, &QTimer::timeout, this, &StoriesBar::refresh);
    auto kick = [later] { if (!later->isActive()) later->start(); };
    connect(&s_->chats, &QAbstractItemModel::rowsInserted, later, kick);
    connect(&s_->chats, &QAbstractItemModel::rowsRemoved, later, kick);
    connect(&s_->chats, &QAbstractItemModel::dataChanged, later, kick);
    connect(&s_->chats, &QAbstractItemModel::modelReset, later, kick);
    connect(&s_->chats, &QAbstractItemModel::layoutChanged, later, kick);
    refresh();
}

void StoriesBar::refresh() {
    QVector<StoryStrip::Item> items;
    for (const Session::StoryChat &sc : s_->stories) {
        const ChatInfo *c = s_->chats.find(sc.chatId);
        if (!c) continue;
        StoryStrip::Item it;
        it.chat = sc.chatId;
        it.title = sc.chatId == s_->myId() ? QStringLiteral("Вы") : c->title;
        it.photo = c->photoPath;
        it.unread = sc.unread();
        items.push_back(it);
    }
    static_cast<StoryStrip *>(strip_)->setItems(items);
    const bool any = !items.isEmpty();
    strip_->setVisible(any);
    empty_->setVisible(!any);
}

// ---------------------------------------------------------------- просмотр

StoryViewer::StoryViewer(Session *s, qint64 chat, QWidget *parent) : QDialog(parent), s_(s), chat_(chat) {
    setModal(true);
    setAttribute(Qt::WA_DeleteOnClose);
    setWindowTitle("История");
    for (const Session::StoryChat &sc : s_->stories) if (sc.chatId == chat) ids_ = sc.ids;
    if (const ChatInfo *c = s_->chats.find(chat)) title_ = chat == s_->myId() ? QStringLiteral("Ваши истории") : c->title;
    openVid_ = new QPushButton("▶  Открыть видео", this);
    openVid_->setObjectName("primary");
    openVid_->hide();
    connect(openVid_, &QPushButton::clicked, this, &StoryViewer::fetchVideo_);
    connect(&tick_, &QTimer::timeout, this, [this] {
        if (!video_ && !loading_ && QDateTime::currentMSecsSinceEpoch() - shownAt_ >= kPhotoMs) next_();
        update();
    });
    tick_.start(60);
    if (uiMobile()) showMaximized(); else resize(420, 760);      // после создания кнопки: показ сразу вызывает resizeEvent
    if (ids_.isEmpty()) { note_ = "Историй больше нет"; loading_ = false; }
    else show_(0);
}

StoryViewer::~StoryViewer() {}

void StoryViewer::show_(int i) {
    if (i < 0) i = 0;
    if (i >= ids_.size()) { close(); return; }
    idx_ = i;
    ++gen_;
    pic_ = QPixmap();
    caption_.clear();
    note_.clear();
    video_ = false;
    videoFile_ = 0;
    loading_ = true;
    shownAt_ = QDateTime::currentMSecsSinceEpoch();
    openVid_->hide();
    update();
    fetch_(gen_, ids_.at(i));
    s_->openStory(chat_, ids_.at(i));        // отметка «просмотрено»; в режиме «Призрак» ничего не отправляется
}

void StoryViewer::next_() { show_(idx_ + 1); }
void StoryViewer::prev_() { show_(idx_ - 1); }

void StoryViewer::fetch_(int gen, qint64 id) {
    QPointer<StoryViewer> self(this);
    s_->ask({{"@type", "getStory"}, {"story_poster_chat_id", double(chat_)}, {"story_sender_chat_id", double(chat_)},
             {"story_id", double(id)}, {"only_local", false}},
            [self, gen](const QJsonObject &r) {
        if (!self || self->gen_ != gen) return;
        if (r.value("@type").toString() == "error") { self->note_ = "Эта история уже недоступна"; self->loading_ = false; QTimer::singleShot(1200, self, [self, gen] { if (self && self->gen_ == gen) self->next_(); }); self->update(); return; }
        self->caption_ = r.value("caption").toObject().value("text").toString();
        const QJsonObject content = r.value("content").toObject();
        const QString ct = content.value("@type").toString();
        QJsonObject fileObj;
        if (ct == "storyContentPhoto") {
            const QJsonArray sizes = content.value("photo").toObject().value("sizes").toArray();
            if (!sizes.isEmpty()) fileObj = sizes.last().toObject().value("photo").toObject();
        } else if (ct == "storyContentVideo") {
            self->video_ = true;
            const QJsonObject v = content.value("video").toObject();
            self->videoFile_ = v.value("video").toObject().value("id").toInt();
            fileObj = v.value("thumbnail").toObject().value("file").toObject();
        } else {
            self->note_ = "Такую историю Gram пока не показывает";
            self->loading_ = false;
            self->update();
            return;
        }
        const int fid = fileObj.value("id").toInt();
        if (fid <= 0) { self->loading_ = false; if (self->video_) self->openVid_->show(); self->update(); return; }
        self->s_->ask({{"@type", "downloadFile"}, {"file_id", fid}, {"priority", 16}, {"offset", 0}, {"limit", 0}, {"synchronous", true}},
                      [self, gen](const QJsonObject &f) {
            if (!self || self->gen_ != gen) return;
            self->loading_ = false;
            self->shownAt_ = QDateTime::currentMSecsSinceEpoch();       // время показа считаем с момента, когда картинка готова
            const QString path = f.value("local").toObject().value("path").toString();
            if (!path.isEmpty()) self->pic_.load(path);
            if (self->pic_.isNull() && !self->video_) self->note_ = "Не удалось загрузить картинку";
            if (self->video_) { self->openVid_->show(); self->resizeEvent(nullptr); }
            self->update();
        });
    });
}

void StoryViewer::fetchVideo_() {
    if (videoFile_ <= 0) { note_ = "Видео не найдено в этой истории"; update(); return; }
    note_ = "Скачиваю видео…";
    openVid_->setEnabled(false);
    update();
    QPointer<StoryViewer> self(this);
    const int gen = gen_;
    s_->ask({{"@type", "downloadFile"}, {"file_id", videoFile_}, {"priority", 16}, {"offset", 0}, {"limit", 0}, {"synchronous", true}},
            [self, gen](const QJsonObject &f) {
        if (!self || self->gen_ != gen) return;
        self->openVid_->setEnabled(true);
        const QString path = f.value("local").toObject().value("path").toString();
        if (path.isEmpty() || !QDesktopServices::openUrl(QUrl::fromLocalFile(path))) self->note_ = "Не получилось открыть видео. Файл: " + path;
        else self->note_.clear();
        self->update();
    });
}

void StoryViewer::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    p.setRenderHint(QPainter::SmoothPixmapTransform);
    p.fillRect(rect(), QColor("#050209"));
    const int m = 12;
    const QRect area(0, 60, width(), height() - 60 - (caption_.isEmpty() ? 0 : 0));
    if (!pic_.isNull()) {
        const QSize sz = pic_.size().scaled(area.size(), Qt::KeepAspectRatio);
        p.drawPixmap(QRect(QPoint(area.center().x() - sz.width() / 2, area.center().y() - sz.height() / 2), sz), pic_);
    } else if (loading_) {
        p.setPen(Theme::muted());
        p.drawText(rect(), Qt::AlignCenter, "Загружаю…");
    }
    if (!note_.isEmpty()) {
        p.setPen(Theme::text());
        p.drawText(QRect(m * 2, height() / 2 + 40, width() - m * 4, 120), Qt::AlignHCenter | Qt::AlignTop | Qt::TextWordWrap, note_);
    }
    if (video_ && !loading_ && pic_.isNull() && note_.isEmpty()) {
        p.setPen(Theme::muted());
        p.drawText(QRect(m * 2, height() / 2 - 60, width() - m * 4, 40), Qt::AlignCenter, "Видео");
    }
    // полоски сверху: сколько историй и какая сейчас
    const int n = qMax(1, int(ids_.size()));
    const int barW = (width() - 2 * m - (n - 1) * 4) / n;
    const double frac = (video_ || loading_) ? 0.0 : qBound(0.0, double(QDateTime::currentMSecsSinceEpoch() - shownAt_) / kPhotoMs, 1.0);
    for (int i = 0; i < n; ++i) {
        const QRectF b(m + i * (barW + 4), 10, barW, 3);
        p.setPen(Qt::NoPen);
        p.setBrush(QColor(255, 255, 255, 60));
        p.drawRoundedRect(b, 1.5, 1.5);
        p.setBrush(Theme::accent());
        if (i < idx_) p.drawRoundedRect(b, 1.5, 1.5);
        else if (i == idx_ && frac > 0) p.drawRoundedRect(QRectF(b.left(), b.top(), b.width() * frac, 3), 1.5, 1.5);
    }
    // шапка: название и крестик
    QFont f = font();
    f.setWeight(QFont::DemiBold);
    f.setPixelSize(15);
    p.setFont(f);
    p.setPen(Theme::text());
    p.drawText(QRect(m + 4, 20, width() - 90, 32), Qt::AlignVCenter | Qt::AlignLeft, QFontMetrics(f).elidedText(title_, Qt::ElideRight, width() - 90));
    p.drawPixmap(width() - 44, 24, Icons::pixmap("close", 22, Theme::text()));
    // подпись внизу
    if (!caption_.isEmpty()) {
        QFont cf = font();
        cf.setPixelSize(14);
        p.setFont(cf);
        const QRect cr(m * 2, height() - 130, width() - m * 4, 110);
        QLinearGradient g(0, cr.top() - 30, 0, height());
        g.setColorAt(0, QColor(0, 0, 0, 0));
        g.setColorAt(1, QColor(0, 0, 0, 200));
        p.fillRect(QRect(0, cr.top() - 30, width(), height() - cr.top() + 30), g);
        p.setPen(Qt::white);
        p.drawText(cr, Qt::AlignLeft | Qt::AlignBottom | Qt::TextWordWrap, caption_);
    }
}

void StoryViewer::resizeEvent(QResizeEvent *) {
    if (!openVid_) return;
    openVid_->adjustSize();
    openVid_->move((width() - openVid_->width()) / 2, height() / 2);
}

void StoryViewer::mouseReleaseEvent(QMouseEvent *e) {
    const QPoint pt = e->position().toPoint();
    if (pt.x() >= width() - 60 && pt.y() < 64) { close(); return; }
    if (childAt(pt) == openVid_) return;
    if (pt.x() < width() * 0.35) prev_(); else next_();
}

void StoryViewer::keyPressEvent(QKeyEvent *e) {
    if (e->key() == Qt::Key_Back || e->key() == Qt::Key_Escape) { close(); return; }
    if (e->key() == Qt::Key_Right) { next_(); return; }
    if (e->key() == Qt::Key_Left) { prev_(); return; }
    QDialog::keyPressEvent(e);
}
