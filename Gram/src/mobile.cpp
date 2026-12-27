#include "mobile.h"
#include <QAbstractItemView>
#include <QApplication>
#include <QContextMenuEvent>
#include <QMouseEvent>
#include <QPointer>
#include <QScrollBar>
#include <QScroller>
#include <QScrollerProperties>
#include <QTimer>

namespace {
// Один такой объект на каждую прокручиваемую область: запоминает, где палец коснулся, и ждёт долгого нажатия.
class Touch : public QObject {
public:
    Touch(QAbstractScrollArea *a, QScroller *sc) : QObject(a), area_(a), sc_(sc) {
        timer_.setSingleShot(true);
        timer_.setInterval(520);
        connect(&timer_, &QTimer::timeout, this, [this] {
            if (!area_ || !sc_ || sc_->state() != QScroller::Pressed) return;      // уже тянем — это прокрутка, а не долгое нажатие
            if (area_->contextMenuPolicy() != Qt::CustomContextMenu && area_->viewport()->contextMenuPolicy() != Qt::CustomContextMenu) return;
            QContextMenuEvent ev(QContextMenuEvent::Mouse, pos_, area_->viewport()->mapToGlobal(pos_));
            QApplication::sendEvent(area_->viewport(), &ev);
        });
        connect(sc, &QScroller::stateChanged, this, [this](QScroller::State s) { if (s != QScroller::Pressed) timer_.stop(); });
        a->viewport()->installEventFilter(this);
    }
    bool eventFilter(QObject *, QEvent *e) override {
        if (e->type() == QEvent::MouseButtonPress) {
            auto *me = static_cast<QMouseEvent *>(e);
            if (me->button() == Qt::LeftButton) { pos_ = me->position().toPoint(); timer_.start(); }
        } else if (e->type() == QEvent::MouseButtonRelease) timer_.stop();
        return false;
    }
private:
    QPointer<QAbstractScrollArea> area_;
    QScroller *sc_;
    QPoint pos_;
    QTimer timer_;
};

// Ловит появление любой прокручиваемой области и учит её прокручиваться пальцем.
class Filter : public QObject {
public:
    bool eventFilter(QObject *o, QEvent *e) override {
        if (e->type() == QEvent::Polish || e->type() == QEvent::Show) {
            if (auto *a = qobject_cast<QAbstractScrollArea *>(o)) touchify(a);
        }
        return false;
    }
};
} // namespace

void touchify(QAbstractScrollArea *area) {
    if (!area || area->property("gsTouch").toBool()) return;
    area->setProperty("gsTouch", true);
    if (auto *v = qobject_cast<QAbstractItemView *>(area)) v->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    area->setHorizontalScrollBarPolicy(area->horizontalScrollBarPolicy() == Qt::ScrollBarAsNeeded ? Qt::ScrollBarAlwaysOff : area->horizontalScrollBarPolicy());
    area->verticalScrollBar()->setSingleStep(24);
    QScroller::grabGesture(area->viewport(), QScroller::LeftMouseButtonGesture);
    QScroller *sc = QScroller::scroller(area->viewport());
    QScrollerProperties p = sc->scrollerProperties();
    p.setScrollMetric(QScrollerProperties::DragStartDistance, 0.006);                                  // палец дрожит: меньше 6 мм — это нажатие, а не прокрутка
    p.setScrollMetric(QScrollerProperties::OvershootDragResistanceFactor, 0.4);
    p.setScrollMetric(QScrollerProperties::OvershootScrollDistanceFactor, 0.15);
    p.setScrollMetric(QScrollerProperties::DecelerationFactor, 0.07);
    p.setScrollMetric(QScrollerProperties::HorizontalOvershootPolicy, QScrollerProperties::OvershootAlwaysOff);
    // «Отскок» за край списка рисовал пустую полосу сверху (на снимках с телефона) — на телефоне его нет.
    p.setScrollMetric(QScrollerProperties::VerticalOvershootPolicy, QScrollerProperties::OvershootAlwaysOff);
    sc->setScrollerProperties(p);
    // На экране с дробным масштабом (телефон) Qt при прокрутке сдвигает готовые пиксели, а новую полосу рисует заново
    // с другим округлением: строки рвутся и двоятся. Поэтому после каждого сдвига перерисовываем область целиком.
    QObject::connect(area->verticalScrollBar(), &QScrollBar::valueChanged, area->viewport(), qOverload<>(&QWidget::update));
    new Touch(area, sc);
}

void installTouchFilter() {
    if (!uiMobile()) return;
    static Filter *f = new Filter;
    qApp->installEventFilter(f);
}
