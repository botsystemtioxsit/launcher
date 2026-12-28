#pragma once
// Ползунок, который ставится ровно туда, куда нажали, и не заставляет перерисовывать весь интерфейс на каждом шаге.
//
// Обычный QSlider при нажатии на дорожку двигается на «страницу», а не к пальцу или курсору: при частых нажатиях
// казалось, что ползунок «принимает позицию через раз». А каждое значение сразу уходило в настройки: сохранение
// файла и перекраска всего окна на каждый шаг, из-за чего события мыши копились и движение выходило рваным.
#include <QMouseEvent>
#include <QPointer>
#include <QSlider>
#include <QStyle>
#include <QTimer>
#include <functional>
#include <memory>

class GhostSlider : public QSlider {
public:
    explicit GhostSlider(Qt::Orientation o = Qt::Horizontal, QWidget *parent = nullptr) : QSlider(o, parent) {
        setMinimumHeight(26);   // по высоте удобно попадать, ползунок крупнее самой дорожки
        setCursor(Qt::PointingHandCursor);
    }
    int valueAtPos(const QPoint &p) const {
        const int h = kHandle;
        if (orientation() == Qt::Horizontal)
            return QStyle::sliderValueFromPosition(minimum(), maximum(), p.x() - h / 2, qMax(1, width() - h), invertedAppearance());
        return QStyle::sliderValueFromPosition(minimum(), maximum(), p.y() - h / 2, qMax(1, height() - h), !invertedAppearance());
    }

protected:
    void mousePressEvent(QMouseEvent *e) override {
        if (e->button() != Qt::LeftButton) { QSlider::mousePressEvent(e); return; }
        setSliderDown(true);
        setValue(valueAtPos(e->position().toPoint()));
        e->accept();
    }
    void mouseMoveEvent(QMouseEvent *e) override {
        if (!isSliderDown()) { QSlider::mouseMoveEvent(e); return; }
        setValue(valueAtPos(e->position().toPoint()));
        e->accept();
    }
    void mouseReleaseEvent(QMouseEvent *e) override {
        if (e->button() != Qt::LeftButton || !isSliderDown()) { QSlider::mouseReleaseEvent(e); return; }
        setValue(valueAtPos(e->position().toPoint()));
        setSliderDown(false);
        e->accept();
    }

private:
    static constexpr int kHandle = 16;   // как в стиле (theme.cpp: QSlider::handle width 16px)
};

// Ползунок с применением значения: во время движения не чаще раза в 90 мс, а когда отпустили — сразу и точным значением.
inline QSlider *makeSlider(QObject *owner, int min, int max, int value, std::function<void(int)> apply, int minWidth = 190) {
    auto *s = new GhostSlider(Qt::Horizontal);
    s->setRange(min, max);
    s->setValue(value);
    s->setMinimumWidth(minWidth);
    auto *timer = new QTimer(s);
    timer->setSingleShot(true);
    timer->setInterval(90);
    auto fn = std::make_shared<std::function<void(int)>>(std::move(apply));
    QObject::connect(timer, &QTimer::timeout, s, [s, fn] { (*fn)(s->value()); });
    QObject::connect(s, &QSlider::valueChanged, s, [s, timer, fn] {
        if (s->isSliderDown()) { if (!timer->isActive()) timer->start(); }   // двигают: применяем не на каждом шаге
        else { timer->stop(); (*fn)(s->value()); }                              // нажали/колесо/клавиши: сразу
    });
    QObject::connect(s, &QSlider::sliderReleased, s, [s, timer, fn] { timer->stop(); (*fn)(s->value()); });
    Q_UNUSED(owner);
    return s;
}
