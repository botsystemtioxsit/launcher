#include "profile.h"
#include "sheet.h"
#include "mobile.h"
#include "mobile.h"
#include "tabs.h"
#include "emoji.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include <QApplication>
#include <QClipboard>
#include <QComboBox>
#include <QDate>
#include <QDateTime>
#include <QDesktopServices>
#include <QDialogButtonBox>
#include <QFileDialog>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QJsonArray>
#include <QPainterPath>
#include <QLabel>
#include <QLineEdit>
#include <QLinearGradient>
#include <QListWidget>
#include <QMenu>
#include <QMessageBox>
#include <QMouseEvent>
#include <QPainter>
#include <QPointer>
#include <QPushButton>
#include <QScrollArea>
#include <QTabBar>
#include <QToolTip>
#include <QUrl>
#include <QVBoxLayout>

namespace {
QString S(const QJsonValue &v) { return v.toString(); }
qint64 I(const QJsonValue &v) { return v.isString() ? v.toString().toLongLong() : qint64(v.toDouble()); }
bool isErr(const QJsonObject &o) { return o.value("@type").toString() == "error"; }
// formattedText {text: "…"} или просто строка
QString FT(const QJsonValue &v) { return v.isObject() ? v.toObject().value("text").toString() : v.toString(); }

QString statusText(const QJsonObject &st) {
    const QString t = st.value("@type").toString();
    if (t == "userStatusOnline") return "в сети";
    if (t == "userStatusRecently") return "был(а) недавно";
    if (t == "userStatusLastWeek") return "был(а) на этой неделе";
    if (t == "userStatusLastMonth") return "был(а) в этом месяце";
    if (t == "userStatusOffline") return "был(а) " + QDateTime::fromSecsSinceEpoch(I(st.value("was_online"))).toString("d.MM в HH:mm");
    return "был(а) давно";
}

QString fullName(const QJsonObject &u) { return (S(u.value("first_name")) + " " + S(u.value("last_name"))).trimmed(); }

QString yearsWord(int n) {
    const int a = n % 100, b = n % 10;
    if (a >= 11 && a <= 14) return "лет";
    if (b == 1) return "год";
    if (b >= 2 && b <= 4) return "года";
    return "лет";
}

QString birthdayText(const QJsonObject &bd) {
    const int d = bd.value("day").toInt(), m = bd.value("month").toInt(), y = bd.value("year").toInt();
    if (!d || !m) return QString();
    QString s = QString("%1.%2").arg(d).arg(m, 2, 10, QChar('0'));
    const QDate today = QDate::currentDate();
    if (y) {
        s += "." + QString::number(y);
        int age = today.year() - y;
        if (today.month() < m || (today.month() == m && today.day() < d)) --age;
        if (age >= 0 && age < 130) s += QString(" (%1 %2)").arg(age).arg(yearsWord(age));
    }
    if (today.month() == m && today.day() == d) s += "  — сегодня день рождения!";
    return s;
}

QString hhmm(int minutes) { minutes %= 1440; return QString("%1:%2").arg(minutes / 60, 2, 10, QChar('0')).arg(minutes % 60, 2, 10, QChar('0')); }

// businessOpeningHours → «Пн–Пт: 09:00–18:00; Сб: 10:00–14:00»
QString hoursText(const QJsonObject &oh) {
    static const char *dn[] = {"Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"};
    QString perDay[7];
    for (const QJsonValue &v : oh.value("opening_hours").toArray()) {
        const QJsonObject iv = v.toObject();
        const int a = iv.value("start_minute").toInt(), b = iv.value("end_minute").toInt();
        const int day = (a / 1440) % 7;
        if (!perDay[day].isEmpty()) perDay[day] += ", ";
        perDay[day] += hhmm(a) + "–" + hhmm(b);
    }
    QStringList out;
    for (int i = 0; i < 7;) {
        if (perDay[i].isEmpty()) { ++i; continue; }
        int j = i;
        while (j + 1 < 7 && perDay[j + 1] == perDay[i]) ++j;
        out << (j == i ? QString::fromUtf8(dn[i]) : QString::fromUtf8(dn[i]) + "–" + QString::fromUtf8(dn[j])) + ": " + perDay[i];
        i = j + 1;
    }
    return out.join("\n");
}

QString duration(int sec) { return QString("%1:%2").arg(sec / 60).arg(sec % 60, 2, 10, QChar('0')); }

QString sizeText(qint64 b) {
    if (b >= 1048576) return QString::number(b / 1048576.0, 'f', 1) + " МБ";
    if (b >= 1024) return QString::number(b / 1024) + " КБ";
    return QString::number(b) + " Б";
}

// Что показать про сообщение во вкладках «Фото / Видео / Файлы / Ссылки…».
struct MediaRow { QString title, sub, url, icon; };
MediaRow mediaRow(const QJsonObject &m) {
    const QJsonObject c = m.value("content").toObject();
    const QString t = c.value("@type").toString();
    const QString date = QDateTime::fromSecsSinceEpoch(I(m.value("date"))).toString("d.MM.yyyy");
    const QString cap = FT(c.value("caption")).simplified();
    MediaRow r;
    r.sub = date + (cap.isEmpty() ? QString() : " · " + cap.left(60));
    if (t == "messagePhoto") { r.title = "Фото"; r.icon = "photo"; }
    else if (t == "messageVideo") { r.title = "Видео · " + duration(c.value("video").toObject().value("duration").toInt()); r.icon = "video"; }
    else if (t == "messageDocument") {
        const QJsonObject d = c.value("document").toObject();
        r.title = S(d.value("file_name")) + " · " + sizeText(I(d.value("document").toObject().value("size"))); r.icon = "file";
    } else if (t == "messageAudio") {
        const QJsonObject a = c.value("audio").toObject();
        const QString who = S(a.value("performer")), ti = S(a.value("title"));
        r.title = (who.isEmpty() ? (ti.isEmpty() ? S(a.value("file_name")) : ti) : who + " — " + ti) + " · " + duration(a.value("duration").toInt()); r.icon = "music";
    } else if (t == "messageVoiceNote") { r.title = "Голосовое · " + duration(c.value("voice_note").toObject().value("duration").toInt()); r.icon = "voice"; }
    else if (t == "messageText") {
        const QJsonObject ft = c.value("text").toObject();
        const QString text = S(ft.value("text"));
        QString url;
        for (const QJsonValue &e : ft.value("entities").toArray()) {
            const QJsonObject eo = e.toObject();
            const QString et = eo.value("type").toObject().value("@type").toString();
            if (et == "textEntityTypeUrl") { url = text.mid(eo.value("offset").toInt(), eo.value("length").toInt()); break; }
            if (et == "textEntityTypeTextUrl") { url = S(eo.value("type").toObject().value("url")); break; }
        }
        const QString pv = S(c.value("link_preview").toObject().value("title"));
        r.title = url.isEmpty() ? text.simplified().left(80) : url; r.icon = "link";
        if (!pv.isEmpty()) r.sub = date + " · " + pv.left(60);
        if (url.startsWith("http", Qt::CaseInsensitive)) r.url = url;
        else if (!url.isEmpty() && url.contains('.')) r.url = "https://" + url;
    } else r.title = t;
    return r;
}

// Подпись, которая копируется по двойному нажатию.
class CopyLabel : public QLabel {
public:
    explicit CopyLabel(const QString &t, QWidget *p = nullptr) : QLabel(t, p) { setCursor(Qt::PointingHandCursor); }
protected:
    void mouseDoubleClickEvent(QMouseEvent *e) override {
        QApplication::clipboard()->setText(text());
        QToolTip::showText(e->globalPosition().toPoint(), "Скопировано", this);
    }
};

// Верхняя часть окна: фиолетовая полоса под аватаркой.
class Banner : public QWidget {
public:
    using QWidget::QWidget;
    double radius = -1;                     // <0: обычное скругление; в колонке — ровно как у самой колонки
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QLinearGradient g(0, 0, 0, height());
        QColor a = Theme::purple(); a.setAlpha(150);
        QColor b = Theme::purple(); b.setAlpha(0);
        g.setColorAt(0, a); g.setColorAt(1, b);
        // верхние углы повторяют скругление колонки, а не торчат квадратом
        const double r = radius >= 0 ? radius : Theme::rad(22);
        QPainterPath path;
        path.moveTo(0, height());
        path.lineTo(0, r);
        path.arcTo(QRectF(0, 0, 2 * r, 2 * r), 180, -90);
        path.lineTo(width() - r, 0);
        path.arcTo(QRectF(width() - 2 * r, 0, 2 * r, 2 * r), 90, -90);
        path.lineTo(width(), height());
        path.closeSubpath();
        p.fillPath(path, g);
    }
};

