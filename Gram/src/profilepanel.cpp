#include "profilepanel.h"
#include "tabs.h"
#include "emoji.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include <algorithm>
#include <QApplication>
#include <QBitmap>
#include <QTimer>
#include <QCheckBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QGridLayout>
#include <QLineEdit>
#include <QListWidget>
#include <QPlainTextEdit>
#include <QRadialGradient>
#include <QSpinBox>
#include <QHBoxLayout>
#include <QClipboard>
#include <QDate>
#include <QDateTime>
#include <QJsonArray>
#include <QLabel>
#include <QMouseEvent>
#include <QFontMetrics>
#include <QPainter>
#include <QPainterPath>
#include <QPointer>
#include <QPropertyAnimation>
#include <QPushButton>
#include <QScrollArea>
#include <QVariantAnimation>
#include <QToolTip>
#include <QVBoxLayout>

namespace {
QString S(const QJsonValue &v) { return v.toString(); }
bool isErr(const QJsonObject &o) { return o.value("@type").toString() == "error"; }
qint64 I(const QJsonValue &v) { return v.isString() ? v.toString().toLongLong() : qint64(v.toDouble()); }

QString yearsWord(int n) {
    const int a = n % 100, b = n % 10;
    if (a >= 11 && a <= 14) return "лет";
    if (b == 1) return "год";
    if (b >= 2 && b <= 4) return "года";
    return "лет";
}

// Читаемый цвет текста на градиенте: светлый на тёмном, тёмный на светлом.
QColor inkOn(const QColor &a, const QColor &b) {
    const double l = (a.lightnessF() + (b.isValid() ? b.lightnessF() : a.lightnessF())) / 2;
    return l > 0.62 ? QColor("#12071F") : QColor("#FFFFFF");
}
}

// Карточка с закруглением и своим фоном; по нажатию вызывает onClick.
class ProfilePanel::Card : public QFrame {
public:
    std::function<void()> onClick;
    bool gradient = false;
    QColor ca, cb;                                  // свои цвета шапки (если заданы)
    explicit Card(QWidget *p = nullptr) : QFrame(p) { setAttribute(Qt::WA_StyledBackground, false); }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        const int r = Theme::rad(24);
        path.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r);
        if (gradient) {
            QColor a = ca.isValid() ? ca : Theme::outTone(), b = cb.isValid() ? cb : Theme::outTone2();
            if (!b.isValid()) b = Theme::purple();
            QLinearGradient g(rect().topLeft(), rect().bottomRight());
            g.setColorAt(0, a);
            g.setColorAt(1, b);
            p.fillPath(path, g);
        } else {
            QColor c = Theme::panel2();
            c.setAlpha(Prefs::i().light() ? 255 : 215);
            p.fillPath(path, c);
            p.setPen(QPen(Theme::line(), 1));
            p.drawPath(path);
        }
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        if (onClick && e->button() == Qt::LeftButton && rect().contains(e->position().toPoint())) onClick();
    }
    void enterEvent(QEnterEvent *) override { if (onClick) setCursor(Qt::PointingHandCursor); }
};

namespace {
// Плитка подарка: фон — цвета подарка (NFT) или тёмный, по центру картинка стикера, в углу номер.
class GiftTile : public QWidget {
public:
    QColor center, edge;
    bool nft = false;
    QString number;
    QPixmap img;
    std::function<void()> onClick;
    GiftTile() { setFixedSize(108, 108); setCursor(Qt::PointingHandCursor); }
protected:
    void mouseReleaseEvent(QMouseEvent *e) override { if (e->button() == Qt::LeftButton && rect().contains(e->pos()) && onClick) onClick(); }
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        const int r = Theme::rad(16);
        path.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r);
        p.setClipPath(path);
        if (nft && center.isValid()) {
            QRadialGradient g(QPointF(width() / 2.0, height() / 2.0), width() * 0.75);
            g.setColorAt(0, center);
            g.setColorAt(1, edge.isValid() ? edge : center.darker(150));
            p.fillPath(path, g);
        } else {
            QColor c = Theme::panel();
            p.fillPath(path, c.darker(120));
        }
        p.setClipping(false);
        if (!img.isNull()) {
            const QSize s(72, 72);
            const QPixmap sc = img.scaled(s * 2, Qt::KeepAspectRatio, Qt::SmoothTransformation);
            QPixmap dp = sc;
            dp.setDevicePixelRatio(2);
            p.drawPixmap(QPointF((width() - sc.width() / 2.0) / 2, (height() - sc.height() / 2.0) / 2), dp);
        }
        p.setPen(QPen(nft ? QColor(255, 255, 255, 60) : Theme::line(), 1));
        p.drawPath(path);
        if (!number.isEmpty()) {
            QFont f = font();
            f.setPixelSize(11);
            f.setBold(true);
            p.setFont(f);
            const int tw = QFontMetrics(f).horizontalAdvance(number) + 12;
            QRectF badge(width() - tw - 6, 6, tw, 18);
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(0, 0, 0, 90));
            p.drawRoundedRect(badge, 9, 9);
            p.setPen(Qt::white);
            p.drawText(badge, Qt::AlignCenter, number);
        }
    }
};
}

namespace {
// Строка с значением: двойной щелчок копирует.
class CopyLabel : public QLabel {
public:
    using QLabel::QLabel;
protected:
    void mouseDoubleClickEvent(QMouseEvent *) override {
        QApplication::clipboard()->setText(text());
        QToolTip::showText(QCursor::pos(), "Скопировано", this);
    }
};
}

ProfilePanel::GiftSummary ProfilePanel::giftSummary(const QJsonObject &r) {
    GiftSummary g;
    g.total = r.value("total_count").toInt();
    const QJsonArray arr = r.value("gifts").toArray();
    if (!g.total) g.total = arr.size();
    for (const QJsonValue &v : arr) {
        const QJsonObject rg = v.toObject();
        // receivedGift.gift = sentGiftRegular{gift} | sentGiftUpgraded{gift: upgradedGift}; в старых версиях gift лежит сразу
        const QJsonObject sg = rg.value("gift").toObject();
        const bool upgraded = sg.value("@type").toString() == "sentGiftUpgraded" || sg.value("@type").toString() == "upgradedGift"
                              || sg.contains("number") || sg.contains("model");
        const QJsonObject inner = sg.value("gift").isObject() ? sg.value("gift").toObject() : sg;
        QString nm = S(inner.value("title"));
        if (nm.isEmpty()) nm = S(inner.value("name"));
        const int num = inner.value("number").toInt();
        if (upgraded) {
            ++g.nft;
            if (nm.isEmpty()) nm = "NFT-подарок";
            if (num) nm += " #" + QString::number(num);
        } else if (nm.isEmpty()) {
            nm = "Подарок";
        }
        if (g.names.size() < 6) g.names << (upgraded ? "◆ " : "• ") + nm;
    }
    return g;
}

QColor ProfilePanel::rgbOf(const QJsonValue &v) {
    if (!v.isDouble()) return QColor();
    return QColor::fromRgb(QRgb(quint32(qint64(v.toDouble())) & 0xFFFFFFu));
}

