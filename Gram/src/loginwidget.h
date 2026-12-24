#pragma once
#include "session.h"
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QStackedWidget>
#include <QWidget>

class LoginWidget : public QWidget {
    Q_OBJECT
public:
    explicit LoginWidget(QWidget *parent = nullptr);
    void showState(Session::Auth a, const QString &info);
    void showError(const QString &text);
    void showFatal(const QString &text);
    QLineEdit *phone, *code, *pass;
    QPushButton *phoneBtn, *codeBtn, *passBtn;
protected:
    void paintEvent(QPaintEvent *) override;
signals:
    void phoneEntered(const QString &phone);
    void codeEntered(const QString &code);
    void passwordEntered(const QString &password);
    void proxyRequested();
    void backToPhone();
private:
    QStackedWidget *pages_;
    QLabel *busyText_, *phoneErr_, *codeErr_, *passErr_, *codeInfo_, *passInfo_, *otherText_, *fatalText_;
    QWidget *page(QWidget *inner);
};
