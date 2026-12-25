#include "tabs.h"
#include "emoji.h"
#include "theme.h"
#include <QDialog>
#include <QLabel>
#include <QDragEnterEvent>
#include <QDropEvent>
#include <QHBoxLayout>
#include <QMimeData>
#include <QMouseEvent>
#include <QPushButton>
#include <QTimer>
#include <QToolButton>
#include <QVBoxLayout>

std::function<void(QWidget *, const QString &)> g_openTab;

void presentPanel(QDialog *d, const QString &title) {
    d->setWindowTitle(title);
    if (g_openTab) { d->setWindowFlags(Qt::Widget); g_openTab(d, title); }
    else d->open();
}

TabStrip::TabStrip(QWidget *parent) : QTabBar(parent) {
    setObjectName("gsTabs");
    setDrawBase(false);
    setExpanding(false);
    setMovable(true);
    setUsesScrollButtons(true);
    setElideMode(Qt::ElideRight);
    setAcceptDrops(true);
    setCursor(Qt::ArrowCursor);
    setFocusPolicy(Qt::NoFocus);
    setChangeCurrentOnDrag(false);
    connect(this, &QTabBar::currentChanged, this, [this] { refreshIcons(); });
}

// Крестик на выбранной (жёлтой) вкладке — тёмный, на остальных — светлый.
void TabStrip::refreshIcons() {
    for (int i = 1; i < count(); ++i)
        if (auto *b = qobject_cast<QToolButton *>(tabButton(i, QTabBar::RightSide)))
            b->setIcon(Icons::icon("close", 12, i == currentIndex() ? Theme::onAccent() : Theme::muted()));
}

bool TabStrip::isPageTab(const QVariant &d) { return d.canConvert<QObject *>() && d.metaType().id() != QMetaType::LongLong && qvariant_cast<QObject *>(d); }
QWidget *TabStrip::pageOf(const QVariant &d) { return isPageTab(d) ? qobject_cast<QWidget *>(qvariant_cast<QObject *>(d)) : nullptr; }
qint64 TabStrip::chatOf(const QVariant &d) { return d.metaType().id() == QMetaType::LongLong ? d.toLongLong() : 0; }

QSize TabStrip::tabSizeHint(int index) const {
    QSize s = QTabBar::tabSizeHint(index);
    s.setWidth(qBound(index == 0 ? 96 : 120, s.width(), 220));
    s.setHeight(34);
    return s;
}

void TabStrip::addCloseButton(int index) {
    auto *b = new QToolButton;
    b->setObjectName("tabClose");
    b->setCursor(Qt::PointingHandCursor);
    b->setAutoRaise(true);
    b->setFixedSize(20, 20);
    b->setIcon(Icons::icon("close", 12, Theme::muted()));
    b->setIconSize(QSize(12, 12));
    b->setToolTip("Закрыть вкладку");
    setTabButton(index, QTabBar::RightSide, b);
    QTimer::singleShot(0, this, [this] { refreshIcons(); });
    connect(b, &QToolButton::clicked, this, [this, b] {
        for (int i = 1; i < count(); ++i)
            if (tabButton(i, QTabBar::RightSide) == b) { emit closeRequested(i); return; }
    });
}

int TabStrip::addChatTab(qint64 chatId, const QString &title) {
    const int i = addTab(Icons::icon("chat", 14, Theme::muted()), title.isEmpty() ? QString("Чат") : title);
    setTabData(i, QVariant::fromValue<qint64>(chatId));
    setTabToolTip(i, title);
    addCloseButton(i);
    return i;
}

int TabStrip::addPageTab(QWidget *w, const QString &title) {
    const int i = addTab(title);
    setTabData(i, QVariant::fromValue<QObject *>(w));
    setTabToolTip(i, title + " — потяните вкладку вверх или вниз, чтобы открыть в отдельном окне");
    addCloseButton(i);
    return i;
}

int TabStrip::indexOfChat(qint64 id) const {
    for (int i = 1; i < count(); ++i) if (chatOf(tabData(i)) == id) return i;
    return -1;
}
int TabStrip::indexOfPage(QWidget *w) const {
    for (int i = 1; i < count(); ++i) if (pageOf(tabData(i)) == w) return i;
    return -1;
}

void TabStrip::mousePressEvent(QMouseEvent *e) {
    pressed_ = e->button() == Qt::LeftButton;
    if (e->button() == Qt::MiddleButton) {
        const int i = tabAt(e->pos());
        if (i > 0) { emit closeRequested(i); return; }
    }
    QTabBar::mousePressEvent(e);
}

void TabStrip::mouseMoveEvent(QMouseEvent *e) {
    const int i = currentIndex();
    if (pressed_ && (e->buttons() & Qt::LeftButton) && i > 0 && pageOf(tabData(i))) {
        // вытащили вкладку за пределы полосы по вертикали — это отдельное окно
        const int out = e->pos().y() < -26 ? -e->pos().y() : (e->pos().y() > height() + 26 ? e->pos().y() - height() : 0);
        if (out > 26) {
            pressed_ = false;
            QMouseEvent rel(QEvent::MouseButtonRelease, e->position(), e->globalPosition(), Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
            QTabBar::mouseReleaseEvent(&rel);
            emit tearOff(i, e->globalPosition().toPoint());
            return;
        }
    }
    QTabBar::mouseMoveEvent(e);
}

void TabStrip::mouseReleaseEvent(QMouseEvent *e) {
    pressed_ = false;
    QTabBar::mouseReleaseEvent(e);
}

void TabStrip::dragEnterEvent(QDragEnterEvent *e) {
    if (e->mimeData()->hasFormat("application/x-gsg-chat")) e->acceptProposedAction();
}
void TabStrip::dragMoveEvent(QDragMoveEvent *e) {
    if (e->mimeData()->hasFormat("application/x-gsg-chat")) e->acceptProposedAction();
}
void TabStrip::dropEvent(QDropEvent *e) {
    if (!e->mimeData()->hasFormat("application/x-gsg-chat")) return;
    bool ok = false;
    const qint64 id = QString::fromUtf8(e->mimeData()->data("application/x-gsg-chat")).toLongLong(&ok);
    if (ok && id) { e->acceptProposedAction(); emit chatDropped(id); }
}

FloatHost::FloatHost(QWidget *content, const QString &title) : content_(content), title_(title) {
    setWindowTitle(title + " · Ghost Shell Gram");
    setWindowIcon(QIcon(":/logo.png"));
    setAttribute(Qt::WA_DeleteOnClose);
    auto *v = new QVBoxLayout(this);
    v->setContentsMargins(0, 0, 0, 0);
    v->setSpacing(0);
    auto *bar = new QWidget;
    auto *h = new QHBoxLayout(bar);
    h->setContentsMargins(10, 6, 10, 6);
    auto *t = new QLabel(title);
    t->setStyleSheet("font-weight: 700; background: transparent;");
    h->addWidget(t, 1);
    auto *back = new QPushButton("В основное окно");
    back->setCursor(Qt::PointingHandCursor);
    back->setToolTip("Вернуть это окно вкладкой в главное окно");
    connect(back, &QPushButton::clicked, this, [this] {
        QWidget *c = content_;
        c->setParent(nullptr);
        emit dockBack(c, title_);
        close();
    });
    h->addWidget(back);
    v->addWidget(bar);
    content->setParent(this);
    content->setWindowFlags(Qt::Widget);
    v->addWidget(content, 1);
    content->show();
    resize(content->width() > 300 ? content->width() : 460, content->height() > 300 ? content->height() + 40 : 640);
}
