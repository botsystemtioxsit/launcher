#pragma once
#include "kinetic.h"
#include <QAbstractItemDelegate>
#include <QAbstractItemModel>
#include <QPointer>
#include <QWidget>

// Список чатов телефона. Нарисован вручную и прокручивается своей инерцией (Kinetic): никаких QListView/QScroller/QScrollBar,
// каждый кадр рисуется целиком. Прежний QListView на ряде телефонов «рвал» картинку при прокрутке — строки двоились.
class PhoneList : public QWidget {
    Q_OBJECT
public:
    explicit PhoneList(QWidget *parent = nullptr);
    void setModel(QAbstractItemModel *m);
    void setDelegate(QAbstractItemDelegate *d) { del_ = d; update(); }
    QModelIndex indexAt(const QPoint &p) const;
    qreal offset() const { return kin_->offset(); }
    void setRound(int radius) { radius_ = radius; update(); }
signals:
    void clicked(const QModelIndex &index);
protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void wheelEvent(QWheelEvent *e) override;
    void resizeEvent(QResizeEvent *e) override;
    QSize sizeHint() const override { return QSize(300, 400); }
private:
    QPointer<QAbstractItemModel> model_;
    QAbstractItemDelegate *del_ = nullptr;
    Kinetic *kin_;
    int pressRow_ = -1;
    int radius_ = 28;
    static constexpr int kPad = 6;
    int rowH() const;
    int rows() const { return model_ ? model_->rowCount() : 0; }
    void relayout();
};