// Файл с картинкой подарка: сам стикер (webp) или маленькое превью анимированного.
static QJsonObject stickerFile(const QJsonObject &st) {
    if (st.isEmpty()) return QJsonObject();
    if (st.value("format").toObject().value("@type").toString() == "stickerFormatWebp") return st.value("sticker").toObject();
    const QJsonObject th = st.value("thumbnail").toObject();
    const QString f = th.value("format").toObject().value("@type").toString();
    if (f == "thumbnailFormatWebp" || f == "thumbnailFormatJpeg" || f == "thumbnailFormatPng") return th.value("file").toObject();
    return QJsonObject();
}

QList<ProfilePanel::Tile> ProfilePanel::giftTiles(const QJsonObject &r, int limit) {
    QList<Tile> out;
    for (const QJsonValue &v : r.value("gifts").toArray()) {
        if (out.size() >= limit) break;
        const QJsonObject rg = v.toObject();
        const QJsonObject sg = rg.value("gift").toObject();
        const QJsonObject inner = sg.value("gift").isObject() ? sg.value("gift").toObject() : sg;
        Tile t;
        t.raw = rg;
        t.nft = sg.value("@type").toString() == "sentGiftUpgraded" || sg.value("@type").toString() == "upgradedGift" || inner.contains("model") || inner.contains("number");
        t.title = S(inner.value("title")).isEmpty() ? S(inner.value("name")) : S(inner.value("title"));
        t.number = inner.value("number").toInt();
        t.saved = rg.contains("is_saved") ? rg.value("is_saved").toBool() : true;
        const QJsonValue rid = rg.value("received_gift_id");
        t.receivedId = rid.isString() ? rid.toString() : QString();
        QJsonObject file;
        if (t.nft) {
            const QJsonObject colors = inner.value("backdrop").toObject().value("colors").toObject();
            t.center = rgbOf(colors.value("center_color"));
            t.edge = rgbOf(colors.value("edge_color"));
            file = stickerFile(inner.value("model").toObject().value("sticker").toObject());
        } else {
            file = stickerFile(inner.value("sticker").toObject());
        }
        t.fileId = file.value("id").toInt();
        const QJsonObject loc = file.value("local").toObject();
        if (loc.value("is_downloading_completed").toBool()) t.path = S(loc.value("path"));
        out.append(t);
    }
    // сначала NFT, потом обычные (порядок внутри групп сохраняется)
    std::stable_sort(out.begin(), out.end(), [](const Tile &a, const Tile &b) { return a.nft && !b.nft; });
    return out;
}

QString ProfilePanel::birthdayLine(const QJsonObject &bd) {
    const int d = bd.value("day").toInt(), m = bd.value("month").toInt(), y = bd.value("year").toInt();
    if (!d || !m) return QString();
    QString s = QString("%1.%2").arg(d).arg(m, 2, 10, QChar('0'));
    if (y) {
        s += "." + QString::number(y);
        const QDate t = QDate::currentDate();
        int age = t.year() - y;
        if (t.month() < m || (t.month() == m && t.day() < d)) --age;
        if (age >= 0 && age < 130) s += QString(" (%1 %2)").arg(age).arg(yearsWord(age));
    }
    return s;
}

ProfilePanel::ProfilePanel(Session *s, QWidget *parent) : QFrame(parent), s_(s) {
    setObjectName("profilePanel");
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(6, 0, 6, 8);      // поля одинаковые слева и справа: карточки по центру
    root->setSpacing(10);

    // ---- «Никнейм»: аватар, имя, @имя на градиенте; нажатие — профиль, ⚙ — настройки, ⋯ — меню
    nick_ = new Card;
    nick_->gradient = true;
    nick_->setFixedHeight(116);
    nick_->onClick = [this] { if (onProfile) onProfile(); };
    auto *nl = new QHBoxLayout(nick_);
    nl->setContentsMargins(14, 12, 12, 12);
    nl->setSpacing(10);
    nickAvatar_ = new QLabel;
    nickAvatar_->setFixedSize(64, 64);
    nickAvatar_->setAttribute(Qt::WA_TransparentForMouseEvents);
    nl->addWidget(nickAvatar_);
    auto *tl = new QVBoxLayout;
    tl->setSpacing(1);
    nickName_ = new QLabel("…");
    nickName_->setWordWrap(true);
    nickName_->setAttribute(Qt::WA_TransparentForMouseEvents);
    nickSub_ = new QLabel;
    nickSub_->setAttribute(Qt::WA_TransparentForMouseEvents);
    tl->addStretch();
    nickEmoji_ = new QLabel;
    nickEmoji_->setFixedSize(24, 24);
    nickEmoji_->setAttribute(Qt::WA_TransparentForMouseEvents);
    nickEmoji_->hide();
    auto *nameRow = new QHBoxLayout;
    nameRow->setSpacing(4);
    nameRow->addWidget(nickName_, 0, Qt::AlignVCenter);
    nameRow->addWidget(nickEmoji_, 0, Qt::AlignVCenter);
    nameRow->addStretch(1);
    tl->addLayout(nameRow);
    tl->addWidget(nickSub_);
    tl->addStretch();
    nl->addLayout(tl, 1);
    auto *bl = new QVBoxLayout;
    bl->setSpacing(4);
    auto mk = [](const char *icon, const QString &tip) {
        auto *b = new QPushButton;
        b->setFixedSize(26, 26);
        b->setFlat(true);
        b->setCursor(Qt::PointingHandCursor);
        b->setToolTip(tip);
        b->setProperty("gsIcon", icon);
        b->setStyleSheet("QPushButton { background: rgba(0,0,0,0.18); border: none; border-radius: 13px; } QPushButton:hover { background: rgba(0,0,0,0.34); }");
        return b;
    };
    auto *gear = mk("gear", "Настройки");
    auto *more = mk("more", "Меню");
    auto *close = mk("close", "Закрыть панель");
    connect(close, &QPushButton::clicked, this, [this] { if (onClose) onClose(); });
    connect(gear, &QPushButton::clicked, this, [this] { if (onSettings) onSettings(); });
    connect(more, &QPushButton::clicked, this, [this, more] { if (onMenu) onMenu(more); });
    bl->addWidget(close);
    bl->addWidget(gear);
    bl->addWidget(more);
    bl->addStretch();
    nl->addLayout(bl);
    root->addWidget(nick_);

    // ---- «Канал»
    channel_ = new Card;
    auto *cOuter = new QVBoxLayout(channel_);
    cOuter->setContentsMargins(12, 8, 10, 10);
    cOuter->setSpacing(6);
    {
        auto *hr = new QHBoxLayout;
        auto *hl2 = new QLabel("Канал");
        hl2->setObjectName("panelHead");
        hr->addWidget(hl2);
        hr->addStretch(1);
        chPen_ = pencil("Выбрать канал для профиля");
        connect(chPen_, &QPushButton::clicked, this, [this] { editChannel(); });
        hr->addWidget(chPen_);
        cOuter->addLayout(hr);
    }
    auto *cl = new QHBoxLayout;
    cOuter->addLayout(cl);
    cl->setSpacing(10);
    chAvatar_ = new QLabel;
    chAvatar_->setFixedSize(46, 46);
    chAvatar_->setAttribute(Qt::WA_TransparentForMouseEvents);
    cl->addWidget(chAvatar_);
    auto *ct = new QVBoxLayout;
    ct->setSpacing(0);
    ct->addStretch();
    chTitle_ = new QLabel("Канал");
    chTitle_->setAttribute(Qt::WA_TransparentForMouseEvents);
    chSub_ = new QLabel("не подключён");
    chSub_->setAttribute(Qt::WA_TransparentForMouseEvents);
    ct->addWidget(chTitle_);
    ct->addWidget(chSub_);
    ct->addStretch();
    cl->addLayout(ct, 1);
    connect(s_, &Session::emojiReady, this, [this] { if (statusEmoji_) paintNickText(); });
    channel_->onClick = [this] { if (channelId_ && onOpenChat) onOpenChat(channelId_); else if (onProfile) onProfile(); };
    root->addWidget(channel_);

    // ---- «Информация»
    info_ = new Card;
    infoLay_ = new QVBoxLayout(info_);
    infoLay_->setContentsMargins(14, 10, 10, 12);
    infoLay_->setSpacing(6);
    root->addWidget(info_);

    // ---- «Telegram NFT подарки»
    gifts_ = new Card;
    giftLay_ = new QVBoxLayout(gifts_);
    giftLay_->setContentsMargins(14, 12, 10, 12);
    giftLay_->setSpacing(6);
    {
        auto *hr = new QHBoxLayout;
        giftHead_ = new QLabel("Telegram NFT подарки");
        hr->addWidget(giftHead_);
        hr->addStretch(1);
        auto *pen = pencil("Какие подарки показывать в профиле");
        connect(pen, &QPushButton::clicked, this, [this] { editGifts(); });
        hr->addWidget(pen);
        giftLay_->addLayout(hr);
    }
    root->addWidget(gifts_);
    root->addStretch(1);

    refreshLook();
    setInfo({});
    setGifts({}, false);
}

