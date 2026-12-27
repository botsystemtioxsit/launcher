#pragma once
#include <QElapsedTimer>
#include <QObject>
#include <QPoint>
#include <QTimer>
#include <QVector>

// Прокрутка пальцем с инерцией для самодельных (нарисованных вручную) списков телефона.
// Не использует QAbstractScrollArea и QScroller: у них на Android на некоторых телефонах ломается перерисовка при прокрутке
// (строки двоятся, верх экрана «рвётся»). Здесь список каждый кадр рисуется целиком, готовые пиксели не сдвигаются.
class Kinetic : public QObject {
    Q_OBJECT
public:
    explicit Kinetic(Qt::Orientation o, QObject *parent = nullptr);
    qreal offset() const { return off_; }
    qreal maxOffset() const { return max_; }
    void setMax(qreal m);                    // сколько можно прокрутить (0 — незачем)
    void setOffset(qreal v);
    bool dragging() const { return dragging_; }
    bool flying() const { return fling_.isActive(); }
    void press(const QPoint &p);
    void move(const QPoint &p);
    bool release(const QPoint &p);           // true — это было простое нажатие (не прокрутка и не долгое нажатие)
    void cancel();                           // сбросить жест (например, окно потеряло нажатие)
    void wheel(qreal pixels);                // колесо мыши (проверка на компьютере)
signals:
    void changed();                          // сдвиг изменился — перерисовать
    void longPress(QPoint at);               // палец держат дольше ~0,5 с на месте
    void settled();                          // прокрутка кончилась (отпустили без разгона или инерция остановилась)
private:
    Qt::Orientation o_;
    qreal off_ = 0, max_ = 0, startOff_ = 0, v_ = 0;
    QPoint pressPos_;
    bool down_ = false, dragging_ = false, longFired_ = false;
    struct Sample { qint64 t; qreal off; };
    QVector<Sample> samples_;
    QElapsedTimer clock_, tick_;
    QTimer fling_, longTimer_;
    QPoint lastPos_;
    void step();
};
