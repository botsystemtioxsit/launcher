#include "session.h"
#include "prefs.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSettings>
#include <QStandardPaths>
#include <QSysInfo>

namespace {
QString s(const QJsonValue &v) { return v.toString(); }
qint64 i64(const QJsonValue &v) {
    if (v.isString()) return v.toString().toLongLong();
    return qint64(v.toDouble());
}
QJsonObject textObj(const QString &t) {
    return QJsonObject{{"@type", "formattedText"}, {"text", t}};
}
}

QString Session::dataDir() {
    QString d = qEnvironmentVariable("GSG_DATA");
    if (d.isEmpty()) d = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation);
    if (Prefs::profile() != "main") d += "/profiles/" + Prefs::profile();      // у каждого дополнительного аккаунта своя папка
    QDir().mkpath(d);
    return d;
}

bool Session::apiKeys(int *id, QString *hash) {
    int a = QString(GSG_API_ID_BUILD).toInt();
    QString h = GSG_API_HASH_BUILD;
    const QString envId = qEnvironmentVariable("GSG_API_ID"), envHash = qEnvironmentVariable("GSG_API_HASH");
    if (!envId.isEmpty() && !envHash.isEmpty()) { a = envId.toInt(); h = envHash; }
    if (a == 0 || h.isEmpty()) {          // файл api.json рядом с программой или в папке данных
        for (const QString &dir : {QCoreApplication::applicationDirPath(), dataDir()}) {
            QFile f(dir + "/api.json");
            if (!f.open(QIODevice::ReadOnly)) continue;
            const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
            a = o.value("api_id").toInt(a);
            h = o.value("api_hash").toString(h);
            if (a && !h.isEmpty()) break;
        }
    }
    *id = a;
    *hash = h;
    return a != 0 && h.size() >= 16;
}

Session::Proxy Session::savedProxy() {
    QSettings st;
    Proxy p;
    p.type = st.value("proxy/type").toString();
    p.server = st.value("proxy/server").toString();
    p.port = st.value("proxy/port").toInt();
    p.secret = st.value("proxy/secret").toString();
    p.user = st.value("proxy/user").toString();
    p.pass = st.value("proxy/pass").toString();
    return p;
}

void Session::saveProxy(const Proxy &p) {
    QSettings st;
    st.setValue("proxy/type", p.type);
    st.setValue("proxy/server", p.server);
    st.setValue("proxy/port", p.port);
    st.setValue("proxy/secret", p.secret);
    st.setValue("proxy/user", p.user);
    st.setValue("proxy/pass", p.pass);
}

Session::Session(Backend *backend, QObject *parent) : QObject(parent), be_(backend) {
    msgs.nameOf = [this](qint64 id) { return names_.value(id); };
    connect(be_, &Backend::received, this, &Session::handle);
    connect(&Prefs::i(), &Prefs::changed, this, [this] { applyOnline(); emit unreadChanged(chats.totalUnread()); });
    connect(&Prefs::i(), &Prefs::hiddenChanged, this, [this] { emit unreadChanged(chats.totalUnread()); });
    callTimer_.setInterval(20000);
    connect(&callTimer_, &QTimer::timeout, this, &Session::pollCall);
}

// «В сети» показываем, только пока окно активно и не включён «Призрак» (TDLib без этого считает нас не в сети).
void Session::applyOnline() {
    if (auth_ != Ready) return;
    const bool on = active_ && !Prefs::i().ghost();
    request({{"@type", "setOption"}, {"name", "online"}, {"value", QJsonObject{{"@type", "optionValueBoolean"}, {"value", on}}}});
}

void Session::setActive(bool active) {
    active_ = active;
    applyOnline();
    if (active) markRead();
}

void Session::request(QJsonObject obj, std::function<void(const QJsonObject &)> cb) {
    if (cb) {
        const qint64 e = extra_++;
        obj["@extra"] = double(e);
        callbacks_[e] = std::move(cb);
    }
    be_->send(obj);
}

