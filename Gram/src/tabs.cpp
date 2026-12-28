#include "tabs.h"
#include "emoji.h"
#include "theme.h"
#include "mobile.h"
#include <QDialog>
#include <QLabel>
#include <QDragEnterEvent>
#include <QDropEvent>
#include <QHBoxLayout>
#include <QMimeData>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QPushButton>
#include <QRegularExpression>
#include <QWindow>
#include <QTimer>
#include <QToolButton>
#include <QVBoxLayout>

namespace {
constexpr int kBarH = 40;
constexpr int kFrame = 5;
QColor frameColor() { return Theme::bg().darker(165); }
}
std::function<void(QWidget *, const QString &)> g_openTab;

void presentPanel(QDialog *d, const QString &title) {
    d->setWindowTitle(title);
    if (uiMobile()) {                               // на телефоне окно настроек и прочих панелей — на весь экран, а не плавающая карточка посередине
        d->setWindowModality(Qt::ApplicationModal);
        d->showMaximized();
        return;
    }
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
    setMouseTracking(true);
    connect(this, &QTabBar::currentChanged, this, [this] { refreshIcons(); });
}

// Крестик на выбранной (жёлтой) вкладке — тёмный, на остальных — светлый.
void TabStrip::refreshIcons() {
    for (int i = 1; i < count(); ++i)
        if (auto *b = qobject_cast<QToolButton *>(tabButton(i, QTabBar::RightSide)))
            b->setIcon(Icons::icon("close", 12, i == currentIndex() ? Theme::text() : Theme::muted()));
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

// «+» как в браузере: стоит сразу за последней вкладкой, место под неё добавлено к ширине полосы
QRect TabStrip::plusRect() const {
    const int n = count();
    const int x = n > 0 ? tabRect(n - 1).right() + 8 : 8;
    return QRect(x, (height() - 26) / 2, 26, 26);
}
QSize TabStrip::sizeHint() const {
    QSize s = QTabBar::sizeHint();
    s.setWidth(s.width() + 44);
    return s;
}
QSize TabStrip::minimumSizeHint() const {
    QSize s = QTabBar::minimumSizeHint();
    s.setWidth(s.width() + 44);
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
    if (e->button() == Qt::LeftButton && plusRect().contains(e->pos())) {
        pressed_ = false;
        emit newTabRequested(e->globalPosition().toPoint());
        return;
    }
    pressed_ = e->button() == Qt::LeftButton;
    if (e->button() == Qt::MiddleButton) {
        const int i = tabAt(e->pos());
        if (i > 0) { emit closeRequested(i); return; }
    }
    QTabBar::mousePressEvent(e);
}

void TabStrip::leaveEvent(QEvent *e) {
    if (plusHover_) { plusHover_ = false; update(); }
    if (hover_ != -1) { hover_ = -1; update(); }
    QTabBar::leaveEvent(e);
}

// Вкладки как в Chrome: выбранная — «язычок» со скруглённым верхом и плавным переходом в окно под ним, остальные — только подсветка при наведении.
void TabStrip::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    QFont f = font();
    f.setPixelSize(13);
    p.setFont(f);
    const int cur = currentIndex();
    const int n = count();
    auto drawContent = [&](int i, const QRect &r, bool sel) {
        const QColor ink = sel ? Theme::text() : Theme::muted();
        int x = r.left() + 12;
        if (i == 0 || chatOf(tabData(i))) {
            p.drawPixmap(x, r.center().y() - 6, Icons::pixmap("chat", 14, ink));
            x += 21;
        }
        const int right = r.right() - (i > 0 ? 30 : 12);
        p.setPen(ink);
        p.drawText(QRect(x, r.top(), qMax(10, right - x), r.height()), Qt::AlignVCenter | Qt::AlignLeft,
                   fontMetrics().elidedText(tabText(i), Qt::ElideRight, qMax(10, right - x)));
    };
    for (int i = 0; i < n; ++i) {
        if (i == cur) continue;
        const QRect r = tabRect(i);
        if (i == hover_) {
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(255, 255, 255, 22));
            p.drawRoundedRect(QRectF(r).adjusted(1, 3, -1, -4), Theme::rad(8), Theme::rad(8));
        } else if (i + 1 < n && i + 1 != cur && i + 1 != hover_) {      // тонкий разделитель между соседними невыбранными вкладками
            p.setPen(QColor(255, 255, 255, 30));
            p.drawLine(r.right(), r.top() + 9, r.right(), r.bottom() - 9);
        }
        drawContent(i, r, false);
    }
    if (cur >= 0) {
        const QRect r = tabRect(cur);
        const qreal L = r.left(), R = r.right() + 1, T = r.top(), B = r.bottom() + 1;
        const qreal rr = qMax(2, Theme::rad(10)), fl = qMax(0, Theme::rad(8));
        QPainterPath path;
        const bool flareL = L >= fl;
        path.moveTo(flareL ? L - fl : L, B);
        if (flareL) path.quadTo(L, B, L, B - fl);
        path.lineTo(L, T + rr);
        path.arcTo(QRectF(L, T, rr * 2, rr * 2), 180, -90);
        path.lineTo(R - rr, T);
        path.arcTo(QRectF(R - rr * 2, T, rr * 2, rr * 2), 90, -90);
        path.lineTo(R, B - fl);
        path.quadTo(R, B, R + fl, B);
        path.closeSubpath();
        p.setPen(Qt::NoPen);
        QColor fill = Theme::bg();                  // выбранная вкладка светлее рамки: слегка подкрашена в фиолетовый
        const QColor pu = Theme::purple();
        fill = QColor(fill.red() + (pu.red() - fill.red()) * 22 / 100, fill.green() + (pu.green() - fill.green()) * 22 / 100, fill.blue() + (pu.blue() - fill.blue()) * 22 / 100);
        p.setBrush(fill);
        p.drawPath(path);
        drawContent(cur, r, true);
    }
    {   // «+» — новая вкладка
        const QRect pr = plusRect();
        if (plusHover_) {
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(255, 255, 255, 30));
            p.drawRoundedRect(QRectF(pr), Theme::rad(8), Theme::rad(8));
        }
        p.drawPixmap(pr.center().x() - 8, pr.center().y() - 8, Icons::pixmap("plus", 16, plusHover_ ? Theme::text() : Theme::muted()));
    }
}