// Диалог с тем же фоном, что у настроек.
class GhostDialog : public QDialog {
public:
    using QDialog::QDialog;
protected:
    void paintEvent(QPaintEvent *) override { Theme::paintGhostBg(this); }
};
}

void ProfileDialog::paintEvent(QPaintEvent *) { if (!embedded_) Theme::paintGhostBg(this); }

ProfileDialog::ProfileDialog(Session *s, qint64 chatId, qint64 userId, QWidget *parent) : QDialog(parent), s_(s), chatId_(chatId), userId_(userId) {
    setWindowTitle("Профиль · Ghost Shell Gram");
    setAttribute(Qt::WA_DeleteOnClose);
    resize(580, 720);
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    auto *area = new QScrollArea;
    area_ = area;
    area->setWidgetResizable(true);
    area->setFrameShape(QFrame::NoFrame);
    area->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    area->viewport()->setAutoFillBackground(false);
    // полоса прокрутки не упирается в скруглённые углы колонки (иначе торчит квадратным краем)
    area->setStyleSheet("QScrollArea { background: transparent; } QScrollBar:vertical { margin: 24px 1px 24px 1px; }");
    outer->addWidget(area);
    auto *page = new QWidget;
    area->setWidget(page);
    page->setAutoFillBackground(false);                    // setWidget сам включает заливку — серый фон вместо фона Gram
    page->setStyleSheet("QWidget#profilePage { background: transparent; }");
    page->setObjectName("profilePage");
    auto *col = new QVBoxLayout(page);
    col->setContentsMargins(0, 0, 0, 18);
    col->setSpacing(10);
    auto *banner = new Banner;
    banner_ = banner;
    auto *bl = new QVBoxLayout(banner);
    bl->setContentsMargins(24, 26, 24, 8);
    bl->setSpacing(6);
    avatar_ = new QLabel;
    avatar_->setFixedSize(112, 112);
    bl->addWidget(avatar_, 0, Qt::AlignHCenter);
    name_ = new QLabel("…");
    name_->setAlignment(Qt::AlignCenter);
    name_->setWordWrap(true);
    name_->setStyleSheet("font-size: 22px; font-weight: 800;");
    bl->addWidget(name_);
    badges_ = new QHBoxLayout;
    badges_->setAlignment(Qt::AlignHCenter);
    badges_->setSpacing(6);
    bl->addLayout(badges_);
    status_ = new QLabel;
    status_->setObjectName("muted");
    status_->setAlignment(Qt::AlignCenter);
    bl->addWidget(status_);
    col->addWidget(banner);
    auto *body = new QVBoxLayout;
    body->setContentsMargins(24, 0, 24, 0);
    body->setSpacing(10);
    col->addLayout(body);
    actions_ = new QGridLayout;
    actions_->setSpacing(8);
    body->addLayout(actions_);
    extras_ = new QVBoxLayout;
    extras_->setSpacing(8);
    body->addLayout(extras_);
    auto *card = new QFrame;
    card->setObjectName("card");
    info_ = new QVBoxLayout(card);
    info_->setContentsMargins(16, 12, 16, 12);
    info_->setSpacing(10);
    body->addWidget(card);
    // Медиа: вкладки и список
    mediaBox_ = new QWidget;
    auto *ml = new QVBoxLayout(mediaBox_);
    ml->setContentsMargins(0, 0, 0, 0);
    ml->setSpacing(6);
    mediaTabs_ = new QTabBar;
    mediaTabs_->setExpanding(false);
    mediaTabs_->setDrawBase(false);
    mediaTabs_->setUsesScrollButtons(true);                  // без этого минимальная ширина = сумма всех вкладок, и вся страница шире колонки
    mediaTabs_->setElideMode(Qt::ElideNone);
    ml->addWidget(mediaTabs_);
    mediaList_ = new QListWidget;
    mediaList_->setMinimumHeight(0);
    mediaList_->setFrameShape(QFrame::NoFrame);
    mediaList_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    mediaList_->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    mediaList_->setStyleSheet("QListWidget { background: rgba(255,255,255,0.04); border-radius: 16px; padding: 4px; } QListWidget::item { padding: 6px 8px; border-radius: 10px; } QListWidget::item:hover { background: rgba(255,255,255,0.07); }");
    mediaList_->setIconSize(QSize(22, 22));
    mediaList_->setToolTip("Двойное нажатие: ссылку откроет в браузере, остальное — перейдёт в чат");
    ml->addWidget(mediaList_);
    mediaBox_->hide();
    body->addWidget(mediaBox_);
    // Участники
    membersBox_ = new QWidget;
    auto *ul = new QVBoxLayout(membersBox_);
    ul->setContentsMargins(0, 0, 0, 0);
    ul->setSpacing(6);
    auto *mh = new QHBoxLayout;
    memberFilter_ = new QComboBox;
    memberFilter_->addItem("Все участники");
    memberFilter_->addItem("Администраторы");
    memberSearch_ = new QLineEdit;
    memberSearch_->setPlaceholderText("Поиск по имени");
    mh->addWidget(memberFilter_);
    mh->addWidget(memberSearch_, 1);
    ul->addLayout(mh);
    members_ = new QListWidget;
    members_->setMinimumHeight(0);
    members_->setFrameShape(QFrame::NoFrame);
    members_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    members_->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    members_->setIconSize(QSize(36, 36));
    members_->setStyleSheet("QListWidget { background: rgba(255,255,255,0.04); border-radius: 16px; padding: 4px; } QListWidget::item { padding: 5px 8px; border-radius: 10px; } QListWidget::item:hover { background: rgba(255,255,255,0.07); }");
    ul->addWidget(members_);
    membersBox_->hide();
    body->addWidget(membersBox_);
    col->addStretch(1);
    connect(members_, &QListWidget::itemActivated, this, [this](QListWidgetItem *it) {
        auto *d = new ProfileDialog(s_, 0, qint64(it->data(Qt::UserRole).toDouble()), this);
        connect(d, &ProfileDialog::writeTo, this, &ProfileDialog::writeTo);
        d->show();
    });
    connect(memberSearch_, &QLineEdit::textChanged, this, [this](const QString &q) {
        for (int i = 0; i < members_->count(); ++i) members_->item(i)->setHidden(!q.isEmpty() && !members_->item(i)->text().contains(q, Qt::CaseInsensitive));
    });
    connect(memberFilter_, &QComboBox::currentIndexChanged, this, [this](int) { if (sgId_) loadMembers(); else applyBasicFilter(); });
    connect(mediaTabs_, &QTabBar::currentChanged, this, [this](int i) { loadMediaList(i); });
    connect(mediaList_, &QListWidget::itemActivated, this, [this](QListWidgetItem *it) {
        const QString url = it->data(Qt::UserRole).toString();
        if (!url.isEmpty()) { QDesktopServices::openUrl(QUrl(url)); return; }
        emit openChat(qint64(it->data(Qt::UserRole + 1).toDouble()));
        close();
    });
    resolve();
}

