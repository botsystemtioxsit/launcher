#pragma once
#include <QDialog>
#include <functional>
#include <QFrame>
#include <QPixmap>
#include <QTimer>
#include <QVector>

class Session;
class QListView;
class QLabel;
class QStandardItemModel;

// Полоса историй (короткие ролики и картинки, которые выкладывают люди и каналы) — самая верхняя «полка» телефонного экрана.
// Кружок с кольцом: яркое — есть непросмотренные, серое — всё посмотрено. Нажатие открывает просмотр.
class StoriesBar : public QFrame {
    Q_OBJECT
public:
    explicit StoriesBar(Session *s, QWidget *parent = nullptr);
    void refresh();                                  // перечитать список из Session (вызывается сама)
    std::function<void(qint64 chat)> onOpen;         // нажали на кружок
private:
    Session *s_;
    QListView *list_;
    QStandardItemModel *model_;
    QLabel *empty_;
};

// Просмотр историй одного человека или канала: полоски сверху, нажатие справа — дальше, слева — назад, ✕ — закрыть.
// Картинки показываются и сменяются сами; видео — обложкой и кнопкой «Открыть видео» (свой плеер в Gram пока не встроен).
class StoryViewer : public QDialog {
    Q_OBJECT
public:
    StoryViewer(Session *s, qint64 chat, QWidget *parent = nullptr);
    ~StoryViewer() override;
protected:
    void paintEvent(QPaintEvent *) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void keyPressEvent(QKeyEvent *e) override;
    void resizeEvent(QResizeEvent *e) override;
private:
    Session *s_;
    qint64 chat_;
    QVector<qint64> ids_;
    int idx_ = 0;
    int gen_ = 0;                  // номер показа: опоздавший ответ про прежнюю историю игнорируем
    QPixmap pic_;
    QString caption_, note_, title_;
    bool video_ = false, loading_ = true;
    int videoFile_ = 0;
    QTimer tick_;
    qint64 shownAt_ = 0;
    class QPushButton *openVid_ = nullptr;
    void show_(int i);
    void next_();
    void prev_();
    void fetch_(int gen, qint64 id);
    void fetchVideo_();
    static constexpr int kPhotoMs = 6000;
};