QPushButton *ProfilePanel::pencil(const QString &tip) {
    auto *b = new QPushButton;
    b->setFixedSize(26, 26);
    b->setFlat(true);
    b->setCursor(Qt::PointingHandCursor);
    b->setToolTip(tip);
    b->setProperty("gsPencil", true);
    b->setIcon(QIcon(Icons::pixmap("edit", 15, Theme::muted())));
    b->setIconSize(QSize(15, 15));
    b->setStyleSheet("QPushButton { background: rgba(255,255,255,0.06); border: none; border-radius: 13px; } QPushButton:hover { background: rgba(255,255,255,0.16); }");
    return b;
}

void ProfilePanel::setHeadColors(const QColor &a, const QColor &b) {
    headA_ = a;
    headB_ = b;
    nick_->ca = a;
    nick_->cb = b;
    refreshLook();
}

void ProfilePanel::refreshLook() {
    const QColor a = headA_.isValid() ? headA_ : Theme::outTone(), b = headB_.isValid() ? headB_ : (Theme::outTone2().isValid() ? Theme::outTone2() : Theme::purple());
    const QColor ink = inkOn(a, b);
    const QString f = QString("font-size: %1px;").arg(Theme::fontPx());
    nickName_->setStyleSheet(QString("color: %1; font-weight: 700; font-size: %2px; background: transparent;").arg(ink.name()).arg(Theme::fontPx() + 3));
    nickSub_->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(ink.name()).arg(Theme::fontPx() - 1));
    chTitle_->setStyleSheet(QString("color: %1; font-weight: 600; %2 background: transparent;").arg(Theme::text().name(), f));
    chSub_->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(Theme::muted().name()).arg(Theme::fontPx() - 2));
    for (QLabel *l : channel_->findChildren<QLabel *>("panelHead")) l->setStyleSheet(QString("color: %1; font-weight: 700; %2 background: transparent;").arg(Theme::text().name(), f));
    giftHead_->setStyleSheet(QString("color: %1; font-weight: 700; %2 background: transparent;").arg(Theme::text().name(), f));
    for (QPushButton *b2 : nick_->findChildren<QPushButton *>()) {
        const QString ic = b2->property("gsIcon").toString();
        b2->setIcon(QIcon(Icons::pixmap(ic, 18, ink)));
        b2->setIconSize(QSize(18, 18));
    }
    paintNickText();
    nick_->update();
    channel_->update();
    info_->update();
    gifts_->update();
}

void ProfilePanel::paintNickText() {
    nickName_->setTextFormat(Qt::RichText);
    const QPixmap st = statusEmoji_ ? EmojiCache::pixmap(statusEmoji_, 22) : QPixmap();
    if (!st.isNull()) { nickEmoji_->setPixmap(st); nickEmoji_->show(); } else nickEmoji_->hide();
    if (!name_.isEmpty()) nickName_->setText(name_.toHtmlEscaped() + (premium_ && st.isNull() ? QStringLiteral("  <span style='color:#F5C542;'>&#9733;</span>") : QString()));
    nickSub_->setText(username_.isEmpty() ? "в сети" : "@" + username_);
    const QColor a = Theme::outTone(), b = Theme::outTone2().isValid() ? Theme::outTone2() : Theme::purple();
    (void)b;
    (void)a;
    const qint64 id = s_->myId();
    if (id && !name_.isEmpty()) {
        QPixmap ph;
        if (ChatInfo *ci = s_->chats.find(id)) if (!ci->photoPath.isEmpty()) ph.load(ci->photoPath);
        nickAvatar_->setPixmap(Theme::avatar(name_, id, 64, ph, false));
    }
}

void ProfilePanel::setInfo(const QList<QPair<QString, QString>> &rows) {
    while (QLayoutItem *it = infoLay_->takeAt(0)) {
        if (it->widget()) it->widget()->deleteLater();
        delete it;
    }
    auto *headRow = new QWidget;
    auto *hr = new QHBoxLayout(headRow);
    hr->setContentsMargins(0, 0, 0, 0);
    auto *head = new QLabel("Информация");
    head->setStyleSheet(QString("color: %1; font-weight: 700; font-size: %2px; background: transparent;").arg(Theme::text().name()).arg(Theme::fontPx()));
    hr->addWidget(head);
    hr->addStretch(1);
    auto *pen = pencil("Изменить: день рождения, адрес, «о себе»");
    connect(pen, &QPushButton::clicked, this, [this] { editInfo(); });
    hr->addWidget(pen);
    infoLay_->addWidget(headRow);
    bool any = false;
    for (const auto &r : rows) {
        if (r.second.trimmed().isEmpty()) continue;
        any = true;
        auto *v = new CopyLabel(r.second);
        v->setWordWrap(true);
        v->setToolTip("Двойной щелчок — скопировать");
        v->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(Theme::text().name()).arg(Theme::fontPx()));
        auto *k = new QLabel(r.first);
        k->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(Theme::muted().name()).arg(Theme::fontPx() - 3));
        infoLay_->addWidget(v);
        infoLay_->addWidget(k);
    }
    if (!any) {
        auto *e = new QLabel("Заполните профиль в настройках: телефон, день рождения, «о себе».");
        e->setWordWrap(true);
        e->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(Theme::muted().name()).arg(Theme::fontPx() - 2));
        infoLay_->addWidget(e);
    }
}