void ProfileDialog::addInfo(const QString &title, const QString &value, bool copyable) {
    if (value.trimmed().isEmpty()) return;
    auto *box = new QWidget;
    auto *l = new QVBoxLayout(box);
    l->setContentsMargins(0, 0, 0, 0);
    l->setSpacing(0);
    QLabel *v = copyable ? new CopyLabel(value) : new QLabel(value);
    v->setWordWrap(true);
    v->setTextInteractionFlags(Qt::TextSelectableByMouse);
    auto *t = new QLabel(title);
    t->setObjectName("muted");
    t->setStyleSheet("font-size: 12px;");
    l->addWidget(v);
    l->addWidget(t);
    if (copyable) box->setToolTip("Двойное нажатие — скопировать");
    info_->addWidget(box);
}

void ProfileDialog::setEmbedded() {
    embedded_ = true;
    if (area_) area_->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    if (auto *b = dynamic_cast<Banner *>(banner_)) { b->radius = qMax(0, Theme::rad(30) - 1); b->update(); }   // верхние углы шапки совпадают с углами колонки
}

void ProfileDialog::addAction(const QString &text, std::function<void()> fn, const QString &icon) {
    auto *b = new QPushButton(text);
    if (!icon.isEmpty()) { b->setIcon(Icons::icon(icon, 18, Theme::text())); b->setIconSize(QSize(18, 18)); }
    connect(b, &QPushButton::clicked, this, [fn] { fn(); });
    const int n = actions_->count(), cols = (embedded_ || uiMobile()) ? 2 : 3;   // в узкой колонке три кнопки в ряд не помещаются
    actions_->addWidget(b, n / cols, n % cols);
}