void Session::handle(const QJsonObject &o) {
    if (o.contains("@extra")) {
        const qint64 e = i64(o.value("@extra"));
        auto it = callbacks_.find(e);
        if (it != callbacks_.end()) {
            auto cb = std::move(it.value());
            callbacks_.erase(it);
            cb(o);
            return;
        }
    }
    const QString t = o.value("@type").toString();
    if (t == "updateAuthorizationState") return handleAuth(o.value("authorization_state").toObject());
    if (t == "error") {
        emit infoMessage(s(o.value("message")));
        return;
    }
    if (t == "updateConnectionState") {
        const QString st = o.value("state").toObject().value("@type").toString();
        QString text;
        if (st == "connectionStateWaitingForNetwork") text = "Нет сети…";
        else if (st == "connectionStateConnecting") text = "Подключаюсь…";
        else if (st == "connectionStateConnectingToProxy") text = "Подключаюсь через прокси…";
        else if (st == "connectionStateUpdating") text = "Обновляю…";
        emit connectionText(text);
    } else if (t == "updateNewChat") {
        parseChat(o.value("chat").toObject());
    } else if (t == "updateChatTitle") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) { c->title = s(o.value("title")); chats.touch(); emit chatTitleChanged(c->id); }
    } else if (t == "updateChatPhoto") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) {
            wantFile(o.value("photo").toObject().value("small").toObject(), &c->photoId, &c->photoPath, !Prefs::i().light());
            chats.touch();
        }
    } else if (t == "updateChatLastMessage") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) {
            applyLast(*c, o.value("last_message").toObject());
            applyPositions(*c, o.value("positions").toArray());
            chats.touch();
        }
    } else if (t == "updateChatPosition") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) {
            const QJsonObject p = o.value("position").toObject();
            if (p.value("list").toObject().value("@type").toString() == "chatListMain") {
                c->order = i64(p.value("order"));
                c->pinned = p.value("is_pinned").toBool();
                chats.touch();
            }
        }
    } else if (t == "updateChatReadInbox") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) { c->unread = o.value("unread_count").toInt(); chats.touch(); emitUnread(); }
    } else if (t == "updateChatNotificationSettings") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) {
            c->muted = o.value("notification_settings").toObject().value("mute_for").toInt() > 0;
            chats.touch();
        }
    } else if (t == "updateUserStatus") {
        if (ChatInfo *c = chats.find(i64(o.value("user_id")))) {          // у личного чата номер чата = номер пользователя
            const bool on = o.value("status").toObject().value("@type").toString() == "userStatusOnline";
            if (c->kind == "user" && c->online != on) { c->online = on; chats.touch(); }
        }
    } else if (t == "updateChatVideoChat") {
        if (ChatInfo *c = chats.find(i64(o.value("chat_id")))) {
            c->callId = o.value("video_chat").toObject().value("group_call_id").toInt();
            if (c->id == current_) pollCall();
        }
    } else if (t == "updateUser") {
        learnUser(o.value("user").toObject());
    } else if (t == "updateNewMessage") {
        const QJsonObject m = o.value("message").toObject();
        const MsgInfo mi = parseMessage(m);
        if (mi.chatId == current_) {
            msgs.addOrReplace(mi);
            if (!mi.out && active_) markRead();
        }
        if (!mi.out && !mi.pending) {
            const ChatInfo *c = chats.find(mi.chatId);
            emit incoming(mi.chatId, c ? c->title : QString(), mi.text, c ? c->muted : false);
        }
    } else if (t == "updateMessageSendSucceeded") {
        const MsgInfo mi = parseMessage(o.value("message").toObject());
        if (mi.chatId == current_) msgs.addOrReplace(mi, i64(o.value("old_message_id")));
    } else if (t == "updateMessageSendFailed") {
        const MsgInfo mi = parseMessage(o.value("message").toObject());
        if (mi.chatId == current_) msgs.markFailed(i64(o.value("old_message_id")));
    } else if (t == "updateMessageContent") {
        if (i64(o.value("chat_id")) == current_) {
            MsgInfo tmp;
            const QString text = describe(o.value("new_content").toObject(), &tmp);
            msgs.setContent(i64(o.value("message_id")), text, true);
        }
    } else if (t == "updateDeleteMessages") {
        if (i64(o.value("chat_id")) == current_ && o.value("is_permanent").toBool()) {
            QVector<qint64> ids;
            for (const QJsonValue &v : o.value("message_ids").toArray()) ids.push_back(i64(v));
            msgs.remove(ids);
        }
    } else if (t == "updateFile") {
        fileUpdated(o.value("file").toObject());
    }
}

