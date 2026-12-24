#include "mainwindow.h"
#include "dialogs.h"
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
#include <QInputDialog>
#include <QKeyEvent>
#include <QLineEdit>
#include <QMenu>
<<<<<<< HEAD
#include <QTabBar>
=======
>>>>>>> origin/main
#include <QDialog>
#include <QListWidget>
#include <QDialogButtonBox>
#include <QMessageBox>
#include <QPainter>
#include <QProcess>
#include <QScrollBar>
#include <QShortcut>
#include <QStatusBar>
#include <QSystemTrayIcon>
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
    resize(1100, 720);
    setMinimumSize(760, 480);
    root_ = new QStackedWidget;
    setCentralWidget(root_);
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
        pinBar_->setText("📌  " + QFontMetrics(pinBar_->font()).elidedText(t, Qt::ElideRight, 640));
    });
    connect(s_, &Session::infoMessage, this, [this](const QString &t) { statusBar()->showMessage(t, 6000); });
    if (QSystemTrayIcon::isSystemTrayAvailable() && !s_->isMock()) {
        tray_ = new QSystemTrayIcon(QIcon(":/logo.png"), this);
        tray_->setToolTip("Ghost Shell Gram");
        connect(tray_, &QSystemTrayIcon::messageClicked, this, [this] { showNormal(); raise(); activateWindow(); });
        tray_->show();
    }
    connect(s_, &Session::incoming, this, &MainWindow::onIncoming);
    connect(s_, &Session::openRequested, this, &MainWindow::openChatId);
<<<<<<< HEAD
    connect(s_, &Session::foldersChanged, this, &MainWindow::rebuildFolderTabs);
    connect(folderBar_, &QTabBar::currentChanged, this, [this](int i) { proxy_->setFolder(i > 0 ? folderBar_->tabData(i).toInt() : 0); });
    hdrAvatar_->setCursor(Qt::PointingHandCursor);
    hdrTitle_->setCursor(Qt::PointingHandCursor);
    hdrAvatar_->installEventFilter(this);
    hdrTitle_->installEventFilter(this);
    hdrSub_->installEventFilter(this);
