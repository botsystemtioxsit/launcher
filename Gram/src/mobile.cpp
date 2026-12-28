#include "mobile.h"
#include "sheet.h"
#include <QComboBox>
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
        frame_.setInterval(16);
        // Покадрово перерисовываем только саму прокручиваемую область (а не всё окно с шапкой и полем ввода: раньше это было ×3 по времени и не оставляло
        // процессору места на нажатия) и только если она действительно сдвинулась
        connect(&frame_, &QTimer::timeout, this, [this] {
            if (!area_) return;
            const int v = area_->verticalScrollBar()->value(), h = area_->horizontalScrollBar()->value();
            if (v == lastV_ && h == lastH_) return;
            lastV_ = v; lastH_ = h;
            area_->viewport()->update();
        });
        connect(sc, &QScroller::stateChanged, this, [this](QScroller::State s) {
            if (s == QScroller::Dragging || s == QScroller::Scrolling) { lastV_ = lastH_ = -1; frame_.start(); } else frame_.stop();      // покадрово целым окном, пока палец тянет или список едет
            if (s != QScroller::Pressed) timer_.stop();
            // прокрутка кончилась — перерисовываем окно целиком: так исчезает любой «след» от частичного обновления (рваные строки на некоторых телефонах)
            if (s == QScroller::Inactive && area_) QTimer::singleShot(40, area_, [a = area_] { if (a && a->window()) a->window()->update(); });
        });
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
    QTimer timer_, frame_;
    int lastV_ = -1, lastH_ = -1;
};

// Выпадающий список (QComboBox) на телефоне: его всплывающее окно «сдвигает» нажатия, как и меню. Вместо него — панель внутри окна.
class ComboSheet : public QObject {
public:
    using QObject::QObject;
    bool eventFilter(QObject *o, QEvent *e) override {
        auto *cb = qobject_cast<QComboBox *>(o);
        if (!cb || !cb->isEnabled()) return false;
        if (e->type() == QEvent::MouseButtonPress) { pressed_ = true; return true; }
        if (e->type() == QEvent::MouseButtonRelease && pressed_) {
            pressed_ = false;
            QPointer<QComboBox> p(cb);
            QTimer::singleShot(0, cb, [p] {
                if (!p) return;
                QMenu m;
                for (int i = 0; i < p->count(); ++i) {
                    QAction *a = m.addAction(p->itemText(i));
                    a->setCheckable(true);
                    a->setChecked(i == p->currentIndex());
                    a->setData(i);
                }
                if (QAction *r = sheetExec(&m, p)) {
                    const int i = r->data().toInt();
                    p->setCurrentIndex(i);
                    emit p->activated(i);
                    emit p->textActivated(p->itemText(i));
                }
            });
            return true;
        }
        return false;
    }
private:
    bool pressed_ = false;
};

// Ловит появление любой прокручиваемой области и учит её прокручиваться пальцем.
class Filter : public QObject {
public:
    bool eventFilter(QObject *o, QEvent *e) override {
        if (e->type() == QEvent::Polish) {
            if (auto *cb = qobject_cast<QComboBox *>(o)) {
                if (!cb->property("gsSheet").toBool()) { cb->setProperty("gsSheet", true); cb->installEventFilter(new ComboSheet(cb)); }
            }
        }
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
