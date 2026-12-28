#include "session.h"
#include <algorithm>
#include "prefs.h"
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QImageReader>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>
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
    connect(this, &Session::emojiReady, &msgs, &MessageModel::refreshAll);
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
            const QJsonObject lst = p.value("list").toObject();
            if (lst.value("@type").toString() == "chatListFolder") {
                const int fid = lst.value("chat_folder_id").toInt();
                if (i64(p.value("order")) > 0) c->folderIds.insert(fid); else c->folderIds.remove(fid);
                chats.touch();
            }
            if (lst.value("@type").toString() == "chatListMain") {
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
    } else if (t == "updateProfileAccentColors") {
        // цвета шапки профиля Premium: TDLib присылает их обновлением (запроса «дай список» у него нет)
        auto colorOf = [](const QJsonValue &v) { const qint64 n = v.isString() ? v.toString().toLongLong() : qint64(v.toDouble(-1)); return n < 0 ? QColor() : QColor::fromRgb(int(n & 0xFFFFFF)); };
        for (const QJsonValue &v : o.value("colors").toArray().isEmpty() ? o.value("profile_accent_colors").toArray() : o.value("colors").toArray()) {
            const QJsonObject c = v.toObject();
            const QJsonObject th = c.value("dark_theme_colors").toObject();
            QJsonArray bg = th.value("background_colors").toArray();
            if (bg.isEmpty()) bg = th.value("palette_colors").toArray();
            if (bg.isEmpty()) continue;
            const QColor a = colorOf(bg.at(0)), b = bg.size() > 1 ? colorOf(bg.at(1)) : QColor();
            if (a.isValid()) profileColors_.insert(c.value("id").toInt(-1), {a, b.isValid() ? b : a.darker(130)});
        }
        emit profileColorsReady();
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
            msgs.setContent(i64(o.value("message_id")), text, true, tmp.ems);
        }
    } else if (t == "updateDeleteMessages") {
        if (i64(o.value("chat_id")) == current_ && o.value("is_permanent").toBool()) {
            QVector<qint64> ids;
            for (const QJsonValue &v : o.value("message_ids").toArray()) ids.push_back(i64(v));
            msgs.remove(ids);
        }
    } else if (t == "updateChatFolders") {
        folders.clear();
        for (const QJsonValue &v : o.value("chat_folders").toArray()) {
            const QJsonObject f = v.toObject();
            FolderInfo fi;
            fi.id = f.value("id").toInt();
            const QJsonValue nm = f.value("name");
            fi.name = nm.isString() ? nm.toString() : nm.toObject().value("text").toObject().value("text").toString();
            if (fi.name.isEmpty()) fi.name = f.value("title").toString();
            if (nm.isObject()) {                                   // эмодзи Premium в названии папки: берём картинку вместо знака
                const QJsonObject ft = nm.toObject().value("text").toObject();
                QVector<qint64> want;
                for (const QJsonValue &ev : ft.value("entities").toArray()) {
                    const QJsonObject eo = ev.toObject(), ty = eo.value("type").toObject();
                    if (ty.value("@type").toString() != "textEntityTypeCustomEmoji") continue;
                    const qint64 cid = i64(ty.value("custom_emoji_id"));
                    if (!cid) continue;
                    if (!fi.emojiId) {
                        fi.emojiId = cid;
                        QString cleaned = fi.name;
                        cleaned.remove(eo.value("offset").toInt(), eo.value("length").toInt());
                        fi.name = cleaned.trimmed();
                    }
                    want.append(cid);
                }
                if (!want.isEmpty()) wantCustomEmoji(want);
            }
            folders.push_back(fi);
        }
        emit foldersChanged();
        for (const FolderInfo &fi : folders)
            if (!folderLoaded_.contains(fi.id)) {
                folderLoaded_.insert(fi.id);
                loadChatList(QJsonObject{{"@type", "chatListFolder"}, {"chat_folder_id", fi.id}});
            }
    } else if (t == "updateMessageInteractionInfo") {
        if (i64(o.value("chat_id")) == current_)
            msgs.setReactions(i64(o.value("message_id")), reactionText(o.value("interaction_info").toObject()));
    } else if (t == "updateChatAction") {
        const qint64 chat = i64(o.value("chat_id"));
        const QJsonObject snd = o.value("sender_id").toObject();
        if (snd.value("@type").toString() == "messageSenderUser" && i64(snd.value("user_id")) == myId_) return;
        const QString a = o.value("action").toObject().value("@type").toString();
        QString text;
        if (a == "chatActionTyping") text = "печатает…";
        else if (a == "chatActionRecordingVoiceNote" || a == "chatActionRecordingVideoNote") text = "записывает голосовое…";
        else if (a == "chatActionUploadingPhoto") text = "отправляет фото…";
        else if (a.startsWith("chatActionUploading")) text = "отправляет файл…";
        if (text.isEmpty()) typing_.remove(chat); else typing_[chat] = text;
        emit typingChanged(chat, text);
        if (!text.isEmpty())
            QTimer::singleShot(6000, this, [this, chat, text] {      // Telegram не всегда присылает «перестал» — гасим сами
                if (typing_.value(chat) == text) { typing_.remove(chat); emit typingChanged(chat, QString()); }
            });
    } else if (t == "updateChatActiveStories") {
        const QJsonObject a = o.value("active_stories").toObject();
        const qint64 cid = a.contains("story_poster_chat_id") ? i64(a.value("story_poster_chat_id")) : i64(a.value("chat_id"));
        const QString list = a.value("list").toObject().value("@type").toString();
        QVector<qint64> ids;
        for (const QJsonValue &v : a.value("stories").toArray()) ids.push_back(i64(v.toObject().value("story_id")));
        std::sort(ids.begin(), ids.end());
        for (int i = 0; i < stories.size(); ++i) if (stories[i].chatId == cid) { stories.remove(i); break; }
        if (cid && !ids.isEmpty() && list == "storyListMain") {
            StoryChat sc;
            sc.chatId = cid;
            sc.order = i64(a.value("order"));
            sc.maxRead = i64(a.value("max_read_story_id"));
            sc.ids = ids;
            stories.push_back(sc);
        }
        sortStories();
        emit storiesChanged();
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
        if (r.value("@type").toString() == "error") {
            const QString m = s(r.value("message"));
            emit authError(m.contains("lock file", Qt::CaseInsensitive) || m.contains("already in use", Qt::CaseInsensitive)
                ? QStringLiteral("Gram уже запущен (посмотрите в области уведомлений и в «Диспетчере задач») или ещё не закрылся после прошлого раза. Закройте его и откройте Gram снова.")
                : "Не удалось запустить Telegram: " + m);
        }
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
        myPhone_ = s(r.value("phone_number"));
        const QJsonArray un = r.value("usernames").toObject().value("active_usernames").toArray();
        if (!un.isEmpty()) myUsername_ = s(un.first());
        emit userPhotoChanged(myId_);
    });
    loadChatList(QJsonObject{{"@type", "chatListMain"}});
    loadStories();
    applyOnline();
}