=======
>>>>>>> origin/main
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
    h->setContentsMargins(0, 0, 0, 0);
    h->setSpacing(0);

    // ---- слева: поиск и список чатов
    auto *side = new QWidget;
    side->setObjectName("side");
    side->setAttribute(Qt::WA_StyledBackground, true);
    side->setFixedWidth(340);
    auto *sl = new QVBoxLayout(side);
    sl->setContentsMargins(0, 0, 0, 0);
    sl->setSpacing(0);
    auto *brand = new QHBoxLayout;
    brand->setContentsMargins(16, 14, 8, 2);
    auto *mark = new QLabel;
    mark->setPixmap(QPixmap(":/logo.png").scaled(30, 30, Qt::KeepAspectRatio, Qt::SmoothTransformation));
    brand->addWidget(mark);
    auto *bname = new QLabel("<span style='color:#F5C542;font-weight:800'>/</span>GHOST SHELL <span style='color:#F5C542'>GRAM</span>");
    bname->setStyleSheet("font-weight: 800; font-size: 13px; letter-spacing: 1px;");
    brand->addWidget(bname, 1);
    sl->addLayout(brand);
    auto *top = new QHBoxLayout;
    top->setContentsMargins(10, 6, 10, 8);
    auto *menuBtn = new QPushButton("☰");
    menuBtn->setObjectName("icon");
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
    menuBtn->setMenu(menu);
    top->addWidget(menuBtn);
    auto *newBtn = new QPushButton("✎");
    newBtn->setObjectName("icon");
    newBtn->setToolTip("Новый чат: найти по @имени, контакты, группа, канал, Избранное");
    connect(newBtn, &QPushButton::clicked, this, [this, newBtn] { newChatMenu(newBtn); });
    top->addWidget(newBtn);
    search_ = new QLineEdit;
    search_->setPlaceholderText("/ поиск");
    top->addWidget(search_, 1);
    ghostBtn_ = new QPushButton("👻");
    ghostBtn_->setObjectName("icon");
    ghostBtn_->setToolTip("Режим «Призрак»: читать, оставаясь невидимым");
    ghostBtn_->setProperty("on", Prefs::i().ghost());
    connect(ghostBtn_, &QPushButton::clicked, this, &MainWindow::toggleGhost);
    top->addWidget(ghostBtn_);
    sl->addLayout(top);
    folderBar_ = new QTabBar;
    folderBar_->setDrawBase(false);
    folderBar_->setExpanding(false);
    folderBar_->setUsesScrollButtons(true);
    folderBar_->hide();
    sl->addWidget(folderBar_);
    proxy_ = new ChatFilter(this);
    proxy_->setSourceModel(&s_->chats);
    chatList_ = new QListView;
    chatList_->setObjectName("chats");
    chatList_->setModel(proxy_);
    chatList_->setItemDelegate(new ChatDelegate(this));
    chatList_->setFrameShape(QFrame::NoFrame);
    chatList_->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    chatList_->setMouseTracking(true);
    chatList_->setEditTriggers(QAbstractItemView::NoEditTriggers);
    sl->addWidget(chatList_, 1);
    connLabel_ = new QLabel;
    connLabel_->setObjectName("warn");
    connLabel_->setAlignment(Qt::AlignCenter);
    connLabel_->setContentsMargins(0, 6, 0, 8);
    connLabel_->hide();
    sl->addWidget(connLabel_);
    relockBtn_ = new QPushButton("🔒 Скрыть чаты снова");
    relockBtn_->setObjectName("flat");
    relockBtn_->hide();
    connect(relockBtn_, &QPushButton::clicked, this, [] { Prefs::i().setRevealed(false); });
    sl->addWidget(relockBtn_);
    connect(search_, &QLineEdit::textChanged, this, [this](const QString &t) {
        if (Prefs::i().hasCode() && t.size() >= 3 && Prefs::i().checkCode(t)) {      // кодом из поиска показываем скрытые чаты
            Prefs::i().setRevealed(true);
            search_->clear();
            statusBar()->showMessage("Скрытые чаты показаны", 4000);
            return;
        }
        proxy_->setNeedle(t);
    });
    chatList_->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(chatList_, &QWidget::customContextMenuRequested, this, &MainWindow::chatMenu);
    h->addWidget(side);

    // ---- справа: переписка
    right_ = new QStackedWidget;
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
    hdr->setFixedHeight(60);
    auto *hl = new QHBoxLayout(hdr);
    hl->setContentsMargins(16, 8, 16, 8);
    hdrAvatar_ = new QLabel;
    hdrAvatar_->setFixedSize(40, 40);
    hl->addWidget(hdrAvatar_);
    auto *tl = new QVBoxLayout;
    tl->setSpacing(0);
    hdrTitle_ = new QLabel;
    hdrTitle_->setStyleSheet("font-weight: 800; font-size: 16px;");
    hdrTitle_->setTextFormat(Qt::RichText);
    hdrSub_ = new QLabel;
    hdrSub_->setObjectName("muted");
    hdrSub_->setStyleSheet("font-size: 12px;");
    tl->addWidget(hdrTitle_);
    tl->addWidget(hdrSub_);
    hl->addLayout(tl, 1);
    callLabel_ = new QLabel;
    callLabel_->setObjectName("call");
    callLabel_->hide();
    hl->addWidget(callLabel_);
    readBtn_ = new QPushButton("✓ Прочитано");
    readBtn_->setObjectName("chip");
    readBtn_->setToolTip("Отметить сообщения в этом чате прочитанными");
    readBtn_->hide();
    connect(readBtn_, &QPushButton::clicked, this, [this] { s_->markReadNow(); });
    hl->addWidget(readBtn_);
    pinBtn_ = new QPushButton("📌");
    pinBtn_->setObjectName("icon");
    pinBtn_->setToolTip("Закреплённые сообщения");
    connect(pinBtn_, &QPushButton::clicked, this, &MainWindow::openPinned);
    hl->addWidget(pinBtn_);
    noteBtn_ = new QPushButton("📝");
    noteBtn_->setObjectName("icon");
    noteBtn_->setToolTip("Личная заметка к чату");
    connect(noteBtn_, &QPushButton::clicked, this, &MainWindow::openNote);
    hl->addWidget(noteBtn_);
    pl->addWidget(hdr);
    pinBar_ = new QPushButton;
    pinBar_->setObjectName("pinbar");
    pinBar_->setCursor(Qt::PointingHandCursor);
    pinBar_->hide();
    pl->addWidget(pinBar_);

    msgView_ = new QListView;
    msgView_->setModel(&s_->msgs);
    bubbles_ = new BubbleDelegate(false, this);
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
    bl->setContentsMargins(12, 10, 12, 10);
    auto *clip = new QPushButton("📎");
    clip->setObjectName("icon");
    clip->setToolTip("Отправить файл или фото");
    input_ = new InputEdit;
    input_->setPlaceholderText("Сообщение");
    input_->setFixedHeight(40);
    sendBtn_ = new QPushButton("➤");
    sendBtn_->setObjectName("sendSq");
    sendBtn_->setToolTip("Отправить (Enter)");
    laterBtn_ = new QPushButton("⏰");
    laterBtn_->setObjectName("icon");
    laterBtn_->setToolTip("Отправить позже…");
    bl->addWidget(clip);
    bl->addWidget(input_, 1);
    bl->addWidget(laterBtn_);
    bl->addWidget(sendBtn_);
    replyBar_ = new QWidget;
    replyBar_->setObjectName("inputBar");
    replyBar_->setAttribute(Qt::WA_StyledBackground, true);
    auto *rl = new QHBoxLayout(replyBar_);
    rl->setContentsMargins(16, 6, 12, 6);
    replyLbl_ = new QLabel;
    replyLbl_->setObjectName("muted");
    auto *replyX = new QPushButton("✕");
    replyX->setObjectName("icon");
    replyX->setToolTip("Отменить (Esc)");
    connect(replyX, &QPushButton::clicked, this, &MainWindow::clearCompose);
    rl->addWidget(replyLbl_, 1);
    rl->addWidget(replyX);
    replyBar_->hide();
    pl->addWidget(replyBar_);
    pl->addWidget(bar);
    right_->addWidget(panel);
    h->addWidget(right_, 1);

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

