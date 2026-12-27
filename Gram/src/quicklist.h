#pragma once
#ifdef GSG_QUICK_LIST
#include <QModelIndex>
#include <QPointer>
#include <QWidget>

class QAbstractItemModel;
class QQuickWidget;
class QuickRows;

// Список чатов телефона на видеокарте (Qt Quick ListView внутри QQuickWidget). Прокрутку и кадры ведёт видеокарта, а не процессор:
// у списка из обычных виджетов на ряде телефонов были лаги и «шов» из двух разных кадров. Если QML не загрузился — ok() == false,
// и приложение берёт прежний PhoneList.
class QuickChatList : public QWidget {
    Q_OBJECT
public:
    explicit QuickChatList(QWidget *parent = nullptr);
    bool ok() const { return ok_; }
    QString error() const { return err_; }
    void setModel(QAbstractItemModel *m);
    QModelIndex indexAt(const QPoint &p) const;       // строка под точкой (в координатах этого виджета)
    QQuickWidget *quick() const { return q_; }
signals:
    void clicked(const QModelIndex &index);
private slots:
    void onTapped(int row);
    void onHeld(int x, int y);
private:
    void pushTheme();
    QQuickWidget *q_ = nullptr;
    QuickRows *rows_ = nullptr;
    bool ok_ = false;
    QString err_;
};
#endif