void ProfileDialog::addMenu(const QList<QPair<QString, std::function<void()>>> &items) {
    auto *b = new QPushButton("Ещё");
    b->setIcon(Icons::icon("more", 18, Theme::text()));
    b->setIconSize(QSize(18, 18));
    auto *menu = new QMenu(b);
    for (const auto &it : items) {
        auto fn = it.second;
        menu->addAction(it.first, this, [fn] { fn(); });
    }
    if (uiMobile()) {      // телефон: всплывающее окно меню «сдвигает» нажатия — показываем панель внутри окна
        connect(b, &QPushButton::clicked, b, [b, menu] { if (QAction *a = sheetExec(menu, b)) a->trigger(); });
    } else b->setMenu(menu);
    const int n = actions_->count(), cols = (embedded_ || uiMobile()) ? 2 : 3;   // в узкой колонке три кнопки в ряд не помещаются
    actions_->addWidget(b, n / cols, n % cols);
}

void ProfileDialog::addCard(const QString &title, const QString &text, std::function<void()> fn, const QString &icon) {
    auto *b = new QPushButton;
    if (!icon.isEmpty()) { b->setIcon(Icons::icon(icon, 22, Theme::accent())); b->setIconSize(QSize(22, 22)); }
    b->setObjectName("cardButton");
    b->setStyleSheet("QPushButton#cardButton { text-align: left; padding: 10px 14px; }");
    b->setText(title + "\n" + text);
    connect(b, &QPushButton::clicked, this, [fn] { fn(); });
    extras_->addWidget(b);
}

void ProfileDialog::muteAction(qint64 chat, bool muted) {
    auto *state = new bool(muted);
    auto *b = new QPushButton(muted ? "Уведомления выкл." : "Уведомления вкл.");
    b->setIcon(Icons::icon(muted ? "bellOff" : "bell", 18, Theme::text()));
    b->setIconSize(QSize(18, 18));
    connect(b, &QPushButton::clicked, this, [this, chat, state, b] {
        *state = !*state;
        s_->setChatMuted(chat, *state);
        b->setText(*state ? "Уведомления выкл." : "Уведомления вкл.");
        b->setIcon(Icons::icon(*state ? "bellOff" : "bell", 18, Theme::text()));
    });
    connect(b, &QObject::destroyed, [state] { delete state; });
    const int n = actions_->count(), cols = (embedded_ || uiMobile()) ? 2 : 3;   // в узкой колонке три кнопки в ряд не помещаются
    actions_->addWidget(b, n / cols, n % cols);
}

void ProfileDialog::resolve() {
    if (userId_) { loadUser(userId_); return; }
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "getChat"}, {"chat_id", double(chatId_)}}, [this, g](const QJsonObject &c) {
        if (!g || isErr(c)) return;
        name_->setText(S(c.value("title")));
        if (ChatInfo *ci = s_->chats.find(chatId_)) {
            QPixmap ph;
            if (!ci->photoPath.isEmpty()) ph.load(ci->photoPath);
            avatar_->setPixmap(Theme::avatar(ci->title, ci->id, 112, ph, false));
        }
        const QJsonObject t = c.value("type").toObject();
        const QString ty = t.value("@type").toString();
        const bool muted = c.value("notification_settings").toObject().value("mute_for").toInt() > 0;
        loadMedia(chatId_);
        if (ty == "chatTypePrivate" || ty == "chatTypeSecret") loadUser(I(t.value("user_id")));
        else {
            muteAction(chatId_, muted);
            if (ty == "chatTypeSupergroup") loadSupergroup(I(t.value("supergroup_id")));
            else if (ty == "chatTypeBasicGroup") loadBasicGroup(I(t.value("basic_group_id")));
        }
    });
}