namespace {
class PanelDialog : public QDialog {
public:
    using QDialog::QDialog;
protected:
    void paintEvent(QPaintEvent *) override { Theme::paintGhostBg(this); }
};
}

namespace {
// Окно одного подарка, как в Telegram: крупная картинка на фоне подарка, название и номер, таблица (владелец, модель, узор, фон, тираж), кто и когда подарил.
class GiftHero : public QWidget {
public:
    QColor center, edge;
    QPixmap img;
    GiftHero() { setFixedHeight(210); }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        const int r = Theme::rad(18);
        path.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r);
        p.setClipPath(path);
        if (center.isValid()) {
            QRadialGradient g(QPointF(width() / 2.0, height() * 0.45), width() * 0.7);
            g.setColorAt(0, center);
            g.setColorAt(1, edge.isValid() ? edge : center.darker(150));
            p.fillPath(path, g);
        } else {
            p.fillPath(path, Theme::panel().darker(120));
        }
        p.setClipping(false);
        if (!img.isNull()) {
            const QPixmap sc = img.scaled(QSize(150, 150) * 2, Qt::KeepAspectRatio, Qt::SmoothTransformation);
            QPixmap dp = sc;
            dp.setDevicePixelRatio(2);
            p.drawPixmap(QPointF((width() - sc.width() / 2.0) / 2, (height() - sc.height() / 2.0) / 2), dp);
        }
    }
};

QString rarityText(const QJsonObject &o) {
    double pm = o.contains("rarity_per_mille") ? o.value("rarity_per_mille").toDouble(-1) : o.value("rarity").toObject().value("per_mille").toDouble(-1);
    if (pm < 0) return QString();
    return QString::number(pm / 10.0, 'f', pm == int(pm / 10) * 10 ? 0 : 1) + "%";
}

void showGiftDetail(Session *s, QWidget *parent, const ProfilePanel::Tile &t) {
    const QJsonObject rg = t.raw;
    const QJsonObject sg = rg.value("gift").toObject();
    const QJsonObject inner = sg.value("gift").isObject() ? sg.value("gift").toObject() : sg;
    auto *d = new PanelDialog(parent);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Подарок");
    d->resize(400, t.nft ? 640 : 480);
    auto *lay = new QVBoxLayout(d);
    lay->setContentsMargins(16, 16, 16, 16);
    lay->setSpacing(10);
    auto *hero = new GiftHero;
    hero->center = t.center;
    hero->edge = t.edge;
    if (!t.path.isEmpty()) hero->img.load(t.path);
    if (hero->img.isNull() && t.fileId > 0) {
        QPointer<GiftHero> gh(hero);
        s->ask({{"@type", "downloadFile"}, {"file_id", t.fileId}, {"priority", 8}, {"offset", 0}, {"limit", 0}, {"synchronous", true}}, [gh](const QJsonObject &f) {
            if (!gh || isErr(f)) return;
            const QJsonObject loc = f.value("local").toObject();
            if (!loc.value("is_downloading_completed").toBool()) return;
            gh->img.load(S(loc.value("path")));
            gh->update();
        });
    }
    lay->addWidget(hero);
    auto *title = new QLabel;
    title->setAlignment(Qt::AlignCenter);
    const QString nm = t.title.isEmpty() ? (t.nft ? QString("NFT-подарок") : QString("Подарок")) : t.title;
    title->setText(QString("<span style='font-size:20px;font-weight:800;'>%1</span>%2").arg(nm.toHtmlEscaped(), t.number ? QString(" <span style='color:%1;font-size:16px;'>#%2</span>").arg(Theme::muted().name()).arg(t.number) : QString()));
    lay->addWidget(title);
    auto addRow = [&](QGridLayout *g, int row, const QString &k, const QString &v) {
        auto *kl = new QLabel(k);
        kl->setStyleSheet("font-weight: 700; background: transparent;");
        auto *vl = new QLabel(v);
        vl->setTextFormat(Qt::RichText);
        vl->setWordWrap(true);
        vl->setStyleSheet("background: transparent;");
        g->addWidget(kl, row, 0, Qt::AlignTop);
        g->addWidget(vl, row, 1);
    };
    auto *box = new QFrame;
    box->setObjectName("card");
    auto *grid = new QGridLayout(box);
    grid->setContentsMargins(16, 12, 16, 12);
    grid->setHorizontalSpacing(18);
    grid->setVerticalSpacing(10);
    grid->setColumnStretch(1, 1);
    auto withRarity = [](const QJsonObject &o) {
        const QString n = S(o.value("name")), r = rarityText(o);
        return r.isEmpty() ? n.toHtmlEscaped() : QString("%1 <span style='color:%2;'>%3</span>").arg(n.toHtmlEscaped(), "#B8A8D8", r);
    };
    int row = 0;
    if (t.nft) {
        const QJsonObject own = inner.value("owner_id").toObject();
        const qint64 oid = own.contains("user_id") ? qint64(own.value("user_id").toDouble()) : 0;
        const QString on = oid ? s->userName(oid) : S(inner.value("owner_name"));
        if (!on.isEmpty()) addRow(grid, row++, "Владелец", on.toHtmlEscaped());
        const QJsonObject model = inner.value("model").toObject(), sym = inner.value("symbol").toObject(), bd = inner.value("backdrop").toObject();
        if (!S(model.value("name")).isEmpty()) addRow(grid, row++, "Модель", withRarity(model));
        if (!S(sym.value("name")).isEmpty()) addRow(grid, row++, "Узор", withRarity(sym));
        if (!S(bd.value("name")).isEmpty()) addRow(grid, row++, "Фон", withRarity(bd));
        const qint64 issued = qint64(inner.value("total_upgraded_count").toDouble()), maxc = qint64(inner.value("max_upgraded_count").toDouble());
        if (issued || maxc) addRow(grid, row++, "Количество", QString("%1 / %2 выпущено").arg(QLocale(QLocale::Russian).toString(issued), QLocale(QLocale::Russian).toString(maxc)));
    } else {
        const int stars = inner.value("star_count").toInt();
        if (stars) addRow(grid, row++, "Стоимость", QString("%1 ★").arg(stars));
        const qint64 tot = qint64(inner.value("total_count").toDouble()), left = qint64(inner.value("remaining_count").toDouble());
        if (tot) addRow(grid, row++, "Тираж", QString("осталось %1 из %2").arg(left).arg(tot));
    }
    lay->addWidget(box);
    const QJsonObject snd = rg.value("sender_id").toObject();
    const qint64 sid = snd.contains("user_id") ? qint64(snd.value("user_id").toDouble()) : 0;
    const qint64 when = qint64(rg.value("date").toDouble());
    QString who = sid ? s->userName(sid) : QString();
    if (who.isEmpty() && rg.value("is_private").toBool()) who = "скрытый отправитель";
    if (!who.isEmpty() || when) {
        auto *from = new QLabel(QString("%1%2").arg(who.isEmpty() ? QString("Подарок") : QString("От: <b>%1</b>").arg(who.toHtmlEscaped()),
                                                     when ? QString(", %1").arg(QLocale(QLocale::Russian).toString(QDateTime::fromSecsSinceEpoch(when), "d MMMM yyyy")) : QString()));
        from->setTextFormat(Qt::RichText);
        from->setObjectName("muted");
        from->setWordWrap(true);
        lay->addWidget(from);
    }
    if (!t.receivedId.isEmpty()) {
        auto *vis = new QPushButton(t.saved ? "Подарок виден в вашем профиле — скрыть" : "Подарок скрыт — показать в профиле");
        auto *state = new bool(t.saved);
        QObject::connect(vis, &QPushButton::clicked, d, [s, vis, state, rid = t.receivedId] {
            *state = !*state;
            s->ask({{"@type", "toggleGiftIsSaved"}, {"received_gift_id", rid}, {"is_saved", *state}}, nullptr);
            vis->setText(*state ? "Подарок виден в вашем профиле — скрыть" : "Подарок скрыт — показать в профиле");
        });
        QObject::connect(vis, &QObject::destroyed, [state] { delete state; });
        lay->addWidget(vis);
    }
    lay->addStretch(1);
    auto *ok = new QPushButton("OK");
    ok->setObjectName("primary");
    QObject::connect(ok, &QPushButton::clicked, d, &QDialog::accept);
    lay->addWidget(ok);
    presentPanel(d, "Подарок");
}

