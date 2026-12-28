#include "mainwindow.h"
#include "singleinstance.h"
#include "mobile.h"
#include "tabs.h"
#include "stories.h"
#include "phonelist.h"
#include "quicklist.h"
#include "sheet.h"
#include "notifyhub.h"
#include <QDrag>
#include <QElapsedTimer>
#include <QMimeData>
#include <QScreen>
#include "dialogs.h"
#include "emoji.h"
#include "prefs.h"
#include "profile.h"
#include "proxydialog.h"
#include "theme.h"
#include <QApplication>
#include <QClipboard>
#include <QEventLoop>
#include <QCloseEvent>
#include <QFileDialog>
#include <QHBoxLayout>
#include "profilepanel.h"
#include <QInputDialog>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QLineF>
#include <QFrame>
#include <functional>
#include <QLineEdit>
#include <QMenu>
#include <QTabBar>
#include <QDialog>
#include <QListWidget>
#include <QDialogButtonBox>
#include <QMessageBox>
#include <QPainter>
#include <QPainterPath>
#include <QLinearGradient>
#include <QPointer>
#include <QGuiApplication>
#include <QLabel>
#include <QDir>
#include <QWindow>
#include <QProcess>
#include <QScrollBar>
#include <QShortcut>
#include <QStatusBar>
#ifndef Q_OS_ANDROID
#include <QSystemTrayIcon>
#endif
#include <QTimer>
#include <QVBoxLayout>

namespace {
class GhostPage : public QWidget {
public:
    using QWidget::QWidget;
protected:
    void paintEvent(QPaintEvent *) override { Theme::paintGhostBg(this); }
};
}

namespace {
// Большая панель переписки: под сообщениями — выбранный в настройках фон (цвет, градиент или своя картинка).
class WallPanel : public QFrame {
protected:
    void paintEvent(QPaintEvent *e) override {
        {
            QPainter p(this);
            Theme::paintWallPanel(p, rect(), Theme::rad(32), devicePixelRatioF());
        }
        QFrame::paintEvent(e);
    }
};

// Ваш аватар в левом верхнем углу: нажатие — меню, шестерёнка на углу — настройки (макет владельца).
// Лента кружков: высота — по числу чатов (но не больше места), чтобы «+» стоял сразу после последнего кружка, а в длинной ленте — внизу.
class RailList : public QListView {
public:
    using QListView::QListView;
    QSize sizeHint() const override { return QSize(QListView::sizeHint().width(), model() ? model()->rowCount() * 72 + 2 * frameWidth() : 0); }
    QSize minimumSizeHint() const override { return QSize(0, 72); }
};

class SelfAvatar : public QWidget {
public:
    std::function<void()> onAvatar, onGear;
    SelfAvatar() {
        setFixedSize(84, 84);
        setCursor(Qt::PointingHandCursor);
        setToolTip("Профиль и меню · шестерёнка — настройки");
    }
    void setIdentity(const QString &name, qint64 id, const QString &photo = QString()) {
        if (name == name_ && id == id_ && photo == photo_ && rk_ == Prefs::i().round() && !pm_.isNull()) return;
        name_ = name;
        id_ = id;
        photo_ = photo;
        rk_ = Prefs::i().round();
        QPixmap ph;
        if (!photo.isEmpty()) ph.load(photo);
        pm_ = Theme::avatar(name.isEmpty() ? QStringLiteral("…") : name, id ? id : 7, 72, ph, false);
        update();
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        if (!pm_.isNull()) p.drawPixmap(2, 2, pm_);
        p.setPen(QPen(Theme::bg(), 3));
        p.setBrush(Theme::panel2());
        p.drawRoundedRect(QRectF(51, 51, 30, 30), 15 * Theme::roundK(), 15 * Theme::roundK());
        p.drawPixmap(QPointF(66 - 9, 66 - 9), Icons::pixmap("gear", 18, Theme::text()));
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        if (QLineF(e->position(), QPointF(66, 66)).length() < 17) { if (onGear) onGear(); }
        else if (onAvatar) onAvatar();
    }
private:
    QPixmap pm_;
    QString name_, photo_;
    qint64 id_ = -1;
    int rk_ = -1;
};

// Телефон: ваш аватар в верхней строке (кружок слева) — нажатие открывает меню: профиль, настройки, папки…
class MobAvatar : public QWidget {
public:
    std::function<void()> onTap;
    MobAvatar() {
        setFixedSize(44, 44);
        setCursor(Qt::PointingHandCursor);
    }
    void setIdentity(const QString &name, qint64 id, const QString &photo) {
        if (name == name_ && id == id_ && photo == photo_ && rk_ == Prefs::i().round() && !pm_.isNull()) return;
        name_ = name; id_ = id; photo_ = photo; rk_ = Prefs::i().round();
        QPixmap ph;
        if (!photo.isEmpty()) ph.load(photo);
        pm_ = Theme::avatar(name.isEmpty() ? QStringLiteral("…") : name, id ? id : 7, 40, ph, false);
        update();
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        if (!pm_.isNull()) p.drawPixmap(2, 2, pm_);
        p.setPen(QPen(Theme::bg(), 2));
        p.setBrush(Theme::panel2());
        p.drawRoundedRect(QRectF(27, 27, 16, 16), 8 * Theme::roundK(), 8 * Theme::roundK());
        p.drawPixmap(QPointF(35 - 5, 35 - 5), Icons::pixmap("gear", 10, Theme::text()));
    }
    void mouseReleaseEvent(QMouseEvent *) override { if (onTap) onTap(); }
private:
    QPixmap pm_;
    QString name_, photo_;
    qint64 id_ = -1;
    int rk_ = -1;
};
}

class MainWindow::ChatFilter : public QSortFilterProxyModel {
public:
    using QSortFilterProxyModel::QSortFilterProxyModel;
    void setNeedle(const QString &n) { needle_ = n; invalidateFilter(); }
    void setFolder(int f) { folder_ = f; invalidateFilter(); }
    void refresh() { invalidateFilter(); }
protected:
    bool filterAcceptsRow(int r, const QModelIndex &p) const override {
        const ChatInfo c = sourceModel()->index(r, 0, p).data(ChatModel::InfoRole).value<ChatInfo>();
        if (!Prefs::i().chatVisible(c.id)) return false;
        if (folder_ && !c.folderIds.contains(folder_)) return false;
        return needle_.isEmpty() || c.title.contains(needle_, Qt::CaseInsensitive);
    }
private:
    QString needle_;
    int folder_ = 0;
};

void InputEdit::keyPressEvent(QKeyEvent *e) {
    if (e->key() == Qt::Key_Escape) { emit cancel(); return; }
    if (e->key() == Qt::Key_Return || e->key() == Qt::Key_Enter) {
        // по умолчанию Enter отправляет, Shift+Enter — новая строка; в настройках можно наоборот: Ctrl+Enter отправляет
        const bool ctrl = e->modifiers() & Qt::ControlModifier, shift = e->modifiers() & Qt::ShiftModifier;
        if (Prefs::i().sendByEnter() ? !shift : ctrl) {
            emit submit();
            return;
        }
    }
    QPlainTextEdit::keyPressEvent(e);
}

MainWindow::MainWindow(Session *session, const QString &startError) : s_(session) {
    setWindowTitle(baseTitle());
    setWindowIcon(QIcon(":/logo.png"));
    mobile_ = uiMobile();                                     // на компьютере — только для проверки вида телефона (GSG_MOBILE=1)
    if (mobile_) resize(390, 844);
    else {
        resize(1100, 720);
        setMinimumSize(760, 480);
    }
    root_ = new QStackedWidget;
    {   // вверху вкладки, как в браузере; под ними — главный экран (0) и окна из вкладок
        QWidget *shell = nullptr;
        QVBoxLayout *sl = nullptr;
        if (mobile_) {                                      // телефон: окно и так на весь экран, вкладок и рамки нет
            shell = new QWidget;
            sl = new QVBoxLayout(shell);
            sl->setContentsMargins(0, 0, 0, 0);
            sl->setSpacing(0);
            tabs_ = new TabStrip(shell);
        } else {
            setWindowFlag(Qt::FramelessWindowHint);        // системной (синей) рамки нет: вкладки и кнопки окна рисуем сами, в цветах Gram
            shell_ = new FrameShell(this);
            shell = shell_;
            sl = static_cast<QVBoxLayout *>(shell_->layout());
            tabs_ = new TabStrip;
        }
        tabs_->addTab(Icons::icon("chat", 14, Theme::muted()), "Чаты");
        tabs_->setTabToolTip(0, "Главный экран. Перетащите кружок чата вверх, на вкладки, чтобы закрепить чат вкладкой");
        tabs_->hide();
        if (!mobile_) {
            titleBar_ = new TitleBar(this, tabs_);
            sl->addWidget(titleBar_);
            connect(this, &QWidget::windowTitleChanged, titleBar_, &TitleBar::setTitle);
            titleBar_->setTitle(windowTitle());
        }
        pages_ = new QStackedWidget;
        pages_->addWidget(root_);
        sl->addWidget(pages_, 1);
        setCentralWidget(shell);
        if (!mobile_) g_openTab = [this](QWidget *w, const QString &t) { openInTab(w, t); };    // на телефоне окна открываются поверх, как обычные диалоги
        connect(tabs_, &QTabBar::currentChanged, this, [this](int i) {
            if (i < 0) return;
            const QVariant d = tabs_->tabData(i);
            if (QWidget *w = TabStrip::pageOf(d)) { pages_->setCurrentWidget(w); return; }
            pages_->setCurrentIndex(0);
            if (const qint64 id = TabStrip::chatOf(d)) openChatId(id);
        });
        connect(tabs_, &TabStrip::closeRequested, this, [this](int i) { closeTabAt(i); });
        connect(tabs_, &TabStrip::tearOff, this, [this](int i, const QPoint &p) { tearOffTab(i, p); });
        connect(tabs_, &TabStrip::chatDropped, this, [this](qint64 id) { openChatTab(id); });
        connect(tabs_, &TabStrip::newTabRequested, this, &MainWindow::newTabMenu);
        connect(root_, &QStackedWidget::currentChanged, this, [this] { if (!mobile_) tabs_->setVisible(root_->currentWidget() == chatsPage_); });
    }
    login_ = new LoginWidget;
    root_->addWidget(login_);
    buildChats();
    root_->addWidget(chatsPage_);

    connect(login_, &LoginWidget::phoneEntered, s_, &Session::setPhone);
    connect(login_, &LoginWidget::codeEntered, s_, &Session::submitCode);
    connect(login_, &LoginWidget::passwordEntered, s_, &Session::submitPassword);
    connect(login_, &LoginWidget::proxyRequested, this, &MainWindow::editProxy);
    connect(login_, &LoginWidget::backToPhone, this, [this] { login_->showState(Session::WaitPhone, QString()); });
    connect(s_, &Session::authChanged, this, [this](int a, const QString &info) {
        if (a == Session::Ready) { root_->setCurrentWidget(chatsPage_); return; }
        if (a == Session::Closed) return;
        root_->setCurrentWidget(login_);
        login_->showState(Session::Auth(a), info);
    });
    connect(s_, &Session::authError, login_, &LoginWidget::showError);
    connect(s_, &Session::connectionText, this, [this](const QString &t) { connLabel_->setText(t); connLabel_->setVisible(!t.isEmpty()); });
    connect(s_, &Session::unreadChanged, this, [this](int n) { setWindowTitle(n > 0 ? QString("(%1) ").arg(n) + baseTitle() : baseTitle()); refreshExtras(); });
    connect(&Prefs::i(), &Prefs::changed, this, &MainWindow::applyLook);
    connect(&Prefs::i(), &Prefs::hiddenChanged, this, [this] {
        proxy_->refresh();
        relockBtn_->setVisible(Prefs::i().revealed());
        if (s_->currentChat() && !Prefs::i().chatVisible(s_->currentChat())) { saveDraft(); s_->closeChat(); shownChat_ = 0; right_->setCurrentIndex(0); }
    });
    auto *sc = new QShortcut(QKeySequence("Ctrl+K"), this);
    connect(sc, &QShortcut::activated, this, &MainWindow::quickSwitch);
    draftTimer_.setSingleShot(true);
    draftTimer_.setInterval(800);
    connect(&draftTimer_, &QTimer::timeout, this, &MainWindow::saveDraft);
    callTick_.setInterval(1000);
    connect(&callTick_, &QTimer::timeout, this, &MainWindow::updateCallLabel);
    callTick_.start();
    connect(s_, &Session::callChanged, this, &MainWindow::updateCallLabel);
    connect(s_, &Session::pinnedBar, this, [this](qint64 id, const QString &t) {
        if (id != s_->currentChat()) return;
        pinBar_->setVisible(!t.isEmpty());
        pinBar_->setIcon(Icons::icon("pin", 16, Theme::accent()));
        pinBar_->setText("  " + QFontMetrics(pinBar_->font()).elidedText(t, Qt::ElideRight, mobile_ ? 300 : 640));
    });
    connect(s_, &Session::infoMessage, this, [this](const QString &t) { statusBar()->showMessage(t, 6000); });
#ifndef Q_OS_ANDROID
    if (QSystemTrayIcon::isSystemTrayAvailable() && !s_->isMock()) {
        tray_ = new QSystemTrayIcon(QIcon(":/logo.png"), this);
        tray_->setToolTip("Ghost Shell Gram");
        connect(tray_, &QSystemTrayIcon::messageClicked, this, [this] { showNormal(); raise(); activateWindow(); });
        tray_->show();
    }
#endif
    connect(s_, &Session::incoming, this, &MainWindow::onIncoming);
    connect(s_, &Session::openRequested, this, &MainWindow::openChatId);
    connect(s_, &Session::foldersChanged, this, &MainWindow::rebuildFolderTabs);
    connect(s_, &Session::emojiReady, this, &MainWindow::rebuildFolderTabs);
    connect(s_, &Session::userPhotoChanged, this, [this](qint64 id) { if (id == s_->myId()) refreshExtras(); });
    connect(folderBar_, &QTabBar::currentChanged, this, [this](int i) { proxy_->setFolder(i > 0 ? folderBar_->tabData(i).toInt() : 0); });
    hdrAvatar_->setCursor(Qt::PointingHandCursor);
    hdrTitle_->setCursor(Qt::PointingHandCursor);
    hdrAvatar_->installEventFilter(this);
    hdrTitle_->installEventFilter(this);
    hdrSub_->installEventFilter(this);
    connect(s_, &Session::typingChanged, this, [this](qint64 chat, const QString &text) {
        if (chat != s_->currentChat()) return;
        typingText_ = text;
        updateHeader(chat);
    });
    connect(input_, &InputEdit::cancel, this, &MainWindow::clearCompose);
    connect(input_, &QPlainTextEdit::textChanged, this, [this] { if (!input_->toPlainText().isEmpty() && !editing_) s_->sendTyping(); });
    if (!startError.isEmpty()) login_->showFatal(startError);
}