// Истории приходят обновлениями updateChatActiveStories; порциями просим, пока Telegram не ответит 404 («всё загружено»)
void Session::loadStories(int round) {
    request({{"@type", "loadActiveStories"}, {"story_list", QJsonObject{{"@type", "storyListMain"}}}}, [this, round](const QJsonObject &r) {
        if (r.value("@type").toString() == "error") return;
        if (round < 8) loadStories(round + 1);
    });
}

void Session::sortStories() {
    std::stable_sort(stories.begin(), stories.end(), [this](const StoryChat &a, const StoryChat &b) {
        const bool am = a.chatId == myId_, bm = b.chatId == myId_;
        if (am != bm) return am;
        if (a.unread() != b.unread()) return a.unread();
        return a.order > b.order;
    });
}

void Session::openStory(qint64 chatId, qint64 storyId) {
    for (StoryChat &sc : stories)
        if (sc.chatId == chatId && storyId > sc.maxRead) { sc.maxRead = storyId; sortStories(); emit storiesChanged(); break; }
    if (Prefs::i().ghost()) return;                   // «Призрак»: человек не узнает, что вы смотрели его историю
    request({{"@type", "openStory"}, {"story_poster_chat_id", double(chatId)}, {"story_sender_chat_id", double(chatId)}, {"story_id", double(storyId)}});
}

