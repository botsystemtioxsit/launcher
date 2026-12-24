#include "profile.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include <QApplication>
#include <QClipboard>
#include <QDateTime>
#include <QDialogButtonBox>
#include <QFileDialog>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QJsonArray>
#include <QLabel>
#include <QListWidget>
#include <QMessageBox>
#include <QPainter>
#include <QPointer>
#include <QPushButton>
#include <QScrollArea>
#include <QVBoxLayout>

namespace {
QString S(const QJsonValue &v) { return v.toString(); }
qint64 I(const QJsonValue &v) { return v.isString() ? v.toString().toLongLong() : qint64(v.toDouble()); }
bool isErr(const QJsonObject &o) { return o.value("@type").toString() == "error"; }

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

// Диалог с тем же фоном, что у настроек.
class GhostDialog : public QDialog {
public:
    using QDialog::QDialog;
protected:
    void paintEvent(QPaintEvent *) override { Theme::paintGhostBg(this); }
};
}

void ProfileDialog::paintEvent(QPaintEvent *) { Theme::paintGhostBg(this); }

ProfileDialog::ProfileDialog(Session *s, qint64 chatId, qint64 userId, QWidget *parent) : QDialog(parent), s_(s), chatId_(chatId), userId_(userId) {
    setWindowTitle("Профиль · Ghost Shell Gram");
    setAttribute(Qt::WA_DeleteOnClose);
    resize(540, 640);
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    auto *area = new QScrollArea;
    area->setWidgetResizable(true);
    area->setFrameShape(QFrame::NoFrame);
    area->viewport()->setAutoFillBackground(false);
    area->setStyleSheet("QScrollArea { background: transparent; }");
    outer->addWidget(area);
    auto *page = new QWidget;
    page->setAutoFillBackground(false);
    area->setWidget(page);
    page->setAutoFillBackground(false);                    // setWidget сам включает заливку — серый фон вместо фона Gram
    page->setStyleSheet("QWidget#profilePage { background: transparent; }");
    page->setObjectName("profilePage");
    auto *col = new QVBoxLayout(page);
    col->setContentsMargins(24, 22, 24, 18);
    col->setSpacing(10);
    avatar_ = new QLabel;
    avatar_->setFixedSize(96, 96);
    col->addWidget(avatar_, 0, Qt::AlignHCenter);
    name_ = new QLabel("…");
    name_->setAlignment(Qt::AlignCenter);
    name_->setWordWrap(true);
    name_->setStyleSheet("font-size: 20px; font-weight: 800;");
    col->addWidget(name_);
    status_ = new QLabel;
    status_->setObjectName("muted");
    status_->setAlignment(Qt::AlignCenter);
    col->addWidget(status_);
    actions_ = new QHBoxLayout;
    actions_->setSpacing(8);
    col->addLayout(actions_);
    auto *card = new QFrame;
    card->setObjectName("card");
    info_ = new QVBoxLayout(card);
    info_->setContentsMargins(16, 12, 16, 12);
    info_->setSpacing(8);
    col->addWidget(card);
    members_ = new QListWidget;
    members_->hide();
    members_->setMinimumHeight(220);
    col->addWidget(members_);
    col->addStretch(1);
    connect(members_, &QListWidget::itemActivated, this, [this](QListWidgetItem *it) {
        auto *d = new ProfileDialog(s_, 0, qint64(it->data(Qt::UserRole).toDouble()), this);
        connect(d, &ProfileDialog::writeTo, this, &ProfileDialog::writeTo);
        d->show();
    });
    resolve();
}

void ProfileDialog::addInfo(const QString &title, const QString &value, bool copyable) {
    if (value.trimmed().isEmpty()) return;
    auto *box = new QWidget;
    auto *l = new QVBoxLayout(box);
    l->setContentsMargins(0, 0, 0, 0);
    l->setSpacing(0);
    auto *v = new QLabel(value);
    v->setWordWrap(true);
    v->setTextInteractionFlags(Qt::TextSelectableByMouse);
    auto *t = new QLabel(title);
    t->setObjectName("muted");
    t->setStyleSheet("font-size: 12px;");
    l->addWidget(v);
    l->addWidget(t);
    if (copyable) { box->setToolTip("Нажмите дважды, чтобы скопировать"); }
    info_->addWidget(box);
}

void ProfileDialog::addAction(const QString &text, std::function<void()> fn) {
    auto *b = new QPushButton(text);
    connect(b, &QPushButton::clicked, this, [fn] { fn(); });
    actions_->addWidget(b, 1);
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
            avatar_->setPixmap(Theme::avatar(ci->title, ci->id, 96, ph, false));
        }
        const QJsonObject t = c.value("type").toObject();
        const QString ty = t.value("@type").toString();
        loadMedia(chatId_);
        if (ty == "chatTypePrivate" || ty == "chatTypeSecret") loadUser(I(t.value("user_id")));
        else if (ty == "chatTypeSupergroup") loadSupergroup(I(t.value("supergroup_id")));
        else if (ty == "chatTypeBasicGroup") loadBasicGroup(I(t.value("basic_group_id")));
    });
}

