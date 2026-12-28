#include "mockbackend.h"
#include "prefs.h"
#include "slider.h"
#include "notifyhub.h"
#include "profilepanel.h"
#include "session.h"
#include "theme.h"
#include "kinetic.h"
#include "phonelist.h"
#ifdef GSG_QUICK_LIST
#include "quicklist.h"
#include <QQuickWidget>
#include <QQuickItem>
#endif
#include "sheet.h"
#include <QMenu>
#include <QMouseEvent>
#include <QWidget>
#include <QApplication>
#include <QCoreApplication>
#include <QDateTime>
#include <QEventLoop>
#include <QElapsedTimer>
#include <QJsonArray>
#include <QPainter>
#include <QTimer>

// Проверка «умной» части без окна и без сети: подставной Telegram записывает, что у него просили.
// Запуск: GhostShellGram --selftest-logic (в сборке на GitHub идёт на каждый пуш).
namespace {
int failed = 0, passed = 0;
void check(bool ok, const char *what) {
    if (ok) ++passed; else { ++failed; fprintf(stderr, "ПРОВАЛ: %s\n", what); }
    printf("%s  %s\n", ok ? "ok " : "!! ", what);
}
void wait(int ms) {
    QEventLoop l;
    QTimer::singleShot(ms, &l, &QEventLoop::quit);
    l.exec();
}
int count(MockBackend &be, const char *type, qint64 chat = 0) {
    int n = 0;
    for (const QJsonObject &r : be.requests())
        if (r.value("@type").toString() == type && (!chat || qint64(r.value("chat_id").toDouble()) == chat)) ++n;
    return n;
}
QJsonObject last(MockBackend &be, const char *type) {
    for (int i = be.requests().size() - 1; i >= 0; --i)
        if (be.requests()[i].value("@type").toString() == type) return be.requests()[i];
    return {};
}
}