void MainWindow::buildChats() {
    chatsPage_ = new GhostPage;
    auto *h = new QHBoxLayout(chatsPage_);
    h->setContentsMargins(16, 14, 16, 14);
    h->setSpacing(14);
    if (mobile_) { h->setContentsMargins(6, 6, 6, 6); h->setSpacing(6); }

    // ---- слева: ваш аватар с шестерёнкой и лента круглых аватарок чатов (макет владельца)
    auto *leftCol = new QVBoxLayout;
    leftCol->setSpacing(12);
    auto *self = new SelfAvatar;
    selfBtn_ = self;
    auto *menu = new QMenu(this);
    menu->addAction("Мой профиль", this, [this] { openProfile(0, s_->myId()); });
    menu->addAction("Папки с чатами…", this, [this] { showFolders(s_, this); });
    menu->addAction("Настройки…", this, &MainWindow::openSettings);
    menu->addAction("Быстрый переход  (Ctrl+K)", this, &MainWindow::quickSwitch);
    menu->addAction("Открыть другой аккаунт…", this, &MainWindow::newAccount);
    menu->addAction("Прокси…", this, &MainWindow::editProxy);
    menu->addAction("О программе", this, &MainWindow::showAbout);
    menu->addSeparator();
    menu->addAction("Выйти из аккаунта", this, [this] {
        if (QMessageBox::question(this, "Выход", "Выйти из аккаунта на этом компьютере?") == QMessageBox::Yes) s_->logOut();
    });
    menu->addAction("Закрыть программу", this, &QWidget::close);
    self->onAvatar = [this] { toggleProfileDrawer(!drawer_->isOpen()); };
    self->onGear = [this] { openSettings(); };
    leftCol->addWidget(self, 0, Qt::AlignHCenter);
    selfAv_ = self;

    // панель профиля выезжает слева по нажатию на аватар и сдвигает остальной экран: ник на градиенте, канал, информация, подарки
    drawer_ = new ProfileDrawer(s_);
    h->addWidget(drawer_);                           // слева от аватара и ленты чатов; пока закрыта — скрыта и места не занимает
    connect(drawer_, &ProfileDrawer::closed, this, [this] { shrinkBy(leftGrown_); leftGrown_ = 0; });
    ProfilePanel *pp = drawer_->panel();
    pp->onProfile = [this] { openProfile(0, s_->myId()); };
    pp->onSettings = [this] { openSettings(); };
    pp->onClose = [this] { toggleProfileDrawer(false); };
    pp->onMenu = [menu](QWidget *w) { menu->exec(w->mapToGlobal(QPoint(0, w->height()))); };
    pp->onOpenChat = [this](qint64 id) { openChatId(id); };
    auto *rail = new QFrame;
    rail->setObjectName("rail");
    rail->setFixedWidth(88);
    auto *railLay = new QVBoxLayout(rail);
    railLay->setContentsMargins(7, 10, 7, 10);
    proxy_ = new ChatFilter(this);
    proxy_->setSourceModel(&s_->chats);
    chatList_ = new RailList;
    chatList_->setObjectName("chats");
    chatList_->setModel(proxy_);
    chatList_->setItemDelegate(new RailDelegate(this));
    chatList_->setFrameShape(QFrame::NoFrame);
    chatList_->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    chatList_->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    chatList_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    chatList_->setMouseTracking(true);
    chatList_->setEditTriggers(QAbstractItemView::NoEditTriggers);
    chatList_->setStyleSheet("QListView { background: transparent; }");
    chatList_->viewport()->setAutoFillBackground(false);
    railLay->addWidget(chatList_);
    // «+» в самом конце ленты: найти человека, бота, группу или канал, открыть контакты, создать группу
    railPlus_ = new QPushButton;
    railPlus_->setObjectName("railPlus");
    railPlus_->setCursor(Qt::PointingHandCursor);
    railPlus_->setToolTip("Добавить чат: найти по @имени или ссылке, контакты, новая группа, канал");
    railPlus_->setFixedSize(54, 54);
    connect(railPlus_, &QPushButton::clicked, this, [this] { newChatMenu(railPlus_); });
    railLay->addWidget(railPlus_, 0, Qt::AlignHCenter);
    railLay->addStretch(1);
    for (auto sig : {&QAbstractItemModel::rowsInserted, &QAbstractItemModel::rowsRemoved})
        connect(proxy_, sig, this, [this] { chatList_->updateGeometry(); });
    connect(proxy_, &QAbstractItemModel::modelReset, this, [this] { chatList_->updateGeometry(); });
    connect(proxy_, &QAbstractItemModel::layoutChanged, this, [this] { chatList_->updateGeometry(); });
    leftCol->addWidget(rail, 1);
    h->addLayout(leftCol);
    if (mobile_) { self->hide(); rail->hide(); }        // на телефоне список чатов — обычный, с названиями (ниже)

    // ---- справа: поиск и папки сверху, под ними большая панель с перепиской
    auto *rightCol = new QVBoxLayout;
    rightCol->setSpacing(10);
    auto *top = new QHBoxLayout;
    top->setSpacing(8);
    auto *searchBox = new QFrame;      // «пилюля» с полем внутри: у самого поля Qt не умеет большое скругление
    searchBox->setObjectName("pillBox");
    if (mobile_) { searchBox->setFixedHeight(40); searchBox->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed); }
    else searchBox->setFixedSize(300, 40);
    auto *sbl = new QHBoxLayout(searchBox);
    sbl->setContentsMargins(18, 0, 14, 0);
    search_ = new QLineEdit;
    search_->setObjectName("bareEdit");
    search_->setPlaceholderText("/ поиск");
    search_->installEventFilter(this);
    sbl->addWidget(search_);
    auto *newBtn = new QPushButton;
    newBtn->setObjectName(mobile_ ? "flat" : "roundBtn");
    newBtn_ = newBtn;
    newBtn->setToolTip("Новый чат: найти по @имени, контакты, группа, канал, Избранное");
    connect(newBtn, &QPushButton::clicked, this, [this, newBtn] { newChatMenu(newBtn); });
    ghostBtn_ = new QPushButton;
    ghostBtn_->setObjectName("roundBtn");
    ghostBtn_->setToolTip("Режим «Призрак»: читать, оставаясь невидимым");
    ghostBtn_->setProperty("on", Prefs::i().ghost());
    connect(ghostBtn_, &QPushButton::clicked, this, &MainWindow::toggleGhost);
    if (mobile_) {            // по макету владельца: кружок аккаунта, кружок «Призрак» и длинная «пилюля» поиска (карандаш «новый чат» — внутри неё)
        auto *ma = new MobAvatar;
        mobSelf_ = ma;
        ma->onTap = [this] { openMobileMenu(); };
        top->addWidget(ma);
        top->addWidget(ghostBtn_);
        newBtn->setObjectName("pillIcon");
        newBtn->setFixedSize(32, 32);
        sbl->addWidget(newBtn, 0, Qt::AlignVCenter);
        top->addWidget(searchBox, 1);
    } else {
        top->addWidget(searchBox, 1);
        top->addWidget(newBtn);
        top->addWidget(ghostBtn_);
        top->addStretch(1);
    }
    connLabel_ = new QLabel;
    connLabel_->setObjectName("warn");
    connLabel_->hide();
    top->addWidget(connLabel_);
    relockBtn_ = new QPushButton(mobile_ ? "Скрыть" : "Скрыть чаты снова");
    relockBtn_->setObjectName("flat");
    relockBtn_->hide();
    connect(relockBtn_, &QPushButton::clicked, this, [] { Prefs::i().setRevealed(false); });
    top->addWidget(relockBtn_);
    folderBar_ = new QTabBar;
    folderBar_->setDrawBase(false);
    folderBar_->setExpanding(false);
    folderBar_->setUsesScrollButtons(true);
    folderBar_->hide();
    if (mobile_) {
        // Телефон, три «полки» сверху (макет владельца): истории · аккаунт, «Призрак», поиск · папки-«таблетки»; ниже — чёрное поле с чатами
        mobHeader_ = new QWidget;
        auto *mv = new QVBoxLayout(mobHeader_);
        mv->setContentsMargins(0, 0, 0, 0);
        mv->setSpacing(8);
        stories_ = new StoriesBar(s_);
        stories_->onOpen = [this](qint64 chat) {
            auto *v = new StoryViewer(s_, chat, this);
            v->open();
        };
        mv->addWidget(stories_);
        auto *topShelf = new QFrame;
        topShelf->setObjectName("topShelf");
        top->setContentsMargins(8, 6, 8, 6);
        top->setSpacing(8);
        topShelf->setLayout(top);
        mv->addWidget(topShelf);
        folderShelf_ = new QFrame;
        folderShelf_->setObjectName("folderShelf");
        auto *fl = new QHBoxLayout(folderShelf_);
        fl->setContentsMargins(6, 3, 6, 3);
        fl->addWidget(folderBar_);
        folderShelf_->hide();
        mv->addWidget(folderShelf_);
        rightCol->addWidget(mobHeader_);
    } else {
        rightCol->addLayout(top);
        rightCol->addWidget(folderBar_);
    }
    // выпадающий список результатов поиска: названия чатов (лента слева показывает только аватарки)
    searchProxy_ = new ChatFilter(this);
    searchProxy_->setSourceModel(&s_->chats);
    searchPop_ = new QListView(chatsPage_);
    searchPop_->setObjectName("searchPop");
    searchPop_->setModel(searchProxy_);
    searchPop_->setItemDelegate(new ChatDelegate(this));
    searchPop_->setFrameShape(QFrame::NoFrame);
    searchPop_->setEditTriggers(QAbstractItemView::NoEditTriggers);
    searchPop_->setMouseTracking(true);
    searchPop_->hide();
    connect(searchPop_, &QListView::clicked, this, [this](const QModelIndex &i) {
        const ChatInfo c = i.data(ChatModel::InfoRole).value<ChatInfo>();
        search_->clear();
        openChatId(c.id);
    });
    connect(search_, &QLineEdit::textChanged, this, [this](const QString &t) {
        if (Prefs::i().hasCode() && t.size() >= 3 && Prefs::i().checkCode(t)) {      // кодом из поиска показываем скрытые чаты
            Prefs::i().setRevealed(true);
            search_->clear();
            statusBar()->showMessage("Скрытые чаты показаны", 4000);
            return;
        }
        searchProxy_->setNeedle(t.trimmed());
        const int rows = searchProxy_->rowCount();
        if (t.trimmed().isEmpty() || rows == 0) { searchPop_->hide(); return; }
        const QPoint at = search_->parentWidget()->mapTo(chatsPage_, QPoint(0, search_->parentWidget()->height() + 6));
        searchPop_->setGeometry(at.x(), at.y(), 380, qBound(80, rows * 68 + 16, 460));
        searchPop_->show();
        searchPop_->raise();
    });
    auto *mainPanel = new WallPanel;
    mainPanel->setObjectName("mainPanel");
    auto *panelLay = new QVBoxLayout(mainPanel);
    panelLay->setContentsMargins(0, 0, 0, 0);
    panelLay->setSpacing(0);
    if (mobile_) {
        mobPages_ = new QStackedWidget;
        QWidget *listW = nullptr;
#ifdef GSG_QUICK_LIST
        if (qEnvironmentVariableIntValue("GSG_NOQUICK") != 1) {       // список на видеокарте: ни лагов, ни «шва» из двух кадров
            quick_ = new QuickChatList;
            if (quick_->ok()) {
                quick_->setModel(proxy_);
                quick_->setContextMenuPolicy(Qt::CustomContextMenu);
                connect(quick_, &QuickChatList::clicked, this, [this](const QModelIndex &i) { openChatId(i.data(ChatModel::InfoRole).value<ChatInfo>().id); });
                connect(quick_, &QWidget::customContextMenuRequested, this, &MainWindow::chatMenu);
                listW = quick_;
            } else { qWarning("Gram: список на Qt Quick не запустился (%s) — беру обычный", qPrintable(quick_->error())); delete quick_; quick_ = nullptr; }
        }
#endif
        if (!listW) {
            phoneList_ = new PhoneList;                  // запасной: нарисован вручную, прокручивается своей инерцией
            phoneList_->setObjectName("phoneList");
            phoneList_->setModel(proxy_);
            phoneList_->setDelegate(new ChatDelegate(this));
            phoneList_->setContextMenuPolicy(Qt::CustomContextMenu);
            connect(phoneList_, &PhoneList::clicked, this, [this](const QModelIndex &i) { openChatId(i.data(ChatModel::InfoRole).value<ChatInfo>().id); });
            listW = phoneList_;
        }
        auto *chatShelf = new QFrame;                 // чёрное поле с чатами
        chatShelf->setObjectName("chatShelf");
        auto *csl = new QVBoxLayout(chatShelf);
        csl->setContentsMargins(0, 0, 0, 0);
        csl->addWidget(listW);
        mobPages_->addWidget(chatShelf);
        mobPages_->addWidget(mainPanel);
        rightCol->addWidget(mobPages_, 1);
    } else rightCol->addWidget(mainPanel, 1);
    h->addLayout(rightCol, 1);
    side_ = new SideColumn;                          // справа от переписки; пока закрыта — скрыта и места не занимает
    h->addWidget(side_);
    connect(side_, &SideColumn::closedColumn, this, [this] { shrinkBy(rightGrown_); rightGrown_ = 0; });
    chatList_->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(chatList_, &QWidget::customContextMenuRequested, this, &MainWindow::chatMenu);
    if (phoneList_) connect(phoneList_, &QWidget::customContextMenuRequested, this, &MainWindow::chatMenu);
    chatList_->viewport()->installEventFilter(this);

    // ---- справа: переписка
    right_ = new QStackedWidget;
    right_->installEventFilter(this);
    auto *empty = new QWidget;
    auto *el = new QVBoxLayout(empty);
    el->addStretch(1);
    auto *ebig = new QLabel;
    QPixmap big = QPixmap(":/logo.png").scaled(120, 120, Qt::KeepAspectRatio, Qt::SmoothTransformation);
    QPixmap faded(big.size());
    faded.fill(Qt::transparent);
    { QPainter pp(&faded); pp.setOpacity(0.35); pp.drawPixmap(0, 0, big); }
    ebig->setPixmap(faded);
    ebig->setAlignment(Qt::AlignCenter);
    el->addWidget(ebig);
    auto *etxt = new QLabel("Выберите чат, чтобы начать переписку");
    etxt->setObjectName("muted");
    etxt->setAlignment(Qt::AlignCenter);
    el->addWidget(etxt);
    el->addStretch(1);
    right_->addWidget(empty);
    auto *panel = new QWidget;
    auto *pl = new QVBoxLayout(panel);
    pl->setContentsMargins(0, 0, 0, 0);
    pl->setSpacing(0);
    auto *hdr = new QWidget;
    hdr->setObjectName("chatHeader");
    hdr->setAttribute(Qt::WA_StyledBackground, true);
    hdr->setFixedHeight(mobile_ ? 64 : 80);
    auto *hl = new QHBoxLayout(hdr);
    hl->setContentsMargins(mobile_ ? 8 : 16, mobile_ ? 8 : 14, mobile_ ? 8 : 16, 8);
    hl->setSpacing(mobile_ ? 6 : 10);
    if (mobile_) {                                   // «назад» к списку чатов
        backBtn_ = new QPushButton;
        backBtn_->setObjectName("icon");
        backBtn_->setIcon(Icons::icon("back", 22, Theme::text()));
        backBtn_->setIconSize(QSize(22, 22));
        connect(backBtn_, &QPushButton::clicked, this, &MainWindow::mobileBack);
        hl->addWidget(backBtn_);
    }
    auto *pill = new QFrame;
    pill->setObjectName("hdrPill");
    pill->setMinimumWidth(mobile_ ? 80 : 150);
    pill->setMaximumWidth(mobile_ ? 16777215 : 380);                            // плашка с названием не растягивается на всю шапку
    pill->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
    auto *pillLay = new QHBoxLayout(pill);
    pillLay->setContentsMargins(10, 6, 22, 6);
    pillLay->setSpacing(10);
    hdrAvatar_ = new QLabel;
    hdrAvatar_->setFixedSize(40, 40);
    pillLay->addWidget(hdrAvatar_);
    auto *tl = new QVBoxLayout;
    tl->setSpacing(0);
    hdrTitle_ = new QLabel;
    hdrTitle_->setStyleSheet("font-weight: 800; font-size: 16px;");
    hdrTitle_->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
    hdrTitle_->setTextFormat(Qt::RichText);
    hdrSub_ = new QLabel;
    hdrSub_->setObjectName("muted");
    hdrSub_->setStyleSheet("font-size: 12px;");
    hdrSub_->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
    tl->addWidget(hdrTitle_);
    tl->addWidget(hdrSub_);
    pillLay->addLayout(tl, 1);
    hl->addWidget(pill, 1);
    if (!mobile_) hl->addStretch(1);
    callLabel_ = new QPushButton("Войти в голосовой чат");
    callLabel_->setObjectName("callPill");
    callLabel_->setCursor(Qt::PointingHandCursor);
    callLabel_->hide();
    connect(callLabel_, &QPushButton::clicked, this, [this] {
        statusBar()->showMessage("Видеочат идёт. Gram пока не умеет входить в голосовой чат сам — откройте его в обычном Telegram.", 9000);
    });
    hl->addWidget(callLabel_);
    if (callLabel_->parentWidget()) callLabel_->parentWidget()->installEventFilter(this);   // ширина шапки меняется — подпись кнопки подстраивается
    callLabel_->setSizePolicy(QSizePolicy::Fixed, QSizePolicy::Fixed);
    readBtn_ = new QPushButton("Прочитано");
    readBtn_->setObjectName("chip");
    readBtn_->setToolTip("Отметить сообщения в этом чате прочитанными");
    readBtn_->hide();
    connect(readBtn_, &QPushButton::clicked, this, [this] { s_->markReadNow(); });
    hl->addWidget(readBtn_);
    pinBtn_ = new QPushButton;
    pinBtn_->setObjectName("icon");
    pinBtn_->setToolTip("Закреплённые сообщения");
    connect(pinBtn_, &QPushButton::clicked, this, &MainWindow::openPinned);
    hl->addWidget(pinBtn_);
    noteBtn_ = new QPushButton;
    noteBtn_->setObjectName("icon");
    noteBtn_->setToolTip("Личная заметка к чату");
    connect(noteBtn_, &QPushButton::clicked, this, &MainWindow::openNote);
    hl->addWidget(noteBtn_);
    pl->addWidget(hdr);
    pinBar_ = new QPushButton;
    pinBar_->setObjectName("pinbar");
    pinBar_->setCursor(Qt::PointingHandCursor);
    if (mobile_) pinBar_->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
    pinBar_->hide();
    pl->addWidget(pinBar_);

    auto *mv = new MessageView;
    msgView_ = mv;
    msgView_->setMouseTracking(true);
    connect(mv, &MessageView::avatarClicked, this, [this](const MsgInfo &m) {
        // аватарка автора: человек — его профиль (в чате любой группы, а не только из контактов), канал — профиль канала, своё — свой
        const qint64 uid = m.out ? s_->myId() : m.senderUser;
        if (uid) openProfile(0, uid);
        else if (m.chatId) openProfile(m.chatId, 0);
    });
    msgView_->setModel(&s_->msgs);
    bubbles_ = new BubbleDelegate(false, this);
    bubbles_->avatarFor = [this](const MsgInfo &m, int px) {       // аватарка автора на углу пузыря
        const qint64 uid = m.out ? s_->myId() : (m.senderUser ? m.senderUser : m.chatId);
        QString name = m.out ? s_->userName(s_->myId()) : (!m.senderName.isEmpty() ? m.senderName : s_->userName(m.senderUser));
        QPixmap photo;
        const ChatInfo *c = s_->chats.find(m.chatId);
        if (!m.out && c && c->kind == "user" && !c->photoPath.isEmpty()) photo.load(c->photoPath);
        if (photo.isNull()) { const QString up = s_->userPhoto(uid); if (!up.isEmpty()) photo.load(up); }   // фото профиля автора (группы, каналы, свой)
        if (name.isEmpty() && c && !m.out) name = c->title;
        return Theme::avatar(name, uid ? uid : 7, px, photo);
    };
    msgView_->setItemDelegate(bubbles_);
    msgView_->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    msgView_->setSelectionMode(QAbstractItemView::NoSelection);
    msgView_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    msgView_->setContextMenuPolicy(Qt::CustomContextMenu);
    msgView_->setStyleSheet("QListView { background: transparent; }");
    msgView_->viewport()->setAutoFillBackground(false);
    chatList_->viewport()->setAutoFillBackground(false);
    msgView_->setResizeMode(QListView::Adjust);
    pl->addWidget(msgView_, 1);

    auto *bar = new QWidget;
    bar->setObjectName("inputBar");
    bar->setAttribute(Qt::WA_StyledBackground, true);
    auto *bl = new QHBoxLayout(bar);
    bl->setContentsMargins(mobile_ ? 8 : 16, 6, mobile_ ? 8 : 16, mobile_ ? 8 : 16);
    auto *clip = new QPushButton;
    clipBtn_ = clip;
    clip->setObjectName("icon");
    clip->setToolTip("Отправить файл или фото");
    input_ = new InputEdit;
    input_->setPlaceholderText("Сообщение");
    input_->setObjectName("bareEdit");
    input_->setFixedHeight(30);
    input_->viewport()->setAutoFillBackground(false);
    input_->installEventFilter(this);
    auto *composerBox = new QFrame;
    composerBox->setObjectName("pillBox");
    auto *cbl = new QHBoxLayout(composerBox);
    cbl->setContentsMargins(18, 7, 12, 7);
    cbl->addWidget(input_);
    sendBtn_ = new QPushButton;
    sendBtn_->setObjectName("sendSq");
    sendBtn_->setToolTip("Отправить (Enter)");
    laterBtn_ = new QPushButton;
    laterBtn_->setObjectName("icon");
    laterBtn_->setToolTip("Отправить позже…");
    bl->addWidget(composerBox, 1);
    bl->addWidget(clip);                 // скрепка — к остальным кнопкам справа от поля ввода
    bl->addWidget(laterBtn_);
    bl->addWidget(sendBtn_);
    replyBar_ = new QWidget;
    replyBar_->setObjectName("replyBar");
    replyBar_->setAttribute(Qt::WA_StyledBackground, true);
    auto *rl = new QHBoxLayout(replyBar_);
    rl->setContentsMargins(16, 6, 12, 6);
    replyLbl_ = new QLabel;
    replyLbl_->setObjectName("muted");
    auto *replyX = new QPushButton;
    replyX_ = replyX;
    replyX->setObjectName("icon");
    replyX->setToolTip("Отменить (Esc)");
    connect(replyX, &QPushButton::clicked, this, &MainWindow::clearCompose);
    rl->addWidget(replyLbl_, 1);
    rl->addWidget(replyX);
    replyBar_->hide();
    pl->addWidget(replyBar_);
    pl->addWidget(bar);
    right_->addWidget(panel);
    panelLay->addWidget(right_);
    if (mobile_) connect(right_, &QStackedWidget::currentChanged, this, [this](int i) { mobPages_->setCurrentIndex(i == 1 ? 1 : 0); if (mobHeader_) mobHeader_->setVisible(i != 1); });

    // ---- связи
    connect(chatList_->selectionModel(), &QItemSelectionModel::currentChanged, this, [this](const QModelIndex &cur) {
        if (!cur.isValid()) return;
        const ChatInfo c = cur.data(ChatModel::InfoRole).value<ChatInfo>();
        if (c.id == s_->currentChat()) return;
        openChatId(c.id);
    });
    connect(&s_->chats, &QAbstractItemModel::layoutChanged, this, [this] {      // после пересортировки оставляем открытый чат выбранным
        const int r = s_->chats.rowOf(s_->currentChat());
        if (r >= 0) {
            QSignalBlocker b(chatList_->selectionModel());
            chatList_->setCurrentIndex(proxy_->mapFromSource(s_->chats.index(r)));
        }
        if (s_->currentChat()) updateHeader(s_->currentChat());
    });
    connect(s_, &Session::chatTitleChanged, this, [this](qint64 id) { if (id == s_->currentChat()) updateHeader(id); });
    connect(sendBtn_, &QPushButton::clicked, this, &MainWindow::doSend);
    connect(input_, &InputEdit::submit, this, &MainWindow::doSend);
    connect(input_, &QPlainTextEdit::textChanged, this, &MainWindow::updateInputHeight);
    connect(clip, &QPushButton::clicked, this, &MainWindow::attach);
    connect(laterBtn_, &QPushButton::clicked, this, &MainWindow::sendLater);
    connect(input_, &QPlainTextEdit::textChanged, this, [this] { draftTimer_.start(); });

    QScrollBar *sb = msgView_->verticalScrollBar();
    connect(&s_->msgs, &QAbstractItemModel::rowsAboutToBeInserted, this, [this, sb](const QModelIndex &, int first, int) {
        prevMax_ = sb->maximum();
        prevVal_ = sb->value();
        wasAtBottom_ = prevVal_ >= prevMax_ - 8;
        insertedAtTop_ = first == 0 && s_->msgs.count() > 0;
    });
    connect(&s_->msgs, &QAbstractItemModel::rowsInserted, this, [this, sb](const QModelIndex &, int first, int last) {
        msgView_->doItemsLayout();
        const MsgInfo *m = s_->msgs.byRow(last);
        if (insertedAtTop_) {
            sb->setValue(prevVal_ + sb->maximum() - prevMax_);       // подгрузили старое — оставляем на месте то, что читали
        } else if (wasAtBottom_ || (m && m->out)) {
            scrollBottom();
        }
        Q_UNUSED(first);
    });
    connect(sb, &QScrollBar::valueChanged, this, [this](int v) { if (v < 60) s_->loadOlder(); });
    connect(s_, &Session::historyLoaded, this, [this](bool initial) { if (initial) QTimer::singleShot(0, this, [this] { msgView_->doItemsLayout(); scrollBottom(); }); });
    connect(msgView_, &QWidget::customContextMenuRequested, this, &MainWindow::messageMenu);
    connect(msgView_, &QListView::clicked, this, [this](const QModelIndex &i) {
        const MsgInfo m = i.data(MessageModel::InfoRole).value<MsgInfo>();
        if (m.photoManual && m.photoId && m.photoPath.isEmpty()) { s_->msgs.photoLoading(m.photoId); s_->downloadPhoto(m.photoId); }
    });
    connect(pinBar_, &QPushButton::clicked, this, &MainWindow::openPinned);
    connect(&s_->chats, &QAbstractItemModel::dataChanged, this, [this] { refreshExtras(); });
    connect(&s_->chats, &QAbstractItemModel::layoutChanged, this, [this] { refreshExtras(); });
}

