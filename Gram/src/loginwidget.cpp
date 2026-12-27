#include "loginwidget.h"
#include "theme.h"
#include <QHBoxLayout>
#include <QVBoxLayout>

QWidget *LoginWidget::page(QWidget *inner) { pages_->addWidget(inner); return inner; }

static QLabel *label(const QString &t, const char *name = nullptr, bool wrap = true) {
    auto *l = new QLabel(t);
    if (name) l->setObjectName(name);
    l->setWordWrap(wrap);
    return l;
}

LoginWidget::LoginWidget(QWidget *parent) : QWidget(parent) {
    auto *outer = new QVBoxLayout(this);
    outer->addStretch(1);
    auto *card = new QWidget;
    card->setMaximumWidth(380);
    card->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);          // на телефоне уже 380 — занимает всю ширину
    auto *cl = new QVBoxLayout(card);
    cl->setSpacing(10);
    auto *logo = new QLabel;
    logo->setPixmap(QPixmap(":/logo.png").scaled(96, 96, Qt::KeepAspectRatio, Qt::SmoothTransformation));
    logo->setAlignment(Qt::AlignCenter);
    cl->addWidget(logo);
    auto *title = label("Ghost Shell Gram", "title");
    title->setAlignment(Qt::AlignCenter);
    cl->addWidget(title);
    auto *sub = label("Лёгкий клиент Telegram", "muted");
    sub->setAlignment(Qt::AlignCenter);
    cl->addWidget(sub);
    cl->addSpacing(8);
    pages_ = new QStackedWidget;
    cl->addWidget(pages_);

    // 0 — идёт подключение
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        busyText_ = label("Подключаюсь…", "muted");
        busyText_->setAlignment(Qt::AlignCenter);
        l->addWidget(busyText_);
        page(w);
    }
    // 1 — номер
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        l->setContentsMargins(0, 0, 0, 0);
        l->addWidget(label("Введите номер телефона в международном формате:", "muted"));
        phone = new QLineEdit; phone->setPlaceholderText("+7 900 000 00 00");
        l->addWidget(phone);
        phoneErr_ = label("", "err");
        l->addWidget(phoneErr_);
        phoneBtn = new QPushButton("Далее"); phoneBtn->setObjectName("primary");
        l->addWidget(phoneBtn);
        page(w);
        connect(phoneBtn, &QPushButton::clicked, this, [this] {
            phoneErr_->clear();
            if (phone->text().trimmed().length() < 6) { phoneErr_->setText("Введите номер полностью."); return; }
            phoneBtn->setEnabled(false);
            emit phoneEntered(phone->text().trimmed());
        });
        connect(phone, &QLineEdit::returnPressed, phoneBtn, &QPushButton::click);
    }
    // 2 — код
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        l->setContentsMargins(0, 0, 0, 0);
        codeInfo_ = label("", "muted");
        l->addWidget(codeInfo_);
        code = new QLineEdit; code->setPlaceholderText("Код из Telegram");
        l->addWidget(code);
        codeErr_ = label("", "err");
        l->addWidget(codeErr_);
        codeBtn = new QPushButton("Войти"); codeBtn->setObjectName("primary");
        l->addWidget(codeBtn);
        auto *back = new QPushButton("Другой номер"); back->setObjectName("flat");
        l->addWidget(back);
        page(w);
        connect(codeBtn, &QPushButton::clicked, this, [this] {
            codeErr_->clear();
            if (code->text().trimmed().isEmpty()) return;
            codeBtn->setEnabled(false);
            emit codeEntered(code->text().trimmed());
        });
        connect(code, &QLineEdit::returnPressed, codeBtn, &QPushButton::click);
        connect(back, &QPushButton::clicked, this, [this] { emit backToPhone(); });
    }
    // 3 — облачный пароль
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        l->setContentsMargins(0, 0, 0, 0);
        l->addWidget(label("Включена двухэтапная проверка. Введите облачный пароль:", "muted"));
        passInfo_ = label("", "muted");
        l->addWidget(passInfo_);
        pass = new QLineEdit; pass->setEchoMode(QLineEdit::Password); pass->setPlaceholderText("Облачный пароль");
        l->addWidget(pass);
        passErr_ = label("", "err");
        l->addWidget(passErr_);
        passBtn = new QPushButton("Войти"); passBtn->setObjectName("primary");
        l->addWidget(passBtn);
        page(w);
        connect(passBtn, &QPushButton::clicked, this, [this] {
            passErr_->clear();
            if (pass->text().isEmpty()) return;
            passBtn->setEnabled(false);
            emit passwordEntered(pass->text());
        });
        connect(pass, &QLineEdit::returnPressed, passBtn, &QPushButton::click);
    }
    // 4 — нужно сделать что-то вне программы
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        otherText_ = label("", "warn");
        l->addWidget(otherText_);
        page(w);
    }
    // 5 — ошибка запуска (нет ключей, нет библиотеки)
    {
        auto *w = new QWidget; auto *l = new QVBoxLayout(w);
        fatalText_ = label("", "err");
        l->addWidget(fatalText_);
        page(w);
    }
    auto *row = new QHBoxLayout;
    row->addStretch(1);
    row->addWidget(card, 100);
    row->addStretch(1);
    outer->addLayout(row);
    auto *proxy = new QPushButton("Прокси…"); proxy->setObjectName("flat");
    connect(proxy, &QPushButton::clicked, this, &LoginWidget::proxyRequested);
    outer->addWidget(proxy, 0, Qt::AlignHCenter);
    outer->addStretch(1);
    auto *foot = label("Неофициальный клиент Telegram. Не связан с Telegram FZ-LLC. Работает на открытой библиотеке TDLib.", "muted");
    foot->setAlignment(Qt::AlignCenter);
    foot->setStyleSheet("font-size: 12px;");
    outer->addWidget(foot);
}

void LoginWidget::showState(Session::Auth a, const QString &info) {
    switch (a) {
    case Session::Starting: busyText_->setText("Подключаюсь…"); pages_->setCurrentIndex(0); break;
    case Session::WaitPhone: phoneBtn->setEnabled(true); pages_->setCurrentIndex(1); phone->setFocus(); break;
    case Session::WaitCode: codeBtn->setEnabled(true); codeInfo_->setText(info); code->clear(); pages_->setCurrentIndex(2); code->setFocus(); break;
    case Session::WaitPassword: passBtn->setEnabled(true); passInfo_->setText(info); pass->clear(); pages_->setCurrentIndex(3); pass->setFocus(); break;
    case Session::WaitOther: otherText_->setText(info); pages_->setCurrentIndex(4); break;
    case Session::NeedKeys:
        showFatal("Не заданы ключи приложения Telegram (api_id и api_hash).\n\nПолучите их на my.telegram.org и положите файл api.json рядом с программой:\n{\"api_id\": 12345, \"api_hash\": \"…\"}");
        break;
    default: busyText_->setText("Подождите…"); pages_->setCurrentIndex(0); break;
    }
}

void LoginWidget::showError(const QString &text) {
    const int p = pages_->currentIndex();
    if (p == 1) { phoneErr_->setText(text); phoneBtn->setEnabled(true); }
    else if (p == 2) { codeErr_->setText(text); codeBtn->setEnabled(true); }
    else if (p == 3) { passErr_->setText(text); passBtn->setEnabled(true); }
    else { fatalText_->setText(text); pages_->setCurrentIndex(5); }
}

void LoginWidget::showFatal(const QString &text) { fatalText_->setText(text); pages_->setCurrentIndex(5); }

void LoginWidget::paintEvent(QPaintEvent *) { Theme::paintGhostBg(this); }