// Плитка подарка с картинкой (скачивается по мере надобности) — одна и для карточки, и для окна «все подарки».
GiftTile *makeGiftTile(Session *s, const ProfilePanel::Tile &t) {
    auto *w = new GiftTile;
    w->nft = t.nft;
    w->center = t.center;
    w->edge = t.edge;
    w->number = t.number ? "#" + QString::number(t.number) : QString();
    w->setToolTip(t.title.isEmpty() ? (t.nft ? "NFT-подарок" : "Подарок") : t.title);
    if (!t.path.isEmpty()) w->img.load(t.path);
    w->onClick = [s, t, w] { showGiftDetail(s, w->window(), t); };
    if (w->img.isNull() && t.fileId > 0) {
        QPointer<GiftTile> gw(w);
        s->ask({{"@type", "downloadFile"}, {"file_id", t.fileId}, {"priority", 6}, {"offset", 0}, {"limit", 0}, {"synchronous", true}}, [gw](const QJsonObject &f) {
            if (!gw || isErr(f)) return;
            const QJsonObject loc = f.value("local").toObject();
            if (!loc.value("is_downloading_completed").toBool()) return;
            gw->img.load(S(loc.value("path")));
            gw->update();
        });
    }
    return w;
}
}

void ProfilePanel::setGifts(const GiftSummary &g, bool known) {
    while (giftLay_->count() > 1) {
        QLayoutItem *it = giftLay_->takeAt(1);
        if (it->widget()) it->widget()->deleteLater();
        delete it;
    }
    auto line = [this](const QString &t, bool muted) {
        auto *l = new QLabel(t);
        l->setWordWrap(true);
        l->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg((muted ? Theme::muted() : Theme::text()).name()).arg(Theme::fontPx() - (muted ? 2 : 1)));
        giftLay_->addWidget(l);
    };
    if (!known) { line("загрузка…", true); return; }
    if (!g.total) { line("Подарков пока нет.", true); return; }
    line(g.nft ? QString("Всего %1, из них NFT: %2").arg(g.total).arg(g.nft) : QString("Всего: %1").arg(g.total), true);
    if (tiles_.isEmpty()) {                          // картинок нет (старая версия TDLib) — хотя бы названия
        for (const QString &n : g.names) line(n, false);
        if (g.total > g.names.size()) line(QString("…и ещё %1").arg(g.total - g.names.size()), true);
        return;
    }
    tileHost_ = new QWidget;
    tileHost_->setStyleSheet("background: transparent;");
    auto *grid = new QGridLayout(tileHost_);
    grid->setContentsMargins(0, 2, 0, 2);
    grid->setSpacing(6);
    const int shown = qMin(6, int(tiles_.size()));
    for (int i = 0; i < shown; ++i) grid->addWidget(makeGiftTile(s_, tiles_.at(i)), i / 2, i % 2);
    giftLay_->addWidget(tileHost_);
    if (g.total > shown) {
        auto *more = new QPushButton(QString("Показать все (%1)").arg(g.total));
        more->setCursor(Qt::PointingHandCursor);
        connect(more, &QPushButton::clicked, this, [this] { showAllGifts(); });
        giftLay_->addWidget(more);
    }
}

// Окно «все подарки»: страницы по 50 подгружаются, пока Telegram их отдаёт (до 600).
void ProfilePanel::showAllGifts() {
    auto *d = new PanelDialog(window());
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Подарки");
    d->resize(400, 620);
    auto *lay = new QVBoxLayout(d);
    auto *head = new QLabel("Загрузка…");
    head->setObjectName("muted");
    lay->addWidget(head);
    auto *area = new QScrollArea;
    area->setWidgetResizable(true);
    area->setFrameShape(QFrame::NoFrame);
    area->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    area->viewport()->setAutoFillBackground(false);
    area->setStyleSheet("QScrollArea { background: transparent; }");
    auto *host = new QWidget;
    host->setStyleSheet("background: transparent;");
    auto *grid = new QGridLayout(host);
    grid->setSpacing(6);
    grid->setAlignment(Qt::AlignTop | Qt::AlignLeft);
    area->setWidget(host);
    lay->addWidget(area, 1);
    auto *count = new int(0);
    auto page = std::make_shared<std::function<void(QString, int)>>();
    QPointer<QDialog> dg(d);
    Session *ses = s_;
    const qint64 me = s_->myId();
    *page = [=](QString offset, int round) {
        const QJsonObject owner{{"@type", "messageSenderUser"}, {"user_id", double(me)}};
        auto got = [=](const QJsonObject &r) {
            if (!dg) { delete count; *page = nullptr; return; }
            if (isErr(r)) { head->setText(*count ? QString("Показано: %1").arg(*count) : QString("Не удалось загрузить подарки.")); *page = nullptr; return; }
            for (const Tile &t : giftTiles(r, 60)) {
                grid->addWidget(makeGiftTile(ses, t), *count / 3, *count % 3);
                ++*count;
            }
            const QString next = S(r.value("next_offset"));
            head->setText(QString("Показано: %1").arg(*count));
            if (next.isEmpty() || round > 12) { delete count; *page = nullptr; return; }
            (*page)(next, round + 1);
        };
        ses->ask({{"@type", "getReceivedGifts"}, {"owner_id", owner}, {"offset", offset}, {"limit", 50}}, [=](const QJsonObject &r) {
            if (isErr(r) && round == 0) { ses->ask({{"@type", "getUserGifts"}, {"user_id", double(me)}, {"offset", offset}, {"limit", 50}}, got); return; }
            got(r);
        });
    };
    (*page)(QString(), 0);
    presentPanel(d, "Подарки");
}