bool MainWindow::eventFilter(QObject *o, QEvent *e) {
    if (chatList_ && o == chatList_->viewport()) {      // кружок чата можно потянуть вверх на вкладки; средняя кнопка — сразу во вкладку
        if (e->type() == QEvent::MouseButtonPress) {
            auto *me = static_cast<QMouseEvent *>(e);
            const QModelIndex ix = chatList_->indexAt(me->pos());
            railPressChat_ = (me->button() == Qt::LeftButton && ix.isValid()) ? ix.data(ChatModel::InfoRole).value<ChatInfo>().id : 0;
            railPressPos_ = me->pos();
            if (me->button() == Qt::MiddleButton && ix.isValid()) { openChatTab(ix.data(ChatModel::InfoRole).value<ChatInfo>().id); return true; }
        } else if (e->type() == QEvent::MouseMove && railPressChat_) {
            auto *me = static_cast<QMouseEvent *>(e);
            if ((me->buttons() & Qt::LeftButton) && (me->pos() - railPressPos_).manhattanLength() > QApplication::startDragDistance() + 6) {
                const qint64 id = railPressChat_;
                railPressChat_ = 0;
                const ChatInfo *c = s_->chats.find(id);
                auto *drag = new QDrag(chatList_);
                auto *mime = new QMimeData;
                mime->setData("application/x-gsg-chat", QByteArray::number(id));
                drag->setMimeData(mime);
                if (c) drag->setPixmap(Theme::avatar(c->title, c->id, 44, QPixmap(), false));
                drag->exec(Qt::CopyAction);
                return true;
            }
        } else if (e->type() == QEvent::MouseButtonRelease) railPressChat_ = 0;
    }
    if (hdrTitle_ && o == hdrTitle_ && e->type() == QEvent::Resize && s_->currentChat()) QTimer::singleShot(0, this, [this] { if (s_->currentChat()) updateHeader(s_->currentChat()); });
    if (callLabel_ && (o == right_ || o == callLabel_->parentWidget()) && e->type() == QEvent::Resize) updateCallLabel();      // места стало больше/меньше — подпись кнопки «голосовой чат» короче/длиннее
    if ((o == search_ || o == input_) && (e->type() == QEvent::FocusIn || e->type() == QEvent::FocusOut)) {      // рамка «пилюли» светится акцентом, пока в ней печатают
        if (auto *box = qobject_cast<QWidget *>(o->parent())) {
            box->setProperty("focus", e->type() == QEvent::FocusIn);
            box->style()->unpolish(box);
            box->style()->polish(box);
        }
    }
    if (o == search_) {
        if (e->type() == QEvent::KeyPress && static_cast<QKeyEvent *>(e)->key() == Qt::Key_Escape) { search_->clear(); return true; }
        if (e->type() == QEvent::FocusOut)
            QTimer::singleShot(220, this, [this] { if (!searchPop_->underMouse() && !search_->hasFocus()) searchPop_->hide(); });
    }
    if (e->type() == QEvent::MouseButtonRelease && (o == hdrAvatar_ || o == hdrTitle_ || o == hdrSub_) && s_->currentChat()) {
        openProfile(s_->currentChat(), 0);
        return true;
    }
    return QMainWindow::eventFilter(o, e);
}

