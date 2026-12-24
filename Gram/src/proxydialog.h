#pragma once
#include "session.h"
#include <QComboBox>
#include <QDialog>
#include <QLineEdit>

// Настройка прокси (MTProto или SOCKS5): в части стран Telegram без него не открывается.
class ProxyDialog : public QDialog {
    Q_OBJECT
public:
    explicit ProxyDialog(QWidget *parent = nullptr);
    Session::Proxy proxy() const;
private:
    QComboBox *type_;
    QLineEdit *server_, *port_, *secret_, *user_, *pass_;
    QWidget *rowSecret_, *rowUser_;
    void refresh();
};
