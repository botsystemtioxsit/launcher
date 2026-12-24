#pragma once
#include "bubbledelegate.h"
#include "loginwidget.h"
#include "session.h"
#include <QLabel>
#include <QListView>
#include <QMainWindow>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QSortFilterProxyModel>
#include <QStackedWidget>

class InputEdit : public QPlainTextEdit {
    Q_OBJECT
public:
    using QPlainTextEdit::QPlainTextEdit;
signals:
    void submit();
protected:
    void keyPressEvent(QKeyEvent *e) override;
};

class MainWindow : public QMainWindow {
    Q_OBJECT
public:
    MainWindow(Session *session, const QString &startError);
    void runShots(const QString &dir);          // проверка вида: снимки окна (ключ --shots)
protected:
    void closeEvent(QCloseEvent *e) override;
    void changeEvent(QEvent *e) override;
private:
    Session *s_;
    QStackedWidget *root_;
    LoginWidget *login_;
    QWidget *chatsPage_;
    QListView *chatList_, *msgView_;
    QSortFilterProxyModel *proxy_;
    BubbleDelegate *bubbles_;
    QStackedWidget *right_;
    QLabel *hdrAvatar_, *hdrTitle_, *hdrSub_, *connLabel_;
    InputEdit *input_;
    QPushButton *sendBtn_;
    int prevMax_ = 0, prevVal_ = 0;
    bool wasAtBottom_ = true, insertedAtTop_ = false;

    void buildChats();
    void updateHeader(qint64 id);
    void scrollBottom();
    void doSend();
    void attach();
    void showAbout();
    void editProxy();
    void openRow(int row);
    void updateInputHeight();
};
