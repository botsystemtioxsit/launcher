#pragma once
#include <QTabBar>
#include <QWidget>
#include <functional>

// Вкладки сверху окна, как в браузере: «Чаты» (стартовая) и ещё вкладки — закреплённые чаты и окна (подарки и т. п.).
// Вкладку-окно можно вытащить вверх или вниз за полосу — она станет отдельным окном, и вернуть кнопкой «В основное окно».
// Чат во вкладку кладётся перетаскиванием кружка чата из ленты вверх, на полосу вкладок.
class TabStrip : public QTabBar {
    Q_OBJECT
public:
    explicit TabStrip(QWidget *parent = nullptr);
    static bool isPageTab(const QVariant &d);          // во вкладке лежит окно (а не чат)
    static QWidget *pageOf(const QVariant &d);
    static qint64 chatOf(const QVariant &d);           // номер чата или 0
    int addChatTab(qint64 chatId, const QString &title);
    int addPageTab(QWidget *w, const QString &title);
    int indexOfChat(qint64 chatId) const;
    int indexOfPage(QWidget *w) const;
signals:
    void closeRequested(int index);
    void tearOff(int index, const QPoint &globalPos);
    void chatDropped(qint64 chatId);
    void newTabRequested(const QPoint &globalPos);     // нажали «+» в конце полосы
protected:
    void mousePressEvent(QMouseEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void dragEnterEvent(QDragEnterEvent *e) override;
    void dragMoveEvent(QDragMoveEvent *e) override;
    void dropEvent(QDropEvent *e) override;
    void paintEvent(QPaintEvent *e) override;
    void leaveEvent(QEvent *e) override;
    QSize tabSizeHint(int index) const override;
    QSize sizeHint() const override;
    QSize minimumSizeHint() const override;
private:
    QRect plusRect() const;                            // кнопка «+» сразу за последней вкладкой
    bool plusHover_ = false;
    void addCloseButton(int index);
    void refreshIcons();
    bool pressed_ = false;
    int hover_ = -1;
};

// Своя рамка окна вместо системной синей: вкладки слева, название и кнопки окна справа (как в Chrome и Проводнике).
class TitleBar : public QWidget {
    Q_OBJECT
public:
    TitleBar(QWidget *window, TabStrip *tabs);
    void setTitle(const QString &title);
    void syncState();                  // значок «развернуть/вернуть» и цвета
protected:
    void paintEvent(QPaintEvent *e) override;
    void mousePressEvent(QMouseEvent *e) override;
    void mouseDoubleClickEvent(QMouseEvent *e) override;
private:
    void toggleMax();
    QWidget *win_;
    class QLabel *title_, *badge_;
    class QToolButton *min_, *max_, *close_;
};

// Корень окна: по краю полоска для растягивания мышью (у окна без системной рамки её нет) и тонкая обводка.
class FrameShell : public QWidget {
    Q_OBJECT
public:
    explicit FrameShell(QWidget *window);
    void setMaximizedLook(bool on);
protected:
    void paintEvent(QPaintEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
    void mousePressEvent(QMouseEvent *e) override;
private:
    Qt::Edges edgesAt(const QPoint &p) const;
    QWidget *win_;
    bool max_ = false;
};

// Окно, которое открылось вкладкой, можно открыть из любого места: если вкладки есть — окно ляжет во вкладку, иначе откроется как диалог.
extern std::function<void(QWidget *, const QString &)> g_openTab;
void presentPanel(class QDialog *d, const QString &title);

// Окно, вынесенное из вкладки: сверху кнопка «В основное окно».
class FloatHost : public QWidget {
    Q_OBJECT
public:
    FloatHost(QWidget *content, const QString &title);
    QWidget *content() const { return content_; }
signals:
    void dockBack(QWidget *content, const QString &title);
private:
    QWidget *content_;
    QString title_;
};