// ---------------------------------------------------------------- вход

void Session::handleAuth(const QJsonObject &st) {
    const QString t = st.value("@type").toString();
    auto set = [this](Auth a, const QString &info = QString()) { auth_ = a; emit authChanged(int(a), info); };
    if (t == "authorizationStateWaitTdlibParameters") {
        sendParameters();
    } else if (t == "authorizationStateWaitPhoneNumber") {
        set(WaitPhone);
    } else if (t == "authorizationStateWaitCode") {
        const QJsonObject ci = st.value("code_info").toObject();
        const QString ty = ci.value("type").toObject().value("@type").toString();
        QString how = "Код отправлен";
        if (ty == "authenticationCodeTypeTelegramMessage") how = "Код придёт в приложение Telegram на другом вашем устройстве";
        else if (ty == "authenticationCodeTypeSms" || ty == "authenticationCodeTypeSmsWord" || ty == "authenticationCodeTypeSmsPhrase") how = "Код отправлен в SMS";
        else if (ty == "authenticationCodeTypeCall" || ty == "authenticationCodeTypeFlashCall" || ty == "authenticationCodeTypeMissedCall") how = "Код придёт звонком";
        set(WaitCode, how + " на номер " + s(ci.value("phone_number")));
    } else if (t == "authorizationStateWaitPassword") {
        const QString hint = s(st.value("password_hint"));
        set(WaitPassword, hint.isEmpty() ? QString() : "Подсказка: " + hint);
    } else if (t == "authorizationStateWaitRegistration") {
        set(WaitOther, "Этот номер ещё не зарегистрирован в Telegram. Сначала зарегистрируйтесь в официальном приложении, потом войдите здесь.");
    } else if (t == "authorizationStateWaitEmailAddress" || t == "authorizationStateWaitEmailCode") {
        set(WaitOther, "Telegram просит подтвердить почту. Это пока не поддерживается: войдите один раз в официальном приложении, потом здесь.");
    } else if (t == "authorizationStateWaitOtherDeviceConfirmation") {
        set(WaitOther, "Подтвердите вход на другом устройстве.");
    } else if (t == "authorizationStateReady") {
        set(Ready);
        afterReady();
    } else if (t == "authorizationStateLoggingOut" || t == "authorizationStateClosing") {
        // ждём
    } else if (t == "authorizationStateClosed") {
        set(Closed);
    }
}

void Session::sendParameters() {
    int id = 0;
    QString hash;
    if (be_->isMock()) { id = 1; hash = "mock"; }
    else if (!apiKeys(&id, &hash)) {
        auth_ = NeedKeys;
        emit authChanged(int(NeedKeys), QString());
        return;
    }
    const QString dir = dataDir() + "/tdlib";
    QDir().mkpath(dir);
    QJsonObject p{
        {"@type", "setTdlibParameters"},
        {"use_test_dc", qEnvironmentVariable("GSG_TEST_DC") == "1"},
        {"database_directory", dir},
        {"files_directory", dir + "/files"},
        {"database_encryption_key", ""},
        {"use_file_database", true},
        {"use_chat_info_database", true},
        {"use_message_database", true},
        {"use_secret_chats", false},
        {"api_id", id},
        {"api_hash", hash},
        {"system_language_code", "ru"},
        {"device_model", "Desktop"},
        {"system_version", QSysInfo::prettyProductName()},
        {"application_version", GSG_VERSION},
    };
    request(p, [this](const QJsonObject &r) {
        if (r.value("@type").toString() == "error") emit authError("Не удалось запустить Telegram: " + s(r.value("message")));
    });
    applyProxy(savedProxy());
}