void ProfilePanel::reload(bool force) {
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    const qint64 me = s_->myId();
    if (!me) return;
    if (!force && reloaded_ && now - reloaded_ < 60) { paintNickText(); return; }
    reloaded_ = now;
    QPointer<ProfilePanel> g(this);

    s_->ask({{"@type", "getUser"}, {"user_id", double(me)}}, [g, this](const QJsonObject &u) {
        if (!g || isErr(u)) return;
        name_ = (S(u.value("first_name")) + " " + S(u.value("last_name"))).trimmed();
        premium_ = u.value("is_premium").toBool();
        const QJsonArray names = u.value("usernames").toObject().value("active_usernames").toArray();
        username_ = names.isEmpty() ? S(u.value("usernames").toObject().value("editable_username")) : S(names.at(0));
        paintNickText();
        applyUserColors(u);
        const QString phone = S(u.value("phone_number"));
        s_->ask({{"@type", "getUserFullInfo"}, {"user_id", double(s_->myId())}}, [g, this, phone, names](const QJsonObject &f) {
            if (!g) return;
            QList<QPair<QString, QString>> rows;
            if (!phone.isEmpty()) rows.append({"Телефон", "+" + phone});
            if (!username_.isEmpty()) rows.append({"Имя пользователя", "@" + username_});
            if (!isErr(f)) {
                const QJsonObject bio = f.value("bio").toObject();
                const QString b = S(bio.value("text")).isEmpty() ? S(f.value("bio")) : S(bio.value("text"));
                bio_ = b;
                birthdate_ = f.value("birthdate").toObject();
                address_ = S(f.value("business_info").toObject().value("location").toObject().value("address"));
                rows.append({"День рождения", birthdayLine(f.value("birthdate").toObject())});
                rows.append({"Адрес", S(f.value("business_info").toObject().value("location").toObject().value("address"))});
                rows.append({"О себе", b});
                const qint64 pcid = I(f.value("personal_chat_id"));
                if (pcid) {
                    s_->ask({{"@type", "getChat"}, {"chat_id", double(pcid)}}, [g, this, pcid](const QJsonObject &c) {
                        if (!g || isErr(c)) return;
                        channelId_ = pcid;
                        chTitle_->setToolTip(S(c.value("title")));
                        chTitle_->setText(QFontMetrics(chTitle_->font()).elidedText(S(c.value("title")), Qt::ElideRight, 150));
                        const QJsonObject lm = c.value("last_message").toObject().value("content").toObject();
                        const QJsonObject tx = lm.value("text").toObject();
                        const QString prev = S(tx.value("text")).simplified().left(48);
                        chSub_->setText(QFontMetrics(chSub_->font()).elidedText(prev.isEmpty() ? "Открыть канал" : prev, Qt::ElideRight, 150));
                        QPixmap ph;
                        if (ChatInfo *ci = s_->chats.find(pcid)) if (!ci->photoPath.isEmpty()) ph.load(ci->photoPath);
                        chAvatar_->setPixmap(Theme::avatar(S(c.value("title")), pcid, 46, ph, false));
                    });
                }
            }
            setInfo(rows);
        });
    });

    // подарки: новый запрос TDLib, у старых версий — другое название
    const QJsonObject owner{{"@type", "messageSenderUser"}, {"user_id", double(me)}};
    s_->ask({{"@type", "getReceivedGifts"}, {"owner_id", owner}, {"offset", ""}, {"limit", 12}}, [g, this, me](const QJsonObject &r) {
        if (!g) return;
        if (!isErr(r)) { tiles_ = giftTiles(r); setGifts(giftSummary(r), true); gotGiftColors(); return; }
        s_->ask({{"@type", "getUserGifts"}, {"user_id", double(me)}, {"offset", ""}, {"limit", 12}}, [g, this](const QJsonObject &r2) {
            if (!g) return;
            tiles_ = isErr(r2) ? QList<Tile>() : giftTiles(r2);
            setGifts(isErr(r2) ? GiftSummary() : giftSummary(r2), true);
            gotGiftColors();
        });
    });
}

// Цвет шапки как в Telegram: если у человека статус из NFT-подарка — его фон, иначе цвет профиля (Premium), иначе фон первого NFT-подарка.
// Заодно запоминается эмодзи-статус (Premium): он рисуется рядом с именем вместо обычной звезды.
void ProfilePanel::applyUserColors(const QJsonObject &u) {
    headFromUser_ = false;
    const QJsonObject es = u.value("emoji_status").toObject();
    const QJsonObject st = es.value("type").toObject();
    qint64 eid = I(st.value("custom_emoji_id"));                       // обычный эмодзи-статус
    if (!eid) eid = I(st.value("model_custom_emoji_id"));              // статус из NFT-подарка: рисуем модель подарка
    if (!eid) eid = I(es.value("custom_emoji_id"));                    // старые версии TDLib
    statusEmoji_ = eid;
    if (eid) {
        if (!EmojiCache::has(eid)) s_->requestEmoji({eid});
        paintNickText();
    }
    if (st.value("@type").toString() == "emojiStatusTypeUpgradedGift") {
        const QJsonObject c = st.value("backdrop_colors").toObject();
        const QColor a = rgbOf(c.value("center_color")), b = rgbOf(c.value("edge_color"));
        if (a.isValid()) { headFromUser_ = true; setHeadColors(a, b.isValid() ? b : a.darker(140)); return; }
    }
    profileColorId_ = u.contains("profile_accent_color_id") ? u.value("profile_accent_color_id").toInt(-1) : -1;
    applyProfileColor();
}

// Цвет профиля Premium: список цветов приходит от TDLib отдельным обновлением, поэтому берём из памяти сессии и,
// если его ещё нет, ждём его (один раз).
void ProfilePanel::applyProfileColor() {
    if (profileColorId_ < 0 || headFromUser_) return;
    const auto c = s_->profileColors(profileColorId_);
    if (c.first.isValid()) { headFromUser_ = true; setHeadColors(c.first, c.second); return; }
    QPointer<ProfilePanel> g(this);
    auto *conn = new QMetaObject::Connection;
    *conn = connect(s_, &Session::profileColorsReady, this, [g, conn, this] {
        if (!g) return;
        if (s_->profileColors(profileColorId_).first.isValid()) { disconnect(*conn); delete conn; applyProfileColor(); }
    });
}

void ProfilePanel::gotGiftColors() {
    if (headFromUser_ || headA_.isValid()) return;
    for (const Tile &t : tiles_)
        if (t.nft && t.center.isValid()) { setHeadColors(t.center, t.edge.isValid() ? t.edge : t.center.darker(140)); return; }
}