void TabStrip::mouseMoveEvent(QMouseEvent *e) {
    const bool ph = plusRect().contains(e->pos());
    if (ph != plusHover_) { plusHover_ = ph; setCursor(ph ? Qt::PointingHandCursor : Qt::ArrowCursor); setToolTip(ph ? "Новая вкладка" : QString()); update(); }
    const int h = tabAt(e->pos());
    if (h != hover_) { hover_ = h; update(); }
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
    bar->setObjectName("floatBar");
    bar->setAttribute(Qt::WA_StyledBackground, true);
    bar->setStyleSheet(QString("QWidget#floatBar { background: %1; }").arg(frameColor().name()));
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


// ---------- своя рамка окна ----------


TitleBar::TitleBar(QWidget *window, TabStrip *tabs) : win_(window) {
    setFixedHeight(kBarH);
    auto *h = new QHBoxLayout(this);
    h->setContentsMargins(6, 0, 0, 0);
    h->setSpacing(0);
    h->addWidget(tabs, 0, Qt::AlignBottom);
    h->addStretch(1);
    auto *logo = new QLabel;
    logo->setPixmap(QPixmap(":/logo.png").scaled(16, 16, Qt::KeepAspectRatio, Qt::SmoothTransformation));
    logo->setAttribute(Qt::WA_TransparentForMouseEvents);
    logo->setStyleSheet("background: transparent;");
    title_ = new QLabel;
    title_->setAttribute(Qt::WA_TransparentForMouseEvents);
    badge_ = new QLabel;
    badge_->setAttribute(Qt::WA_TransparentForMouseEvents);
    h->addWidget(logo);
    h->addSpacing(7);
    h->addWidget(title_);
    h->addSpacing(7);
    h->addWidget(badge_);
    h->addSpacing(14);
    auto mk = [&](const char *name, const QString &tip, bool closeBtn) {
        auto *b = new QToolButton;
        b->setObjectName(closeBtn ? "winClose" : "winBtn");
        b->setFixedSize(46, kBarH);
        b->setIconSize(QSize(16, 16));
        b->setToolTip(tip);
        b->setFocusPolicy(Qt::NoFocus);
        b->setCursor(Qt::ArrowCursor);
        Q_UNUSED(name);
        h->addWidget(b);
        return b;
    };
    min_ = mk("min", "Свернуть", false);
    max_ = mk("max", "Развернуть", false);
    close_ = mk("close", "Закрыть", true);
    connect(min_, &QToolButton::clicked, win_, [this] { win_->showMinimized(); });
    connect(max_, &QToolButton::clicked, this, [this] { toggleMax(); });
    connect(close_, &QToolButton::clicked, win_, [this] { win_->close(); });
    syncState();
}

void TitleBar::setTitle(const QString &t) {
    static const QRegularExpression re("^\\((\\d+)\\)\\s*(.*)$");
    const auto m = re.match(t);
    title_->setText(m.hasMatch() ? m.captured(2) : t);
    badge_->setText(m.hasMatch() ? m.captured(1) : QString());
    badge_->setVisible(m.hasMatch());
}

void TitleBar::syncState() {
    const bool mx = win_->isMaximized() || win_->isFullScreen();
    min_->setIcon(Icons::icon("winmin", 16, Theme::text()));
    max_->setIcon(Icons::icon(mx ? "winrestore" : "winmax", 16, Theme::text()));
    max_->setToolTip(mx ? "Вернуть в окно" : "Развернуть");
    close_->setIcon(Icons::icon("close", 16, Theme::text()));
    title_->setStyleSheet(QString("background: transparent; color: %1; font-size: 13px; font-weight: 600;").arg(Theme::muted().name()));
    badge_->setStyleSheet(QString("background: %1; color: %2; border-radius: %3px; padding: 1px 7px; font-size: 11px; font-weight: 700;")
                              .arg(Theme::accent().name(), Theme::onAccent().name()).arg(Theme::rad(9)));
    update();
}

void TitleBar::toggleMax() {
    if (win_->isMaximized()) win_->showNormal(); else win_->showMaximized();
}

void TitleBar::paintEvent(QPaintEvent *) {}

void TitleBar::mousePressEvent(QMouseEvent *e) {
    if (e->button() == Qt::LeftButton) {
        if (auto *wh = win_->windowHandle()) wh->startSystemMove();
        e->accept();
        return;
    }
    QWidget::mousePressEvent(e);
}

void TitleBar::mouseDoubleClickEvent(QMouseEvent *e) {
    if (e->button() == Qt::LeftButton) { toggleMax(); e->accept(); return; }
    QWidget::mouseDoubleClickEvent(e);
}

FrameShell::FrameShell(QWidget *window) : win_(window) {
    setMouseTracking(true);
    auto *l = new QVBoxLayout(this);
    l->setSpacing(0);
    l->setContentsMargins(kFrame, kFrame, kFrame, kFrame);
}

void FrameShell::setMaximizedLook(bool on) {
    max_ = on;
    const int m = on ? 0 : kFrame;
    layout()->setContentsMargins(m, m, m, m);
    update();
}

void FrameShell::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.fillRect(rect(), frameColor());
    const int m = max_ ? 0 : kFrame;
    p.fillRect(QRect(m, m + kBarH, width() - 2 * m, height() - 2 * m - kBarH), Theme::bg());
    if (!max_) {
        p.setPen(QColor(255, 255, 255, 38));
        p.drawRect(rect().adjusted(0, 0, -1, -1));
    }
}

