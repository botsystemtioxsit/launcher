#pragma once
#include <QStyledItemDelegate>

// Рисует переписку: пузыри слева и справа, разделители дней, фото, время и отметку отправки.
class BubbleDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    explicit BubbleDelegate(bool groupChat, QObject *parent = nullptr);
    void setGroup(bool g) { group_ = g; }
    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
    QSize sizeHint(const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
private:
    bool group_;
    struct Layout { int dayH; int w; int h; int textH; int imgW; int imgH; int senderH; QRect text; };
    Layout layoutFor(const QStyleOptionViewItem &opt, const QModelIndex &idx) const;
};

// Список чатов слева.
class ChatDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
    QSize sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const override { return QSize(300, 68); }
};