// Карандаш у «Информации»: день рождения, адрес, «о себе».
void ProfilePanel::editInfo() {
    auto *d = new PanelDialog(this);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Изменить профиль");
    d->resize(420, 420);
    auto *l = new QVBoxLayout(d);
    l->addWidget(new QLabel("О себе"));
    auto *bio = new QPlainTextEdit(bio_);
    bio->setFixedHeight(80);
    l->addWidget(bio);
    l->addWidget(new QLabel("День рождения (год можно не указывать)"));
    auto *row = new QHBoxLayout;
    auto *dd = new QSpinBox; dd->setRange(0, 31); dd->setSpecialValueText("день"); dd->setValue(birthdate_.value("day").toInt());
    auto *mm = new QSpinBox; mm->setRange(0, 12); mm->setSpecialValueText("месяц"); mm->setValue(birthdate_.value("month").toInt());
    auto *yy = new QSpinBox; yy->setRange(0, 2026); yy->setSpecialValueText("год"); yy->setValue(birthdate_.value("year").toInt());
    row->addWidget(dd); row->addWidget(mm); row->addWidget(yy);
    l->addLayout(row);
    l->addWidget(new QLabel("Адрес"));
    auto *addr = new QLineEdit(address_);
    l->addWidget(addr);
    auto *note = new QLabel("Номер телефона и @имя меняются в «Настройки → Профиль».");
    note->setObjectName("muted");
    note->setWordWrap(true);
    l->addWidget(note);
    l->addStretch(1);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Save | QDialogButtonBox::Cancel);
    l->addWidget(bb);
    connect(bb, &QDialogButtonBox::rejected, d, &QDialog::reject);
    QPointer<ProfilePanel> g(this);
    connect(bb, &QDialogButtonBox::accepted, d, [this, d, g, bio, dd, mm, yy, addr] {
        s_->ask({{"@type", "setBio"}, {"bio", bio->toPlainText().trimmed()}}, nullptr);
        QJsonObject req{{"@type", "setBirthdate"}};
        if (dd->value() && mm->value()) {
            QJsonObject b{{"day", dd->value()}, {"month", mm->value()}};
            if (yy->value()) b["year"] = yy->value();
            req["birthdate"] = b;
        }
        s_->ask(req, nullptr);
        const QString a = addr->text().trimmed();
        QJsonObject loc{{"@type", "businessLocation"}, {"address", a}};
        QJsonObject lr{{"@type", "setBusinessLocation"}};
        if (!a.isEmpty()) lr["location"] = loc;
        s_->ask(lr, [g](const QJsonObject &) { if (g) g->reload(true); });
        d->accept();
    });
    presentPanel(d, d->windowTitle().isEmpty() ? QString("Редактор") : d->windowTitle());
}

// Карандаш у «Канала»: выбрать канал для профиля из тех, что подходят.
void ProfilePanel::editChannel() {
    auto *d = new PanelDialog(this);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Канал в профиле");
    d->resize(380, 420);
    auto *l = new QVBoxLayout(d);
    auto *hint = new QLabel("Выберите канал, который будет виден в вашем профиле. Подходят каналы, которыми вы владеете.");
    hint->setObjectName("muted");
    hint->setWordWrap(true);
    l->addWidget(hint);
    auto *list = new QListWidget;
    l->addWidget(list, 1);
    list->addItem("Загружаю…");
    auto *bb = new QDialogButtonBox;
    auto *ok = bb->addButton("Выбрать", QDialogButtonBox::AcceptRole);
    auto *none = bb->addButton("Убрать канал", QDialogButtonBox::DestructiveRole);
    bb->addButton(QDialogButtonBox::Cancel);
    l->addWidget(bb);
    connect(bb, &QDialogButtonBox::rejected, d, &QDialog::reject);
    QPointer<QDialog> gd(d);
    s_->ask({{"@type", "getSuitablePersonalChats"}}, [this, gd, list](const QJsonObject &r) {
        if (!gd) return;
        list->clear();
        const QJsonArray ids = r.value("chat_ids").toArray();
        if (isErr(r) || ids.isEmpty()) { list->addItem("Подходящих каналов нет"); return; }
        for (const QJsonValue &v : ids) {
            const qint64 id = I(v);
            const ChatInfo *ci = s_->chats.find(id);
            auto *it = new QListWidgetItem(ci ? ci->title : QString::number(id));
            it->setData(Qt::UserRole, double(id));
            list->addItem(it);
        }
    });
    QPointer<ProfilePanel> g(this);
    auto apply = [this, d, g](qint64 id) {
        s_->ask({{"@type", "setPersonalChat"}, {"chat_id", double(id)}}, [g](const QJsonObject &) { if (g) g->reload(true); });
        d->accept();
    };
    connect(ok, &QPushButton::clicked, d, [list, apply] {
        auto *it = list->currentItem();
        if (it && it->data(Qt::UserRole).isValid()) apply(qint64(it->data(Qt::UserRole).toDouble()));
    });
    connect(none, &QPushButton::clicked, d, [apply] { apply(0); });
    presentPanel(d, d->windowTitle().isEmpty() ? QString("Редактор") : d->windowTitle());
}

// Карандаш у подарков: отметить, какие показывать в профиле.
void ProfilePanel::editGifts() {
    auto *d = new PanelDialog(this);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Подарки в профиле");
    d->resize(380, 460);
    auto *l = new QVBoxLayout(d);
    auto *hint = new QLabel("Отмеченные подарки видны всем в вашем профиле. Снимите галочку, чтобы скрыть подарок.");
    hint->setObjectName("muted");
    hint->setWordWrap(true);
    l->addWidget(hint);
    auto *list = new QListWidget;
    l->addWidget(list, 1);
    for (const Tile &t : tiles_) {
        QString nm = t.title.isEmpty() ? (t.nft ? "NFT-подарок" : "Подарок") : t.title;
        if (t.number) nm += " #" + QString::number(t.number);
        auto *it = new QListWidgetItem(nm);
        it->setFlags(it->flags() | Qt::ItemIsUserCheckable);
        it->setCheckState(t.saved ? Qt::Checked : Qt::Unchecked);
        it->setData(Qt::UserRole, t.receivedId);
        it->setData(Qt::UserRole + 1, t.saved);
        list->addItem(it);
    }
    if (!list->count()) list->addItem("Подарков пока нет");
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Save | QDialogButtonBox::Cancel);
    l->addWidget(bb);
    connect(bb, &QDialogButtonBox::rejected, d, &QDialog::reject);
    QPointer<ProfilePanel> g(this);
    connect(bb, &QDialogButtonBox::accepted, d, [this, d, g, list] {
        for (int i = 0; i < list->count(); ++i) {
            QListWidgetItem *it = list->item(i);
            const QString rid = it->data(Qt::UserRole).toString();
            const bool now = it->checkState() == Qt::Checked;
            if (rid.isEmpty() || now == it->data(Qt::UserRole + 1).toBool()) continue;
            s_->ask({{"@type", "toggleGiftIsSaved"}, {"received_gift_id", rid}, {"is_saved", now}}, nullptr);
        }
        QTimer::singleShot(800, this, [g] { if (g) g->reload(true); });
        d->accept();
    });
    presentPanel(d, d->windowTitle().isEmpty() ? QString("Редактор") : d->windowTitle());
}