void ProfileDialog::loadUser(qint64 uid) {
    userId_ = uid;
    self_ = uid == s_->myId();
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "getUser"}, {"user_id", double(uid)}}, [this, g, uid](const QJsonObject &u) {
        if (!g || isErr(u)) return;
        const QString nm = fullName(u);
        name_->setText(self_ ? nm + " (вы)" : nm);
        status_->setText(statusText(u.value("status").toObject()));
        if (avatar_->pixmap().isNull()) avatar_->setPixmap(Theme::avatar(nm, uid, 96, QPixmap(), false));
        const QString phone = S(u.value("phone_number"));
        const QString un = u.value("usernames").toObject().value("active_usernames").toArray().isEmpty() ? QString()
                           : S(u.value("usernames").toObject().value("active_usernames").toArray().at(0));
        const bool isContact = u.value("is_contact").toBool();
        if (self_) {
            addAction("Выбрать фото", [this] {
                const QString f = QFileDialog::getOpenFileName(this, "Фото профиля", QString(), "Картинки (*.jpg *.jpeg *.png *.webp)");
                if (f.isEmpty()) return;
                s_->ask({{"@type", "setProfilePhoto"}, {"photo", QJsonObject{{"@type", "inputChatPhotoStatic"}, {"photo", QJsonObject{{"@type", "inputFileLocal"}, {"path", f}}}}}, {"is_public", false}},
                        [this](const QJsonObject &r) { QMessageBox::information(this, "Фото профиля", isErr(r) ? "Не получилось: " + S(r.value("message")) : "Фото обновлено."); });
            });
            addAction("Изменить", [this] { emit openSettings(); close(); });
            addAction("Настройки", [this] { emit openSettings(); close(); });
        } else {
            addAction("Написать", [this, uid] { emit writeTo(uid); close(); });
            addAction(isContact ? "Убрать из контактов" : "В контакты", [this, u, isContact] {
                if (isContact) s_->ask({{"@type", "removeContacts"}, {"user_ids", QJsonArray{u.value("id")}}}, nullptr);
                else s_->ask({{"@type", "addContact"}, {"contact", QJsonObject{{"@type", "contact"}, {"phone_number", S(u.value("phone_number"))}, {"first_name", S(u.value("first_name"))},
                              {"last_name", S(u.value("last_name"))}, {"user_id", u.value("id")}}}, {"share_phone_number", false}}, nullptr);
                close();
            });
        }
        addInfo("Телефон", phone.isEmpty() ? QString() : "+" + phone);
        addInfo("Имя пользователя", un.isEmpty() ? QString() : "@" + un);
        s_->ask({{"@type", "getUserFullInfo"}, {"user_id", double(uid)}}, [this, g, uid](const QJsonObject &f) {
            if (!g || isErr(f)) return;
            const QJsonObject bio = f.value("bio").toObject();
            addInfo("О себе", S(bio.value("text")).isEmpty() ? S(f.value("bio")) : S(bio.value("text")));
            const QJsonObject bd = f.value("birthdate").toObject();
            if (!bd.isEmpty()) addInfo("День рождения", QString("%1.%2%3").arg(bd.value("day").toInt()).arg(bd.value("month").toInt(), 2, 10, QChar('0'))
                                                       .arg(bd.value("year").toInt() ? "." + QString::number(bd.value("year").toInt()) : QString()));
            if (f.value("common_chat_count").toInt() > 0) addInfo("Общих групп", QString::number(f.value("common_chat_count").toInt()));
            if (!self_) {
                const bool blocked = f.value("is_blocked").toBool() || (f.contains("block_list") && !f.value("block_list").isNull() && f.value("block_list").isObject());
                addAction(blocked ? "Разблокировать" : "Заблокировать", [this, uid, blocked] {
                    if (!blocked && QMessageBox::question(this, "Заблокировать", "Заблокировать этого человека?") != QMessageBox::Yes) return;
                    QJsonObject req{{"@type", "setMessageSenderBlockList"}, {"sender_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", double(uid)}}}};
                    if (!blocked) req["block_list"] = QJsonObject{{"@type", "blockListMain"}};
                    s_->ask(req, nullptr);
                    close();
                });
            } else {
                addAction("День рожд.", [this, bd] {
                    bool ok = false;
                    const QString t = QInputDialog::getText(this, "День рождения", "Дата в виде ДД.ММ или ДД.ММ.ГГГГ (пусто — убрать):", QLineEdit::Normal,
                                                            bd.isEmpty() ? QString() : QString("%1.%2").arg(bd.value("day").toInt()).arg(bd.value("month").toInt()), &ok);
                    if (!ok) return;
                    const QStringList p = t.trimmed().split('.', Qt::SkipEmptyParts);
                    QJsonObject req{{"@type", "setBirthdate"}};
                    if (p.size() >= 2) req["birthdate"] = QJsonObject{{"@type", "birthdate"}, {"day", p[0].toInt()}, {"month", p[1].toInt()}, {"year", p.size() > 2 ? p[2].toInt() : 0}};
                    s_->ask(req, [this](const QJsonObject &r) { if (isErr(r)) QMessageBox::warning(this, "День рождения", S(r.value("message"))); });
                });
            }
        });
        if (!self_ && chatId_ == 0) loadMedia(uid);          // личный чат номер = номер человека
    });
}