<<<<<<< HEAD
bool MainWindow::eventFilter(QObject *o, QEvent *e) {
    if (e->type() == QEvent::MouseButtonRelease && (o == hdrAvatar_ || o == hdrTitle_ || o == hdrSub_) && s_->currentChat()) {
        openProfile(s_->currentChat(), 0);
        return true;
    }
    return QMainWindow::eventFilter(o, e);
}

void MainWindow::openProfile(qint64 chatId, qint64 userId) {
    auto *d = new ProfileDialog(s_, chatId, userId, this);
    connect(d, &ProfileDialog::writeTo, this, [this](qint64 uid) { s_->openUser(uid); });
    connect(d, &ProfileDialog::openChat, this, &MainWindow::openChatId);
    connect(d, &ProfileDialog::openSettings, this, &MainWindow::openSettings);
    d->show();
}

void MainWindow::rebuildFolderTabs() {
    QSignalBlocker b(folderBar_);
    const int keep = folderBar_->currentIndex() > 0 ? folderBar_->tabData(folderBar_->currentIndex()).toInt() : 0;
    while (folderBar_->count()) folderBar_->removeTab(0);
    folderBar_->addTab("Все");
    int sel = 0;
    for (const Session::FolderInfo &f : s_->folders) {
        const int i = folderBar_->addTab(f.name);
        folderBar_->setTabData(i, f.id);
        if (f.id == keep) sel = i;
    }
    folderBar_->setCurrentIndex(sel);
    folderBar_->setVisible(!s_->folders.isEmpty());
    proxy_->setFolder(sel > 0 ? keep : 0);
}