void ProfileDialog::loadUser(qint64 uid) {
    userId_ = uid;
    self_ = uid == s_->myId();
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "getUser"}, {"user_id", double(uid)}}, [this, g, uid](const QJsonObject &u) {
        if (!g || isErr(u)) return;
        const QString nm = fullName(u);
        const QJsonObject vs = u.value("verification_status").toObject();
        auto badge = [this](const QString &icon, const QColor &c, const QString &tip) {
            auto *l = new QLabel;
            l->setPixmap(Icons::pixmap(icon, 20, c));
            l->setToolTip(tip);
            badges_->addWidget(l);
        };
        if (u.value("is_premium").toBool()) badge("star", Theme::accent(), "Telegram Premium");
        if (u.value("is_verified").toBool() || vs.value("is_verified").toBool()) badge("check", Theme::green(), "Подтверждённый аккаунт");
        if (u.value("is_scam").toBool() || vs.value("is_scam").toBool()) badge("warn", Theme::red(), "Помечен как мошенник");
        if (u.value("is_fake").toBool() || vs.value("is_fake").toBool()) badge("warn", Theme::red(), "Помечен как фейк");
        name_->setText(self_ ? nm + " (вы)" : nm);
        const bool isBot = u.value("type").toObject().value("@type").toString() == "userTypeBot";
        status_->setText(isBot ? "бот" : statusText(u.value("status").toObject()));
        QPixmap ph;
        if (ChatInfo *ci = s_->chats.find(uid)) if (!ci->photoPath.isEmpty()) ph.load(ci->photoPath);
        if (avatar_->pixmap().isNull()) avatar_->setPixmap(Theme::avatar(nm, uid, 112, ph, false));
        const QString phone = S(u.value("phone_number"));
        const QJsonArray names = u.value("usernames").toObject().value("active_usernames").toArray();
        QStringList uns;
        for (const QJsonValue &v : names) uns << "@" + S(v);
        const QString un = names.isEmpty() ? QString() : S(names.at(0));
        const bool isContact = u.value("is_contact").toBool();
        if (self_) {
            addAction("Выбрать фото", [this] {
                const QString f = QFileDialog::getOpenFileName(this, "Фото профиля", QString(), "Картинки (*.jpg *.jpeg *.png *.webp)");
                if (f.isEmpty()) return;
                s_->ask({{"@type", "setProfilePhoto"}, {"photo", QJsonObject{{"@type", "inputChatPhotoStatic"}, {"photo", QJsonObject{{"@type", "inputFileLocal"}, {"path", f}}}}}, {"is_public", false}},
                        [this](const QJsonObject &r) { QMessageBox::information(this, "Фото профиля", isErr(r) ? "Не получилось: " + S(r.value("message")) : "Фото обновлено."); });
            }, "camera");
            addAction("Изменить", [this] { emit openSettings(); close(); }, "edit");
            addAction("Настройки", [this] { emit openSettings(); close(); }, "gear");
        } else {
            addAction("Написать", [this, uid] { emit writeTo(uid); close(); }, "chat");
            ChatInfo *pc = s_->chats.find(uid);
            muteAction(uid, pc && pc->muted);
            addAction(isContact ? "Из контактов" : "В контакты", [this, u, isContact] {
                if (isContact) s_->ask({{"@type", "removeContacts"}, {"user_ids", QJsonArray{u.value("id")}}}, nullptr);
                else s_->ask({{"@type", "addContact"}, {"contact", QJsonObject{{"@type", "contact"}, {"phone_number", S(u.value("phone_number"))}, {"first_name", S(u.value("first_name"))},
                              {"last_name", S(u.value("last_name"))}, {"user_id", u.value("id")}}}, {"share_phone_number", false}}, nullptr);
                close();
            }, isContact ? "userRemove" : "userAdd");
        }
        addInfo("Телефон", phone.isEmpty() ? QString() : "+" + phone);
        addInfo(uns.size() > 1 ? "Имена пользователя" : "Имя пользователя", uns.join(", "));
        QList<QPair<QString, std::function<void()>>> menu;
        menu.append({"Скопировать номер (ID)", [uid] { QApplication::clipboard()->setText(QString::number(uid)); }});
        if (!un.isEmpty()) menu.append({"Скопировать ссылку", [un] { QApplication::clipboard()->setText("https://t.me/" + un); }});
        if (!un.isEmpty()) menu.append({"Открыть в браузере", [un] { QDesktopServices::openUrl(QUrl("https://t.me/" + un)); }});
        s_->ask({{"@type", "getUserFullInfo"}, {"user_id", double(uid)}}, [this, g, uid, menu, isBot](const QJsonObject &f) {
            if (!g || isErr(f)) { addMenu(menu); return; }
            const QJsonObject bio = f.value("bio").toObject();
            addInfo("О себе", S(bio.value("text")).isEmpty() ? S(f.value("bio")) : S(bio.value("text")));
            addInfo("Заметка (видна только вам)", FT(f.value("note")));
            const QJsonObject bd = f.value("birthdate").toObject();
            addInfo("День рождения", birthdayText(bd));
            const QJsonObject bi = f.value("business_info").toObject();
            addInfo("Адрес", S(bi.value("location").toObject().value("address")));
            addInfo("Время работы", hoursText(bi.value("opening_hours").toObject()));
            addInfo("Начальное сообщение", FT(bi.value("start_page").toObject().value("message")));
            if (isBot) {
                const QJsonObject bo = f.value("bot_info").toObject();
                addInfo("О боте", S(bo.value("description")).isEmpty() ? S(bo.value("short_description")) : S(bo.value("description")));
                QStringList cmds;
                for (const QJsonValue &c : bo.value("commands").toArray()) cmds << "/" + S(c.toObject().value("command")) + " — " + S(c.toObject().value("description"));
                addInfo("Команды", cmds.join("\n"), false);
            }
            if (f.value("common_chat_count").toInt() > 0) addInfo("Общих групп", QString::number(f.value("common_chat_count").toInt()), false);
            addInfo("Номер (ID)", QString::number(uid));
            const qint64 pcid = I(f.value("personal_chat_id"));
            if (pcid) {
                s_->ask({{"@type", "getChat"}, {"chat_id", double(pcid)}}, [this, g, pcid](const QJsonObject &c) {
                    if (!g || isErr(c)) return;
                    const QJsonObject lm = c.value("last_message").toObject().value("content").toObject();
                    const QString prev = FT(lm.value("text")).simplified().left(70);
                    addCard("Канал: " + S(c.value("title")), prev.isEmpty() ? "Открыть" : prev, [this, pcid] { emit openChat(pcid); close(); }, "channel");
                });
            }
            QList<QPair<QString, std::function<void()>>> m2 = menu;
            if (!self_) {
                const bool blocked = f.value("is_blocked").toBool() || (f.contains("block_list") && !f.value("block_list").isNull() && f.value("block_list").isObject());
                m2.append({blocked ? "Разблокировать" : "Заблокировать", [this, uid, blocked] {
                    if (!blocked && QMessageBox::question(this, "Заблокировать", "Заблокировать этого человека?") != QMessageBox::Yes) return;
                    QJsonObject req{{"@type", "setMessageSenderBlockList"}, {"sender_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", double(uid)}}}};
                    if (!blocked) req["block_list"] = QJsonObject{{"@type", "blockListMain"}};
                    s_->ask(req, nullptr);
                    close();
                }});
            } else {
                m2.append({"День рождения…", [this, bd] {
                    bool ok = false;
                    const QString t = QInputDialog::getText(this, "День рождения", "Дата в виде ДД.ММ или ДД.ММ.ГГГГ (пусто — убрать):", QLineEdit::Normal,
                                                            bd.isEmpty() ? QString() : QString("%1.%2").arg(bd.value("day").toInt()).arg(bd.value("month").toInt()), &ok);
                    if (!ok) return;
                    const QStringList p = t.trimmed().split('.', Qt::SkipEmptyParts);
                    QJsonObject req{{"@type", "setBirthdate"}};
                    if (p.size() >= 2) req["birthdate"] = QJsonObject{{"@type", "birthdate"}, {"day", p[0].toInt()}, {"month", p[1].toInt()}, {"year", p.size() > 2 ? p[2].toInt() : 0}};
                    s_->ask(req, [this](const QJsonObject &r) { if (isErr(r)) QMessageBox::warning(this, "День рождения", S(r.value("message"))); });
                }});
            }
            addMenu(m2);
        });
        if (chatId_ == 0) loadMedia(uid);          // личный чат номер = номер человека
    });
}