void Session::applyProxy(const Proxy &p) {
    if (p.type.isEmpty() || p.server.isEmpty() || p.port <= 0) {
        request({{"@type", "disableProxy"}});
        return;
    }
    QJsonObject type;
    if (p.type == "mtproto") type = {{"@type", "proxyTypeMtproto"}, {"secret", p.secret}};
    else type = {{"@type", "proxyTypeSocks5"}, {"username", p.user}, {"password", p.pass}};
    request({{"@type", "addProxy"}, {"server", p.server}, {"port", p.port}, {"enable", true}, {"type", type}},
            [this](const QJsonObject &r) {
                if (r.value("@type").toString() == "error") emit infoMessage("Прокси не принят: " + s(r.value("message")));
            });
}

static void authResult(Session *self, const QJsonObject &r, std::function<void(const QString &)> fail) {
    Q_UNUSED(self);
    if (r.value("@type").toString() != "error") return;
    const QString m = r.value("message").toString();
    QString text = m;
    if (m.contains("PHONE_NUMBER_INVALID")) text = "Неверный номер телефона.";
    else if (m.contains("PHONE_CODE_INVALID")) text = "Неверный код.";
    else if (m.contains("PHONE_CODE_EXPIRED")) text = "Код устарел. Запросите новый.";
    else if (m.contains("PASSWORD_HASH_INVALID")) text = "Неверный пароль.";
    else if (m.contains("FLOOD_WAIT") || m.contains("Too Many Requests")) text = "Слишком много попыток. Подождите и повторите.";
    fail(text);
}

void Session::setPhone(const QString &phone) {
    request({{"@type", "setAuthenticationPhoneNumber"}, {"phone_number", phone}}, [this](const QJsonObject &r) {
        authResult(this, r, [this](const QString &t) { emit authError(t); });
    });
}

void Session::submitCode(const QString &code) {
    request({{"@type", "checkAuthenticationCode"}, {"code", code}}, [this](const QJsonObject &r) {
        authResult(this, r, [this](const QString &t) { emit authError(t); });
    });
}

void Session::submitPassword(const QString &password) {
    request({{"@type", "checkAuthenticationPassword"}, {"password", password}}, [this](const QJsonObject &r) {
        authResult(this, r, [this](const QString &t) { emit authError(t); });
    });
}

void Session::logOut() {
    chats.clear();
    msgs.reset(0);
    current_ = 0;
    request({{"@type", "logOut"}});
}

void Session::afterReady() {
    request({{"@type", "getMe"}}, [this](const QJsonObject &r) {
        learnUser(r);
        myId_ = i64(r.value("id"));
        myName_ = names_.value(myId_);
    });
    request({{"@type", "loadChats"}, {"chat_list", QJsonObject{{"@type", "chatListMain"}}}, {"limit", 100}});
    applyOnline();
}

// ---------------------------------------------------------------- чаты и сообщения

void Session::learnUser(const QJsonObject &u) {
    if (u.isEmpty()) return;
    const qint64 id = i64(u.value("id"));
    QString name = (s(u.value("first_name")) + " " + s(u.value("last_name"))).trimmed();
    if (name.isEmpty()) {
        const QJsonArray un = u.value("usernames").toObject().value("active_usernames").toArray();
        if (!un.isEmpty()) name = "@" + un.first().toString();
    }
    if (name.isEmpty()) name = "Пользователь";
    if (names_.value(id) != name) {
        names_[id] = name;
        msgs.namesChanged();
    }
}

