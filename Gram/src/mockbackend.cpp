#include <cmath>
#include <QPainter>
#include <QPolygonF>
#include "mockbackend.h"
#include "session.h"
#include <QDateTime>
#include <QImage>
#include <QJsonArray>
#include <QLinearGradient>
#include <QPainter>
#include <QTimer>

MockBackend::MockBackend(QObject *parent) : Backend(parent) {
    QImage img(640, 400, QImage::Format_RGB32);
    QPainter p(&img);
    QLinearGradient g(0, 0, 640, 400);
    g.setColorAt(0, QColor("#8B5CF6"));
    g.setColorAt(1, QColor("#F5C542"));
    p.fillRect(img.rect(), g);
    p.setPen(QColor("#12071F"));
    QFont f;
    f.setPixelSize(54);
    f.setBold(true);
    p.setFont(f);
    p.drawText(img.rect(), Qt::AlignCenter, "Пробное фото");
    p.end();
    photoPath_ = Session::dataDir() + "/mock-photo.png";
    img.save(photoPath_);
    {   // картинка для кастомных эмодзи (два вида: сердце и звезда)
        for (int k = 0; k < 2; ++k) {
            QImage e(96, 96, QImage::Format_ARGB32);
            e.fill(Qt::transparent);
            QPainter pp(&e);
            pp.setRenderHint(QPainter::Antialiasing);
            pp.setPen(Qt::NoPen);
            pp.setBrush(k ? QColor("#F5C542") : QColor("#FF3B6B"));
            if (k) { QPolygonF st; for (int i = 0; i < 10; ++i) { const double a = -M_PI / 2 + i * M_PI / 5, r = i % 2 ? 20 : 44; st << QPointF(48 + std::cos(a) * r, 50 + std::sin(a) * r); } pp.drawPolygon(st); }
            else { pp.drawEllipse(QRectF(10, 14, 40, 40)); pp.drawEllipse(QRectF(46, 14, 40, 40)); QPolygonF tr; tr << QPointF(12, 44) << QPointF(84, 44) << QPointF(48, 86); pp.drawPolygon(tr); }
            e.save(Session::dataDir() + (k ? "/mock-emoji2.png" : "/mock-emoji1.png"));
        }
    }
    {   // картинка для подставных историй (вертикальная, как у настоящих)
        QImage st(540, 960, QImage::Format_ARGB32);
        QPainter sp(&st);
        QLinearGradient g(0, 0, 540, 960);
        g.setColorAt(0, QColor("#3a1a78"));
        g.setColorAt(1, QColor("#F5C542"));
        sp.fillRect(st.rect(), g);
        sp.setPen(Qt::white);
        QFont sf;
        sf.setPixelSize(56);
        sf.setBold(true);
        sp.setFont(sf);
        sp.drawText(st.rect(), Qt::AlignCenter, "Пробная\nистория");
        sp.end();
        st.save(Session::dataDir() + "/mock-story.png");
    }
    QTimer::singleShot(30, this, [this] {
        emit received({{"@type", "updateAuthorizationState"}, {"authorization_state", QJsonObject{{"@type", "authorizationStateWaitTdlibParameters"}}}});
    });
}

void MockBackend::later(int ms, const QJsonObject &o) {
    QTimer::singleShot(ms, this, [this, o] { emit received(o); });
}

void MockBackend::reply(const QJsonObject &req, QJsonObject res) {
    if (req.contains("@extra")) res["@extra"] = req.value("@extra");
    QTimer::singleShot(5, this, [this, res] { emit received(res); });
}

static QJsonObject authState(const QString &t, const QJsonObject &extra = {}) {
    QJsonObject s = extra;
    s["@type"] = t;
    return {{"@type", "updateAuthorizationState"}, {"authorization_state", s}};
}