void MainWindow::mobileBack() {
    if (!mobile_ || right_->currentIndex() == 0) return;
    saveDraft();
    s_->closeChat();
    shownChat_ = 0;
    right_->setCurrentIndex(0);
}

void MainWindow::keyPressEvent(QKeyEvent *e) {
    if (mobile_ && (e->key() == Qt::Key_Back || e->key() == Qt::Key_Escape) && right_ && right_->currentIndex() == 1) { mobileBack(); return; }
    QMainWindow::keyPressEvent(e);
}

int MainWindow::growFor(int w) {
    if (isMaximized() || isFullScreen()) return 0;
    const QRect av = screen() ? screen()->availableGeometry() : QRect(0, 0, 1920, 1080);
    const int nw = qMin(width() + w, av.width());
    const int d = nw - width();
    if (d <= 0) return 0;
    QRect g = geometry();
    int left = g.left();
    if (left + nw > av.right() + 1) left = qMax(av.left(), av.right() + 1 - nw);
    setGeometry(left, g.top(), nw, g.height());
    return d;
}

void MainWindow::shrinkBy(int d) {
    if (d <= 0 || isMaximized() || isFullScreen()) return;
    resize(qMax(minimumWidth(), width() - d), height());
}

void MainWindow::openProfile(qint64 chatId, qint64 userId) {
    // профиль выезжает справа колонкой (как панель своего профиля слева) — чат остаётся рабочим
    auto *d = new ProfileDialog(s_, chatId, userId);
    if (mobile_) {
        d->setAttribute(Qt::WA_DeleteOnClose);
        connect(d, &ProfileDialog::writeTo, this, [this, d](qint64 uid) { d->close(); s_->openUser(uid); });
        connect(d, &ProfileDialog::openChat, this, [this, d](qint64 id) { d->close(); openChatId(id); });
        connect(d, &ProfileDialog::openSettings, this, [this, d] { d->close(); openSettings(); });
        d->showMaximized();
        return;
    }
    d->setEmbedded();
    connect(d, &ProfileDialog::writeTo, this, [this](qint64 uid) { s_->openUser(uid); });
    connect(d, &ProfileDialog::openChat, this, &MainWindow::openChatId);
    connect(d, &ProfileDialog::openSettings, this, &MainWindow::openSettings);
    if (!side_->isOpen()) rightGrown_ = growFor(372 + 16);
    side_->showContent(d);
}

void MainWindow::rebuildFolderTabs() {
    QSignalBlocker b(folderBar_);
    const int keep = folderBar_->currentIndex() > 0 ? folderBar_->tabData(folderBar_->currentIndex()).toInt() : 0;
    while (folderBar_->count()) folderBar_->removeTab(0);
    folderBar_->addTab("Все");
    int sel = 0;
    for (const Session::FolderInfo &f : s_->folders) {
        const int i = folderBar_->addTab(f.name.isEmpty() && f.emojiId ? QStringLiteral(" ") : f.name);
        folderBar_->setTabData(i, f.id);
        if (f.emojiId) {
            const QPixmap pm = EmojiCache::pixmap(f.emojiId, 16);
            if (!pm.isNull()) folderBar_->setTabIcon(i, QIcon(pm));
        }
        if (f.id == keep) sel = i;
    }
    folderBar_->setCurrentIndex(sel);
    folderBar_->setVisible(!s_->folders.isEmpty());
    if (folderShelf_) folderShelf_->setVisible(!s_->folders.isEmpty());
    proxy_->setFolder(sel > 0 ? keep : 0);
}

void MainWindow::openChatId(qint64 id) {
    const ChatInfo *c = s_->chats.find(id);
    if (!c) return;
    saveDraft();
    clearCompose();
    bubbles_->setGroup(c->kind == "group" || c->kind == "channel");
    typingText_.clear();
    updateHeader(id);
    syncTabToChat(id);
    right_->setCurrentIndex(1);
    pinBar_->hide();
    shownChat_ = id;
    s_->openChat(id);
    input_->setPlainText(Prefs::i().draft(id));
    input_->moveCursor(QTextCursor::End);
    refreshExtras();
    input_->setFocus();
}

void MainWindow::showCompose(const QString &label) {
    replyLbl_->setText(QFontMetrics(replyLbl_->font()).elidedText(label, Qt::ElideRight, 560));
    replyBar_->show();
    input_->setFocus();
}

void MainWindow::clearCompose() {
    const bool wasEdit = editing_ != 0;
    replyTo_ = editing_ = 0;
    if (replyBar_) replyBar_->hide();
    if (wasEdit) input_->clear();
}

void MainWindow::updateHeader(qint64 id) {
    ChatInfo *c = s_->chats.find(id);
    if (!c) return;
    QPixmap photo;
    if (!c->photoPath.isEmpty()) photo.load(c->photoPath);
    hdrAvatar_->setPixmap(Theme::avatar(c->title, c->id, 40, photo, c->online));
    {
        const int room = qMax(60, (hdrTitle_->parentWidget() ? hdrTitle_->width() : 300) - 4);
        const QString shown = QFontMetrics(hdrTitle_->font()).elidedText(c->title, Qt::ElideRight, qMax(60, room - 14));
        hdrTitle_->setText("<span style='color:#F5C542'>/</span> " + shown.toHtmlEscaped());
        hdrTitle_->setToolTip(c->title);
    }
    if (id == s_->currentChat() && !typingText_.isEmpty()) { hdrSub_->setText(typingText_); return; }
    hdrSub_->setText(c->online ? "в сети" : c->kind == "channel" ? "канал" : c->kind == "group" ? "группа" : c->kind == "secret" ? "секретный чат" : "личная переписка");
}

void MainWindow::scrollBottom() {
    // высота пузырей считается по мере раскладки списка — прокручиваем сразу и ещё раз чуть позже, когда размеры устоялись
    auto go = [this] { msgView_->doItemsLayout(); msgView_->verticalScrollBar()->setValue(msgView_->verticalScrollBar()->maximum()); };
    go();
    QTimer::singleShot(60, this, go);
}

void MainWindow::updateInputHeight() {
    const int h = int(input_->document()->size().height()) + 6;
    input_->setFixedHeight(qBound(30, h, 130));
}

void MainWindow::doSend() {
    const QString t = input_->toPlainText().trimmed();
    if (t.isEmpty()) return;
    if (editing_) { s_->editMessage(editing_, t); editing_ = 0; replyBar_->hide(); input_->clear(); return; }
    if (replyTo_) { s_->sendReplyText(replyTo_, t); replyTo_ = 0; replyBar_->hide(); input_->clear(); return; }
    s_->sendText(t);
    input_->clear();
}

void MainWindow::attach() {
    if (!s_->currentChat()) return;
    const QStringList files = QFileDialog::getOpenFileNames(this, "Отправить файл или фото");
    for (const QString &f : files) s_->sendFile(f);
}

void MainWindow::showAbout() {
    QMessageBox::about(this, "О программе",
        QString("<b>Ghost Shell Gram</b> %1<br><br>Лёгкий неофициальный клиент Telegram: только переписка, без историй, Premium и магазинов стикеров.<br><br>"
                "Не связан с Telegram FZ-LLC. Работает на открытой библиотеке TDLib.<br>Сделано нейросетью.").arg(GSG_VERSION));
}

void MainWindow::editProxy() {
    ProxyDialog d(this);
    if (d.exec() != QDialog::Accepted) return;
    Session::saveProxy(d.proxy());
    s_->applyProxy(d.proxy());
}