// ---------------------------------------------------------------------------------------------------------------- ProfileDrawer
namespace {
constexpr int kPad = 8, kScrollW = 274, kFullW = kScrollW + 2 * kPad;
}

ProfileDrawer::ProfileDrawer(Session *s, QWidget *parent) : QWidget(parent) {
    hide();
    setFixedWidth(0);
    panel_ = new ProfilePanel(s);
    scroll_ = new QScrollArea(this);
    scroll_->setWidget(panel_);
    scroll_->setWidgetResizable(true);
    scroll_->setFrameShape(QFrame::NoFrame);
    scroll_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    scroll_->setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }");
    scroll_->viewport()->setAutoFillBackground(false);
    scroll_->setFixedWidth(kScrollW);
    anim_ = new QVariantAnimation(this);
    anim_->setDuration(230);
    anim_->setEasingCurve(QEasingCurve::OutCubic);
    connect(anim_, &QVariantAnimation::valueChanged, this, [this](const QVariant &v) { t_ = v.toDouble(); apply(); });
    connect(anim_, &QVariantAnimation::finished, this, [this] {
        if (!open_) { hide(); emit closed(); }
    });
}

// Ширина колонки растёт от нуля; содержимое привязано к правому краю, поэтому панель «выезжает» из-за левого края окна.
void ProfileDrawer::apply() {
    setFixedWidth(int(kFullW * t_ + 0.5));
    resizeEvent(nullptr);
    update();
}

void ProfileDrawer::resizeEvent(QResizeEvent *) {
    scroll_->setFixedHeight(qMax(120, height() - 2 * kPad));
    scroll_->move(width() - kScrollW - kPad, kPad);
}

void ProfileDrawer::setOpen(bool on, bool animate) {
    if (on == open_ && (anim_->state() == QAbstractAnimation::Running || t_ == (on ? 1.0 : 0.0))) return;
    open_ = on;
    anim_->stop();
    if (on) {
        show();
        panel_->reload();
    }
    if (!animate || Prefs::i().light()) {
        t_ = on ? 1 : 0;
        apply();
        if (!on) { hide(); emit closed(); }
        return;
    }
    anim_->setStartValue(t_);
    anim_->setEndValue(on ? 1.0 : 0.0);
    anim_->start();
}

void ProfileDrawer::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    QPainterPath path;
    path.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), Theme::rad(30), Theme::rad(30));
    QColor bg = Theme::panel();
    bg.setAlpha(Prefs::i().light() ? 255 : 235);
    p.fillPath(path, bg);
    p.setPen(QPen(Theme::line(), 1));
    p.drawPath(path);
}

// ---------------------------------------------------------------------------------------------------------------- SideColumn
namespace {
constexpr int kSidePad = 8, kSideInner = 372, kSideFull = kSideInner + 2 * kSidePad;
}

SideColumn::SideColumn(QWidget *parent) : QWidget(parent) {
    hide();
    setFixedWidth(0);
    x_ = new QPushButton(this);
    x_->setFixedSize(30, 30);
    x_->setFlat(true);
    x_->setCursor(Qt::PointingHandCursor);
    x_->setToolTip("Закрыть");
    x_->setIcon(QIcon(Icons::pixmap("close", 18, QColor(255, 255, 255))));
    x_->setIconSize(QSize(18, 18));
    x_->setStyleSheet("QPushButton { background: rgba(0,0,0,0.34); border: none; border-radius: 15px; } QPushButton:hover { background: rgba(0,0,0,0.55); }");
    connect(x_, &QPushButton::clicked, this, [this] { closeColumn(); });
    anim_ = new QVariantAnimation(this);
    anim_->setDuration(230);
    anim_->setEasingCurve(QEasingCurve::OutCubic);
    connect(anim_, &QVariantAnimation::valueChanged, this, [this](const QVariant &v) { t_ = v.toDouble(); apply(); });
    connect(anim_, &QVariantAnimation::finished, this, [this] {
        if (open_) return;
        hide();
        if (content_) { content_->deleteLater(); content_ = nullptr; }
        emit closedColumn();
    });
}

// Содержимое привязано к левому краю колонки: пока колонка растёт, оно «въезжает» справа, а не открывается шторкой.
void SideColumn::layoutInner() {
    if (content_) {
        content_->setGeometry(1, 1, kSideFull - 2, qMax(120, height() - 2));
        // Всё содержимое обрезается по скруглённой форме колонки (в том числе нижние углы, куда доходят списки и полосы прокрутки):
        // иначе квадратные края вложенных виджетов торчат за дугой чёрными углами.
        const QSize sz = content_->size();
        if (sz != maskSize_ || maskRad_ != Theme::rad(30)) {
            maskSize_ = sz;
            maskRad_ = Theme::rad(30);
            QBitmap bm(sz);
            bm.fill(Qt::color0);
            QPainter mp(&bm);
            mp.setPen(Qt::NoPen);
            mp.setBrush(Qt::color1);
            const double r = qMax(0, maskRad_ - 1);
            mp.drawRoundedRect(QRectF(0, 0, sz.width(), sz.height()), r, r);
            mp.end();
            content_->setMask(bm);
        }
    }   // окно при открытии растёт на ширину колонки (MainWindow::growFor)
    x_->move(kSideFull - 1 - x_->width() - 16, 1 + 16);
    x_->raise();
}

void SideColumn::apply() {
    setFixedWidth(int(kSideFull * t_ + 0.5));
    layoutInner();
    update();
}

void SideColumn::resizeEvent(QResizeEvent *) { layoutInner(); }

void SideColumn::animateTo(double v) {
    anim_->stop();
    if (Prefs::i().light()) {
        t_ = v;
        apply();
        if (v == 0) { hide(); if (content_) { content_->deleteLater(); content_ = nullptr; } emit closedColumn(); }
        return;
    }
    anim_->setStartValue(t_);
    anim_->setEndValue(v);
    anim_->start();
}

void SideColumn::showContent(QWidget *w) {
    if (content_ && content_ != w) { content_->hide(); content_->deleteLater(); }
    content_ = w;
    content_->setParent(this);
    content_->show();
    connect(w, &QObject::destroyed, this, [this, w] {
        if (content_ == w) { content_ = nullptr; closeColumn(); }       // профиль закрыл себя сам («Написать», «Открыть чат»…)
    });
    open_ = true;
    show();
    layoutInner();
    animateTo(1);
}

void SideColumn::closeColumn(bool animate) {
    if (!open_ && t_ == 0) return;
    open_ = false;
    if (!animate) {
        anim_->stop();
        t_ = 0;
        apply();
        hide();
        if (content_) { content_->deleteLater(); content_ = nullptr; }
        emit closedColumn();
        return;
    }
    animateTo(0);
}

void SideColumn::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    QPainterPath path;
    path.addRoundedRect(QRectF(0.5, 0.5, kSideFull - 1, height() - 1), Theme::rad(30), Theme::rad(30));
    QColor bg = Theme::panel();
    bg.setAlpha(Prefs::i().light() ? 255 : 235);
    p.fillPath(path, bg);
    p.setPen(QPen(Theme::line(), 1));
    p.drawPath(path);
}