QJsonObject MockBackend::message(qint64 chatId, qint64 id, bool out, qint64 date, const QString &text, qint64 user) {
    return {{"@type", "message"}, {"id", double(id)}, {"chat_id", double(chatId)},
            {"sender_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", double(out ? 100 : user)}}},
            {"is_outgoing", out}, {"date", double(date)},
            {"content", QJsonObject{{"@type", "messageText"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", text}}}}}};
}

QJsonObject MockBackend::chat(qint64 id, const QString &title, const QString &type, const QString &last, qint64 date, int unread, qint64 order, bool out) {
    QJsonObject ty;
    if (type == "user") ty = {{"@type", "chatTypePrivate"}, {"user_id", double(id)}};
    else if (type == "channel") ty = {{"@type", "chatTypeSupergroup"}, {"supergroup_id", double(id)}, {"is_channel", true}};
    else ty = {{"@type", "chatTypeSupergroup"}, {"supergroup_id", double(id)}, {"is_channel", false}};
    QJsonObject c{{"@type", "chat"}, {"id", double(id)}, {"type", ty}, {"title", title}, {"unread_count", unread},
                  {"notification_settings", QJsonObject{{"mute_for", type == "channel" ? 100000 : 0}}},
                  {"last_message", message(id, nextId_ += 1048576, out, date, last, id)},
                  {"positions", folderPositions(id, order)}};
    if (id == 1) c["video_chat"] = QJsonObject{{"@type", "videoChat"}, {"group_call_id", 555}, {"has_participants", true}};
    return {{"@type", "updateNewChat"}, {"chat", c}};
}

QJsonArray MockBackend::folderPositions(qint64 id, qint64 order) {
    QJsonArray a{QJsonObject{{"@type", "chatPosition"}, {"list", QJsonObject{{"@type", "chatListMain"}}}, {"order", QString::number(order)}, {"is_pinned", false}}};
    const int fid = (id == 1 || id == 6) ? 11 : (id == 2 || id == 5) ? 12 : 0;
    if (fid) a.append(QJsonObject{{"@type", "chatPosition"}, {"list", QJsonObject{{"@type", "chatListFolder"}, {"chat_folder_id", fid}}}, {"order", QString::number(order)}, {"is_pinned", false}});
    return a;
}

QJsonObject MockBackend::history(qint64 chatId) {
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    QJsonArray arr;
    struct Row { int minsAgo; bool out; const char *text; };
    const Row rows[] = {
        {60 * 30, false, "Привет! Ты видел новую версию лаунчера?"},
        {60 * 29, true, "Да, уже поставил. Очередь обновлений удобная."},
        {60 * 28, false, "А кольцо с процентами при запуске нравится?"},
        {60 * 28 - 2, true, "Очень. Только хочется ещё тёмную тему для чата 🙂"},
        {60 * 5, false, "Смотри, какая картинка получилась:"},
        {60 * 4, false, "Длинное сообщение, чтобы проверить перенос строк: Ghost Shell Gram — лёгкий клиент Telegram без историй, Premium и стикерных магазинов. Только переписка."},
        {60 * 2, true, "Отлично, жду первую настоящую проверку."},
        {20, false, "Принято."},
    };
    const int n = int(sizeof(rows) / sizeof(rows[0]));
    for (int i = n - 1; i >= 0; --i) {
        QJsonObject m = message(chatId, 5000LL * 1048576 + i * 1048576, rows[i].out, now - rows[i].minsAgo * 1, QString::fromUtf8(rows[i].text), chatId);
        if (i == 4) {   // фото
            m["content"] = QJsonObject{{"@type", "messagePhoto"}, {"caption", QJsonObject{{"text", "Пробное фото"}}},
                {"photo", QJsonObject{{"sizes", QJsonArray{QJsonObject{{"type", "m"}, {"width", 640}, {"height", 400},
                    {"photo", QJsonObject{{"id", 77}, {"size", 1}, {"local", QJsonObject{{"path", ""}, {"is_downloading_completed", false}}}}}}}}}}};
        }
        static const int parentOf[] = {-1, 0, 1, -1, -1, -1, 5, -1};    // кто на кого отвечает (ветка из макета владельца)
        if (parentOf[i] >= 0)
            m["reply_to"] = QJsonObject{{"@type", "messageReplyToMessage"}, {"chat_id", double(chatId)}, {"message_id", double(5000LL * 1048576 + parentOf[i] * 1048576)}};
        arr.append(m);
    }
    if (chatId == 1 || chatId == 2) {   // сообщение с кастомными эмодзи
        QJsonObject m = message(chatId, 5000LL * 1048576 + 90 * 1048576, false, now - 5 * 60, "", chatId);
        const QString tx = QString::fromUtf8("Смотри ⭐ какие эмодзи ❤ бывают у Premium ⭐ и обычные 😀");
        QJsonArray en;
        auto add = [&](const QString &needle, int nth, qint64 id) {
            int pos = -1; for (int i = 0; i <= nth; ++i) pos = tx.indexOf(needle, pos + 1);
            en.append(QJsonObject{{"@type", "textEntity"}, {"offset", pos}, {"length", needle.size()}, {"type", QJsonObject{{"@type", "textEntityTypeCustomEmoji"}, {"custom_emoji_id", QString::number(id)}}}});
        };
        add(QString::fromUtf8("⭐"), 0, 5001); add(QString::fromUtf8("❤"), 0, 5002); add(QString::fromUtf8("⭐"), 1, 5001);
        m["content"] = QJsonObject{{"@type", "messageText"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", tx}, {"entities", en}}}};
        arr.append(m);
    }
    // вчерашнее сообщение для разделителя дней
    arr.append(message(chatId, 4000LL * 1048576, false, now - 86400 - 3600, "Вчерашнее сообщение", chatId));
    return {{"@type", "messages"}, {"total_count", arr.size()}, {"messages", arr}};
}

void MockBackend::send(const QJsonObject &req) {
    log_.push_back(req);
    const QString t = req.value("@type").toString();
    const qint64 now = QDateTime::currentSecsSinceEpoch();
    if (t == "setTdlibParameters") {
        reply(req, {{"@type", "ok"}});
        later(120, authState("authorizationStateWaitPhoneNumber"));
    } else if (t == "setAuthenticationPhoneNumber") {
        reply(req, {{"@type", "ok"}});
        later(250, authState("authorizationStateWaitCode", {{"code_info", QJsonObject{{"phone_number", req.value("phone_number")}, {"type", QJsonObject{{"@type", "authenticationCodeTypeTelegramMessage"}}}}}}));
    } else if (t == "checkAuthenticationCode") {
        const QString c = req.value("code").toString();
        if (c == "12345") {
            reply(req, {{"@type", "ok"}});
            later(150, authState("authorizationStateReady"));
        } else if (c == "11111") {
            reply(req, {{"@type", "ok"}});
            later(150, authState("authorizationStateWaitPassword", {{"password_hint", "кличка первой собаки"}}));
        } else {
            reply(req, {{"@type", "error"}, {"code", 400}, {"message", "PHONE_CODE_INVALID"}});
        }
    } else if (t == "checkAuthenticationPassword") {
        if (req.value("password").toString() == "pass") {
            reply(req, {{"@type", "ok"}});
            later(150, authState("authorizationStateReady"));
        } else {
            reply(req, {{"@type", "error"}, {"code", 400}, {"message", "PASSWORD_HASH_INVALID"}});
        }
    } else if (t == "getMe") {
        reply(req, {{"@type", "user"}, {"id", 100}, {"first_name", "Алекс"}, {"last_name", ""}, {"phone_number", "79990001122"},
                    {"usernames", QJsonObject{{"editable_username", "alex_demo"}}}});
    } else if (t == "getUserFullInfo") {
        const qint64 uid = qint64(req.value("user_id").toDouble());
        QJsonObject f{{"@type", "userFullInfo"}, {"bio", QJsonObject{{"text", uid == 100 ? "Тестирую Ghost Shell Gram" : "Люблю чай и тишину"}}},
                      {"birthdate", QJsonObject{{"@type", "birthdate"}, {"day", 1}, {"month", 1}, {"year", 1990}}}, {"common_chat_count", uid == 100 ? 0 : 3}};
        if (uid != 100) {
            f["business_info"] = QJsonObject{{"@type", "businessInfo"},
                {"location", QJsonObject{{"@type", "businessLocation"}, {"address", "Musterstraße 1, 10115 Berlin, Германия"}}},
                {"opening_hours", QJsonObject{{"@type", "businessOpeningHours"}, {"opening_hours", QJsonArray{
                    QJsonObject{{"start_minute", 540}, {"end_minute", 1080}}, QJsonObject{{"start_minute", 1980}, {"end_minute", 2520}},
                    QJsonObject{{"start_minute", 3420}, {"end_minute", 3960}}, QJsonObject{{"start_minute", 4860}, {"end_minute", 5400}},
                    QJsonObject{{"start_minute", 6300}, {"end_minute", 6840}}}}}}};
        } else {
            f["personal_chat_id"] = double(3);
        }
        reply(req, f);
    } else if (t == "getChat") {
        const qint64 cid = qint64(req.value("chat_id").toDouble());
        const bool grp = cid == 1 || cid == 3 || cid == 4 || cid == 6;
        reply(req, {{"@type", "chat"}, {"id", double(cid)}, {"title", cid == 3 ? "Chat Accounts · новости" : cid == 1 ? "Ghost Shell · админы" : "Собеседник"},
                    {"type", grp ? QJsonObject{{"@type", "chatTypeSupergroup"}, {"supergroup_id", double(cid)}, {"is_channel", cid == 3}}
                                 : QJsonObject{{"@type", "chatTypePrivate"}, {"user_id", double(cid)}}},
                    {"notification_settings", QJsonObject{{"mute_for", cid == 3 ? 100000 : 0}}},
                    {"last_message", message(cid, 1, false, QDateTime::currentSecsSinceEpoch() - 3600, "Вышла версия 2.8.0", cid)}});
    } else if (t == "getSupergroup") {
        reply(req, {{"@type", "supergroup"}, {"is_channel", qint64(req.value("supergroup_id").toDouble()) == 3},
                    {"usernames", QJsonObject{{"active_usernames", QJsonArray{"ghostshell_admins"}}}}});
    } else if (t == "getSupergroupFullInfo") {
        reply(req, {{"@type", "supergroupFullInfo"}, {"description", "Обсуждаем бота, видеочат и записи. Без рекламы."}, {"member_count", 128},
                    {"administrator_count", 5}, {"banned_count", 9}, {"slow_mode_delay", 10},
                    {"invite_link", QJsonObject{{"invite_link", "https://t.me/+AbCdEfGh123"}}}});
    } else if (t == "getSupergroupMembers") {
        const bool adm = req.value("filter").toObject().value("@type").toString().contains("Administrators");
        QJsonArray a;
        a.append(QJsonObject{{"member_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 100.0}}}, {"status", QJsonObject{{"@type", "chatMemberStatusCreator"}, {"custom_title", "владелец"}}}});
        a.append(QJsonObject{{"member_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 2.0}}}, {"status", QJsonObject{{"@type", "chatMemberStatusAdministrator"}}}});
        if (!adm) { a.append(QJsonObject{{"member_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 5.0}}}, {"status", QJsonObject{{"@type", "chatMemberStatusMember"}}}});
                    a.append(QJsonObject{{"member_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 6.0}}}, {"status", QJsonObject{{"@type", "chatMemberStatusMember"}}}}); }
        reply(req, {{"@type", "chatMembers"}, {"total_count", a.size()}, {"members", a}});
    } else if (t == "getChatMessageCount") {
        const QString k = req.value("filter").toObject().value("@type").toString();
        reply(req, {{"@type", "count"}, {"count", k.endsWith("Photo") ? 24 : k.endsWith("Video") ? 3 : k.endsWith("Document") ? 11 : k.endsWith("Url") ? 7 : k.endsWith("VoiceNote") ? 5 : 0}});
    } else if (t == "getScopeNotificationSettings") {
        reply(req, {{"@type", "scopeNotificationSettings"}, {"mute_for", req.value("scope").toObject().value("@type").toString().contains("Channel") ? 366 * 86400 : 0}, {"show_preview", true}});
    } else if (t == "getUserPrivacySettingRules") {
        const QString k = req.value("setting").toObject().value("@type").toString();
        QJsonArray r;
        if (k.endsWith("ShowStatus")) r = {QJsonObject{{"@type", "userPrivacySettingRuleAllowContacts"}}, QJsonObject{{"@type", "userPrivacySettingRuleRestrictAll"}}};
        else if (k.endsWith("ShowPhoneNumber")) r = {QJsonObject{{"@type", "userPrivacySettingRuleRestrictAll"}}};
        else if (k.endsWith("AllowCalls")) r = {QJsonObject{{"@type", "userPrivacySettingRuleAllowContacts"}}, QJsonObject{{"@type", "userPrivacySettingRuleRestrictUsers"}}, QJsonObject{{"@type", "userPrivacySettingRuleRestrictAll"}}};
        else r = {QJsonObject{{"@type", "userPrivacySettingRuleAllowAll"}}};
        reply(req, {{"@type", "userPrivacySettingRules"}, {"rules", r}});
    } else if (t == "getAccountTtl") {
        reply(req, {{"@type", "accountTtl"}, {"days", 730}});
    } else if (t == "getPasswordState") {
        reply(req, {{"@type", "passwordState"}, {"has_password", true}});
    } else if (t == "getBlockedMessageSenders") {
        reply(req, {{"@type", "messageSenders"}, {"total_count", 3}, {"senders", QJsonArray()}});
    } else if (t == "getStorageStatisticsFast") {
        reply(req, {{"@type", "storageStatisticsFast"}, {"files_size", "48234496"}, {"file_count", 312}, {"database_size", "9437184"}});
    } else if (t == "getActiveSessions") {
        const qint64 now2 = QDateTime::currentSecsSinceEpoch();
        reply(req, {{"@type", "sessions"}, {"sessions", QJsonArray{
            QJsonObject{{"id", "1"}, {"is_current", true}, {"application_name", "Ghost Shell Gram"}, {"device_model", "ПК"}, {"platform", "Windows"}, {"last_active_date", double(now2)}, {"country", "Германия"}, {"ip", "203.0.113.7"}},
            QJsonObject{{"id", "2"}, {"is_current", false}, {"application_name", "Telegram Android"}, {"device_model", "Pixel 8"}, {"platform", "Android"}, {"last_active_date", double(now2 - 7200)}, {"country", "Германия"}, {"ip", "198.51.100.4"}},
            QJsonObject{{"id", "3"}, {"is_current", false}, {"application_name", "Telegram Desktop"}, {"device_model", "Старый ноутбук"}, {"platform", "Linux"}, {"last_active_date", double(now2 - 86400 * 9)}, {"country", "Россия"}, {"ip", "192.0.2.55"}}}}});
    } else if (t == "getCustomEmojiStickers") {
        QJsonArray st;
        for (const QJsonValue &v : req.value("custom_emoji_ids").toArray()) {
            const qint64 id = v.toString().toLongLong();
            st.append(QJsonObject{{"@type", "sticker"}, {"full_type", QJsonObject{{"@type", "stickerFullTypeCustomEmoji"}, {"custom_emoji_id", v.toString()}}},
                {"format", QJsonObject{{"@type", "stickerFormatWebp"}}},
                {"sticker", QJsonObject{{"id", int(9000 + id % 10)}, {"size", 1}, {"local", QJsonObject{{"path", ""}, {"is_downloading_completed", false}}}}}});
        }
        reply(req, {{"@type", "stickers"}, {"stickers", st}});
    } else if (t == "getReceivedGifts") {
        auto stk = [](int fid) { return QJsonObject{{"@type", "sticker"}, {"format", QJsonObject{{"@type", "stickerFormatWebp"}}}, {"sticker", QJsonObject{{"@type", "file"}, {"id", fid}}}}; };
        auto nft = [&](const char *title, int num, int fid, int center, int edge, const char *rid) {
            QJsonObject up{{"@type", "upgradedGift"}, {"title", title}, {"number", num}, {"model", QJsonObject{{"name", "Dream Orb"}, {"rarity_per_mille", 25}, {"sticker", stk(fid)}}},
                           {"symbol", QJsonObject{{"name", "Sunflower"}, {"rarity_per_mille", 7}}},
                           {"total_upgraded_count", 130151}, {"max_upgraded_count", 226713}, {"owner_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 100}}},
                           {"backdrop", QJsonObject{{"name", "Sapphire"}, {"rarity_per_mille", 12}, {"colors", QJsonObject{{"center_color", center}, {"edge_color", edge}}}}}};
            return QJsonObject{{"@type", "receivedGift"}, {"received_gift_id", rid}, {"is_saved", true}, {"date", 1764400000}, {"sender_id", QJsonObject{{"@type", "messageSenderUser"}, {"user_id", 2}}},
                               {"gift", QJsonObject{{"@type", "sentGiftUpgraded"}, {"gift", up}}}};
        };
        const QJsonObject nft1 = nft("Plush Pepe", 1204, 9001, 0x6AA4D8, 0x2F5F95, "g1");
        const QJsonObject nft2 = nft("Heart Locket", 88, 9002, 0xB06AD8, 0x5C2F95, "g2");
        const QJsonObject reg{{"@type", "receivedGift"}, {"received_gift_id", "g3"}, {"is_saved", true}, {"gift", QJsonObject{{"@type", "sentGiftRegular"}, {"gift", QJsonObject{{"@type", "gift"}, {"id", "1"}, {"star_count", 50}, {"sticker", stk(9003)}}}}}};
        // два листа по 8 подарков: проверка «Показать все» (подгрузка по next_offset)
        const bool second = req.value("offset").toString() == "p2";
        QJsonArray page;
        for (int i = 0; i < 8; ++i) page.append(i % 3 == 0 ? nft1 : i % 3 == 1 ? nft2 : reg);
        if (!second && req.value("limit").toInt() <= 12) { page = QJsonArray{nft1, nft2, reg, nft2, reg, nft1, reg, nft1}; }
        reply(req, {{"@type", "receivedGifts"}, {"total_count", 16}, {"gifts", page}, {"next_offset", second ? "" : "p2"}});
    } else if (t == "getUser") {
        if (qint64(req.value("user_id").toDouble()) == 100) {
            reply(req, {{"@type", "user"}, {"id", 100}, {"first_name", "Алекс"}, {"last_name", "Демо"}, {"phone_number", "490000000000"},
                        {"usernames", QJsonObject{{"active_usernames", QJsonArray{"alex_demo"}}, {"editable_username", "alex_demo"}}}, {"profile_accent_color_id", 7},
                        {"status", QJsonObject{{"@type", "userStatusOnline"}}}});
        } else
        reply(req, {{"@type", "user"}, {"id", req.value("user_id")}, {"first_name", "Собеседник"}, {"last_name", ""},
                    {"status", QJsonObject{{"@type", qint64(req.value("user_id").toDouble()) == 2 ? "userStatusOnline" : "userStatusOffline"}}}});
    } else if (t == "loadChats") {
        reply(req, {{"@type", "ok"}});
        struct C { qint64 id; const char *title; const char *type; const char *last; int mins; int unread; };
        const C cs[] = {
            {1, "Ghost Shell · админы", "group", "Запись за 07:00 пришла одним файлом", 3, 4},
            {2, "Мама", "user", "Не забудь позвонить вечером", 25, 1},
            {3, "Chat Accounts · новости", "channel", "Вышла версия 2.8.0", 90, 12},
            {4, "Тролль-Баттл", "group", "Кто сегодня играет?", 600, 0},
            {5, "Саша Д.", "user", "ок, договорились", 1500, 0},
            {6, "Работа", "group", "Релиз перенесли на пятницу", 3000, 0},
            {7, "Сохранённое", "user", "ссылка на инструкцию", 9000, 0},
        };
        later(5, {{"@type", "updateChatFolders"}, {"chat_folders", QJsonArray{
            QJsonObject{{"@type", "chatFolderInfo"}, {"id", 11}, {"name", QJsonObject{{"@type", "chatFolderName"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", "Работа"}}}}}},
            QJsonObject{{"@type", "chatFolderInfo"}, {"id", 12}, {"name", QJsonObject{{"@type", "chatFolderName"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", "Личное"}}}}}}}}});
        int k = 0;
        for (const C &c : cs) {
            const qint64 order = 9000000000000LL - c.mins * 1000 + (7 - k);
            later(10 + 8 * k, chat(c.id, QString::fromUtf8(c.title), c.type, QString::fromUtf8(c.last), now - c.mins * 60, c.unread, order, c.id == 5));
            ++k;
        }
    } else if (t == "getChatHistory") {
        if (req.value("from_message_id").toDouble() > 0) reply(req, {{"@type", "messages"}, {"total_count", 0}, {"messages", QJsonArray()}});
        else reply(req, history(qint64(req.value("chat_id").toDouble())));
    } else if (t == "getStorageStatistics") {
        auto ft = [](const char *type, qint64 size) { return QJsonObject{{"file_type", QJsonObject{{"@type", type}}}, {"size", double(size)}, {"count", 12}}; };
        reply(req, {{"@type", "storageStatistics"}, {"size", 900000000.0}, {"count", 80}, {"by_chat", QJsonArray{QJsonObject{{"chat_id", 0}, {"by_file_type", QJsonArray{
            ft("fileTypePhoto", 312000000), ft("fileTypeVideo", 540000000), ft("fileTypeDocument", 28000000), ft("fileTypeVoiceNote", 9000000)}}}}}});
    } else if (t == "getNetworkStatistics") {
        auto en = [](const char *net, qint64 rx, qint64 tx) { return QJsonObject{{"@type", "networkStatisticsEntryFile"}, {"network_type", QJsonObject{{"@type", net}}}, {"received_bytes", double(rx)}, {"sent_bytes", double(tx)}}; };
        reply(req, {{"@type", "networkStatistics"}, {"since_date", QDateTime::currentSecsSinceEpoch() - 86400 * 30}, {"entries", QJsonArray{en("networkTypeWiFi", 1800000000, 90000000), en("networkTypeMobile", 210000000, 12000000)}}});
    } else if (t == "getAutoDownloadSettingsPresets") {
        QJsonObject one{{"@type", "autoDownloadSettings"}, {"is_auto_download_enabled", true}, {"max_photo_file_size", 1048576}};
        reply(req, {{"@type", "autoDownloadSettingsPresets"}, {"low", one}, {"medium", one}, {"high", one}});
    } else if (t == "getProfileAccentColors") {
        reply(req, {{"@type", "profileAccentColors"}, {"colors", QJsonArray{QJsonObject{{"@type", "profileAccentColor"}, {"id", 7},
            {"dark_theme_colors", QJsonObject{{"background_colors", QJsonArray{0xB45FE0, 0x7A66E8}}}}}}}});
    } else if (t == "downloadFile") {
        const int fid = req.value("file_id").toInt();
        if (fid >= 9100 && fid < 9300) {
            reply(req, {{"@type", "file"}, {"id", fid}, {"local", QJsonObject{{"path", Session::dataDir() + "/mock-story.png"}, {"is_downloading_completed", true}}}});
            return;
        }
        if (req.value("synchronous").toBool()) {
            reply(req, {{"@type", "file"}, {"id", fid}, {"local", QJsonObject{{"path", Session::dataDir() + (fid % 2 ? "/mock-emoji2.png" : "/mock-emoji1.png")}, {"is_downloading_completed", true}}}});
            return;
        }
        reply(req, {{"@type", "file"}, {"id", fid}});
        later(150, {{"@type", "updateFile"}, {"file", QJsonObject{{"@type", "file"}, {"id", fid},
            {"local", QJsonObject{{"path", fid >= 9000 ? Session::dataDir() + (fid % 2 ? "/mock-emoji2.png" : "/mock-emoji1.png") : photoPath_}, {"is_downloading_completed", true}}}}}});
    } else if (t == "loadActiveStories") {
        if (storiesSent_) { reply(req, {{"@type", "error"}, {"code", 404}, {"message", "Not Found"}}); return; }
        storiesSent_ = true;
        reply(req, {{"@type", "ok"}});
        auto active = [&](qint64 cid, std::initializer_list<int> ids, qint64 maxRead, qint64 order) {
            QJsonArray st;
            for (int i : ids) st.push_back(QJsonObject{{"@type", "storyInfo"}, {"story_id", i}, {"date", double(now - 600)}});
            later(40, {{"@type", "updateChatActiveStories"}, {"active_stories", QJsonObject{{"@type", "chatActiveStories"}, {"chat_id", double(cid)},
                {"list", QJsonObject{{"@type", "storyListMain"}}}, {"order", double(order)}, {"max_read_story_id", double(maxRead)}, {"stories", st}}}});
        };
        active(2, {11, 12}, 0, 500);          // Мама: две непросмотренные
        active(3, {21}, 21, 400);             // канал: всё просмотрено
        active(5, {31, 32, 33}, 31, 300);     // Саша: есть новые
        active(4, {41}, 0, 200);
        active(6, {51}, 51, 100);
    } else if (t == "getStory") {
        const int sid = req.value("story_id").toInt();
        if (sid == 12) {                      // одна из историй — видео (проверка обложки и кнопки)
            reply(req, {{"@type", "story"}, {"id", sid}, {"content", QJsonObject{{"@type", "storyContentVideo"}, {"video", QJsonObject{{"@type", "storyVideo"}, {"duration", 7.0},
                {"thumbnail", QJsonObject{{"@type", "thumbnail"}, {"file", QJsonObject{{"@type", "file"}, {"id", 9100}}}}}, {"video", QJsonObject{{"@type", "file"}, {"id", 9101}}}}}}},
                {"caption", QJsonObject{{"@type", "formattedText"}, {"text", "Короткое видео с подписью"}}}});
        } else if (sid == 999) {
            reply(req, {{"@type", "error"}, {"code", 404}, {"message", "Story not found"}});
        } else {
            reply(req, {{"@type", "story"}, {"id", sid}, {"content", QJsonObject{{"@type", "storyContentPhoto"}, {"photo", QJsonObject{{"@type", "photo"},
                {"sizes", QJsonArray{QJsonObject{{"@type", "photoSize"}, {"type", "x"}, {"photo", QJsonObject{{"@type", "file"}, {"id", 9200 + sid}}}, {"width", 540}, {"height", 960}}}}}}}},
                {"caption", QJsonObject{{"@type", "formattedText"}, {"text", sid == 11 ? "Доброе утро! Это подпись к истории" : ""}}}});
        }
    } else if (t == "openStory") {
        reply(req, {{"@type", "ok"}});
    } else if (t == "getGroupCall") {
        reply(req, {{"@type", "groupCall"}, {"id", req.value("group_call_id")}, {"is_active", true}, {"participant_count", 3}, {"record_duration", 4980}});
    } else if (t == "getChatPinnedMessage") {
        const qint64 cid = qint64(req.value("chat_id").toDouble());
        if (cid == 1) reply(req, message(cid, 3000LL * 1048576, false, now - 86400 * 3, "Правила чата: без рекламы, без ссылок, уважаем друг друга", 7));
        else reply(req, {{"@type", "error"}, {"code", 404}, {"message", "Message not found"}});
    } else if (t == "searchChatMessages") {
        const qint64 cid = qint64(req.value("chat_id").toDouble());
        QJsonArray arr;
        const QString fk = req.value("filter").toObject().value("@type").toString();
        auto withContent = [&](const QJsonObject &content, qint64 ago) {
            QJsonObject m = message(cid, 7000LL * 1048576 + ago, false, now - ago, "", 7);
            m["content"] = content;
            return m;
        };
        if (fk.endsWith("Url")) {
            arr.append(withContent({{"@type", "messageText"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", "Инструкция: https://botsystemtioxsit.github.io/battle-admin-bot/public/ghost-shell/"},
                {"entities", QJsonArray{QJsonObject{{"offset", 11}, {"length", 66}, {"type", QJsonObject{{"@type", "textEntityTypeUrl"}}}}}}}},
                {"link_preview", QJsonObject{{"title", "Ghost Shell — экосистема"}}}}, 86400 * 2));
            arr.append(withContent({{"@type", "messageText"}, {"text", QJsonObject{{"@type", "formattedText"}, {"text", "t.me/troll_battle_Terminal_bot"}}}}, 86400 * 6));
        } else if (fk.endsWith("Document")) {
            arr.append(withContent({{"@type", "messageDocument"}, {"document", QJsonObject{{"file_name", "GhostShellLauncher.exe"}, {"document", QJsonObject{{"size", 48234496}}}}}}, 86400));
            arr.append(withContent({{"@type", "messageDocument"}, {"document", QJsonObject{{"file_name", "scripts.gsbundle"}, {"document", QJsonObject{{"size", 4096}}}}}}, 86400 * 4));
        } else if (fk.endsWith("Photo")) {
            arr.append(withContent({{"@type", "messagePhoto"}, {"caption", QJsonObject{{"text", "Панель управления"}}}}, 3600 * 5));
        } else if (fk.endsWith("Video")) {
            arr.append(withContent({{"@type", "messageVideo"}, {"video", QJsonObject{{"duration", 112}}}}, 86400 * 3));
        } else if (fk.endsWith("VoiceNote")) {
            arr.append(withContent({{"@type", "messageVoiceNote"}, {"voice_note", QJsonObject{{"duration", 14}}}}, 7200));
        } else if (cid == 1) {
            arr.append(message(cid, 3000LL * 1048576, false, now - 86400 * 3, "Правила чата: без рекламы, без ссылок, уважаем друг друга", 7));
            arr.append(message(cid, 2900LL * 1048576, false, now - 86400 * 9, "Запись видеочата идёт отрезками по 3 часа", 7));
        }
        reply(req, {{"@type", "foundChatMessages"}, {"total_count", arr.size()}, {"messages", arr}});
    } else if (t == "sendMessage") {
        if (req.value("options").toObject().contains("scheduling_state")) {      // запланированное: в переписке появится само, в своё время
            QJsonObject m = message(qint64(req.value("chat_id").toDouble()), nextId_ += 1048576, true, now, "отложено");
            m["scheduling_state"] = req.value("options").toObject().value("scheduling_state");
            reply(req, m);
            return;
        }
        const qint64 cid = qint64(req.value("chat_id").toDouble());
        const QString text = req.value("input_message_content").toObject().value("text").toObject().value("text").toString();
        const qint64 tmpId = nextId_ += 1048576;
        QJsonObject m = message(cid, tmpId, true, now, text.isEmpty() ? QString("Файл") : text);
        m["sending_state"] = QJsonObject{{"@type", "messageSendingStatePending"}};
        reply(req, m);
        later(20, {{"@type", "updateNewMessage"}, {"message", m}});
        QJsonObject ok = message(cid, tmpId + 5 * 1048576, true, now, text.isEmpty() ? QString("Файл") : text);
        later(500, {{"@type", "updateMessageSendSucceeded"}, {"message", ok}, {"old_message_id", double(tmpId)}});
        QJsonObject in = message(cid, tmpId + 9 * 1048576, false, now + 1, "Принято 👍", cid);
        later(1400, {{"@type", "updateNewMessage"}, {"message", in}});
    } else if (t == "logOut") {
        reply(req, {{"@type", "ok"}});
        later(100, authState("authorizationStateLoggingOut"));
        later(200, authState("authorizationStateWaitPhoneNumber"));
    } else {
        reply(req, {{"@type", "ok"}});
    }
}