void MainWindow::openRow(int row) {
    const QModelIndex i = proxy_->index(row, 0);
    chatList_->setCurrentIndex(i);
}

MainWindow::~MainWindow() { g_openTab = nullptr; }

// ---- вкладки сверху ----
void MainWindow::openInTab(QWidget *w, const QString &title) {
    if (!w) return;
    const int old = tabs_->indexOfPage(w);
    if (old > 0) { tabs_->setCurrentIndex(old); return; }
    w->setParent(nullptr);
    w->setWindowFlags(Qt::Widget);
    pages_->addWidget(w);
    const int i = tabs_->addPageTab(w, title);
    if (auto *dlg = qobject_cast<QDialog *>(w))
        connect(dlg, &QDialog::finished, this, [this, w] { const int k = tabs_->indexOfPage(w); if (k > 0) closeTabAt(k); });
    QPointer<TabStrip> ts(tabs_);
    connect(w, &QObject::destroyed, this, [this, w, ts] {
        if (!ts) return;                            // главное окно закрывается: полоса вкладок уже удалена
        const int k = tabs_->indexOfPage(w);
        if (k > 0) { QSignalBlocker b(tabs_); tabs_->removeTab(k); tabs_->setCurrentIndex(0); pages_->setCurrentIndex(0); }
    });
    w->show();
    tabs_->setCurrentIndex(i);
}

void MainWindow::openChatTab(qint64 chatId) {
    const ChatInfo *c = s_->chats.find(chatId);
    if (!c) return;
    int i = tabs_->indexOfChat(chatId);
    if (i < 0) i = tabs_->addChatTab(chatId, c->title);
    tabs_->setCurrentIndex(i);
}

// «+» как в браузере: что открыть в новой вкладке. Самые свежие чаты — одним нажатием; ещё второй аккаунт и настройки.
void MainWindow::newTabMenu(const QPoint &global) {
    QMenu menu;
    const QVector<ChatInfo> snap = s_->chats.snapshot();
    QVector<qint64> ids;
    int shown = 0;
    for (const ChatInfo &c : snap) {
        if (c.id <= 0 && c.title.isEmpty()) continue;
        if (tabs_->indexOfChat(c.id) >= 0) continue;                    // уже во вкладке
        QAction *a = menu.addAction(Icons::icon("chat", 16, Theme::muted()), QFontMetrics(menu.font()).elidedText(c.title.isEmpty() ? QStringLiteral("Чат") : c.title, Qt::ElideRight, 260));
        a->setData(qlonglong(c.id));
        if (++shown >= 10) break;
    }
    if (shown == 0) menu.addAction("Чатов пока нет")->setEnabled(false);
    menu.addSeparator();
    QAction *acc = menu.addAction(Icons::icon("user", 16, Theme::muted()), "Другой аккаунт…");
    QAction *set = menu.addAction(Icons::icon("gear", 16, Theme::muted()), "Настройки");
    QAction *pick = popup(menu, global);
    if (!pick) return;
    if (pick == acc) { newAccount(); return; }
    if (pick == set) { openSettings(); return; }
    const qint64 id = pick->data().toLongLong();
    if (id) openChatTab(id);
}

void MainWindow::closeTabAt(int i) {
    if (i <= 0 || i >= tabs_->count()) return;
    const QVariant d = tabs_->tabData(i);
    QWidget *w = TabStrip::pageOf(d);
    const bool wasCurrent = tabs_->currentIndex() == i;
    {
        QSignalBlocker b(tabs_);
        tabs_->removeTab(i);
        if (w) {
            QObject::disconnect(w, &QObject::destroyed, this, nullptr);
            pages_->removeWidget(w);
            w->hide();
            if (!w->testAttribute(Qt::WA_DeleteOnClose)) w->deleteLater(); else w->deleteLater();
        }
    }
    if (wasCurrent) { tabs_->setCurrentIndex(0); pages_->setCurrentIndex(0); }
}

void MainWindow::tearOffTab(int i, const QPoint &globalPos) {
    QWidget *w = TabStrip::pageOf(tabs_->tabData(i));
    if (!w) return;
    const QString title = tabs_->tabText(i);
    {
        QSignalBlocker b(tabs_);
        QObject::disconnect(w, &QObject::destroyed, this, nullptr);
        if (auto *dlg = qobject_cast<QDialog *>(w)) QObject::disconnect(dlg, &QDialog::finished, this, nullptr);
        tabs_->removeTab(i);
        pages_->removeWidget(w);
    }
    tabs_->setCurrentIndex(0);
    pages_->setCurrentIndex(0);
    auto *host = new FloatHost(w, title);
    connect(host, &FloatHost::dockBack, this, [this](QWidget *c, const QString &t) { openInTab(c, t); });
    host->move(globalPos - QPoint(host->width() / 2, 14));
    host->show();
    host->raise();
}

// Вкладка чата подсвечивается, когда открыт её чат; иначе горит «Чаты».
void MainWindow::syncTabToChat(qint64 chatId) {
    if (!tabs_ || pages_->currentIndex() != 0) return;
    const int k = tabs_->indexOfChat(chatId);
    QSignalBlocker b(tabs_);
    tabs_->setCurrentIndex(k > 0 ? k : 0);
}

void MainWindow::closeEvent(QCloseEvent *e) {
    SingleInstance::closing();
    for (auto *p : findChildren<QProcess *>()) {    // вложенные аккаунты закрываем вместе с окном
        if (p->state() == QProcess::NotRunning) continue;
        p->write("q\n");
        p->closeWriteChannel();
        if (!p->waitForFinished(5000)) p->kill();
    }
    saveDraft();
    s_->shutdown();
    e->accept();
}

void MainWindow::changeEvent(QEvent *e) {
    if (e->type() == QEvent::ActivationChange) s_->setActive(isActiveWindow());
    if (e->type() == QEvent::WindowStateChange && shell_ && titleBar_) {
        shell_->setMaximizedLook(!embedded_ && (isMaximized() || isFullScreen()));
        titleBar_->syncState();
    }
    QMainWindow::changeEvent(e);
}

QString MainWindow::baseTitle() const {
    return Prefs::profile() == "main" ? QString("Ghost Shell Gram") : "Ghost Shell Gram · " + Prefs::profile();
}

void MainWindow::saveDraft() {
    if (shownChat_) Prefs::i().setDraft(shownChat_, input_->toPlainText());
}

// Внешний вид поменяли в настройках: перерисовываем всё сразу.
void MainWindow::applyLook() {
    qApp->setStyleSheet(Theme::styleSheet());
    if (titleBar_) titleBar_->syncState();
    if (shell_) shell_->update();
    ghostBtn_->setProperty("on", Prefs::i().ghost());
    ghostBtn_->style()->unpolish(ghostBtn_);
    ghostBtn_->style()->polish(ghostBtn_);
    refreshButtonIcons();
    msgView_->doItemsLayout();
    chatList_->doItemsLayout();
    msgView_->viewport()->update();
    chatList_->viewport()->update();
    chatsPage_->update();
    if (drawer_) { drawer_->panel()->refreshLook(); drawer_->update(); }
    if (s_->currentChat()) updateHeader(s_->currentChat());
    refreshExtras();
}

// Кнопки шапки: «Прочитано» (когда само не отмечается), цвет значка заметки.
// Первый вызов выполняется сразу, а частые следующие (приходят пачкой при каждом обновлении чатов) склеиваются в один через 200 мс
void MainWindow::refreshExtras() {
    if (!extrasTimer_) {
        extrasTimer_ = new QTimer(this);
        extrasTimer_->setSingleShot(true);
        connect(extrasTimer_, &QTimer::timeout, this, [this] { extrasLast_.restart(); refreshExtrasNow(); });
    }
    if (!extrasLast_.isValid() || extrasLast_.elapsed() > 200) {
        if (extrasTimer_->isActive()) extrasTimer_->stop();
        extrasLast_.restart();
        refreshExtrasNow();
        return;
    }
    if (!extrasTimer_->isActive()) extrasTimer_->start(200);
}

void MainWindow::refreshExtrasNow() {
    const bool inChat = s_->currentChat() != 0;
    readBtn_->setVisible(inChat && !Prefs::i().autoRead() && s_->unreadHere() > 0);
    const bool noteOn = inChat && Prefs::i().hasNote(s_->currentChat());
    if (noteBtn_->property("on").toBool() != noteOn || !noteBtn_->property("on").isValid()) {
        noteBtn_->setProperty("on", noteOn);
        noteBtn_->style()->unpolish(noteBtn_);          // перечитывание таблицы стилей дорогое — только когда состояние кнопки правда поменялось
        noteBtn_->style()->polish(noteBtn_);
    }
    const QString sig = QString("%1|%2|%3|%4|%5|%6|%7").arg(Theme::muted().name(), Theme::accent().name(), Theme::text().name(), Theme::onAccent().name()).arg(Prefs::i().ghost()).arg(noteOn).arg(Prefs::i().light());
    if (sig != iconSig_) { iconSig_ = sig; refreshButtonIcons(); }
    static_cast<SelfAvatar *>(selfBtn_)->setIdentity(s_->userName(s_->myId()), s_->myId(), s_->userPhoto(s_->myId()));
    if (mobSelf_) static_cast<MobAvatar *>(mobSelf_)->setIdentity(s_->userName(s_->myId()), s_->myId(), s_->userPhoto(s_->myId()));
    updateCallLabel();
}

// Панель профиля выезжает слева по нажатию на аватар, убирается кнопкой «✕» на карточке ника; пока она открыта, аватар с шестерёнкой спрятан (в панели он уже есть); остальной экран сдвигается, всё остаётся рабочим.
void MainWindow::toggleProfileDrawer(bool open) {
    if (!drawer_) return;
    if (open && !drawer_->isOpen()) leftGrown_ = growFor(274 + 16);
    if (selfAv_) selfAv_->setVisible(!open);      // в панели уже есть тот же аватар — второй раз не показываем
    drawer_->setOpen(open);
}

// Значки кнопок рисуются кодом (а не смайликами системного шрифта): одного цвета с темой, при наведении — цвет акцента.
void MainWindow::refreshButtonIcons() {
    auto set = [](QPushButton *b, const QString &name, int px, const QColor &normal, const QColor &hover) {
        if (!b) return;
        QIcon ic;
        ic.addPixmap(Icons::pixmap(name, px, normal), QIcon::Normal);
        ic.addPixmap(Icons::pixmap(name, px, hover), QIcon::Active);
        b->setIcon(ic);
        b->setIconSize(QSize(px, px));
    };
    const QColor n = Theme::muted(), a = Theme::accent();
    set(newBtn_, "edit", 18, Theme::text(), a);
    set(railPlus_, "plus", 26, n, a);
    set(ghostBtn_, "ghost", 20, Prefs::i().ghost() ? a : Theme::text(), a);
    set(pinBtn_, "pin", 20, n, a);
    set(noteBtn_, "note", 20, (s_->currentChat() && Prefs::i().hasNote(s_->currentChat())) ? a : n, a);
    set(clipBtn_, "attach", 21, n, a);
    set(laterBtn_, "clock", 21, n, a);
    set(replyX_, "close", 16, n, a);
    set(readBtn_, "check", 14, Theme::text(), a);
    set(relockBtn_, "lock", 14, Theme::text(), a);
    if (sendBtn_) { sendBtn_->setIcon(Icons::icon("send", 22, Theme::onAccent())); sendBtn_->setIconSize(QSize(22, 22)); }
}

void MainWindow::updateCallLabel() {
    if (!callLabel_ || !hdrTitle_ || !hdrSub_) return;
    if (mobile_) { callLabel_->hide(); return; }
    const Session::CallInfo c = s_->call();
    if (!s_->currentChat() || c.chatId != s_->currentChat() || !c.active) { callLabel_->hide(); return; }
    // надпись короче, когда места мало (открыты панели слева и справа, узкое окно): иначе кнопка обрезается по краю
    QWidget *hdr = callLabel_->parentWidget();
    // свободно под кнопку: шапка минус поля, минимальная плашка с названием (150), кнопки справа и промежутки
    int right = 0, n = 1;
    for (QWidget *w : {static_cast<QWidget *>(readBtn_), static_cast<QWidget *>(pinBtn_), static_cast<QWidget *>(noteBtn_)})
        if (w && !w->isHidden()) { right += qMax(w->sizeHint().width(), 34); ++n; }
    const int avail = (hdr ? hdr->width() : 900) - 32 - 150 - right - 10 * (n + 1);
    QString rec;
    if (c.recording) {
        const qint64 sec = QDateTime::currentSecsSinceEpoch() - c.recSince;
        rec = QString("%1:%2:%3").arg(sec / 3600).arg((sec / 60) % 60, 2, 10, QChar('0')).arg(sec % 60, 2, 10, QChar('0'));
    }
    const QString opts[] = {
        QString("Войти в голосовой чат  ·  %1").arg(c.people) + (rec.isEmpty() ? QString() : "  ·  запись " + rec),
        QString("Голосовой чат  ·  %1").arg(c.people) + (rec.isEmpty() ? QString() : "  ·  " + rec),
        QString("Голос  ·  %1").arg(c.people)};
    QString t = opts[2];
    for (const QString &o : opts)
        if (callLabel_->fontMetrics().horizontalAdvance(o) + 56 <= avail) { t = o; break; }
    if (callLabel_->fontMetrics().horizontalAdvance(t) + 56 > avail) { callLabel_->hide(); return; }      // совсем мало места — кнопку не рисуем вместо наложения на соседние
    callLabel_->setText(t);
    callLabel_->show();
}