int runLogicSelfTest() {
    MockBackend be;
    Session s(&be);
    Prefs &P = Prefs::i();
    QObject::connect(&s, &Session::authChanged, &s, [&](int a, const QString &) {
        if (a == Session::WaitPhone) s.setPhone("+70000000000");
        if (a == Session::WaitCode) s.submitCode("12345");
    });
    wait(1800);
    check(s.auth() == Session::Ready, "вход по коду и список чатов загружены");
    check(s.chats.rowOf(1) >= 0 && s.chats.rowOf(2) >= 0, "чаты появились в списке");

    // --- уведомления через лаунчер: лаунчера нет — своё показываем сами (send вернул false), в общую папку ничего не кладём
    check(!NotifyHub::launcherRunning() && !NotifyHub::send("gram", "t", "t", "gram"), "уведомления: нет лаунчера — Gram показывает своё");

    // --- экономия трафика: фото по нажатию (до того, как фото где-то уже скачано)
    P.setSaveTraffic(true);
    s.openChat(5);
    wait(700);
    bool manual = false;
    for (int i = 0; i < s.msgs.count(); ++i) if (const MsgInfo *m = s.msgs.byRow(i)) if (m->photoId && m->photoManual) manual = true;
    check(manual, "экономия трафика: фото ждёт нажатия");
    check(count(be, "downloadFile") == 0, "экономия трафика: само ничего не скачивает");
    s.downloadPhoto(77);
    wait(400);
    check(count(be, "downloadFile") == 1, "экономия трафика: по нажатию фото скачивается");
    P.setSaveTraffic(false);

    // --- обычный режим: само прочитывает, «в сети»
    s.setActive(true);
    wait(100);
    s.openChat(2);
    wait(500);
    check(count(be, "viewMessages", 2) >= 1, "обычный режим: открыли чат — сообщения отмечены прочитанными");
    check(last(be, "setOption").value("value").toObject().value("value").toBool(), "обычный режим: «в сети» включено");

    // --- «Призрак»
    P.setGhost(true);
    wait(100);
    check(!last(be, "setOption").value("value").toObject().value("value").toBool(), "«Призрак»: «в сети» выключено");
    const int before = count(be, "viewMessages");
    s.openChat(3);
    wait(500);
    check(count(be, "viewMessages") == before, "«Призрак»: сообщения не отмечаются прочитанными");
    s.markReadNow();
    wait(50);
    check(count(be, "viewMessages", 3) == 1, "«Призрак»: кнопка «Прочитано» отмечает по просьбе");
    P.setGhost(false);

    // --- «прочитаю сам»
    P.setDeferRead(true);
    const int b2 = count(be, "viewMessages");
    s.openChat(4);
    wait(500);
    check(count(be, "viewMessages") == b2, "«прочитаю сам»: само не отмечает");
    check(P.ghost() == false, "«прочитаю сам» не включает «Призрак»");
    P.setDeferRead(false);

    // --- отправить позже, ответ командой
    s.openChat(1);
    wait(600);
    const qint64 when = QDateTime::currentSecsSinceEpoch() + 7200;
    s.sendTextAt("Позже", when);
    wait(100);
    QJsonObject sm = last(be, "sendMessage");
    check(sm.value("options").toObject().value("scheduling_state").toObject().value("send_date").toDouble() == double(when), "отправить позже: время ушло в TDLib");
    s.sendReplyText(777, "/mute 10");
    wait(100);
    sm = last(be, "sendMessage");
    check(sm.value("reply_to").toObject().value("message_id").toDouble() == 777 && sm.value("reply_to_message_id").toDouble() == 777, "админ-инструменты: команда уходит ответом на сообщение");
    check(sm.value("input_message_content").toObject().value("text").toObject().value("text").toString() == "/mute 10", "админ-инструменты: текст команды");

    // --- закреплённые и видеочат
    QString bar;
    QObject::connect(&s, &Session::pinnedBar, &s, [&](qint64, const QString &t) { bar = t; });
    s.loadPinned();
    wait(100);
    check(bar.contains("Правила чата"), "закреплённое сообщение показывается над перепиской");
    int pinned = 0;
    QObject::connect(&s, &Session::pinnedList, &s, [&](const QVector<MsgInfo> &v) { pinned = v.size(); });
    s.loadPinnedAll();
    wait(100);
    check(pinned == 2, "список закреплённых загружается");
    wait(300);
    check(s.call().active && s.call().recording && s.call().people == 3, "видеочат: идёт, запись идёт, 3 участника");

    // --- личные данные: черновики, заметки, скрытые чаты
    P.setDraft(5, "недописанное");
    P.setNote(5, "позвонить в пятницу");
    check(P.draft(5) == "недописанное" && P.note(5) == "позвонить в пятницу" && P.hasNote(5), "черновики и заметки сохраняются");
    P.setDraft(5, QString());
    check(P.draft(5).isEmpty(), "черновик стирается");
    P.setCode("кодик");
    check(P.hasCode() && P.checkCode("кодик") && !P.checkCode("другой") && !P.checkCode("ко"), "код скрытых чатов: верный подходит, неверный нет");
    const int u0 = s.chats.totalUnread();
    const ChatInfo *c2 = s.chats.find(2);
    P.setHidden(2, true);
    check(!P.chatVisible(2) && s.chats.totalUnread() == u0 - (c2 && !c2->muted ? c2->unread : 0), "скрытый чат пропадает из списка и из счётчика");
    check(!s.chats.snapshot().isEmpty(), "список для быстрого перехода собирается");
    bool listed = false;
    for (const ChatInfo &c : s.chats.snapshot()) if (c.id == 2) listed = true;
    check(!listed, "скрытого чата нет в быстром переходе");
    P.setRevealed(true);
    listed = false;
    for (const ChatInfo &c : s.chats.snapshot()) if (c.id == 2) listed = true;
    check(listed, "по коду скрытый чат показывается");
    P.setRevealed(false);
    P.clearCode();
    check(!P.hasCode() && !P.isHidden(2), "забыли код — скрытые чаты вернулись");

    // --- оформление
    P.setAccent("violet");
    check(P.accent() == "violet", "акцент меняется");
    P.setAccent("нет-такого");
    check(P.accent() == "violet", "неизвестный акцент отклоняется");
    P.setAccent("gold");
    check(Prefs::validProfile("second") && !Prefs::validProfile("../x") && !Prefs::validProfile(""), "имя дополнительного аккаунта проверяется");

    // --- папки с чатами и профиль
    check(s.folders.size() == 2 && s.folders[0].name == "Работа" && s.folders[1].id == 12, "папки с чатами приходят из Telegram (имя из chatFolderName)");
    const ChatInfo *f1 = s.chats.find(1), *f2 = s.chats.find(2), *f3 = s.chats.find(3);
    check(f1 && f1->folderIds.contains(11) && f2 && f2->folderIds.contains(12) && f3 && f3->folderIds.isEmpty(), "чаты знают, в каких они папках");
    // --- обычные действия Telegram: что именно уходит в TDLib
    s.openChat(1);
    wait(500);
    const qint64 cur = s.currentChat();
    s.editMessage(101, "правка");
    s.deleteMessage(102, true);
    s.forwardMessage(2, 103);
    s.pinMessage(104, true);
    s.pinMessage(104, false);
    s.react(105, "👍", false);
    s.react(105, "👍", true);
    s.setChatPinned(2, true);
    s.setChatMuted(2, true);
    s.archiveChat(2);
    s.markChatUnread(2, true);
    s.clearHistory(2);
    wait(300);
    const QJsonObject ed = last(be, "editMessageText");
    check(qint64(ed.value("chat_id").toDouble()) == cur && qint64(ed.value("message_id").toDouble()) == 101 &&
          ed.value("input_message_content").toObject().value("text").toObject().value("text").toString() == "правка", "изменить сообщение: editMessageText с текстом");
    const QJsonObject dl = last(be, "deleteMessages");
    check(qint64(dl.value("message_ids").toArray().at(0).toDouble()) == 102 && dl.value("revoke").toBool(), "удалить у всех: deleteMessages с revoke");
    const QJsonObject fw = last(be, "forwardMessages");
    check(qint64(fw.value("chat_id").toDouble()) == 2 && qint64(fw.value("from_chat_id").toDouble()) == cur, "переслать: forwardMessages в нужный чат");
    check(count(be, "pinChatMessage") == 1 && count(be, "unpinChatMessage") == 1, "закрепить и открепить сообщение");
    const QJsonObject ar = last(be, "addMessageReaction");
    check(ar.value("reaction_type").toObject().value("emoji").toString() == "👍" && count(be, "removeMessageReaction") == 1, "реакция ставится и снимается");
    check(last(be, "toggleChatIsPinned").value("is_pinned").toBool(), "закрепить чат в списке");
    check(last(be, "setChatNotificationSettings").value("notification_settings").toObject().value("mute_for").toInt() > 0, "заглушить чат");
    check(last(be, "addChatToList").value("chat_list").toObject().value("@type").toString() == "chatListArchive", "в архив");
    check(last(be, "toggleChatIsMarkedAsUnread").value("is_marked_as_unread").toBool(), "отметить непрочитанным");
    check(!last(be, "deleteChatHistory").value("remove_from_chat_list").toBool(), "очистить историю (чат остаётся в списке)");
    s.findChat("https://t.me/trollbattle?start=x");
    s.findChat("@ab");
    s.findChat("https://t.me/+AbCdEf123");
    wait(300);
    check(last(be, "searchPublicChat").value("username").toString() == "trollbattle" && count(be, "searchPublicChat") == 1, "поиск по ссылке и @имени (слишком короткое имя отклонено)");
    check(last(be, "joinChatByInviteLink").value("invite_link").toString().contains("+AbCdEf123"), "вход по ссылке-приглашению");
    s.createGroup("Тест", {5, 6});
    s.createChannel("Канал");
    wait(300);
    check(last(be, "createNewBasicGroupChat").value("user_ids").toArray().size() == 2 && last(be, "createNewSupergroupChat").value("is_channel").toBool(), "создание группы и канала");
    P.setGhost(true);
    s.sendTyping();
    check(count(be, "sendChatAction") == 0, "«Призрак»: «печатает…» не отправляется");
    P.setGhost(false);
    s.sendTyping();
    s.sendTyping();
    check(count(be, "sendChatAction") == 1, "«печатает…» уходит не чаще раза в 4 секунды");

    // темы и «Редактор цветов»
    {
        const QJsonObject before = P.snapshot();
        const QJsonArray bt = Theme::builtinThemes();
        check(bt.size() >= 8, "есть готовые темы");
        P.applyTheme(bt[2].toObject());
        check(P.wall() == "dusk" && P.pattern() == "hearts" && Prefs::isHexColor(P.outColor2()), "готовая тема применяется целиком");
        P.applyTheme(QJsonObject{{"wall", "javascript:evil"}, {"accent", "#zzzzzz"}, {"pattern", "<img>"}, {"out", "x"}});
        check(P.wall() == "ghost" && P.accent() == "gold" && P.pattern() == "none" && P.outColor() == "accent", "чужая тема с мусором не ломает настройки");
        P.setColor("bg", "#112233");
        P.setColor("text", "красный");
        check(Theme::bg() == QColor("#112233") && Theme::text() == QColor("#F7F2FF"), "свой цвет фона принят, неверный цвет отвергнут");
        check(Theme::styleSheet().contains("#112233", Qt::CaseInsensitive) && !Theme::styleSheet().contains("#12071F", Qt::CaseInsensitive), "свои цвета попадают в стили окон");
        P.setColor("bogus", "#000000");
        check(P.snapshot().value("colors").toObject().size() == 1, "неизвестное имя цвета отвергается");
        P.resetColors();
        check(Theme::bg() == QColor("#12071F"), "«Вернуть цвета» возвращает стандартные");
        P.saveTheme("Моя проверка");
        bool found = false;
        for (const QJsonValue &v : P.myThemes()) found = found || v.toObject().value("name").toString() == "Моя проверка";
        check(found, "свою тему можно сохранить");
        P.deleteTheme("Моя проверка");
        found = false;
        for (const QJsonValue &v : P.myThemes()) found = found || v.toObject().value("name").toString() == "Моя проверка";
        check(!found, "свою тему можно удалить");
        P.applyTheme(before);
    }

    // --- левая панель профиля: подарки, день рождения, запросы к Telegram
    {
        const QJsonObject sample{{"total_count", 7}, {"gifts", QJsonArray{
            QJsonObject{{"gift", QJsonObject{{"@type", "sentGiftUpgraded"}, {"gift", QJsonObject{{"title", "Plush Pepe"}, {"number", 12}}}}}},
            QJsonObject{{"gift", QJsonObject{{"@type", "sentGiftRegular"}, {"gift", QJsonObject{{"id", "5"}}}}}},
            QJsonObject{{"gift", QJsonObject{{"@type", "sentGiftUpgraded"}, {"gift", QJsonObject{{"name", "SnowGlobe"}}}}}}}}};
        const ProfilePanel::GiftSummary g = ProfilePanel::giftSummary(sample);
        check(g.total == 7 && g.nft == 2, "подарки: всего 7, из них 2 NFT");
        check(g.names.size() == 3 && g.names[0] == "◆ Plush Pepe #12" && g.names[1] == "• Подарок" && g.names[2] == "◆ SnowGlobe", "подарки: названия и пометка NFT");
        check(ProfilePanel::giftSummary(QJsonObject()).total == 0, "подарки: пустой ответ не ломает");
        {
            const QJsonObject up{{"title", "Plush Pepe"}, {"number", 5}, {"model", QJsonObject{{"sticker", QJsonObject{{"format", QJsonObject{{"@type", "stickerFormatWebp"}}}, {"sticker", QJsonObject{{"id", 77}}}}}}},
                                 {"backdrop", QJsonObject{{"colors", QJsonObject{{"center_color", 0x112233}, {"edge_color", 0x445566}}}}}};
            const QJsonObject sampleT{{"gifts", QJsonArray{
                QJsonObject{{"received_gift_id", "a"}, {"is_saved", false}, {"gift", QJsonObject{{"@type", "sentGiftRegular"}, {"gift", QJsonObject{{"sticker", QJsonObject{{"format", QJsonObject{{"@type", "stickerFormatWebp"}}}, {"sticker", QJsonObject{{"id", 5}}}}}}}}}},
                QJsonObject{{"received_gift_id", "b"}, {"gift", QJsonObject{{"@type", "sentGiftUpgraded"}, {"gift", up}}}}}}};
            const auto tl = ProfilePanel::giftTiles(sampleT);
            check(tl.size() == 2 && tl[0].nft && tl[0].number == 5 && tl[0].fileId == 77 && tl[0].center == QColor(0x11, 0x22, 0x33), "плитки подарков: NFT первым, цвет фона и картинка");
            check(!tl[1].nft && tl[1].fileId == 5 && !tl[1].saved && tl[1].receivedId == "a", "плитки подарков: обычный подарок, скрытый в профиле");
            check(!ProfilePanel::rgbOf(QJsonValue("x")).isValid() && ProfilePanel::rgbOf(QJsonValue(0xFF0000)) == QColor(255, 0, 0), "цвет из числа Telegram");
        }
        check(ProfilePanel::giftSummary(QJsonObject{{"gifts", QJsonArray{QJsonObject()}}}).total == 1, "подарки: без total_count считаем по списку");
        const QString b = ProfilePanel::birthdayLine(QJsonObject{{"day", 1}, {"month", 1}, {"year", 1990}});
        check(b.startsWith("1.01.1990 (") && (b.endsWith(" год)") || b.endsWith(" года)") || b.endsWith(" лет)")), "день рождения с возрастом");
        check(ProfilePanel::birthdayLine(QJsonObject{{"day", 1}, {"month", 2}}) == "1.02", "день рождения без года");
        check(ProfilePanel::birthdayLine(QJsonObject()).isEmpty(), "нет дня рождения — пусто");
        const int before = count(be, "getReceivedGifts");
        ProfilePanel panel(&s);
        panel.reload(true);
        wait(700);
        check(count(be, "getReceivedGifts") == before + 1, "панель профиля просит подарки");
        const int again = count(be, "getUserFullInfo");
        panel.reload(false);
        wait(200);
        check(count(be, "getUserFullInfo") == again, "панель профиля не обновляется чаще раза в минуту");
        QJsonObject gi = last(be, "getReceivedGifts");
        check(gi.value("owner_id").toObject().value("@type").toString() == "messageSenderUser" && qint64(gi.value("owner_id").toObject().value("user_id").toDouble()) == s.myId(), "подарки: запрос про вас");
    }

    // --- аватар рисуется один раз, а не при каждой перерисовке строки списка (на телефоне это и было «зависанием» сверху списка)
    {
        QPixmap big(400, 400);
        big.fill(QColor("#336699"));
        { QPainter pp(&big); pp.setPen(Qt::white); pp.drawText(QRect(0, 0, 400, 400), Qt::AlignCenter, "photo"); }
        const QPixmap a1 = Theme::avatar("Тест", 4242, 46, big, true);
        QElapsedTimer t;
        t.start();
        QPixmap a2;
        for (int i = 0; i < 2000; ++i) a2 = Theme::avatar("Тест", 4242, 46, big, true);
        const qint64 ms = t.elapsed();
        printf("   2000 вызовов Theme::avatar с фото: %lld мс\n", ms);
        check(a1.cacheKey() == a2.cacheKey(), "аватар берётся из кэша, а не рисуется заново");
        check(ms < 300, "2000 вызовов Theme::avatar укладываются в 300 мс");
        check(Theme::avatar("Тест", 4242, 46, big, false).cacheKey() != a1.cacheKey(), "аватар без точки «в сети» — другая картинка");
        check(Theme::avatar("Тест", 4243, 46, QPixmap(), false).cacheKey() != Theme::avatar("Тест", 4242, 46, QPixmap(), false).cacheKey(), "у каждого чата свой цвет аватара");
    }

    // --- истории: полоса сверху телефонного экрана
    {
        wait(500);
        check(s.stories.size() == 5, "истории: пять человек и каналов получены");
        check(!s.stories.isEmpty() && s.stories.first().chatId == 2 && s.stories.first().unread(), "истории: непросмотренные идут первыми");
        bool readOk = false;
        for (const Session::StoryChat &sc : s.stories) if (sc.chatId == 3) readOk = !sc.unread();
        check(readOk, "истории: просмотренные помечены");
        check(count(be, "loadActiveStories") >= 2, "истории: просим порциями, пока Telegram не скажет «всё»");
        P.setGhost(false);
        const int before = count(be, "openStory");
        s.openStory(2, 11);
        wait(60);
        check(count(be, "openStory") == before + 1, "истории: просмотр уходит в Telegram");
        P.setGhost(true);
        s.openStory(2, 12);
        wait(60);
        check(count(be, "openStory") == before + 1, "истории: в режиме «Призрак» просмотр не отправляется");
        bool localRead = false;
        for (const Session::StoryChat &sc : s.stories) if (sc.chatId == 2) localRead = !sc.unread();
        check(localRead, "истории: у вас они всё равно отмечены просмотренными");
        P.setGhost(false);
        emit be.received({{"@type", "updateChatActiveStories"}, {"active_stories", QJsonObject{{"@type", "chatActiveStories"}, {"chat_id", 5}, {"list", QJsonObject{{"@type", "storyListMain"}}}, {"order", 0}, {"stories", QJsonArray()}}}});
        wait(30);
        check(s.stories.size() == 4, "истории: пропали у человека — пропали из полосы");
        emit be.received({{"@type", "updateChatActiveStories"}, {"active_stories", QJsonObject{{"@type", "chatActiveStories"}, {"chat_id", 6}, {"list", QJsonObject{{"@type", "storyListArchive"}}}, {"order", 5}, {"stories", QJsonArray{QJsonObject{{"story_id", 1}}}}}}});
        wait(30);
        check(s.stories.size() == 3, "истории: из архива в полосу не попадают");
    }

    // --- прокрутка пальцем (Kinetic), самодельный список чатов и меню-панель телефона
    {
        Kinetic k(Qt::Vertical);
        k.setMax(1000);
        k.press(QPoint(50, 400));
        k.move(QPoint(50, 396));
        check(k.offset() == 0 && !k.dragging(), "прокрутка: маленькая дрожь пальца — ещё не прокрутка");
        k.move(QPoint(50, 300));
        check(k.dragging() && qFuzzyCompare(k.offset() + 1, 100 + 1), "прокрутка: палец вверх на 100 — список сдвинулся на 100");
        k.move(QPoint(50, 0));
        k.move(QPoint(50, -2000));
        check(k.offset() == 1000, "прокрутка: дальше края не уходит");
        k.release(QPoint(50, -2000));
        Kinetic t(Qt::Vertical);
        t.setMax(500);
        t.press(QPoint(10, 10));
        check(t.release(QPoint(10, 10)), "прокрутка: короткое нажатие — это нажатие");
        Kinetic f(Qt::Vertical);
        f.setMax(100000);
        int settled = 0;
        QObject::connect(&f, &Kinetic::settled, [&] { ++settled; });
        f.press(QPoint(5, 800));
        for (int y = 780; y >= 500; y -= 20) { f.move(QPoint(5, y)); wait(8); }
        const qreal at = f.offset();
        f.release(QPoint(5, 500));
        check(f.flying(), "прокрутка: после рывка список едет по инерции");
        wait(900);
        check(f.offset() > at + 50, "прокрутка: инерция сдвинула список дальше");
        wait(2500);
        check(!f.flying() && settled >= 1, "прокрутка: инерция сама затихает");

        PhoneList pl;
        pl.setModel(&s.chats);
        pl.resize(360, 600);
        check(pl.indexAt(QPoint(100, 20)).isValid(), "список чатов: по нажатию находится строка");
        check(!pl.indexAt(QPoint(100, 590)).isValid() || pl.indexAt(QPoint(100, 590)).row() >= 0, "список чатов: ниже последней строки — не падает");
        QPixmap shot = pl.grab();
        check(!shot.isNull() && shot.width() >= 300, "список чатов: рисуется целиком");

#ifdef GSG_QUICK_LIST
        {   // список на видеокарте: загружается, строки находятся по точке, нажатие отдаёт нужный чат
            QuickChatList ql;
            if (!ql.ok()) printf("пропуск: список на Qt Quick не запустился здесь (%s)\n", qPrintable(ql.error()));
            else {
                ql.setModel(&s.chats);
                ql.resize(360, 600);
                ql.show();
                wait(400);
                check(ql.indexAt(QPoint(100, 20)).isValid(), "список на Qt Quick: по точке находится строка");
                check(ql.indexAt(QPoint(100, 20)).row() == 0, "список на Qt Quick: сверху — первая строка");
                QModelIndex got;
                QObject::connect(&ql, &QuickChatList::clicked, &ql, [&got](const QModelIndex &i) { got = i; });
                QMetaObject::invokeMethod(ql.quick()->rootObject(), "tapped", Q_ARG(int, 1));
                check(got.isValid() && got.row() == 1, "список на Qt Quick: нажатие отдаёт строку из модели");
                check(!ql.grab().isNull(), "список на Qt Quick: рисуется");
            }
        }
#endif

        QWidget host;
        host.resize(390, 800);
        host.show();
        wait(150);
        const int H = host.height(), cx = host.width() / 2;      // окно может оказаться ниже заказанного (экран у сборочной машины маленький) — считаем по настоящему
        QMenu m;
        QAction *a1 = m.addAction("Первый");
        m.addSeparator();
        QAction *a2 = m.addAction("Второй");
        QMenu *sub = m.addMenu("Ещё");
        QAction *deep = sub->addAction("Глубокий");
        auto overlay = [&host]() -> QWidget * {
            for (QWidget *w : host.findChildren<QWidget *>(QString(), Qt::FindDirectChildrenOnly))
                if (w->isVisible() && w->width() >= 300 && w->metaObject()->className() == QByteArray("SheetView")) return w;
            return nullptr;
        };
        auto tap = [&](int y) {
            if (QWidget *w = overlay()) {
                QMouseEvent pr(QEvent::MouseButtonPress, QPointF(cx, y), QPointF(cx, y), Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
                QMouseEvent re(QEvent::MouseButtonRelease, QPointF(cx, y), QPointF(cx, y), Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
                QCoreApplication::sendEvent(w, &pr);
                QCoreApplication::sendEvent(w, &re);
            }
        };
        auto guard = [&] {                                       // страховка: если нажатие не дошло, панель закрывается сама — проверка упадёт, но не зависнет
            QTimer::singleShot(3500, &host, [overlay] {
                if (QWidget *w = overlay()) { QKeyEvent ke(QEvent::KeyPress, Qt::Key_Escape, Qt::NoModifier); QCoreApplication::sendEvent(w, &ke); }
            });
        };
        const int ph = qMin(192, int(H * 0.74)), top = H - ph - 10;      // высота панели: 8 + 54 + 14 + 54 + 54 + 8 = 192, стоит у нижнего края с отступом 10
        guard();
        QTimer::singleShot(250, &host, [&] { tap(top + 8 + 20); });
        check(sheetExec(&m, &host) == a1, "меню-панель: нажатие в первый пункт выбирает именно его");
        guard();
        QTimer::singleShot(250, &host, [&] { tap(top + 8 + 54 + 14 + 20); });
        check(sheetExec(&m, &host) == a2, "меню-панель: нажатие во второй пункт (после разделителя) выбирает именно его");
        guard();
        QTimer::singleShot(250, &host, [&] { tap(5); });
        check(sheetExec(&m, &host) == nullptr, "меню-панель: нажатие мимо закрывает без выбора");
        // подменю: «Ещё» открывает вторую панель, в ней единственный пункт
        guard();
        QTimer::singleShot(250, &host, [&] {
            tap(top + 8 + 54 + 14 + 54 + 20);
            QTimer::singleShot(350, &host, [&] { tap(H - 70 - 10 + 8 + 20); });
        });
        check(sheetExec(&m, &host) == deep, "меню-панель: пункт с подменю открывает вложенную панель и возвращает её пункт");
    }

    be.deleteLater();
    // ползунок: ставится туда, куда нажали, а значение в настройки уходит не на каждом шаге
    {
        int applied = 0, lastApplied = -1;
        QSlider *sl = makeSlider(nullptr, 0, 100, 0, [&](int v) { ++applied; lastApplied = v; });
        sl->resize(216, 30);
        sl->show();
        wait(20);
        applied = 0;
        auto press = [&](double x, QEvent::Type t) {
            QMouseEvent e(t, QPointF(x, 15), sl->mapToGlobal(QPointF(x, 15)), Qt::LeftButton,
                          t == QEvent::MouseButtonRelease ? Qt::NoButton : Qt::LeftButton, Qt::NoModifier);
            QApplication::sendEvent(sl, &e);
        };
        press(8 + 0.7 * 200, QEvent::MouseButtonPress);
        check(qAbs(sl->value() - 70) <= 1, "ползунок: нажатие на дорожку ставит ровно туда, а не на «страницу»");
        press(8 + 0.2 * 200, QEvent::MouseMove);
        check(qAbs(sl->value() - 20) <= 1, "ползунок: при движении идёт за курсором");
        for (int i = 0; i < 40; ++i) press(8 + (i % 20) * 9.0, QEvent::MouseMove);
        const int duringDrag = applied;
        check(duringDrag <= 1, "ползунок: во время движения настройки применяются редко, а не на каждый шаг");
        press(8 + 0.9 * 200, QEvent::MouseButtonRelease);
        check(lastApplied == sl->value() && qAbs(sl->value() - 90) <= 1, "ползунок: когда отпустили, применяется точное значение");
        delete sl;
    }
    printf("\nПроверок прошло: %d, не прошло: %d\n", passed, failed);
    return failed ? 1 : 0;
}