=======
>>>>>>> origin/main
void MainWindow::openChatId(qint64 id) {
    const ChatInfo *c = s_->chats.find(id);
    if (!c) return;
    saveDraft();
    clearCompose();
    bubbles_->setGroup(c->kind == "group" || c->kind == "channel");
    typingText_.clear();
    updateHeader(id);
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
    hdrTitle_->setText("<span style='color:#F5C542'>/</span> " + c->title.toHtmlEscaped());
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
    const int h = int(input_->document()->size().height()) + 18;
    input_->setFixedHeight(qBound(40, h, 140));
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

void MainWindow::closeEvent(QCloseEvent *e) {
    saveDraft();
    s_->shutdown();
    e->accept();
}

void MainWindow::changeEvent(QEvent *e) {
    if (e->type() == QEvent::ActivationChange) s_->setActive(isActiveWindow());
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
    ghostBtn_->setProperty("on", Prefs::i().ghost());
    ghostBtn_->style()->unpolish(ghostBtn_);
    ghostBtn_->style()->polish(ghostBtn_);
    msgView_->doItemsLayout();
    chatList_->doItemsLayout();
    msgView_->viewport()->update();
    chatList_->viewport()->update();
    chatsPage_->update();
    if (s_->currentChat()) updateHeader(s_->currentChat());
    refreshExtras();
}

// Кнопки шапки: «Прочитано» (когда само не отмечается), цвет значка заметки.
void MainWindow::refreshExtras() {
    const bool inChat = s_->currentChat() != 0;
    readBtn_->setVisible(inChat && !Prefs::i().autoRead() && s_->unreadHere() > 0);
    noteBtn_->setProperty("on", inChat && Prefs::i().hasNote(s_->currentChat()));
    noteBtn_->style()->unpolish(noteBtn_);
    noteBtn_->style()->polish(noteBtn_);
    updateCallLabel();
}

void MainWindow::updateCallLabel() {
    const Session::CallInfo c = s_->call();
    if (!s_->currentChat() || c.chatId != s_->currentChat() || !c.active) { callLabel_->hide(); return; }
    QString t = QString("🎥 видеочат · %1").arg(c.people);
    if (c.recording) {
        const qint64 sec = QDateTime::currentSecsSinceEpoch() - c.recSince;
        t += QString("  ·  🔴 запись %1:%2:%3").arg(sec / 3600).arg((sec / 60) % 60, 2, 10, QChar('0')).arg(sec % 60, 2, 10, QChar('0'));
    }
    callLabel_->setText(t);
    callLabel_->show();
}

void MainWindow::toggleGhost() {
    Prefs::i().setGhost(!Prefs::i().ghost());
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
    if (!tray_) return;
    const QString head = secret ? QString("Ghost Shell Gram") : (title.isEmpty() ? QString("Новое сообщение") : title);
    const QString body = (secret || !P.notifyText() || text.isEmpty()) ? QString("Новое сообщение") : text.left(160);
    tray_->showMessage(head, body, QSystemTrayIcon::NoIcon, 6000);
}

void MainWindow::openSettings() {
    SettingsDialog d(s_, this);
    d.exec();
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
        PinnedDialog d(list, [this](qint64 u) { return s_->userName(u); }, this);
        d.exec();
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
    QStringList args{"--profile", name};
    if (s_->isMock()) args << "--mock";
    QProcess::startDetached(QCoreApplication::applicationFilePath(), args);
}

void MainWindow::chatMenu(const QPoint &pos) {
    const QModelIndex i = chatList_->indexAt(pos);
    if (!i.isValid()) return;
    const ChatInfo c = i.data(ChatModel::InfoRole).value<ChatInfo>();
    QMenu menu;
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
    QAction *chosen = menu.exec(chatList_->viewport()->mapToGlobal(pos));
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
    QAction *pick = menu.exec(msgView_->viewport()->mapToGlobal(pos));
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
    QAction *pick = menu.exec(anchor->mapToGlobal(QPoint(0, anchor->height())));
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

void MainWindow::runShots(const QString &dir) {
    auto *step = new int(0);
    auto *t = new QTimer(this);
    t->setInterval(900);
    auto shot = [this, dir](const QString &name) { grab().save(dir + "/" + name); printf("снимок %s\n", qPrintable(name)); fflush(stdout); };
    connect(t, &QTimer::timeout, this, [=] {
        switch ((*step)++) {
        case 0: shot("1-phone.png"); login_->phone->setText("+7 900 123 45 67"); login_->phoneBtn->click(); break;
        case 1: shot("2-code.png"); login_->code->setText("00000"); login_->codeBtn->click(); break;
        case 2: shot("3-wrong-code.png"); login_->code->setText("11111"); login_->codeBtn->click(); break;
        case 3: shot("4-password.png"); login_->pass->setText("pass"); login_->passBtn->click(); break;
        case 4: shot("5-chats.png"); openRow(0); break;
        case 5: shot("6-chat.png"); input_->setPlainText("Привет! Проверка отправки"); doSend(); break;
        case 6: break;
        case 7: shot("7-sent.png"); {
                SettingsDialog d(s_, this);
                d.resize(780, 1000);
                d.show();
                for (int k = 0; k < d.pages(); ++k) {           // каждый раздел настроек; ответы «Telegram» приходят не сразу
                    d.openPage(k);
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
<<<<<<< HEAD
            {   // профили: группа, человек, свой
                const struct { qint64 chat, user; const char *file; } pr[] = {{1, 0, "9d-profile-group.png"}, {2, 0, "9e-profile-user.png"}, {0, s_->myId(), "9f-profile-self.png"}};
                for (const auto &q : pr) {
                    auto *dlg = new ProfileDialog(s_, q.chat, q.user, this);
                    dlg->show();
                    QEventLoop w3; QTimer::singleShot(700, &w3, &QEventLoop::quit); w3.exec();
                    dlg->grab().save(dir + "/" + q.file);
                    printf("снимок %s\n", q.file);
                    dlg->close();
                }
            }
=======
>>>>>>> origin/main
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
        case 12: shot("13-narrow.png"); t->stop(); QCoreApplication::quit(); break;
        }
    });
    t->start();
}