void ProfileDialog::loadSupergroup(qint64 id) {
    sgId_ = id;
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "getSupergroup"}, {"supergroup_id", double(id)}}, [this, g](const QJsonObject &sg) {
        if (!g || isErr(sg)) return;
        const bool ch = sg.value("is_channel").toBool();
        status_->setText(ch ? "канал" : "группа");
        const QJsonObject us = sg.value("usernames").toObject();
        if (!us.value("active_usernames").toArray().isEmpty()) addInfo("Ссылка", "t.me/" + S(us.value("active_usernames").toArray().at(0)));
        addAction(ch ? "Отписаться" : "Покинуть", [this] {
            if (QMessageBox::question(this, "Выйти", "Выйти из этого чата?") != QMessageBox::Yes) return;
            s_->leaveChat(chatId_);
            close();
        }, "exit");
    });
    s_->ask({{"@type", "getSupergroupFullInfo"}, {"supergroup_id", double(id)}}, [this, g](const QJsonObject &f) {
        if (!g || isErr(f)) return;
        addInfo("Описание", S(f.value("description")));
        addInfo("Участников", f.value("member_count").toInt() ? QString::number(f.value("member_count").toInt()) : QString(), false);
        addInfo("Администраторов", f.value("administrator_count").toInt() ? QString::number(f.value("administrator_count").toInt()) : QString(), false);
        addInfo("Заблокировано", f.value("banned_count").toInt() ? QString::number(f.value("banned_count").toInt()) : QString(), false);
        if (f.value("slow_mode_delay").toInt() > 0) addInfo("Медленный режим", QString::number(f.value("slow_mode_delay").toInt()) + " с между сообщениями", false);
        addInfo("Ссылка-приглашение", S(f.value("invite_link").toObject().value("invite_link")));
        addInfo("Номер (ID)", QString::number(chatId_));
    });
    loadMembers();
}

void ProfileDialog::loadMembers() {
    if (!sgId_) return;
    QPointer<ProfileDialog> g(this);
    const bool admins = memberFilter_->currentIndex() == 1;
    s_->ask({{"@type", "getSupergroupMembers"}, {"supergroup_id", double(sgId_)}, {"filter", QJsonObject{{"@type", admins ? "supergroupMembersFilterAdministrators" : "supergroupMembersFilterRecent"}}}, {"offset", 0}, {"limit", 100}},
            [this, g](const QJsonObject &m) { if (g && !isErr(m)) fillMembers(m.value("members").toArray()); });
}

void ProfileDialog::loadBasicGroup(qint64 id) {
    QPointer<ProfileDialog> g(this);
    status_->setText("группа");
    addAction("Покинуть", [this] {
        if (QMessageBox::question(this, "Выйти", "Выйти из этой группы?") != QMessageBox::Yes) return;
        s_->leaveChat(chatId_);
        close();
    }, "exit");
    s_->ask({{"@type", "getBasicGroupFullInfo"}, {"basic_group_id", double(id)}}, [this, g](const QJsonObject &f) {
        if (!g || isErr(f)) return;
        addInfo("Описание", S(f.value("description")));
        addInfo("Ссылка-приглашение", S(f.value("invite_link").toObject().value("invite_link")));
        addInfo("Номер (ID)", QString::number(chatId_));
        basicMembers_ = f.value("members").toArray();
        fillMembers(basicMembers_);
    });
}

void ProfileDialog::applyBasicFilter() {
    if (basicMembers_.isEmpty()) return;
    QJsonArray use;
    const bool admins = memberFilter_->currentIndex() == 1;
    for (const QJsonValue &v : basicMembers_) {
        const QString st = v.toObject().value("status").toObject().value("@type").toString();
        if (!admins || st == "chatMemberStatusCreator" || st == "chatMemberStatusAdministrator") use.append(v);
    }
    fillMembers(use);
}

void ProfileDialog::fillMembers(const QJsonArray &members) {
    members_->clear();
    if (members.isEmpty() && memberFilter_->currentIndex() == 0) { membersBox_->hide(); return; }
    membersBox_->show();
    QPointer<ProfileDialog> g(this);
    int n = 0;
    for (const QJsonValue &v : members) {
        const QJsonObject mo = v.toObject();
        const QJsonObject mid = mo.value("member_id").toObject();
        if (mid.value("@type").toString() != "messageSenderUser" || ++n > 100) continue;
        const qint64 uid = I(mid.value("user_id"));
        const QJsonObject st = mo.value("status").toObject();
        const QString stt = st.value("@type").toString();
        QString role;
        if (stt == "chatMemberStatusCreator") role = S(st.value("custom_title")).isEmpty() ? "владелец" : S(st.value("custom_title"));
        else if (stt == "chatMemberStatusAdministrator") role = S(st.value("custom_title")).isEmpty() ? "админ" : S(st.value("custom_title"));
        const QString suffix = role.isEmpty() ? QString() : "\n" + role;
        const QString first = s_->userName(uid).isEmpty() ? QString("…") : s_->userName(uid);
        auto *it = new QListWidgetItem(QIcon(Theme::avatar(first, uid, 36)), first + suffix);
        it->setData(Qt::UserRole, double(uid));
        it->setSizeHint(QSize(0, role.isEmpty() ? 46 : 54));
        members_->addItem(it);
        s_->ask({{"@type", "getUser"}, {"user_id", double(uid)}}, [g, it, suffix, uid](const QJsonObject &u) {
            if (!g || isErr(u)) return;
            const QString nm = fullName(u);
            it->setText(nm + suffix);
            it->setIcon(QIcon(Theme::avatar(nm, uid, 36)));
        });
    }
    members_->setFixedHeight(qBound(60, members_->count() * 50 + 12, 360));
}