void Session::wantFile(const QJsonObject &file, int *idOut, QString *pathOut, bool fetch) {
    if (file.isEmpty()) return;
    const int id = file.value("id").toInt();
    *idOut = id;
    const QJsonObject local = file.value("local").toObject();
    if (local.value("is_downloading_completed").toBool() && !s(local.value("path")).isEmpty()) {
        *pathOut = s(local.value("path"));
        filePaths_[id] = *pathOut;
        return;
    }
    if (filePaths_.contains(id)) { *pathOut = filePaths_[id]; return; }
    if (!fetch) return;
    if (!downloading_.contains(id)) {
        downloading_.insert(id);
        request({{"@type", "downloadFile"}, {"file_id", id}, {"priority", 1}, {"offset", 0}, {"limit", 0}, {"synchronous", false}});
    }
}

void Session::downloadPhoto(int fileId) {
    if (fileId <= 0 || filePaths_.contains(fileId) || downloading_.contains(fileId)) return;
    downloading_.insert(fileId);
    request({{"@type", "downloadFile"}, {"file_id", fileId}, {"priority", 8}, {"offset", 0}, {"limit", 0}, {"synchronous", false}});
}

void Session::fileUpdated(const QJsonObject &file) {
    const QJsonObject local = file.value("local").toObject();
    if (!local.value("is_downloading_completed").toBool()) return;
    const int id = file.value("id").toInt();
    const QString path = s(local.value("path"));
    if (path.isEmpty()) return;
    filePaths_[id] = path;
    downloading_.remove(id);
    chats.photoReady(id, path);
    msgs.photoReady(id, path);
}

void Session::applyPositions(ChatInfo &c, const QJsonArray &positions) {
    for (const QJsonValue &v : positions) {
        const QJsonObject p = v.toObject();
        if (p.value("list").toObject().value("@type").toString() == "chatListMain") {
            c.order = i64(p.value("order"));
            c.pinned = p.value("is_pinned").toBool();
            return;
        }
    }
    if (!positions.isEmpty() || c.order > 0) c.order = 0;   // чат убрали из главного списка (архив и т. п.)
}

void Session::applyLast(ChatInfo &c, const QJsonObject &last) {
    if (last.isEmpty()) { c.lastText.clear(); c.lastDate = 0; return; }
    MsgInfo tmp;
    c.lastText = describe(last.value("content").toObject(), &tmp);
    c.lastText.replace('\n', ' ');
    c.lastDate = i64(last.value("date"));
    c.lastOut = last.value("is_outgoing").toBool();
}

void Session::parseChat(const QJsonObject &o) {
    const qint64 id = i64(o.value("id"));
    ChatInfo &c = chats.ensure(id);
    c.title = s(o.value("title"));
    const QJsonObject ty = o.value("type").toObject();
    const QString tt = ty.value("@type").toString();
    c.kind = tt == "chatTypePrivate" ? "user" : tt == "chatTypeSecret" ? "secret"
           : (tt == "chatTypeSupergroup" && ty.value("is_channel").toBool()) ? "channel" : "group";
    if (tt == "chatTypePrivate") {
        const qint64 uid = i64(ty.value("user_id"));
        if (!names_.contains(uid)) names_[uid] = c.title;
        request({{"@type", "getUser"}, {"user_id", double(uid)}}, [this, id](const QJsonObject &u) {      // начальный статус «в сети»
            learnUser(u);
            if (ChatInfo *ch = chats.find(id)) {
                const bool on = u.value("status").toObject().value("@type").toString() == "userStatusOnline";
                if (ch->online != on) { ch->online = on; chats.touch(); }
            }
        });
    }
    wantFile(o.value("photo").toObject().value("small").toObject(), &c.photoId, &c.photoPath, !Prefs::i().light());
    c.callId = o.value("video_chat").toObject().value("group_call_id").toInt();
    c.unread = o.value("unread_count").toInt();
    c.muted = o.value("notification_settings").toObject().value("mute_for").toInt() > 0;
    applyLast(c, o.value("last_message").toObject());
    applyPositions(c, o.value("positions").toArray());
    chats.touch();
    emitUnread();
}

