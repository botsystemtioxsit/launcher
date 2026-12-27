#include "kinetic.h"
#include <QApplication>
#include <QtMath>

Kinetic::Kinetic(Qt::Orientation o, QObject *parent) : QObject(parent), o_(o) {
    clock_.start();
    fling_.setInterval(16);
    connect(&fling_, &QTimer::timeout, this, &Kinetic::step);
    longTimer_.setSingleShot(true);
    longTimer_.setInterval(520);
    connect(&longTimer_, &QTimer::timeout, this, [this] {
        if (down_ && !dragging_) { longFired_ = true; emit longPress(pressPos_); }
    });
}

void Kinetic::setMax(qreal m) {
    max_ = qMax<qreal>(0, m);
    if (off_ > max_) { off_ = max_; emit changed(); }
}

void Kinetic::setOffset(qreal v) {
    v = qBound<qreal>(0, v, max_);
    if (qFuzzyCompare(v + 1, off_ + 1)) return;
    off_ = v;
    emit changed();
}

void Kinetic::press(const QPoint &p) {
    fling_.stop();
    v_ = 0;
    pressPos_ = lastPos_ = p;
    down_ = true;
    dragging_ = false;
    longFired_ = false;
    startOff_ = off_;
    samples_.clear();
    samples_.push_back({clock_.elapsed(), off_});
    longTimer_.start();
}

void Kinetic::move(const QPoint &p) {
    if (!down_) return;
    lastPos_ = p;
    const QPoint d = p - pressPos_;
    const int along = o_ == Qt::Vertical ? d.y() : d.x();
    if (!dragging_) {
        if (qAbs(d.x()) < QApplication::startDragDistance() && qAbs(d.y()) < QApplication::startDragDistance()) return;
        dragging_ = true;
        longTimer_.stop();
    }
    const qreal want = startOff_ - along;
    const qreal v = qBound<qreal>(0, want, max_);
    if (!qFuzzyCompare(v + 1, off_ + 1)) { off_ = v; emit changed(); }
    samples_.push_back({clock_.elapsed(), off_});
    while (samples_.size() > 2 && clock_.elapsed() - samples_.first().t > 140) samples_.removeFirst();
}

bool Kinetic::release(const QPoint &p) {
    Q_UNUSED(p);
    longTimer_.stop();
    if (!down_) return false;
    down_ = false;
    if (dragging_) {
        dragging_ = false;
        qreal v = 0;
        if (samples_.size() >= 2) {
            const Sample &a = samples_.first(), &b = samples_.last();
            const qint64 dt = qMax<qint64>(1, b.t - a.t);
            if (clock_.elapsed() - b.t < 90) v = (b.off - a.off) * 1000.0 / dt;      // палец ещё двигался в момент отпускания
        }
        v = qBound<qreal>(-7000, v, 7000);
        if (qAbs(v) > 140) {
            v_ = v;
            tick_.start();
            fling_.start();
        } else emit settled();
        return false;
    }
    return !longFired_;
}

void Kinetic::cancel() {
    longTimer_.stop();
    down_ = dragging_ = false;
    fling_.stop();
    v_ = 0;
}

void Kinetic::step() {
    const qreal dt = qBound<qreal>(0.001, tick_.restart() / 1000.0, 0.05);
    off_ += v_ * dt;
    v_ *= qExp(-dt * 3.4);                   // трение: после рывка список плавно замедляется
    bool stop = qAbs(v_) < 30;
    if (off_ <= 0) { off_ = 0; stop = true; }
    if (off_ >= max_) { off_ = max_; stop = true; }
    emit changed();
    if (stop) { fling_.stop(); v_ = 0; emit settled(); }
}

void Kinetic::wheel(qreal pixels) {
    fling_.stop();
    setOffset(off_ - pixels);
    emit settled();
}
