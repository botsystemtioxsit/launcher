#include "proxydialog.h"
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QIntValidator>
#include <QLabel>
#include <QPushButton>
#include <QVBoxLayout>

ProxyDialog::ProxyDialog(QWidget *parent) : QDialog(parent) {
    setWindowTitle("Прокси");
    setMinimumWidth(420);
    auto *lay = new QVBoxLayout(this);
    auto *form = new QFormLayout;
    type_ = new QComboBox;
    type_->addItem("Без прокси", "");
    type_->addItem("MTProto (ссылка вида tg://proxy…)", "mtproto");
    type_->addItem("SOCKS5", "socks5");
    server_ = new QLineEdit;
    port_ = new QLineEdit;
    port_->setValidator(new QIntValidator(1, 65535, this));
    secret_ = new QLineEdit;
    user_ = new QLineEdit;
    pass_ = new QLineEdit;
    pass_->setEchoMode(QLineEdit::Password);
    form->addRow("Тип", type_);
    form->addRow("Адрес сервера", server_);
    form->addRow("Порт", port_);
    form->addRow("Секрет (MTProto)", secret_);
    form->addRow("Логин (SOCKS5)", user_);
    form->addRow("Пароль (SOCKS5)", pass_);
    lay->addLayout(form);
    auto *hint = new QLabel("Если Telegram у вас открывается только через прокси, вставьте его настройки здесь. Они хранятся на этом компьютере.");
    hint->setWordWrap(true);
    hint->setProperty("muted", true);
    lay->addWidget(hint);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText("Сохранить");
    bb->button(QDialogButtonBox::Cancel)->setText("Отмена");
    connect(bb, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, this, &QDialog::reject);
    lay->addWidget(bb);
    const Session::Proxy p = Session::savedProxy();
    type_->setCurrentIndex(qMax(0, type_->findData(p.type)));
    server_->setText(p.server);
    port_->setText(p.port ? QString::number(p.port) : QString());
    secret_->setText(p.secret);
    user_->setText(p.user);
    pass_->setText(p.pass);
    connect(type_, &QComboBox::currentIndexChanged, this, &ProxyDialog::refresh);
    refresh();
}

void ProxyDialog::refresh() {
    const QString t = type_->currentData().toString();
    server_->setEnabled(!t.isEmpty());
    port_->setEnabled(!t.isEmpty());
    secret_->setEnabled(t == "mtproto");
    user_->setEnabled(t == "socks5");
    pass_->setEnabled(t == "socks5");
}

Session::Proxy ProxyDialog::proxy() const {
    Session::Proxy p;
    p.type = type_->currentData().toString();
    if (p.type.isEmpty()) return p;
    p.server = server_->text().trimmed();
    p.port = port_->text().toInt();
    p.secret = secret_->text().trimmed();
    p.user = user_->text();
    p.pass = pass_->text();
    return p;
}