void Session::emitUnread() { emit unreadChanged(chats.totalUnread()); }

QString Session::describe(const QJsonObject &c, MsgInfo *into) {
    const QString t = c.value("@type").toString();
    const QString caption = s(c.value("caption").toObject().value("text"));
    auto withCap = [&](const QString &head) { return caption.isEmpty() ? head : head + "\n" + caption; };
    if (t == "messageText") return s(c.value("text").toObject().value("text"));
    if (t == "messagePhoto") {
        const QJsonArray sizes = c.value("photo").toObject().value("sizes").toArray();
        QJsonObject pick;
        for (const QJsonValue &v : sizes) {
            const QJsonObject sz = v.toObject();
            if (pick.isEmpty() || (pick.value("width").toInt() < 280 && sz.value("width").toInt() >= pick.value("width").toInt())) pick = sz;
        }
        if (!pick.isEmpty() && into) {
            into->photoW = pick.value("width").toInt();
            into->photoH = pick.value("height").toInt();
            const bool fetch = !Prefs::i().saveTraffic();
            wantFile(pick.value("photo").toObject(), &into->photoId, &into->photoPath, fetch);
            into->photoManual = !fetch && into->photoPath.isEmpty();
        }
        return caption.isEmpty() ? QStringLiteral("🖼 Фото") : caption;
    }
    if (t == "messageVideo") return withCap("🎬 Видео");
    if (t == "messageAnimation") return withCap("GIF");
    if (t == "messageDocument") return withCap("📎 " + s(c.value("document").toObject().value("file_name")));
    if (t == "messageAudio") return withCap("🎵 " + s(c.value("audio").toObject().value("title")));
    if (t == "messageVoiceNote") return withCap("🎤 Голосовое сообщение");
    if (t == "messageVideoNote") return "⏺ Видеосообщение";
    if (t == "messageSticker") return s(c.value("sticker").toObject().value("emoji")) + " Стикер";
    if (t == "messageLocation" || t == "messageVenue") return "📍 Геопозиция";
    if (t == "messageContact") return "👤 Контакт";
    if (t == "messagePoll") {
        const QJsonValue q = c.value("poll").toObject().value("question");
        return "📊 " + (q.isObject() ? s(q.toObject().value("text")) : s(q));
    }
    if (t == "messageCall") return "📞 Звонок";
    if (t == "messagePinMessage") return "Сообщение закреплено";
    if (t == "messageChatChangeTitle") return "Название изменено на «" + s(c.value("title")) + "»";
    if (t == "messageChatAddMembers" || t == "messageChatJoinByLink" || t == "messageChatJoinByRequest") return "Новый участник";
    if (t == "messageChatDeleteMember") return "Участник вышел";
    if (t == "messageBasicGroupChatCreate" || t == "messageSupergroupChatCreate") return "Чат создан";
    return "Сообщение";
}

MsgInfo Session::parseMessage(const QJsonObject &m) {
    MsgInfo r;
    r.id = i64(m.value("id"));
    r.chatId = i64(m.value("chat_id"));
    r.out = m.value("is_outgoing").toBool();
    r.date = i64(m.value("date"));
    r.edited = m.value("edit_date").toInt() > 0;
    const QJsonObject snd = m.value("sender_id").toObject();
    if (snd.value("@type").toString() == "messageSenderUser") {
        r.senderUser = i64(snd.value("user_id"));
        if (!names_.contains(r.senderUser) && !r.out) {
            names_[r.senderUser] = QString();
            const qint64 uid = r.senderUser;
            request({{"@type", "getUser"}, {"user_id", double(uid)}}, [this](const QJsonObject &u) { learnUser(u); });
        }
    }
    const QString st = m.value("sending_state").toObject().value("@type").toString();
    r.pending = st == "messageSendingStatePending";
    r.failed = st == "messageSendingStateFailed";
    r.text = describe(m.value("content").toObject(), &r);
    return r;
}

