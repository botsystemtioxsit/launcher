#pragma once
#include <QHash>
#include "models.h"
#include <QListView>
#include <QStyledItemDelegate>
#include <functional>

// Рисует переписку: пузыри слева и справа, разделители дней, фото, время и отметку отправки.
class BubbleDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    explicit BubbleDelegate(bool groupChat, QObject *parent = nullptr);
    void setGroup(bool g) { group_ = g; }
    std::function<QPixmap(const MsgInfo &, int)> avatarFor;      // аватарка автора на углу пузыря
    QRect bubbleRect(const QStyleOptionViewItem &opt, const QModelIndex &idx) const;   // где нарисован пузырь (для линий ответов)
    QRect avatarRect(const QStyleOptionViewItem &opt, const QModelIndex &idx) const;   // где нарисована аватарка автора (нажатие открывает профиль)
    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
    QSize sizeHint(const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
private:
    bool group_;
    struct Layout { int dayH; int w; int h; int textH; int imgW; int imgH; int senderH; QRect text; };
    Layout layoutFor(const QStyleOptionViewItem &opt, const QModelIndex &idx) const;
    // Раскладка пузыря (перенос строк, размеры) считается один раз на сообщение и ширину: раньше — заново в каждом кадре прокрутки и для sizeHint, и для paint, и для линий ответов
    mutable QHash<quint64, Layout> layouts_;
    int epoch_ = 0;     // растёт при смене любых настроек вида: готовые раскладки и картинки пузырей устаревают
};

// Переписка: поверх обычного списка рисуются красные линии «ответ на сообщение» (ветка, как в обсуждениях).
class MessageView : public QListView {
    Q_OBJECT
public:
    using QListView::QListView;
signals:
    void avatarClicked(const MsgInfo &m);                     // нажали на аватарку автора сообщения
protected:
    void paintEvent(QPaintEvent *e) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
private:
    bool avatarAt(const QPoint &pos, MsgInfo *out) const;
};

// Лента аватарок слева: только круглые аватарки, красная точка — непрочитанные.
class RailDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
    QSize sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const override { return QSize(72, 72); }
};

// Список чатов с названиями (поиск).
class ChatDelegate : public QStyledItemDelegate {
    Q_OBJECT
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    void paint(QPainter *p, const QStyleOptionViewItem &opt, const QModelIndex &idx) const override;
    QSize sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const override;
};