void ProfileDialog::loadMedia(qint64 chat) {
    if (mediaChat_) return;                // уже загружаем
    mediaChat_ = chat;
    struct F { const char *type, *title; } fl[] = {{"searchMessagesFilterPhoto", "Фото"}, {"searchMessagesFilterVideo", "Видео"}, {"searchMessagesFilterDocument", "Файлы"},
                                                   {"searchMessagesFilterUrl", "Ссылки"}, {"searchMessagesFilterVoiceNote", "Голосовые"}, {"searchMessagesFilterAudio", "Музыка"}};
    mediaTabs_->blockSignals(true);
    for (const F &f : fl) {
        const int idx = mediaTabs_->addTab(QString::fromUtf8(f.title));
        mediaTabs_->setTabData(idx, QString::fromLatin1(f.type));
        mediaTabs_->setTabVisible(idx, false);
    }
    mediaTabs_->blockSignals(false);
    QPointer<ProfileDialog> g(this);
    for (int i = 0; i < mediaTabs_->count(); ++i) {
        const QString type = mediaTabs_->tabData(i).toString();
        const QString title = QString::fromUtf8(fl[i].title);
        s_->ask({{"@type", "getChatMessageCount"}, {"chat_id", double(chat)}, {"filter", QJsonObject{{"@type", type}}}, {"return_local", false}},
                [g, i, title](const QJsonObject &r) {
                    if (!g || isErr(r)) return;
                    const int n = r.value("count").toInt();
                    if (n <= 0) return;
                    g->mediaTabs_->setTabText(i, title + " " + QString::number(n));
                    g->mediaTabs_->setTabVisible(i, true);
                    g->mediaBox_->show();
                    if (g->mediaTabs_->currentIndex() == i || !g->mediaTabs_->isTabVisible(g->mediaTabs_->currentIndex())) {
                        g->mediaTabs_->blockSignals(true);
                        g->mediaTabs_->setCurrentIndex(i);
                        g->mediaTabs_->blockSignals(false);
                        g->loadMediaList(i);
                    }
                });
    }
}

void ProfileDialog::loadMediaList(int tab) {
    if (tab < 0 || !mediaChat_ || mediaLoaded_.contains(tab)) {
        if (tab >= 0 && mediaLoaded_.contains(tab)) showMedia(tab);
        return;
    }
    mediaLoaded_.insert(tab);
    mediaList_->clear();
    mediaList_->addItem("Загружаю…");
    mediaList_->setFixedHeight(64);
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "searchChatMessages"}, {"chat_id", double(mediaChat_)}, {"query", ""}, {"from_message_id", 0}, {"offset", 0}, {"limit", 50},
             {"filter", QJsonObject{{"@type", mediaTabs_->tabData(tab).toString()}}}},
            [this, g, tab](const QJsonObject &r) {
                if (!g) return;
                QList<MediaRow> rows;
                QList<qint64> chats;
                mediaErr_ = isErr(r) ? S(r.value("message")) : QString();
                if (!isErr(r)) for (const QJsonValue &v : r.value("messages").toArray()) { rows.append(mediaRow(v.toObject())); chats.append(I(v.toObject().value("chat_id"))); }
                mediaRows_[tab].clear();
                for (int i = 0; i < rows.size(); ++i) mediaRows_[tab].append({rows[i].title, rows[i].sub, rows[i].url, chats[i], rows[i].icon});
                showMedia(tab);
            });
}

void ProfileDialog::showMedia(int tab) {
    if (mediaTabs_->currentIndex() != tab) return;
    mediaList_->clear();
    const auto &rows = mediaRows_.value(tab);
    if (rows.isEmpty()) {
        auto *it = new QListWidgetItem(mediaErr_.isEmpty() ? QString("Здесь пока ничего нет") : QString("Не получилось загрузить: ") + mediaErr_);
        it->setFlags(Qt::NoItemFlags);
        it->setTextAlignment(Qt::AlignCenter);
        mediaList_->addItem(it);
        mediaList_->setFixedHeight(64);
        return;
    }
    mediaList_->setFixedHeight(qBound(60, int(rows.size()) * 50 + 12, 330));
    for (const auto &r : rows) {
        auto *it = new QListWidgetItem(r.title + "\n" + r.sub);
        it->setData(Qt::UserRole, r.url);
        it->setData(Qt::UserRole + 1, double(r.chat));
        if (!r.icon.isEmpty()) it->setIcon(Icons::icon(r.icon, 22, Theme::muted()));
        mediaList_->addItem(it);
    }
}

// ---------------------------------------------------------------- заблокированные
void showBlockedList(Session *s, QWidget *parent) {
    auto *d = new GhostDialog(parent);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Заблокированные");
    d->resize(420, 480);
    auto *l = new QVBoxLayout(d);
    auto *list = new QListWidget;
    l->addWidget(list, 1);
    auto *btns = new QHBoxLayout;
    auto *un = new QPushButton("Разблокировать выбранного");
    auto *close = new QPushButton("Закрыть");
    btns->addWidget(un);
    btns->addStretch(1);
    btns->addWidget(close);
    l->addLayout(btns);
    QObject::connect(close, &QPushButton::clicked, d, &QDialog::accept);
    QPointer<QDialog> g(d);
    s->ask({{"@type", "getBlockedMessageSenders"}, {"block_list", QJsonObject{{"@type", "blockListMain"}}}, {"offset", 0}, {"limit", 100}}, [s, g, list](const QJsonObject &r) {
        if (!g) return;
        if (isErr(r)) { list->addItem("Не получилось загрузить: " + S(r.value("message"))); return; }
        const QJsonArray arr = r.value("senders").toArray();
        if (arr.isEmpty()) list->addItem("Никого нет");
        for (const QJsonValue &v : arr) {
            const QJsonObject snd = v.toObject();
            auto *it = new QListWidgetItem("…");
            it->setData(Qt::UserRole, snd.toVariantMap());
            list->addItem(it);
            if (snd.value("@type").toString() == "messageSenderUser")
                s->ask({{"@type", "getUser"}, {"user_id", snd.value("user_id")}}, [g, it](const QJsonObject &u) { if (g && !isErr(u)) it->setText(fullName(u)); });
            else
                s->ask({{"@type", "getChat"}, {"chat_id", snd.value("chat_id")}}, [g, it](const QJsonObject &c) { if (g && !isErr(c)) it->setText(S(c.value("title"))); });
        }
    });
    QObject::connect(un, &QPushButton::clicked, d, [s, list] {
        auto *it = list->currentItem();
        if (!it || !it->data(Qt::UserRole).isValid()) return;
        s->ask({{"@type", "setMessageSenderBlockList"}, {"sender_id", QJsonObject::fromVariantMap(it->data(Qt::UserRole).toMap())}}, nullptr);
        delete list->takeItem(list->row(it));
    });
    presentPanel(d, "Заблокированные");
}