void Session::openChat(qint64 id) {
    if (current_ && current_ != id) request({{"@type", "closeChat"}, {"chat_id", double(current_)}});
    current_ = id;
    loadingOlder_ = false;
    emptyOlder_ = 0;
    msgs.reset(id);
    request({{"@type", "openChat"}, {"chat_id", double(id)}});
    emit chatOpened(id);
    call_ = CallInfo();
    call_.chatId = id;
    emit callChanged();
    pollCall();
    callTimer_.start();
    loadPinned();
    request({{"@type", "getChatHistory"}, {"chat_id", double(id)}, {"from_message_id", 0}, {"offset", 0}, {"limit", 40}, {"only_local", false}},
            [this, id](const QJsonObject &r) {
                if (id != current_) return;
                QVector<MsgInfo> v;
                for (const QJsonValue &x : r.value("messages").toArray()) v.push_back(parseMessage(x.toObject()));
                msgs.prepend(v);
                emit historyLoaded(true);
                markRead();
                if (v.size() < 15) loadOlder();       // TDLib в первый раз часто отдаёт мало — просим ещё
            });
}

void Session::closeChat() {
    callTimer_.stop();
    if (current_) request({{"@type", "closeChat"}, {"chat_id", double(current_)}});
    current_ = 0;
    msgs.reset(0);
}

void Session::loadOlder() {
    if (!current_ || loadingOlder_ || emptyOlder_ >= 2 || msgs.count() == 0) return;
    loadingOlder_ = true;
    const qint64 id = current_;
    request({{"@type", "getChatHistory"}, {"chat_id", double(id)}, {"from_message_id", double(msgs.oldestId())}, {"offset", 0}, {"limit", 30}, {"only_local", false}},
            [this, id](const QJsonObject &r) {
                if (id != current_) return;
                loadingOlder_ = false;
                QVector<MsgInfo> v;
                for (const QJsonValue &x : r.value("messages").toArray()) v.push_back(parseMessage(x.toObject()));
                if (v.isEmpty()) ++emptyOlder_; else emptyOlder_ = 0;
                msgs.prepend(v);
                emit historyLoaded(false);
            });
}

int Session::unreadHere() const {
    ChatInfo *c = const_cast<ChatModel &>(chats).find(current_);
    return c ? c->unread : 0;
}

void Session::markRead() {
    if (!Prefs::i().autoRead()) return;       // «Призрак» или «прочитаю сам»: само не отмечаем
    markReadNow();
}

void Session::markReadNow() {
    if (!current_) return;
    const qint64 last = msgs.newestIncomingId();
    if (!last) return;
    request({{"@type", "viewMessages"}, {"chat_id", double(current_)}, {"message_ids", QJsonArray{double(last)}}, {"force_read", true}});
}

void Session::sendText(const QString &text) {
    const QString t = text.trimmed();
    if (!current_ || t.isEmpty()) return;
    request({{"@type", "sendMessage"}, {"chat_id", double(current_)},
             {"input_message_content", QJsonObject{{"@type", "inputMessageText"}, {"text", textObj(t)}}}});
}

void Session::sendFile(const QString &path) {
    if (!current_) return;
    const QFileInfo fi(path);
    if (!fi.isFile()) return;
    const QJsonObject file{{"@type", "inputFileLocal"}, {"path", fi.absoluteFilePath()}};
    QJsonObject content;
    const QString ext = fi.suffix().toLower();
    QImageReader rd(path);
    const QSize sz = rd.size();
    if ((ext == "jpg" || ext == "jpeg" || ext == "png" || ext == "webp") && sz.isValid())
        content = {{"@type", "inputMessagePhoto"}, {"photo", file}, {"width", sz.width()}, {"height", sz.height()}};
    else
        content = {{"@type", "inputMessageDocument"}, {"document", file}};
    request({{"@type", "sendMessage"}, {"chat_id", double(current_)}, {"input_message_content", content}});
}

// ---------------------------------------------------------------- отправка с параметрами, закреплённые, видеочат

