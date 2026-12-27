#include "phonelist.h"
#include "theme.h"
#include <QContextMenuEvent>
#include <QCoreApplication>
#include <QMouseEvent>
#include <QPainter>
#include <QPainterPath>
#include <QStyleOptionViewItem>
#include <QWheelEvent>
#include <QtMath>

PhoneList::PhoneList(QWidget *parent) : QWidget(parent) {
    kin_ = new Kinetic(Qt::Vertical, this);
    // Каждый кадр прокрутки перерисовывает окно ЦЕЛИКОМ: Qt на Android заливает в видеопамять только «грязный» прямоугольник,
    // и если один такой кадр потерялся, на экране остаётся шов из двух разных кадров. Полный кадр шва не оставляет.
    connect(kin_, &Kinetic::changed, this, [this] { if (QWidget *w = window()) w->update(); else update(); });
    // Когда прокрутка кончилась — перерисовываем окно целиком: если где-то остался «след» от частичного обновления, он исчезнет
    connect(kin_, &Kinetic::settled, this, [this] { update(); if (QWidget *w = window()) w->update(); });
    connect(kin_, &Kinetic::longPress, this, [this](QPoint at) {
        pressRow_ = -1;
        QContextMenuEvent ev(QContextMenuEvent::Other, at, mapToGlobal(at));
        QCoreApplication::sendEvent(this, &ev);        // при политике CustomContextMenu уходит сигналом customContextMenuRequested
        update();
    });
    setAttribute(Qt::WA_OpaquePaintEvent, false);
}

void PhoneList::setModel(QAbstractItemModel *m) {
    model_ = m;
    if (!m) return;
    auto kick = [this] { relayout(); update(); };
    connect(m, &QAbstractItemModel::rowsInserted, this, kick);
    connect(m, &QAbstractItemModel::rowsRemoved, this, kick);
    connect(m, &QAbstractItemModel::modelReset, this, kick);
    connect(m, &QAbstractItemModel::layoutChanged, this, kick);
    connect(m, &QAbstractItemModel::dataChanged, this, [this] { update(); });
    relayout();
}

int PhoneList::rowH() const {
    if (del_ && model_ && model_->rowCount() > 0) {
        QStyleOptionViewItem o;
        o.initFrom(this);
        const int h = del_->sizeHint(o, model_->index(0, 0)).height();
        if (h > 20) return h;
    }
    return 68;
}

void PhoneList::relayout() {
    kin_->setMax(rows() * rowH() + 2 * kPad - height());
}

void PhoneList::resizeEvent(QResizeEvent *) { relayout(); }

QModelIndex PhoneList::indexAt(const QPoint &p) const {
    if (!model_) return {};
    const int y = p.y() + qRound(kin_->offset()) - kPad;
    if (y < 0) return {};
    const int r = y / rowH();
    return r >= 0 && r < rows() ? model_->index(r, 0) : QModelIndex();
}

void PhoneList::paintEvent(QPaintEvent *) {
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    const qreal rad = Theme::rad(radius_);
    QPainterPath shape;
    shape.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), rad, rad);
    p.save();
    p.setClipPath(shape);
    p.fillRect(rect(), Theme::bg().darker(260));         // одно сплошное чёрное поле: ничего не просвечивает и не зависит от старых пикселей
    if (del_ && model_) {
        const int rh = rowH(), off = qRound(kin_->offset());
        const int first = qMax(0, (off - kPad) / rh), last = qMin(rows() - 1, (off + height() - kPad) / rh);
        for (int r = first; r <= last; ++r) {
            QStyleOptionViewItem o;
            o.initFrom(this);
            o.font = p.font();                          // шрифт, которым реально рисуем (из стиля): иначе ширина времени и значков считается по другому и обрезается
            o.rect = QRect(0, kPad + r * rh - off, width(), rh);
            o.state = QStyle::State_Enabled;
            if (r == pressRow_ && !kin_->dragging()) o.state |= QStyle::State_MouseOver;
            del_->paint(&p, o, model_->index(r, 0));
        }
        // тонкая полоска-указатель прокрутки
        if (kin_->maxOffset() > 0 && (kin_->dragging() || kin_->flying())) {
            const qreal total = rows() * rh + 2 * kPad;
            const qreal h = qMax<qreal>(36, height() * height() / total);
            const qreal y = (height() - h) * kin_->offset() / kin_->maxOffset();
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(255, 255, 255, 70));
            p.drawRoundedRect(QRectF(width() - 6, y, 3, h), 1.5, 1.5);
        }
    }
    p.restore();
    p.setPen(QPen(QColor(255, 255, 255, 22), 1));
    p.setBrush(Qt::NoBrush);
    p.drawPath(shape);
}

void PhoneList::mousePressEvent(QMouseEvent *e) {
    pressRow_ = indexAt(e->position().toPoint()).isValid() ? indexAt(e->position().toPoint()).row() : -1;
    kin_->press(e->position().toPoint());
    update();
}

void PhoneList::mouseMoveEvent(QMouseEvent *e) {
    kin_->move(e->position().toPoint());
    if (kin_->dragging() && pressRow_ >= 0) { pressRow_ = -1; update(); }
}

void PhoneList::mouseReleaseEvent(QMouseEvent *e) {
    const QPoint pt = e->position().toPoint();
    const bool tap = kin_->release(pt);
    const int row = pressRow_;
    pressRow_ = -1;
    update();
    if (tap && row >= 0) {
        const QModelIndex i = indexAt(pt);
        if (i.isValid() && i.row() == row) emit clicked(i);
    }
}

void PhoneList::wheelEvent(QWheelEvent *e) {
    kin_->wheel(e->pixelDelta().isNull() ? e->angleDelta().y() / 120.0 * 60 : e->pixelDelta().y());
}
