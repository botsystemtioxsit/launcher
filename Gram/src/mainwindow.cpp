#include "mainwindow.h"
#include "proxydialog.h"
#include "theme.h"
#include <QApplication>
#include <QClipboard>
#include <QCloseEvent>
#include <QFileDialog>
#include <QHBoxLayout>
#include <QKeyEvent>
#include <QLineEdit>
#include <QMenu>
#include <QMessageBox>
#include <QPainter>
#include <QScrollBar>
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

void InputEdit::keyPressEvent(QKeyEvent *e) {
    if ((e->key() == Qt::Key_Return || e->key() == Qt::Key_Enter) && !(e->modifiers() & Qt::ShiftModifier)) {
        emit submit();
        return;
    }
    QPlainTextEdit::keyPressEvent(e);
}

MainWindow::MainWindow(Session *session, const QString &startError) : s_(session) {
    setWindowTitle("Ghost Shell Gram");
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
    connect(s_, &Session::unreadChanged, this, [this](int n) { setWindowTitle(n > 0 ? QString("(%1) Ghost Shell Gram").arg(n) : "Ghost Shell Gram"); });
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
    menu->addAction("Прокси…", this, &MainWindow::editProxy);
    menu->addAction("О программе", this, &MainWindow::showAbout);
    menu->addSeparator();
    menu->addAction("Выйти из аккаунта", this, [this] {
        if (QMessageBox::question(this, "Выход", "Выйти из аккаунта на этом компьютере?") == QMessageBox::Yes) s_->logOut();
    });
    menu->addAction("Закрыть программу", this, &QWidget::close);
    menuBtn->setMenu(menu);
    top->addWidget(menuBtn);
    auto *search = new QLineEdit;
    search->setPlaceholderText("/ поиск");
    top->addWidget(search, 1);
    sl->addLayout(top);
    proxy_ = new QSortFilterProxyModel(this);
    proxy_->setSourceModel(&s_->chats);
    proxy_->setFilterRole(ChatModel::TitleRole);
    proxy_->setFilterCaseSensitivity(Qt::CaseInsensitive);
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
    connect(search, &QLineEdit::textChanged, proxy_, &QSortFilterProxyModel::setFilterFixedString);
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
    pl->addWidget(hdr);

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
    bl->addWidget(clip);
    bl->addWidget(input_, 1);
    bl->addWidget(sendBtn_);
    pl->addWidget(bar);
    right_->addWidget(panel);
    h->addWidget(right_, 1);

    // ---- связи
    connect(chatList_->selectionModel(), &QItemSelectionModel::currentChanged, this, [this](const QModelIndex &cur) {
        if (!cur.isValid()) return;
        const ChatInfo c = cur.data(ChatModel::InfoRole).value<ChatInfo>();
        if (c.id == s_->currentChat()) return;
        bubbles_->setGroup(c.kind == "group" || c.kind == "channel");
        updateHeader(c.id);
        right_->setCurrentIndex(1);
        s_->openChat(c.id);
        input_->setFocus();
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
    connect(msgView_, &QWidget::customContextMenuRequested, this, [this](const QPoint &pos) {
        const QModelIndex i = msgView_->indexAt(pos);
        if (!i.isValid()) return;
        const MsgInfo m = i.data(MessageModel::InfoRole).value<MsgInfo>();
        QMenu menu;
        QAction *copy = menu.addAction("Копировать текст");
        if (menu.exec(msgView_->viewport()->mapToGlobal(pos)) == copy) QApplication::clipboard()->setText(m.text);
    });
}

void MainWindow::updateHeader(qint64 id) {
    ChatInfo *c = s_->chats.find(id);
    if (!c) return;
    QPixmap photo;
    if (!c->photoPath.isEmpty()) photo.load(c->photoPath);
    hdrAvatar_->setPixmap(Theme::avatar(c->title, c->id, 40, photo, c->online));
    hdrTitle_->setText("<span style='color:#F5C542'>/</span> " + c->title.toHtmlEscaped());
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
    s_->shutdown();
    e->accept();
}

void MainWindow::changeEvent(QEvent *e) {
    if (e->type() == QEvent::ActivationChange) s_->setActive(isActiveWindow());
    QMainWindow::changeEvent(e);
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
        case 7: shot("7-sent.png"); resize(820, 620); break;
        case 8: shot("8-narrow.png"); t->stop(); QCoreApplication::quit(); break;
        }
    });
    t->start();
}
