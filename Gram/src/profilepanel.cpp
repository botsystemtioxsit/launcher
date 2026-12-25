#include "profilepanel.h"
#include "emoji.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include <QApplication>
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
qint64 I(const QJsonValue &v) { return qint64(v.toDouble()); }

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
    explicit Card(QWidget *p = nullptr) : QFrame(p) { setAttribute(Qt::WA_StyledBackground, false); }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        const int r = Theme::rad(24);
        path.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), r, r);
        if (gradient) {
            QColor a = Theme::outTone(), b = Theme::outTone2();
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
    tl->addWidget(nickName_);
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
    channel_->setFixedHeight(68);
    auto *cl = new QHBoxLayout(channel_);
    cl->setContentsMargins(12, 8, 12, 8);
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
    channel_->onClick = [this] { if (channelId_ && onOpenChat) onOpenChat(channelId_); else if (onProfile) onProfile(); };
    root->addWidget(channel_);

    // ---- «Информация»
    info_ = new Card;
    infoLay_ = new QVBoxLayout(info_);
    infoLay_->setContentsMargins(14, 12, 14, 12);
    infoLay_->setSpacing(6);
    root->addWidget(info_);

    // ---- «Telegram NFT подарки»
    gifts_ = new Card;
    giftLay_ = new QVBoxLayout(gifts_);
    giftLay_->setContentsMargins(14, 12, 14, 12);
    giftLay_->setSpacing(4);
    giftHead_ = new QLabel("Telegram NFT подарки");
    giftLay_->addWidget(giftHead_);
    root->addWidget(gifts_);
    root->addStretch(1);

    refreshLook();
    setInfo({});
    setGifts({}, false);
}

void ProfilePanel::refreshLook() {
    const QColor a = Theme::outTone(), b = Theme::outTone2().isValid() ? Theme::outTone2() : Theme::purple();
    const QColor ink = inkOn(a, b);
    const QString f = QString("font-size: %1px;").arg(Theme::fontPx());
    nickName_->setStyleSheet(QString("color: %1; font-weight: 700; font-size: %2px; background: transparent;").arg(ink.name()).arg(Theme::fontPx() + 3));
    nickSub_->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(ink.name()).arg(Theme::fontPx() - 1));
    chTitle_->setStyleSheet(QString("color: %1; font-weight: 600; %2 background: transparent;").arg(Theme::text().name(), f));
    chSub_->setStyleSheet(QString("color: %1; font-size: %2px; background: transparent;").arg(Theme::muted().name()).arg(Theme::fontPx() - 2));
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
    if (!name_.isEmpty()) nickName_->setText(name_);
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
    auto *head = new QLabel("Информация");
    head->setStyleSheet(QString("color: %1; font-weight: 700; font-size: %2px; background: transparent;").arg(Theme::text().name()).arg(Theme::fontPx()));
    infoLay_->addWidget(head);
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
    for (const QString &n : g.names) line(n, false);
    if (g.total > g.names.size()) line(QString("…и ещё %1").arg(g.total - g.names.size()), true);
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
        const QJsonArray names = u.value("usernames").toObject().value("active_usernames").toArray();
        username_ = names.isEmpty() ? S(u.value("usernames").toObject().value("editable_username")) : S(names.at(0));
        paintNickText();
        const QString phone = S(u.value("phone_number"));
        s_->ask({{"@type", "getUserFullInfo"}, {"user_id", double(s_->myId())}}, [g, this, phone, names](const QJsonObject &f) {
            if (!g) return;
            QList<QPair<QString, QString>> rows;
            if (!phone.isEmpty()) rows.append({"Телефон", "+" + phone});
            if (!username_.isEmpty()) rows.append({"Имя пользователя", "@" + username_});
            if (!isErr(f)) {
                const QJsonObject bio = f.value("bio").toObject();
                const QString b = S(bio.value("text")).isEmpty() ? S(f.value("bio")) : S(bio.value("text"));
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
        if (!isErr(r)) { setGifts(giftSummary(r), true); return; }
        s_->ask({{"@type", "getUserGifts"}, {"user_id", double(me)}, {"offset", ""}, {"limit", 12}}, [g, this](const QJsonObject &r2) {
            if (!g) return;
            setGifts(isErr(r2) ? GiftSummary() : giftSummary(r2), true);
        });
    });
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
    });
}

// Содержимое привязано к левому краю колонки: пока колонка растёт, оно «въезжает» справа, а не открывается шторкой.
void SideColumn::layoutInner() {
    if (content_) content_->setGeometry(kSidePad, kSidePad, kSideInner, qMax(120, height() - 2 * kSidePad));
    x_->move(kSidePad + kSideInner - x_->width() - 12, kSidePad + 12);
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
        if (v == 0) { hide(); if (content_) { content_->deleteLater(); content_ = nullptr; } }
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