// ---------------------------------------------------------------- чаты и сообщения

// Telegram отдаёт чаты порциями: запрашиваем следующую, пока не придёт ошибка 404 («всё загружено»).
// Раньше брали только первые 100 главного списка — чаты из папок, которых там нет, не появлялись.
void Session::loadChatList(const QJsonObject &list, int round) {
    if (round > 40) return;
    request({{"@type", "loadChats"}, {"chat_list", list}, {"limit", 100}}, [this, list, round](const QJsonObject &r) {
        if (r.value("@type").toString() == "error") return;      // 404 — больше нет
        loadChatList(list, round + 1);
    });
}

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
    // маленькое фото профиля — для аватарки у сообщений (и своей аватарки слева)
    const QJsonObject small = u.value("profile_photo").toObject().value("small").toObject();
    if (!small.isEmpty() && !Prefs::i().light()) {
        int fid = 0;
        QString path;
        wantFile(small, &fid, &path, true);
        if (fid) userPhotoFile_[fid] = id;
        if (!path.isEmpty() && userPhotoPath_.value(id) != path) {
            userPhotoPath_[id] = path;
            msgs.namesChanged();
            emit userPhotoChanged(id);
        }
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

void Session::wantCustomEmoji(const QVector<qint64> &ids) {
    QJsonArray ask;
    for (qint64 id : ids) {
        if (EmojiCache::has(id) || emojiAsked_.contains(id)) continue;
        emojiAsked_.insert(id);
        ask.append(QString::number(id));
    }
    if (ask.isEmpty()) return;
    request({{"@type", "getCustomEmojiStickers"}, {"custom_emoji_ids", ask}}, [this](const QJsonObject &r) {
        for (const QJsonValue &v : r.value("stickers").toArray()) {
            const QJsonObject st = v.toObject();
            qint64 eid = i64(st.value("full_type").toObject().value("custom_emoji_id"));
            if (!eid) eid = i64(st.value("custom_emoji_id"));
            if (!eid) continue;
            // обычная картинка (webp) — сам стикер; анимированные (tgs, webm) — их маленькая картинка-превью
            QJsonObject file;
            if (st.value("format").toObject().value("@type").toString() == "stickerFormatWebp") file = st.value("sticker").toObject();
            else {
                const QJsonObject th = st.value("thumbnail").toObject();
                const QString f = th.value("format").toObject().value("@type").toString();
                if (f == "thumbnailFormatWebp" || f == "thumbnailFormatJpeg" || f == "thumbnailFormatPng") file = th.value("file").toObject();
            }
            if (file.isEmpty()) continue;
            int fid = 0; QString path;
            wantFile(file, &fid, &path, true);
            if (!path.isEmpty()) { EmojiCache::set(eid, path); emit emojiReady(); }
            else if (fid) emojiFile_[fid] = eid;
        }
    });
}

void Session::fileUpdated(const QJsonObject &file) {
    const QJsonObject local = file.value("local").toObject();
    if (!local.value("is_downloading_completed").toBool()) return;
    const int id = file.value("id").toInt();
    const QString path = s(local.value("path"));
    if (path.isEmpty()) return;
    filePaths_[id] = path;
    downloading_.remove(id);
    if (msgPhotoFiles_.contains(id) && !Prefs::i().photoDir().isEmpty()) {          // копия в папку, выбранную в настройках
        QDir dir(Prefs::i().photoDir());
        if (dir.exists()) {
            const QString ext = QFileInfo(path).suffix().isEmpty() ? QStringLiteral("jpg") : QFileInfo(path).suffix();
            const QString dst = dir.filePath(QString("GhostShellGram-%1.%2").arg(id).arg(ext));
            if (!QFile::exists(dst)) QFile::copy(path, dst);
        }
    }
    if (emojiFile_.contains(id)) { EmojiCache::set(emojiFile_.take(id), path); emit emojiReady(); return; }
    if (userPhotoFile_.contains(id)) {
        const qint64 uid = userPhotoFile_.value(id);
        userPhotoPath_[uid] = path;
        msgs.namesChanged();
        emit userPhotoChanged(uid);
    }
    chats.photoReady(id, path);
    msgs.photoReady(id, path);
}

void Session::applyPositions(ChatInfo &c, const QJsonArray &positions) {
    c.folderIds.clear();
    for (const QJsonValue &v : positions) {
        const QJsonObject p = v.toObject();
        const QJsonObject lst = p.value("list").toObject();
        if (lst.value("@type").toString() == "chatListFolder" && i64(p.value("order")) > 0) c.folderIds.insert(lst.value("chat_folder_id").toInt());
    }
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
    if (t == "messageText") {
        const QJsonObject ft = c.value("text").toObject();
        if (into) {
            into->ems.clear();
            QVector<qint64> want;
            for (const QJsonValue &e : ft.value("entities").toArray()) {
                const QJsonObject eo = e.toObject(), ty = eo.value("type").toObject();
                if (ty.value("@type").toString() != "textEntityTypeCustomEmoji") continue;
                CustomEm ce;
                ce.off = eo.value("offset").toInt();
                ce.len = eo.value("length").toInt();
                ce.id = i64(ty.value("custom_emoji_id"));
                if (ce.id) { into->ems.append(ce); want.append(ce.id); }
            }
            if (!want.isEmpty()) wantCustomEmoji(want);
        }
        return s(ft.value("text"));
    }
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
            if (into->photoId) msgPhotoFiles_.insert(into->photoId);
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
    r.reactions = reactionText(m.value("interaction_info").toObject());
    r.replyTo = i64(m.value("reply_to").toObject().value("message_id"));       // новые версии TDLib
    if (!r.replyTo) r.replyTo = i64(m.value("reply_to_message_id"));         // старые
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

QString Session::reactionText(const QJsonObject &info) const {
    const QJsonValue rv = info.value("reactions");
    const QJsonArray arr = rv.isArray() ? rv.toArray() : rv.toObject().value("reactions").toArray();     // в разных версиях TDLib по-разному
    QStringList parts;
    for (const QJsonValue &v : arr) {
        const QJsonObject r = v.toObject();
        const QJsonObject ty = r.value("type").toObject();
        QString e = ty.value("@type").toString() == "reactionTypeEmoji" ? ty.value("emoji").toString() : QStringLiteral("★");
        const int n = r.value("total_count").toInt();
        QString one = n > 1 ? e + " " + QString::number(n) : e;
        parts << (r.value("is_chosen").toBool() ? "[" + one + "]" : one);
    }
    return parts.join("  ");
}

void Session::editMessage(qint64 id, const QString &text) {
    const QString t = text.trimmed();
    if (!current_ || !id || t.isEmpty()) return;
    request({{"@type", "editMessageText"}, {"chat_id", double(current_)}, {"message_id", double(id)},
             {"input_message_content", QJsonObject{{"@type", "inputMessageText"}, {"text", textObj(t)}}}},
            [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Не удалось изменить: " + s(r.value("message"))); });
}

void Session::deleteMessage(qint64 id, bool revoke) {
    if (!current_ || !id) return;
    request({{"@type", "deleteMessages"}, {"chat_id", double(current_)}, {"message_ids", QJsonArray{double(id)}}, {"revoke", revoke}},
            [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Не удалось удалить: " + s(r.value("message"))); });
}

void Session::forwardMessage(qint64 toChat, qint64 id) {
    if (!current_ || !toChat || !id) return;
    request({{"@type", "forwardMessages"}, {"chat_id", double(toChat)}, {"from_chat_id", double(current_)}, {"message_ids", QJsonArray{double(id)}}},
            [this](const QJsonObject &r) {
                if (r.value("@type").toString() == "error") emit infoMessage("Не удалось переслать: " + s(r.value("message")));
                else emit infoMessage("Переслано");
            });
}

void Session::pinMessage(qint64 id, bool pin) {
    if (!current_ || !id) return;
    QJsonObject req{{"@type", pin ? "pinChatMessage" : "unpinChatMessage"}, {"chat_id", double(current_)}, {"message_id", double(id)}};
    if (pin) req["disable_notification"] = true;
    request(req, [this](const QJsonObject &r) {
        if (r.value("@type").toString() == "error") emit infoMessage("Не получилось: " + s(r.value("message")));
        else loadPinned();
    });
}

void Session::react(qint64 id, const QString &emoji, bool remove) {
    if (!current_ || !id) return;
    QJsonObject req{{"@type", remove ? "removeMessageReaction" : "addMessageReaction"}, {"chat_id", double(current_)}, {"message_id", double(id)},
                    {"reaction_type", QJsonObject{{"@type", "reactionTypeEmoji"}, {"emoji", emoji}}}};
    if (!remove) { req["is_big"] = false; req["update_recent_reactions"] = true; }
    request(req, [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Реакция не поставилась: " + s(r.value("message"))); });
}

void Session::sendTyping() {
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    if (!current_ || Prefs::i().ghost() || now - lastTypingSent_ < 4) return;      // в режиме «Призрак» «печатает…» не показываем
    lastTypingSent_ = now;
    request({{"@type", "sendChatAction"}, {"chat_id", double(current_)}, {"action", QJsonObject{{"@type", "chatActionTyping"}}}});
}

void Session::setChatPinned(qint64 chat, bool pin) {
    request({{"@type", "toggleChatIsPinned"}, {"chat_list", QJsonObject{{"@type", "chatListMain"}}}, {"chat_id", double(chat)}, {"is_pinned", pin}},
            [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Не получилось закрепить: " + s(r.value("message"))); });
}

void Session::setChatMuted(qint64 chat, bool mute) {
    QJsonObject ns{{"@type", "chatNotificationSettings"}, {"use_default_mute_for", false}, {"mute_for", mute ? 366 * 86400 : 0},
                   {"use_default_sound", true}, {"use_default_show_preview", true}, {"use_default_mute_stories", true},
                   {"use_default_story_sound", true}, {"use_default_show_story_poster", true},
                   {"use_default_disable_pinned_message_notifications", true}, {"use_default_disable_mention_notifications", true}};
    request({{"@type", "setChatNotificationSettings"}, {"chat_id", double(chat)}, {"notification_settings", ns}});
}

void Session::archiveChat(qint64 chat) {
    request({{"@type", "addChatToList"}, {"chat_id", double(chat)}, {"chat_list", QJsonObject{{"@type", "chatListArchive"}}}});
}

void Session::markChatUnread(qint64 chat, bool unread) {
    request({{"@type", "toggleChatIsMarkedAsUnread"}, {"chat_id", double(chat)}, {"is_marked_as_unread", unread}});
}

void Session::clearHistory(qint64 chat) {
    request({{"@type", "deleteChatHistory"}, {"chat_id", double(chat)}, {"remove_from_chat_list", false}, {"revoke", false}},
            [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Не удалось очистить: " + s(r.value("message"))); });
}

void Session::leaveChat(qint64 chat) {
    const ChatInfo *c = chats.find(chat);
    auto done = [this](const QJsonObject &r) { if (r.value("@type").toString() == "error") emit infoMessage("Не получилось: " + s(r.value("message"))); };
    if (c && (c->kind == "group" || c->kind == "channel")) request({{"@type", "leaveChat"}, {"chat_id", double(chat)}}, done);
    else request({{"@type", "deleteChatHistory"}, {"chat_id", double(chat)}, {"remove_from_chat_list", true}, {"revoke", false}}, done);
    if (chat == current_) closeChat();
}

void Session::openFromChatObject(const QJsonObject &chat) {
    if (chat.value("@type").toString() != "chat") {
        emit infoMessage(chat.value("@type").toString() == "error" ? s(chat.value("message")) : QString("Не нашёл такой чат"));
        return;
    }
    parseChat(chat);          // если updateNewChat ещё не пришёл — чат всё равно известен
    emit openRequested(i64(chat.value("id")));
}

void Session::findChat(const QString &text) {
    QString t = text.trimmed();
    if (t.isEmpty()) return;
    if (t.contains("t.me/+") || t.contains("t.me/joinchat") || t.contains("telegram.me/joinchat")) {
        if (!t.startsWith("http")) t = "https://" + t;
        request({{"@type", "joinChatByInviteLink"}, {"invite_link", t}}, [this](const QJsonObject &r) { openFromChatObject(r); });
        return;
    }
    t.remove(QRegularExpression("^(https?://)?(t|telegram)\\.me/"));
    t.remove(QRegularExpression("^@"));
    t = t.section('/', 0, 0).section('?', 0, 0);
    if (!QRegularExpression("^[A-Za-z][A-Za-z0-9_]{3,31}$").match(t).hasMatch()) { emit infoMessage("Нужно имя вида @name или ссылка t.me/name"); return; }
    request({{"@type", "searchPublicChat"}, {"username", t}}, [this](const QJsonObject &r) { openFromChatObject(r); });
}

void Session::openUser(qint64 userId) {
    request({{"@type", "createPrivateChat"}, {"user_id", double(userId)}, {"force", false}}, [this](const QJsonObject &r) { openFromChatObject(r); });
}

void Session::openSaved() { if (myId_) openUser(myId_); }

void Session::loadContacts(std::function<void(const QVector<QPair<qint64, QString>> &)> cb) {
    request({{"@type", "getContacts"}}, [this, cb](const QJsonObject &r) {
        auto *left = new int(0);
        auto *out = new QVector<QPair<qint64, QString>>;
        const QJsonArray ids = r.value("user_ids").toArray();
        if (ids.isEmpty()) { cb(*out); delete left; delete out; return; }
        *left = ids.size();
        for (const QJsonValue &v : ids) {
            const qint64 uid = i64(v);
            request({{"@type", "getUser"}, {"user_id", double(uid)}}, [this, uid, left, out, cb](const QJsonObject &u) {
                learnUser(u);
                out->push_back({uid, (s(u.value("first_name")) + " " + s(u.value("last_name"))).trimmed()});
                if (--*left == 0) {
                    std::sort(out->begin(), out->end(), [](const QPair<qint64, QString> &a, const QPair<qint64, QString> &b) { return a.second.toLower() < b.second.toLower(); });
                    cb(*out); delete left; delete out;
                }
            });
        }
    });
}

void Session::createGroup(const QString &title, const QVector<qint64> &users) {
    QJsonArray ids;
    for (qint64 u : users) ids.append(double(u));
    request({{"@type", "createNewBasicGroupChat"}, {"user_ids", ids}, {"title", title.trimmed()}},
            [this](const QJsonObject &r) {
                if (r.value("@type").toString() == "error") emit infoMessage("Не удалось создать группу: " + s(r.value("message")));
                else if (r.contains("chat_id")) emit openRequested(i64(r.value("chat_id")));      // createdBasicGroupChat
                else if (r.value("chat").isObject()) openFromChatObject(r.value("chat").toObject());
            });
}

void Session::createChannel(const QString &title) {
    request({{"@type", "createNewSupergroupChat"}, {"title", title.trimmed()}, {"is_channel", true}, {"description", ""}},
            [this](const QJsonObject &r) { openFromChatObject(r); });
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