void MainWindow::toggleGhost() {
    Prefs::i().setGhost(!Prefs::i().ghost());
    refreshButtonIcons();
    statusBar()->showMessage(Prefs::i().ghost() ? "Режим «Призрак» включён: вас не видно «в сети», сообщения не отмечаются прочитанными"
                                                : "Режим «Призрак» выключен", 6000);
}

// Уведомление о новом сообщении: только когда окно не в фокусе или открыт другой чат; без звука и текста — как выбрано в настройках.
void MainWindow::onIncoming(qint64 chat, const QString &title, const QString &text, bool muted) {
    Prefs &P = Prefs::i();
    if (!P.notify() || muted || P.ghost()) return;
    if (isActiveWindow() && chat == s_->currentChat()) return;
    const bool secret = P.isHidden(chat) && !P.revealed();     // скрытый чат: ни названия, ни текста
    if (P.notifySound()) QApplication::beep();
#ifndef Q_OS_ANDROID
    const QString head = secret ? QString("Ghost Shell Gram") : (title.isEmpty() ? QString("Новое сообщение") : title);
    const QString body = (secret || !P.notifyText() || text.isEmpty()) ? QString("Новое сообщение") : text.left(160);
    // Если запущен Ghost Shell Launcher (он живёт в трее), уведомление показывает он — все уведомления приходят из одного места
    if (NotifyHub::send("gram", head, body, "gram")) return;
    if (!tray_) return;
    tray_->showMessage(head, body, QSystemTrayIcon::NoIcon, 6000);
#else
    Q_UNUSED(secret);
#endif
}

void MainWindow::setEmbedded() {
    embedded_ = true;
    g_openTab = nullptr;                        // окна открываются обычными диалогами: своей полосы вкладок тут нет
    if (titleBar_) titleBar_->hide();
    if (shell_) shell_->setMaximizedLook(true);
    tabs_->hide();
}

void MainWindow::openSettings() {
    static QPointer<SettingsDialog> open;          // одно окно настроек: повторное нажатие просто возвращает к нему
    if (open) { if (tabs_->indexOfPage(open) > 0) openInTab(open, "Настройки"); else { open->raise(); open->activateWindow(); } return; }
    auto *d = new SettingsDialog(s_, this);
    d->setAttribute(Qt::WA_DeleteOnClose);
    open = d;
    presentPanel(d, "Настройки");
}

void MainWindow::quickSwitch() {
    if (root_->currentWidget() != chatsPage_) return;
    QuickSwitcher d(s_->chats.snapshot(), this);
    if (d.exec() != QDialog::Accepted || !d.chosen()) return;
    const int r = s_->chats.rowOf(d.chosen());
    if (r < 0) return;
    const QModelIndex i = proxy_->mapFromSource(s_->chats.index(r));
    if (i.isValid()) chatList_->setCurrentIndex(i);
    else {          // чат не виден в текущем поиске: сбросим поиск и откроем
        search_->clear();
        const QModelIndex j = proxy_->mapFromSource(s_->chats.index(r));
        if (j.isValid()) chatList_->setCurrentIndex(j);
    }
}

void MainWindow::openNote() {
    const qint64 id = s_->currentChat();
    if (!id) return;
    ChatInfo *c = s_->chats.find(id);
    NoteDialog d(c ? c->title : QString(), Prefs::i().note(id), this);
    if (d.exec() == QDialog::Accepted) { Prefs::i().setNote(id, d.text()); refreshExtras(); }
}

void MainWindow::openPinned() {
    if (!s_->currentChat()) return;
    auto *conn = new QMetaObject::Connection;
    *conn = connect(s_, &Session::pinnedList, this, [this, conn](const QVector<MsgInfo> &list) {
        disconnect(*conn);
        delete conn;
        auto *d = new PinnedDialog(list, [this](qint64 u) { return s_->userName(u); }, this);
        d->setAttribute(Qt::WA_DeleteOnClose);
        presentPanel(d, "Закреплённые");
    });
    s_->loadPinnedAll();
}

void MainWindow::sendLater() {
    const QString t = input_->toPlainText().trimmed();
    if (!s_->currentChat()) return;
    if (t.isEmpty()) { statusBar()->showMessage("Сначала напишите сообщение, потом выберите время", 4000); return; }
    ScheduleDialog d(this);
    if (d.exec() != QDialog::Accepted) return;
    s_->sendTextAt(t, d.when());
    input_->clear();
}

void MainWindow::newAccount() {
    bool ok = false;
    const QString name = QInputDialog::getText(this, "Другой аккаунт",
        "Короткое имя для нового окна (латиница, цифры, - и _).\nДля него откроется отдельное окно со своим входом, настройками и чатами.",
        QLineEdit::Normal, "second", &ok).trimmed();
    if (!ok || name.isEmpty()) return;
    if (!Prefs::validProfile(name) || name == "main") { QMessageBox::warning(this, "Другой аккаунт", "Имя должно быть из латиницы, цифр, - и _ (до 20 знаков), и не «main»."); return; }
    openAccountTab(name);
}

// Второй аккаунт открывается вкладкой этого же окна: запускаем ещё один Gram со своим профилем (свои данные и вход),
// он сообщает номер своего окна, и мы встраиваем его в страницу. Вкладку можно вытащить в отдельное окно, как остальные.
// Если встроить нельзя (например, Wayland) — остаётся обычное отдельное окно.
void MainWindow::openAccountTab(const QString &name) {
    const QString plat = QGuiApplication::platformName();
    const bool canEmbed = plat == "windows" || plat == "xcb";
    QStringList args{"--profile", name};
    if (s_->isMock()) args << "--mock";
    if (!canEmbed) { QProcess::startDetached(QCoreApplication::applicationFilePath(), args); return; }
    args << "--embed";
    auto *page = new QWidget;
    auto *lay = new QVBoxLayout(page);
    lay->setContentsMargins(0, 0, 0, 0);
    auto *wait = new QLabel("Запускаю аккаунт «" + name + "»…");
    wait->setAlignment(Qt::AlignCenter);
    wait->setObjectName("muted");
    lay->addWidget(wait);
    auto *proc = new QProcess(this);                // живёт, пока окно Gram: закрытие вкладки просит аккаунт закрыться по-хорошему
    proc->setProgram(QCoreApplication::applicationFilePath());
    proc->setArguments(args);
    QPointer<QWidget> pg(page);
    connect(proc, &QProcess::readyReadStandardOutput, page, [proc, page, lay, wait] {
        while (proc->canReadLine()) {
            const QByteArray line = proc->readLine().trimmed();
            if (!line.startsWith("GSG_WID ")) continue;
            const WId wid = WId(line.mid(8).toULongLong());
            QWindow *fw = wid ? QWindow::fromWinId(wid) : nullptr;
            if (!fw) continue;
            wait->hide();
            QWidget *cont = QWidget::createWindowContainer(fw, page);
            cont->setFocusPolicy(Qt::StrongFocus);
            lay->addWidget(cont, 1);
        }
    });
    connect(proc, &QProcess::finished, this, [pg, proc](int, QProcess::ExitStatus) {
        proc->deleteLater();
        if (!pg) return;
        QWidget *w = pg->window();                  // вытащена в своё окно — закрываем его, иначе убираем вкладку
        if (w && qobject_cast<QMainWindow *>(w) == nullptr) w->close(); else pg->deleteLater();
    });
    connect(page, &QObject::destroyed, proc, [proc] {
        if (proc->state() == QProcess::NotRunning) return;
        proc->write("q\n");                        // аккаунт читает это и закрывается как обычно (данные сохраняются)
        proc->closeWriteChannel();
        QTimer::singleShot(6000, proc, [proc] { if (proc->state() != QProcess::NotRunning) proc->kill(); });
    });
    proc->start();
    openInTab(page, "Аккаунт · " + name);
}

void MainWindow::runEmbedTest(const QString &dir) {
    QDir().mkpath(dir);
    auto grab = [this, dir](const QString &n) { if (QScreen *sc = QGuiApplication::primaryScreen()) sc->grabWindow(0).save(dir + "/" + n); };
    QTimer::singleShot(500, this, [this] { login_->phone->setText("+7 900 123 45 67"); login_->phoneBtn->click(); });
    QTimer::singleShot(1500, this, [this] { login_->code->setText("00000"); login_->codeBtn->click(); });
    QTimer::singleShot(2500, this, [this] { login_->code->setText("11111"); login_->codeBtn->click(); });
    QTimer::singleShot(3500, this, [this] { login_->pass->setText("pass"); login_->passBtn->click(); });
    QTimer::singleShot(5200, this, [this, grab] { grab("embed0-chats.png"); openSettings(); });
    QTimer::singleShot(6500, this, [grab] { grab("embed0b-settings-tab.png"); });
    QTimer::singleShot(7000, this, [this] { openAccountTab("second"); });
    QTimer::singleShot(14000, this, [grab] { grab("embed1-account-tab.png"); });
    QTimer::singleShot(14500, this, [this] { const int i = tabs_->count() - 1; if (i > 0) tearOffTab(i, mapToGlobal(QPoint(300, 260))); });
    QTimer::singleShot(17500, this, [grab] { grab("embed2-floating.png"); });
    QTimer::singleShot(18000, this, [this] { for (auto *w : QApplication::topLevelWidgets()) if (w != this && w->isVisible()) w->close(); });
    QTimer::singleShot(21000, this, [] { qApp->quit(); });
}

QAction *MainWindow::popup(QMenu &menu, const QPoint &global) {
    return mobile_ ? sheetExec(&menu, this) : menu.exec(global);
}

// Телефон: меню аккаунта выезжает слева (как в Telegram): шапка с аватаром, именем и номером, ниже крупные пункты со значками.
void MainWindow::openMobileMenu() {
    QMenu m;
    const QColor c = Theme::text();
    m.addAction(Icons::icon("user", 24, c), "Мой профиль", this, [this] { openProfile(0, s_->myId()); });
    m.addAction(Icons::icon("file", 24, c), "Папки с чатами", this, [this] { showFolders(s_, this); });
    m.addAction(Icons::icon("gear", 24, c), "Настройки", this, &MainWindow::openSettings);
    m.addAction(Icons::icon("device", 24, c), "Прокси", this, &MainWindow::editProxy);
    m.addAction(Icons::icon("info", 24, c), "О программе", this, &MainWindow::showAbout);
    m.addSeparator();
    m.addAction(Icons::icon("exit", 24, c), "Выйти из аккаунта", this, [this] {
        if (QMessageBox::question(this, "Выход", "Выйти из аккаунта на этом телефоне?") == QMessageBox::Yes) s_->logOut();
    });
    SheetHeader h;
    h.name = s_->userName(s_->myId());
    if (h.name.isEmpty()) h.name = s_->myName();
    h.sub = s_->myPhone().isEmpty() ? QString() : "+" + s_->myPhone();
    if (!s_->myUsername().isEmpty()) h.sub += (h.sub.isEmpty() ? "" : "  ·  ") + QStringLiteral("@") + s_->myUsername();
    QPixmap ph;
    if (!s_->userPhoto(s_->myId()).isEmpty()) ph.load(s_->userPhoto(s_->myId()));
    h.avatar = Theme::avatar(h.name.isEmpty() ? QStringLiteral("…") : h.name, s_->myId() ? s_->myId() : 7, 64, ph, false);
    if (QAction *a = sheetExec(&m, this, &h)) a->trigger();
}