// ---------------------------------------------------------------- папки с чатами
namespace {
QJsonObject folderBody(const QString &name, const QJsonArray &chats) {
    return QJsonObject{{"@type", "chatFolder"}, {"name", QJsonObject{{"@type", "chatFolderName"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", name}}}, {"animate_custom_emoji", false}}},
                       {"is_shareable", false}, {"pinned_chat_ids", QJsonArray()}, {"included_chat_ids", chats}, {"excluded_chat_ids", QJsonArray()},
                       {"exclude_muted", false}, {"exclude_read", false}, {"exclude_archived", false}, {"include_contacts", false}, {"include_non_contacts", false},
                       {"include_bots", false}, {"include_groups", false}, {"include_channels", false}};
}
}

void showFolders(Session *s, QWidget *parent) {
    auto *d = new GhostDialog(parent);
    d->setAttribute(Qt::WA_DeleteOnClose);
    d->setWindowTitle("Папки с чатами");
    d->resize(420, 460);
    auto *l = new QVBoxLayout(d);
    auto *hint = new QLabel("Папки собирают нужные чаты и переключаются вкладками над списком. Папка «Все» есть всегда.");
    hint->setObjectName("muted");
    hint->setWordWrap(true);
    l->addWidget(hint);
    auto *list = new QListWidget;
    l->addWidget(list, 1);
    auto *row = new QHBoxLayout;
    auto *add = new QPushButton("Создать…");
    auto *ren = new QPushButton("Переименовать");
    auto *del = new QPushButton("Удалить");
    row->addWidget(add); row->addWidget(ren); row->addWidget(del); row->addStretch(1);
    l->addLayout(row);
    auto refill = [s, list] {
        list->clear();
        for (const Session::FolderInfo &f : s->folders) { auto *it = new QListWidgetItem(f.name); it->setData(Qt::UserRole, f.id); list->addItem(it); }
    };
    refill();
    QObject::connect(s, &Session::foldersChanged, d, refill);
    QObject::connect(add, &QPushButton::clicked, d, [s, d] {
        bool ok = false;
        const QString name = QInputDialog::getText(d, "Новая папка", "Название папки:", QLineEdit::Normal, QString(), &ok).trimmed();
        if (!ok || name.isEmpty()) return;
        QDialog pick(d);
        pick.setWindowTitle("Какие чаты положить в «" + name + "»");
        pick.resize(380, 460);
        auto *pl = new QVBoxLayout(&pick);
        auto *chats = new QListWidget;
        chats->setSelectionMode(QAbstractItemView::MultiSelection);
        for (const ChatInfo &c : s->chats.snapshot()) { auto *it = new QListWidgetItem(c.title); it->setData(Qt::UserRole, double(c.id)); chats->addItem(it); }
        pl->addWidget(chats, 1);
        auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
        pl->addWidget(bb);
        QObject::connect(bb, &QDialogButtonBox::accepted, &pick, &QDialog::accept);
        QObject::connect(bb, &QDialogButtonBox::rejected, &pick, &QDialog::reject);
        if (pick.exec() != QDialog::Accepted) return;
        QJsonArray ids;
        for (QListWidgetItem *it : chats->selectedItems()) ids.append(it->data(Qt::UserRole).toDouble());
        s->ask({{"@type", "createChatFolder"}, {"folder", folderBody(name, ids)}}, [d](const QJsonObject &r) {
            if (isErr(r)) QMessageBox::warning(d, "Папка", "Не получилось: " + S(r.value("message")));
        });
    });
    QObject::connect(ren, &QPushButton::clicked, d, [s, d, list] {
        auto *it = list->currentItem();
        if (!it) return;
        const int id = it->data(Qt::UserRole).toInt();
        bool ok = false;
        const QString name = QInputDialog::getText(d, "Переименовать", "Новое название:", QLineEdit::Normal, it->text(), &ok).trimmed();
        if (!ok || name.isEmpty()) return;
        s->ask({{"@type", "getChatFolder"}, {"chat_folder_id", id}}, [s, d, id, name](const QJsonObject &f) {
            if (isErr(f)) return;
            QJsonObject folder = f;
            folder["name"] = QJsonObject{{"@type", "chatFolderName"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", name}}}, {"animate_custom_emoji", false}};
            s->ask({{"@type", "editChatFolder"}, {"chat_folder_id", id}, {"folder", folder}}, [d](const QJsonObject &r) {
                if (isErr(r)) QMessageBox::warning(d, "Папка", "Не получилось: " + S(r.value("message")));
            });
        });
    });
    QObject::connect(del, &QPushButton::clicked, d, [s, d, list] {
        auto *it = list->currentItem();
        if (!it || QMessageBox::question(d, "Удалить папку", "Удалить папку «" + it->text() + "»? Чаты останутся на месте.") != QMessageBox::Yes) return;
        s->ask({{"@type", "deleteChatFolder"}, {"chat_folder_id", it->data(Qt::UserRole).toInt()}, {"leave_chat_ids", QJsonArray()}}, nullptr);
    });
    presentPanel(d, "Папки с чатами");
}