void ProfileDialog::loadSupergroup(qint64 id) {
    QPointer<ProfileDialog> g(this);
    s_->ask({{"@type", "getSupergroup"}, {"supergroup_id", double(id)}}, [this, g](const QJsonObject &sg) {
        if (!g || isErr(sg)) return;
        status_->setText(sg.value("is_channel").toBool() ? "канал" : "группа");
        const QJsonObject us = sg.value("usernames").toObject();
        if (!us.value("active_usernames").toArray().isEmpty()) addInfo("Ссылка", "t.me/" + S(us.value("active_usernames").toArray().at(0)));
    });
    s_->ask({{"@type", "getSupergroupFullInfo"}, {"supergroup_id", double(id)}}, [this, g](const QJsonObject &f) {
        if (!g || isErr(f)) return;
        addInfo("Описание", S(f.value("description")));
        addInfo("Участников", f.value("member_count").toInt() ? QString::number(f.value("member_count").toInt()) : QString());
        addInfo("Ссылка-приглашение", S(f.value("invite_link").toObject().value("invite_link")));
    });
    s_->ask({{"@type", "getSupergroupMembers"}, {"supergroup_id", double(id)}, {"filter", QJsonObject{{"@type", "supergroupMembersFilterRecent"}}}, {"offset", 0}, {"limit", 100}},
            [this, g](const QJsonObject &m) { if (g && !isErr(m)) fillMembers(m.value("members").toArray()); });
}

void ProfileDialog::loadBasicGroup(qint64 id) {
    QPointer<ProfileDialog> g(this);
    status_->setText("группа");
    s_->ask({{"@type", "getBasicGroupFullInfo"}, {"basic_group_id", double(id)}}, [this, g](const QJsonObject &f) {
        if (!g || isErr(f)) return;
        addInfo("Описание", S(f.value("description")));
        addInfo("Ссылка-приглашение", S(f.value("invite_link").toObject().value("invite_link")));
        fillMembers(f.value("members").toArray());
    });
}

void ProfileDialog::fillMembers(const QJsonArray &members) {
    if (members.isEmpty()) return;
    members_->show();
    QPointer<ProfileDialog> g(this);
    int n = 0;
    for (const QJsonValue &v : members) {
        const QJsonObject mid = v.toObject().value("member_id").toObject();
        if (mid.value("@type").toString() != "messageSenderUser" || ++n > 100) continue;
        const qint64 uid = I(mid.value("user_id"));
        auto *it = new QListWidgetItem(s_->userName(uid).isEmpty() ? QString("…") : s_->userName(uid));
        it->setData(Qt::UserRole, double(uid));
        members_->addItem(it);
        s_->ask({{"@type", "getUser"}, {"user_id", double(uid)}}, [g, it](const QJsonObject &u) { if (g && !isErr(u)) it->setText(fullName(u)); });
    }
}

void ProfileDialog::loadMedia(qint64 chat) {
    struct F { const char *type, *title; } fl[] = {{"searchMessagesFilterPhoto", "Фото"}, {"searchMessagesFilterVideo", "Видео"}, {"searchMessagesFilterDocument", "Файлы"},
                                                   {"searchMessagesFilterUrl", "Ссылки"}, {"searchMessagesFilterVoiceNote", "Голосовые"}};
    auto *box = new QLabel("Медиа: считаю…");
    box->setObjectName("muted");
    info_->addWidget(box);
    auto *res = new QStringList;
    auto *left = new int(5);
    QPointer<ProfileDialog> g(this);
    for (const F &f : fl) {
        const QString title = QString::fromUtf8(f.title);
        s_->ask({{"@type", "getChatMessageCount"}, {"chat_id", double(chat)}, {"filter", QJsonObject{{"@type", f.type}}}, {"return_local", false}},
                [g, box, res, left, title](const QJsonObject &r) {
                    if (!isErr(r) && r.value("count").toInt() > 0) res->append(title + " " + QString::number(r.value("count").toInt()));
                    if (--*left == 0) {
                        if (g) box->setText(res->isEmpty() ? "Медиа: пока нет" : "Медиа: " + res->join(" · "));
                        delete res; delete left;
                    }
                });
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
    d->show();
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
    d->show();
}