void MainWindow::chatMenu(const QPoint &pos) {
    auto *lv = qobject_cast<QListView *>(sender());
    auto *pl = qobject_cast<PhoneList *>(sender());
    QModelIndex i;
#ifdef GSG_QUICK_LIST
    if (auto *ql = qobject_cast<QuickChatList *>(sender())) i = ql->indexAt(pos);
    else
#endif
    i = pl ? pl->indexAt(pos) : (lv ? lv : chatList_)->indexAt(pos);
    if (!i.isValid()) return;
    const ChatInfo c = i.data(ChatModel::InfoRole).value<ChatInfo>();
    QMenu menu;
    QAction *tabA = menu.addAction("Открыть во вкладке");
    menu.addSeparator();
    QAction *pinA = menu.addAction(c.pinned ? "Открепить" : "Закрепить");
    QAction *muteA = menu.addAction(c.muted ? "Включить звук" : "Заглушить");
    QAction *unreadA = menu.addAction(c.unread > 0 ? "Отметить прочитанным" : "Отметить непрочитанным");
    QAction *archA = menu.addAction("В архив");
    menu.addSeparator();
    QAction *clearA = menu.addAction("Очистить историю");
    QAction *leaveA = menu.addAction(c.kind == "group" || c.kind == "channel" ? "Покинуть" : "Удалить чат");
    menu.addSeparator();
    QAction *hide = nullptr, *unhide = nullptr;
    if (Prefs::i().isHidden(c.id)) unhide = menu.addAction("Вернуть из скрытых");
    else hide = menu.addAction("Скрыть чат (по коду)");
    QAction *chosen = popup(menu, (pl ? static_cast<QWidget *>(pl) : chatList_->viewport())->mapToGlobal(pos));
    if (chosen && chosen == tabA) { openChatTab(c.id); return; }
    if (!chosen) return;
    if (chosen == pinA) { s_->setChatPinned(c.id, !c.pinned); return; }
    if (chosen == muteA) { s_->setChatMuted(c.id, !c.muted); return; }
    if (chosen == unreadA) {
        if (c.unread > 0) { if (c.id == s_->currentChat()) s_->markReadNow(); else s_->markChatUnread(c.id, false); }
        else s_->markChatUnread(c.id, true);
        return;
    }
    if (chosen == archA) { s_->archiveChat(c.id); return; }
    if (chosen == clearA) {
        if (QMessageBox::question(this, "Очистить историю", "Очистить историю этого чата у вас?") == QMessageBox::Yes) s_->clearHistory(c.id);
        return;
    }
    if (chosen == leaveA) {
        if (QMessageBox::question(this, c.kind == "group" || c.kind == "channel" ? "Покинуть" : "Удалить чат",
                QString("%1 «%2»?").arg(c.kind == "group" || c.kind == "channel" ? "Покинуть" : "Удалить чат").arg(c.title)) == QMessageBox::Yes) s_->leaveChat(c.id);
        return;
    }
    if (chosen == hide) {
        if (!Prefs::i().hasCode()) {
            bool ok = false;
            const QString code = QInputDialog::getText(this, "Скрытые чаты",
                "Придумайте код (минимум 3 знака). Чтобы показать скрытые чаты, введите его в поле поиска.\nЭто прячет чат в программе, но не шифрует переписку на диске.",
                QLineEdit::Password, QString(), &ok);
            if (!ok) return;
            if (code.size() < 3) { QMessageBox::warning(this, "Скрытые чаты", "Код слишком короткий."); return; }
            Prefs::i().setCode(code);
        }
        Prefs::i().setHidden(c.id, true);
        Prefs::i().setRevealed(false);
    } else if (chosen == unhide) {
        Prefs::i().setHidden(c.id, false);
    }
}

void MainWindow::forwardTo(const MsgInfo &m) {
    QVector<ChatInfo> list = s_->chats.snapshot();
    QStringList names;
    for (const ChatInfo &c : list) names << c.title;
    if (names.isEmpty()) return;
    bool ok = false;
    const QString pick = QInputDialog::getItem(this, "Переслать", "Куда переслать сообщение:", names, 0, false, &ok);
    if (!ok) return;
    const int i = names.indexOf(pick);
    if (i >= 0) s_->forwardMessage(list[i].id, m.id);
}

void MainWindow::messageMenu(const QPoint &pos) {
    const QModelIndex i = msgView_->indexAt(pos);
    if (!i.isValid()) return;
    const MsgInfo m = i.data(MessageModel::InfoRole).value<MsgInfo>();
    ChatInfo *c = s_->chats.find(s_->currentChat());
    QMenu menu;
    QAction *reply = menu.addAction("Ответить");
    QAction *copy = menu.addAction("Копировать текст");
    QAction *edit = (m.out && !m.pending && !m.failed && !m.photoId) ? menu.addAction("Изменить") : nullptr;
    QAction *fwd = menu.addAction("Переслать…");
    QAction *pin = menu.addAction("Закрепить");
    QAction *unpin = menu.addAction("Открепить");
    QAction *del = menu.addAction(m.out ? "Удалить у всех" : "Удалить");
    QMenu *rm = menu.addMenu("Реакция");
    static const char *emo[] = {"👍", "❤", "😂", "😮", "😢", "🔥", "👎"};
    QVector<QPair<QAction *, QString>> reacts;
    for (const char *e : emo) reacts.push_back({rm->addAction(QString::fromUtf8(e)), QString::fromUtf8(e)});
    struct Tool { const char *title; const char *cmd; bool confirm; };
    static const Tool tools[] = {
        {"Мут на 10 минут", "/mute 10", false}, {"Мут на час", "/mute 1h", false}, {"Мут на сутки", "/mute 1d", false},
        {"Снять мут", "/unmute", false}, {"Предупредить", "/warn", false}, {"Снять предупреждение", "/unwarn", false},
        {"Выгнать из чата", "/kick", true}, {"Забанить", "/ban", true}, {"Удалить сообщение", "/del", false}};
    QVector<QPair<QAction *, const Tool *>> acts;
    if (c && c->kind == "group" && !m.out) {
        menu.addSeparator();
        QMenu *sub = menu.addMenu("🛡 Админ-инструменты (бот)");
        sub->setToolTip("Команды боту «Терминал» ответом на это сообщение. Сработают, если вы администратор чата.");
        for (const Tool &t : tools) acts.push_back({sub->addAction(QString::fromUtf8(t.title)), &t});
    }
    QAction *pick = popup(menu, msgView_->viewport()->mapToGlobal(pos));
    if (!pick) return;
    if (pick == copy) { QApplication::clipboard()->setText(m.text); return; }
    if (pick == reply) {
        clearCompose();
        replyTo_ = m.id;
        showCompose("Ответ: " + m.text.left(80).replace('\n', ' '));
        return;
    }
    if (pick == edit) {
        clearCompose();
        editing_ = m.id;
        input_->setPlainText(m.text);
        input_->moveCursor(QTextCursor::End);
        showCompose("Изменение сообщения — Enter сохранит, Esc отменит");
        return;
    }
    if (pick == fwd) { forwardTo(m); return; }
    if (pick == pin) { s_->pinMessage(m.id, true); return; }
    if (pick == unpin) { s_->pinMessage(m.id, false); return; }
    if (pick == del) {
        if (QMessageBox::question(this, "Удалить сообщение", m.out ? "Удалить это сообщение у всех?" : "Удалить это сообщение?") == QMessageBox::Yes)
            s_->deleteMessage(m.id, m.out);
        return;
    }
    for (const auto &r : reacts)
        if (r.first == pick) { s_->react(m.id, r.second, m.reactions.contains("[" + r.second)); return; }
    for (const auto &a : acts) {
        if (a.first != pick) continue;
        if (a.second->confirm && QMessageBox::question(this, "Админ-инструменты",
                QString("Отправить боту команду %1 в ответ на это сообщение?").arg(a.second->cmd)) != QMessageBox::Yes) return;
        s_->sendReplyText(m.id, a.second->cmd);
        statusBar()->showMessage(QString("Команда %1 отправлена боту в чат").arg(a.second->cmd), 5000);
    }
}

void MainWindow::newChatMenu(QWidget *anchor) {
    QMenu menu;
    QAction *find = menu.addAction("Найти по @имени или ссылке…");
    QAction *contacts = menu.addAction("Контакты…");
    QAction *saved = menu.addAction("Избранное");
    menu.addSeparator();
    QAction *group = menu.addAction("Новая группа…");
    QAction *channel = menu.addAction("Новый канал…");
    QAction *pick = popup(menu, anchor->mapToGlobal(QPoint(0, anchor->height())));
    if (!pick) return;
    if (pick == saved) { s_->openSaved(); return; }
    if (pick == find) {
        bool ok = false;
        const QString t = QInputDialog::getText(this, "Найти", "@имя, ссылка t.me/имя или ссылка-приглашение:", QLineEdit::Normal, QString(), &ok);
        if (ok) s_->findChat(t);
        return;
    }
    if (pick == channel) {
        bool ok = false;
        const QString t = QInputDialog::getText(this, "Новый канал", "Название канала:", QLineEdit::Normal, QString(), &ok);
        if (ok && !t.trimmed().isEmpty()) s_->createChannel(t);
        return;
    }
    const bool forGroup = pick == group;
    if (forGroup || pick == contacts) {
        QString title;
        if (forGroup) {
            bool ok = false;
            title = QInputDialog::getText(this, "Новая группа", "Название группы:", QLineEdit::Normal, QString(), &ok);
            if (!ok || title.trimmed().isEmpty()) return;
        }
        s_->loadContacts([this, forGroup, title](const QVector<QPair<qint64, QString>> &people) {
            if (people.isEmpty()) { QMessageBox::information(this, "Контакты", "В контактах пока никого нет."); return; }
            QDialog d(this);
            d.setWindowTitle(forGroup ? "Кого добавить в группу" : "Контакты");
            d.resize(380, 460);
            auto *l = new QVBoxLayout(&d);
            auto *list = new QListWidget;
            list->setSelectionMode(forGroup ? QAbstractItemView::MultiSelection : QAbstractItemView::SingleSelection);
            for (const auto &p : people) { auto *it = new QListWidgetItem(p.second.isEmpty() ? QString("без имени") : p.second); it->setData(Qt::UserRole, double(p.first)); list->addItem(it); }
            l->addWidget(list, 1);
            auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
            l->addWidget(bb);
            connect(bb, &QDialogButtonBox::accepted, &d, &QDialog::accept);
            connect(bb, &QDialogButtonBox::rejected, &d, &QDialog::reject);
            connect(list, &QListWidget::itemDoubleClicked, &d, [&d, forGroup] { if (!forGroup) d.accept(); });
            if (d.exec() != QDialog::Accepted) return;
            QVector<qint64> ids;
            for (QListWidgetItem *it : list->selectedItems()) ids.push_back(qint64(it->data(Qt::UserRole).toDouble()));
            if (ids.isEmpty()) return;
            if (forGroup) s_->createGroup(title, ids); else s_->openUser(ids.first());
        });
    }
}

// ---------------------------------------------------------------------------
// Проверка вида: нажимаем кнопки и снимаем окно (на «подставном» Telegram).

// Замер скорости рисования (ключ --bench): сколько миллисекунд уходит на кадр на экране списка чатов и в переписке.
// На телефоне процессор в 3–8 раз медленнее, чем на компьютере, поэтому смотреть надо на отношение между строками, а не на число.
void MainWindow::runBench() {
    auto *step = new int(0);
    auto *t = new QTimer(this);
    t->setInterval(900);
    auto frames = [this](const char *name, int n, const std::function<void(int)> &each) {
        QElapsedTimer tm;
        double total = 0, worst = 0;
        for (int i = 0; i < n; ++i) {
            each(i);
            tm.start();
            const QImage img = grab().toImage();
            const double ms = tm.nsecsElapsed() / 1e6;
            total += ms;
            worst = qMax(worst, ms);
            Q_UNUSED(img);
        }
        printf("bench %-34s среднее %6.2f мс, худший %6.2f мс\n", name, total / n, worst);
        fflush(stdout);
    };
    connect(t, &QTimer::timeout, this, [=] {
        switch ((*step)++) {
        case 0: Prefs::i().setRound(100); Prefs::i().setWall("ghost"); Prefs::i().setWallDim(0); Prefs::i().setWallBlur(0); login_->phone->setText("+7 900 123 45 67"); login_->phoneBtn->click(); break;
        case 1: login_->code->setText("00000"); login_->codeBtn->click(); break;
        case 2: login_->code->setText("11111"); login_->codeBtn->click(); break;
        case 3: login_->pass->setText("pass"); login_->passBtn->click(); break;
        case 4:
            if (!qEnvironmentVariableIsSet("GSG_BENCH_SHORT")) frames("список чатов", 20, [](int) {});
            openRow(0);
            break;
        case 5:
            printf("bench видно: список=%d переписка=%d окно=%dx%d\n", phoneList_ ? phoneList_->isVisible() : -1, msgView_ ? msgView_->isVisible() : -1, width(), height());
            frames("переписка: база", 20, [](int) {});
            msgView_->hide();
            frames("переписка: без списка сообщений", 20, [](int) {});
            msgView_->show();
            {
                const QString css = qApp->styleSheet();
                qApp->setStyleSheet("");
                frames("переписка: без таблицы стилей", 20, [](int) {});
                qApp->setStyleSheet(css);
            }
            if (qEnvironmentVariableIsSet("GSG_BENCH_SHORT")) {          // для профилировщика: только переписка, много кадров
                frames("переписка (прокрутка)", 60, [this](int i) {
                    auto *sb = msgView_->verticalScrollBar();
                    sb->setValue(sb->minimum() + (sb->maximum() - sb->minimum()) * (i % 15) / 15);
                });
                QCoreApplication::quit();
                break;
            }
            frames("переписка (стоит)", 20, [](int) {});
            frames("переписка (прокрутка)", 30, [this](int i) {
                auto *sb = msgView_->verticalScrollBar();
                sb->setValue(sb->minimum() + (sb->maximum() - sb->minimum()) * (i % 15) / 15);
            });
            for (const char *w : {"ghost", "night", "dusk", "grad:#3A1A78,#FF6B9D"}) {
                for (const char *pat : {"none", "ghosts", "stars", "hearts", "grid"}) {
                    Prefs::i().setWall(w); Prefs::i().setPattern(pat);
                    const QString nm = QString("фон %1 + узор %2").arg(w, pat);
                    frames(qPrintable(nm), 10, [](int) {});
                }
            }
            QCoreApplication::quit();
            break;
        }
    });
    t->start();
}