Qt::Edges FrameShell::edgesAt(const QPoint &pt) const {
    if (max_ || win_->isFullScreen()) return {};
    Qt::Edges e;
    if (pt.x() < kFrame) e |= Qt::LeftEdge;
    if (pt.x() >= width() - kFrame) e |= Qt::RightEdge;
    if (pt.y() < kFrame) e |= Qt::TopEdge;
    if (pt.y() >= height() - kFrame) e |= Qt::BottomEdge;
    return e;
}

void FrameShell::mouseMoveEvent(QMouseEvent *e) {
    const Qt::Edges ed = edgesAt(e->pos());
    if (!ed) { unsetCursor(); return; }
    const bool h = ed & (Qt::LeftEdge | Qt::RightEdge), v = ed & (Qt::TopEdge | Qt::BottomEdge);
    if (h && v) setCursor(((ed & Qt::LeftEdge) && (ed & Qt::TopEdge)) || ((ed & Qt::RightEdge) && (ed & Qt::BottomEdge)) ? Qt::SizeFDiagCursor : Qt::SizeBDiagCursor);
    else setCursor(h ? Qt::SizeHorCursor : Qt::SizeVerCursor);
}

void FrameShell::mousePressEvent(QMouseEvent *e) {
    const Qt::Edges ed = edgesAt(e->pos());
    if (e->button() == Qt::LeftButton && ed) {
        if (auto *wh = win_->windowHandle()) wh->startSystemResize(ed);
        return;
    }
    QWidget::mousePressEvent(e);
}
