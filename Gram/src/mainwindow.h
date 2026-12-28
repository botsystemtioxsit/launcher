#pragma once
#include "bubbledelegate.h"
#include "loginwidget.h"
#include "session.h"
#include <QLabel>
#include <QListView>
#include <QMainWindow>
#include <QElapsedTimer>
#include <QPlainTextEdit>
#include <QLineEdit>
#include <QPushButton>
#include <QSortFilterProxyModel>
#include <QStackedWidget>
#include <QTimer>

class InputEdit : public QPlainTextEdit {
    Q_OBJECT
public:
    using QPlainTextEdit::QPlainTextEdit;
signals:
    void submit();
    void cancel();
protected:
    void keyPressEvent(QKeyEvent *e) override;
};

class MainWindow : public QMainWindow {
    Q_OBJECT
public:
    MainWindow(Session *session, const QString &startError);
    ~MainWindow() override;
    void runShots(const QString &dir);
    void runBench();                            // замер скорости рисования (ключ --bench, только для проверок)          // проверка вида: снимки окна (ключ --shots)
protected:
    void closeEvent(QCloseEvent *e) override;
    void changeEvent(QEvent *e) override;
    bool eventFilter(QObject *o, QEvent *e) override;
    void keyPressEvent(QKeyEvent *e) override;
private:
    QStackedWidget *mobPages_ = nullptr;         // телефон: страница 0 — список чатов, страница 1 — переписка
    class PhoneList *phoneList_ = nullptr;
    class QuickChatList *quick_ = nullptr;       // тот же список на видеокарте (Qt Quick); если он есть — phoneList_ не создаётся
    QPushButton *backBtn_ = nullptr;
    QWidget *mobHeader_ = nullptr, *mobSelf_ = nullptr, *folderShelf_ = nullptr;   // телефон: верхние «полки» (истории, аватар/призрак/поиск, папки)
    class StoriesBar *stories_ = nullptr;
    void mobileBack();
    class ChatFilter;
    Session *s_;
    class QSystemTrayIcon *tray_ = nullptr;     // всплывающие уведомления о новых сообщениях
    void onIncoming(qint64 chat, const QString &title, const QString &text, bool muted);
    QStackedWidget *root_;
    class TabStrip *tabs_ = nullptr;            // вкладки сверху: «Чаты», закреплённые чаты и окна
    QStackedWidget *pages_ = nullptr;           // 0 — главный экран, дальше окна из вкладок
    void openInTab(QWidget *w, const QString &title);
    void openChatTab(qint64 chatId);
    void newTabMenu(const QPoint &global);       // «+» на полосе вкладок: чат во вкладке, чужой аккаунт, настройки
    void closeTabAt(int i);
    void tearOffTab(int i, const QPoint &globalPos);
    void syncTabToChat(qint64 chatId);
    qint64 railPressChat_ = 0;                  // чат под нажатой кнопкой мыши в ленте (для перетаскивания во вкладки)
    QPoint railPressPos_;
    LoginWidget *login_;
    QWidget *chatsPage_;
    QListView *chatList_, *msgView_;
    ChatFilter *proxy_;
    QLineEdit *search_;
    QPushButton *ghostBtn_, *readBtn_, *pinBtn_, *noteBtn_, *laterBtn_, *relockBtn_;
    QPushButton *callLabel_ = nullptr;                  // большая кнопка «Войти в голосовой чат» (видна, когда в чате идёт видеочат)
    QWidget *selfBtn_ = nullptr;                // ваш аватар с шестерёнкой (когда панель профиля скрыта)
    class SideColumn *side_ = nullptr;          // профиль чата/канала/бота/человека: выдвигается справа
    QPushButton *clipBtn_ = nullptr, *replyX_ = nullptr, *newBtn_ = nullptr, *railPlus_ = nullptr;
    int growFor(int w);                          // окно не развёрнуто — расширить его на ширину колонки (если есть место на экране), чтобы колонка не обрезалась
    void shrinkBy(int d);
    int leftGrown_ = 0, rightGrown_ = 0;
    void refreshButtonIcons();                  // значки кнопок (вместо смайликов), перекрашиваются вместе с темой
    QWidget *selfAv_ = nullptr;                 // аватар с шестерёнкой слева: прячется, пока открыта панель профиля
    class ProfileDrawer *drawer_ = nullptr;     // панель профиля: колонка, выезжает слева по нажатию на аватар (макет владельца)
    void toggleProfileDrawer(bool open);
    QListView *searchPop_ = nullptr;            // результаты поиска с названиями
    ChatFilter *searchProxy_ = nullptr;
    QPushButton *pinBar_;
    QTimer draftTimer_, callTick_;
    qint64 shownChat_ = 0;
    BubbleDelegate *bubbles_;
    QStackedWidget *right_ = nullptr;
    QLabel *hdrAvatar_ = nullptr, *hdrTitle_ = nullptr, *hdrSub_ = nullptr, *connLabel_ = nullptr;
    InputEdit *input_;
    class QTabBar *folderBar_ = nullptr;
    QWidget *replyBar_ = nullptr;
    QLabel *replyLbl_ = nullptr;
    qint64 replyTo_ = 0, editing_ = 0;
    QString typingText_;
    QPushButton *sendBtn_;
    int prevMax_ = 0, prevVal_ = 0;
    bool wasAtBottom_ = true, insertedAtTop_ = false;

    void buildChats();
    void updateHeader(qint64 id);
    void scrollBottom();
    void doSend();
    void attach();
    void showAbout();
    void editProxy();
    void openRow(int row);
    void updateInputHeight();
    void applyLook();
    void refreshExtras();                        // можно звать сколько угодно раз: частые вызовы склеиваются (раньше каждое обновление чата перекрашивало все значки)
    void refreshExtrasNow();
    QTimer *extrasTimer_ = nullptr;
    QElapsedTimer extrasLast_;
    QString iconSig_;                            // от чего зависит вид значков: не поменялось — не перерисовываем
    void saveDraft();
    void quickSwitch();
    void openSettings();
    void openNote();
    void openPinned();
    void sendLater();
    void newAccount();
public:
    void openAccountTab(const QString &name);   // второй аккаунт — вкладкой (отдельный процесс со своими данными, окно вложено сюда)
    void runEmbedTest(const QString &dir);      // проверка вкладки-аккаунта на реальном экране (GSG_EMBED_TEST)
    void setEmbedded();                         // окно живёт вкладкой другого окна Gram: своей рамки и вкладок нет
private:
    class FrameShell *shell_ = nullptr;
    class TitleBar *titleBar_ = nullptr;
    bool embedded_ = false;
    bool mobile_ = false;                       // телефон: на весь экран, без своей рамки и вкладок
    void openChatId(qint64 id);
    void openProfile(qint64 chatId, qint64 userId);
    void rebuildFolderTabs();
    void showCompose(const QString &label);
    void clearCompose();
    void newChatMenu(QWidget *anchor);
    void openMobileMenu();                                  // телефон: меню аккаунта выезжает слева, как в Telegram
    QAction *popup(QMenu &menu, const QPoint &global);      // меню: на телефоне — панелью внутри окна (QMenu-окошко на Android «сдвигает» нажатия)
    void forwardTo(const MsgInfo &m);
    void chatMenu(const QPoint &pos);
    void messageMenu(const QPoint &pos);
    void updateCallLabel();
    void toggleGhost();
    QString baseTitle() const;
};