void MainWindow::runShots(const QString &dir) {
    auto *step = new int(0);
    auto *t = new QTimer(this);
    t->setInterval(900);
    auto shot = [this, dir](const QString &name) { grab().save(dir + "/" + name); printf("снимок %s\n", qPrintable(name)); fflush(stdout); };
    connect(t, &QTimer::timeout, this, [=] {
        switch ((*step)++) {
        case 0: Prefs::i().setRound(100); Prefs::i().setWall("ghost"); Prefs::i().setWallDim(0); Prefs::i().setWallBlur(0); Prefs::i().setOutColor("accent"); Prefs::i().setAccent("gold");   // снимки не зависят от прежних настроек
            shot("1-phone.png"); login_->phone->setText("+7 900 123 45 67"); login_->phoneBtn->click(); break;
        case 1: shot("2-code.png"); login_->code->setText("00000"); login_->codeBtn->click(); break;
        case 2: shot("3-wrong-code.png"); login_->code->setText("11111"); login_->codeBtn->click(); break;
        case 3: shot("4-password.png"); login_->pass->setText("pass"); login_->passBtn->click(); break;
        case 4: shot("5-chats.png");
            if (mobile_ && stories_ && stories_->onOpen) {        // просмотр истории: фото с подписью, потом видео
                stories_->onOpen(2);
                QTimer::singleShot(450, this, [this, dir] {
                    for (auto *v : findChildren<StoryViewer *>()) {
                        v->grab().save(dir + "/5b-story-photo.png");
                        QKeyEvent ke(QEvent::KeyPress, Qt::Key_Right, Qt::NoModifier);
                        QCoreApplication::sendEvent(v, &ke);
                    }
                });
                QTimer::singleShot(900, this, [this, dir] {
                    for (auto *v : findChildren<StoryViewer *>()) { v->grab().save(dir + "/5c-story-video.png"); v->close(); }
                });
            }
            if (mobile_) {                                        // меню аккаунта (выезжает слева, как в Telegram) и контекстное меню чата (снизу)
                QTimer::singleShot(1100, this, [this, dir] { QTimer::singleShot(450, this, [this, dir] {
                    for (auto *w : findChildren<QWidget *>(QString(), Qt::FindDirectChildrenOnly)) if (w->metaObject()->className() == QByteArray("SheetView")) { w->grab().save(dir + "/5d-drawer.png"); QKeyEvent ke(QEvent::KeyPress, Qt::Key_Escape, Qt::NoModifier); QCoreApplication::sendEvent(w, &ke); }
                }); openMobileMenu(); });
            }
            openRow(0); break;
        case 5: shot("6-chat.png");
            {   // высокое окно: видна вся ветка ответов (красные линии)
                resize(1100, 1060);
                QApplication::processEvents();
                msgView_->doItemsLayout();
                msgView_->verticalScrollBar()->setValue(0);
                QApplication::processEvents();
                shot("6b-thread.png");
                resize(1100, 720);
                QApplication::processEvents();
                toggleProfileDrawer(true);                   // панель профиля выехала слева
                {
                    QEventLoop wait;
                    QTimer::singleShot(500, &wait, &QEventLoop::quit);
                    wait.exec();
                }
                shot("6c-profile-panel.png");
                {   // «Показать все (N)» в карточке подарков открывает окно со всеми подарками
                    QPushButton *more = nullptr;
                    for (auto *b : drawer_->findChildren<QPushButton *>()) if (b->text().startsWith("Показать все")) more = b;
                    if (more) {
                        more->click();
                        QEventLoop w2;
                        QTimer::singleShot(900, &w2, &QEventLoop::quit);
                        w2.exec();
                        QList<QWidget *> panels;
                        for (QWidget *pg : pages_->findChildren<QWidget *>(QString(), Qt::FindDirectChildrenOnly))
                            if (pg != root_ && pg->windowTitle() == "Подарки") panels << pg;
                        shot("6d0-tabs.png");
                        for (QWidget *tw : panels)
                            {
                                tw->grab().save(dir + "/6d-gifts-all.png");
                                printf("снимок 6d-gifts-all.png\n");
                                for (QWidget *c : tw->findChildren<QWidget *>())          // нажатие на первую плитку — окно подарка
                                    if (c->size() == QSize(108, 108)) {
                                        QMouseEvent rel(QEvent::MouseButtonRelease, QPointF(50, 50), QPointF(50, 50), Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
                                        QApplication::sendEvent(c, &rel);
                                        break;
                                    }
                                QEventLoop w3;
                                QTimer::singleShot(900, &w3, &QEventLoop::quit);
                                w3.exec();
                                shot("6e-gift-detail.png");
                                for (QWidget *g : pages_->findChildren<QWidget *>(QString(), Qt::FindDirectChildrenOnly))
                                    if (g != root_ && g->windowTitle() == "Подарок") qobject_cast<QDialog *>(g)->accept();
                                if (auto *dd = qobject_cast<QDialog *>(tw)) dd->accept();
                            }
                    }
                }
                toggleProfileDrawer(false);
                {   // чат во вкладке
                    const ChatInfo *c0 = s_->chats.find(2);
                    if (c0) {
                        openChatTab(2);
                        QEventLoop w4;
                        QTimer::singleShot(500, &w4, &QEventLoop::quit);
                        w4.exec();
                        shot("6f-chat-tab.png");
                        closeTabAt(tabs_->indexOfChat(2));
                    }
                }
                {
                    QEventLoop wait;
                    QTimer::singleShot(400, &wait, &QEventLoop::quit);
                    wait.exec();
                }
                scrollBottom();
            }
            input_->setPlainText("Привет! Проверка отправки"); doSend(); break;
        case 6: break;
        case 7: shot("7-sent.png"); {
                SettingsDialog d(s_, this);
                d.resize(mobile_ ? 390 : 780, 1000);
                if (mobile_) d.resize(390, 844);
                d.show();
                if (mobile_) {                                        // телефон: список разделов, потом раздел; проверяем, что ничего не шире экрана
                    QApplication::processEvents();
                    d.grab().save(dir + "/m-settings-list.png");
                    printf("настройки на телефоне: ширина окна %d, нужная ширина %d\n", d.width(), d.minimumSizeHint().width());
                    d.openPage(0);
                    QEventLoop w0; QTimer::singleShot(500, &w0, &QEventLoop::quit); w0.exec();
                    d.grab().save(dir + "/m-settings-page.png");
                    d.openPage(5);
                    QEventLoop w1; QTimer::singleShot(500, &w1, &QEventLoop::quit); w1.exec();
                    d.grab().save(dir + "/m-settings-look.png");
                }
                for (int k = 0; k < d.pages(); ++k) {           // каждый раздел настроек; ответы «Telegram» приходят не сразу
                    d.openPage(k);
                    d.resize(mobile_ ? 390 : 780, mobile_ ? 844 : (k == 5 ? 2900 : 1000));          // «Чаты и вид» длинная — снимаем целиком
                    QEventLoop wait;
                    QTimer::singleShot(700, &wait, &QEventLoop::quit);
                    wait.exec();
                    const QString name = QString("8-settings-%1.png").arg(k + 1);
                    d.grab().save(dir + "/" + name);
                    printf("снимок %s\n", qPrintable(name));
                }
                d.close();
            } break;
        case 8: {
                QuickSwitcher d(s_->chats.snapshot(), this);
                d.show();
                QApplication::processEvents();
                d.grab().save(dir + "/9-switcher.png");
                printf("снимок 9-switcher.png\n");
                d.close();            }
            {   // ответ на сообщение и «печатает…» в шапке
                replyTo_ = 1;
                showCompose("Ответ: Привет! Проверка отправки");
                typingText_ = "печатает…";
                updateHeader(s_->currentChat());
                QEventLoop w2; QTimer::singleShot(200, &w2, &QEventLoop::quit); w2.exec();
                grab().save(dir + "/9c-reply-typing.png");
                printf("снимок 9c-reply-typing.png\n");
                typingText_.clear(); updateHeader(s_->currentChat()); clearCompose();
            }
            {   // профили: группа, человек, свой
                const struct { qint64 chat, user; const char *file; } pr[] = {{1, 0, "9d-profile-group.png"}, {2, 0, "9e-profile-user.png"}, {0, s_->myId(), "9f-profile-self.png"}};
                for (const auto &q : pr) {
                    auto *dlg = new ProfileDialog(s_, q.chat, q.user, this);
                    if (mobile_) dlg->resize(390, 844);
                    dlg->show();
                    if (mobile_) printf("профиль на телефоне: окно %d, нужная ширина %d\n", dlg->width(), dlg->minimumSizeHint().width());
                    QEventLoop w3; QTimer::singleShot(700, &w3, &QEventLoop::quit); w3.exec();
                    dlg->grab().save(dir + "/" + q.file);
                    printf("снимок %s\n", q.file);
                    dlg->close();
                }
            }
            {   // правая колонка: профиль группы выезжает справа, чат рядом остаётся
                resize(1100, 720);
                openProfile(1, 0);
                QEventLoop w4; QTimer::singleShot(900, &w4, &QEventLoop::quit); w4.exec();
                grab().save(dir + "/9g-profile-side.png");
                printf("снимок 9g-profile-side.png\n");
                side_->closeColumn(false);
                QApplication::processEvents();
            }
            {   // окно выбора файла (раньше было белым с белым текстом)
                QFileDialog fd(this, "Отправить файл или фото");
                fd.setOption(QFileDialog::DontUseNativeDialog);
                fd.setDirectory("/usr/share");
                fd.resize(760, 480);
                fd.show();
                QEventLoop wait;
                QTimer::singleShot(600, &wait, &QEventLoop::quit);
                wait.exec();
                fd.grab().save(dir + "/9b-file-dialog.png");
                printf("снимок 9b-file-dialog.png\n");
                fd.close();
            }
            Prefs::i().setGhost(true); Prefs::i().setDeferRead(true); Prefs::i().setAccent("violet"); Prefs::i().setBubbles(1); Prefs::i().setBg(2);
            break;
        case 9: shot("10-ghost-violet.png");
            Prefs::i().setGhost(false); Prefs::i().setDeferRead(false); Prefs::i().setAccent("green"); Prefs::i().setBubbles(2); Prefs::i().setBg(0); Prefs::i().setDensity(1); Prefs::i().setFontSize(2);
            break;
        case 10: shot("11-green-flat-compact.png");
            Prefs::i().setAccent("gold"); Prefs::i().setBubbles(0); Prefs::i().setDensity(0); Prefs::i().setFontSize(1); Prefs::i().setLight(true);
            break;
        case 11: shot("12-light.png");
            Prefs::i().setLight(false); resize(820, 620);
            break;
        case 12: shot("13-narrow.png");
            {   // свой вид как в Telegram: свой цвет акцента, цвет своих сообщений, фон-картинка с затемнением
                QImage wi(900, 700, QImage::Format_RGB32);
                QPainter wp(&wi);
                QLinearGradient g(0, 0, 900, 700);
                g.setColorAt(0, QColor("#0F4C5C"));
                g.setColorAt(0.55, QColor("#5F0F40"));
                g.setColorAt(1, QColor("#FB8B24"));
                wp.fillRect(wi.rect(), g);
                wp.setPen(Qt::NoPen);
                for (int i = 0; i < 40; ++i) { wp.setBrush(QColor(255, 255, 255, 18)); wp.drawEllipse(QPoint((i * 137) % 900, (i * 91) % 700), 20 + (i * 13) % 60, 20 + (i * 13) % 60); }
                wp.end();
                const QString f = dir + "/mock-wall.png";
                wi.save(f);
                Prefs::i().setAccent("#FF6B9D"); Prefs::i().setOutColor("blue"); Prefs::i().setWall("img:" + f); Prefs::i().setWallDim(30); Prefs::i().setWallBlur(45);
                resize(1100, 720);
            }
            break;
        case 13: shot("14-custom-look.png");
            Prefs::i().applyTheme(Theme::builtinThemes()[6].toObject());       // «Конфета»: градиент пузырей, узор-сердечки, свой фон
            break;
        case 14: shot("14b-theme-candy.png");
            Prefs::i().applyTheme(Theme::builtinThemes()[1].toObject());       // «Ночь»
            Prefs::i().setColor("bg", "#0B1020"); Prefs::i().setColor("panel", "#101A33"); Prefs::i().setColor("reply", "#7BE0B0");
            break;
        case 15: shot("14c-theme-night-custom-colors.png"); Prefs::i().resetColors(); Prefs::i().applyTheme(Theme::builtinThemes()[0].toObject());
  Prefs::i().setRound(0); Prefs::i().setAccent("gold"); Prefs::i().setWall("ghost"); Prefs::i().setOutColor("accent"); break;
        case 16: shot("15-square.png"); Prefs::i().setRound(35); break;
        case 17: shot("16-half-round.png"); t->stop(); QCoreApplication::quit(); break;
        }
    });
    t->start();
}