void Session::sendWithOptions(const QJsonObject &content, const QJsonObject &opts, qint64 replyTo, std::function<void(const QJsonObject &)> cb) {
    QJsonObject req{{"@type", "sendMessage"}, {"chat_id", double(current_)}, {"input_message_content", content}};
    if (!opts.isEmpty()) req["options"] = opts;
    if (replyTo) {      // поле называется по-разному в разных версиях TDLib — кладём оба, лишнее игнорируется
        req["reply_to"] = QJsonObject{{"@type", "inputMessageReplyToMessage"}, {"message_id", double(replyTo)}};
        req["reply_to_message_id"] = double(replyTo);
    }
    request(req, std::move(cb));
}

void Session::sendTextAt(const QString &text, qint64 when) {
    const QString t = text.trimmed();
    if (!current_ || t.isEmpty()) return;
    const QJsonObject opts{{"@type", "messageSendOptions"},
        {"scheduling_state", QJsonObject{{"@type", "messageSchedulingStateSendAtDate"}, {"send_date", double(when)}}}};
    sendWithOptions(QJsonObject{{"@type", "inputMessageText"}, {"text", textObj(t)}}, opts, 0, [this, when](const QJsonObject &r) {
        if (r.value("@type").toString() == "error") emit infoMessage("Не удалось запланировать: " + s(r.value("message")));
        else emit infoMessage("Отправится " + QDateTime::fromSecsSinceEpoch(when).toString("d.MM в HH:mm"));
    });
}

void Session::sendReplyText(qint64 replyTo, const QString &text) {
    if (!current_ || text.trimmed().isEmpty()) return;
    sendWithOptions(QJsonObject{{"@type", "inputMessageText"}, {"text", textObj(text.trimmed())}}, {}, replyTo, nullptr);
}

void Session::loadPinned() {
    const qint64 id = current_;
    if (!id) return;
    request({{"@type", "getChatPinnedMessage"}, {"chat_id", double(id)}}, [this, id](const QJsonObject &r) {
        if (id != current_) return;
        if (r.value("@type").toString() != "message") { emit pinnedBar(id, QString()); return; }
        MsgInfo tmp;
        QString text = describe(r.value("content").toObject(), &tmp);
        text.replace('\n', ' ');
        emit pinnedBar(id, text);
    });
}

void Session::loadPinnedAll() {
    const qint64 id = current_;
    if (!id) return;
    request({{"@type", "searchChatMessages"}, {"chat_id", double(id)}, {"query", ""}, {"from_message_id", 0}, {"offset", 0}, {"limit", 50},
             {"filter", QJsonObject{{"@type", "searchMessagesFilterPinned"}}}}, [this, id](const QJsonObject &r) {
        if (id != current_) return;
        QVector<MsgInfo> v;
        for (const QJsonValue &x : r.value("messages").toArray()) v.push_back(parseMessage(x.toObject()));
        emit pinnedList(v);
    });
}

void Session::pollCall() {
    ChatInfo *c = chats.find(current_);
    if (!c || c->callId == 0) {
        if (call_.active || call_.recording) { call_ = CallInfo(); call_.chatId = current_; emit callChanged(); }
        return;
    }
    const qint64 id = current_;
    request({{"@type", "getGroupCall"}, {"group_call_id", c->callId}}, [this, id](const QJsonObject &r) {
        if (id != current_ || r.value("@type").toString() == "error") return;
        CallInfo n;
        n.chatId = id;
        n.active = r.value("is_active").toBool(true);
        n.people = r.value("participant_count").toInt();
        const qint64 rec = i64(r.value("record_duration"));
        n.recording = n.active && rec > 0;
        n.recSince = n.recording ? QDateTime::currentSecsSinceEpoch() - rec : 0;
        const bool same = n.active == call_.active && n.people == call_.people && n.recording == call_.recording
                          && (!n.recording || qAbs(n.recSince - call_.recSince) < 5);
        call_ = n;
        if (!same) emit callChanged();
    });
}
