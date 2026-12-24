#include "dialogs.h"
#include "prefs.h"
#include "theme.h"
#include <QAbstractButton>
#include <QButtonGroup>
#include <QFrame>
#include <QHBoxLayout>
#include <QLinearGradient>
#include <QPainter>
#include <QPainterPath>
#include <QScrollArea>
#include <QDateTimeEdit>
#include <QDialogButtonBox>
#include <QGroupBox>
#include <QInputDialog>
#include <QKeyEvent>
#include <QLabel>
#include <QLineEdit>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QVBoxLayout>

namespace {
// Переключатель в стиле Ghost Shell: капсула, при включении — цвета акцента.
class Switch : public QAbstractButton {
public:
    explicit Switch(bool on, QWidget *parent = nullptr) : QAbstractButton(parent) {
        setCheckable(true);
        setChecked(on);
        setCursor(Qt::PointingHandCursor);
        setFixedSize(46, 26);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { update(); });
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const QRectF r = QRectF(rect()).adjusted(1, 1, -1, -1);
        p.setPen(isChecked() ? Qt::NoPen : QPen(QColor(255, 255, 255, 50), 1));
        p.setBrush(isChecked() ? Theme::accent() : QColor(255, 255, 255, 22));
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2);
        const qreal d = r.height() - 6;
        const qreal x = isChecked() ? r.right() - d - 3 : r.left() + 3;
        p.setPen(Qt::NoPen);
        p.setBrush(isChecked() ? Theme::onAccent() : QColor("#B8A8D8"));
        p.drawEllipse(QRectF(x, r.top() + 3, d, d));
    }
};

// Кружок цвета акцента.
class Swatch : public QAbstractButton {
public:
    Swatch(const QString &key, const QColor &c, QWidget *parent = nullptr) : QAbstractButton(parent), key_(key), c_(c) {
        setCheckable(true);
        setCursor(Qt::PointingHandCursor);
        setFixedSize(38, 38);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { setChecked(Prefs::i().accent() == key_); update(); });
        setChecked(Prefs::i().accent() == key_);
    }
    QString key() const { return key_; }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        if (isChecked()) { p.setPen(QPen(c_, 2)); p.setBrush(Qt::NoBrush); p.drawEllipse(QRectF(rect()).adjusted(2, 2, -2, -2)); }
        p.setPen(Qt::NoPen);
        p.setBrush(c_);
        p.drawEllipse(QRectF(rect()).adjusted(7, 7, -7, -7));
    }
private:
    QString key_;
    QColor c_;
};

// Живой образец: два пузыря в выбранном оформлении.
class Preview : public QWidget {
public:
    explicit Preview(QWidget *parent = nullptr) : QWidget(parent) {
        setFixedHeight(128);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { update(); });
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath clip;
        clip.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14);
        p.setClipPath(clip);
        const Prefs &P = Prefs::i();
        QPainter &q = p;
        if (P.light() || P.bg() == 1) q.fillRect(rect(), Theme::bg());
        else {
            QLinearGradient g(0, 0, width() * 0.5, height());
            g.setColorAt(0.0, QColor("#3a1a78"));
            g.setColorAt(0.6, QColor("#12071F"));
            g.setColorAt(1.0, QColor("#0a0412"));
            q.fillRect(rect(), g);
        }
        const QColor ac = Theme::accent();
        const int style = P.light() ? 1 : P.bubbles();
        QFont f = font();
        f.setPixelSize(Theme::fontPx());
        q.setFont(f);
        const QFontMetrics fm(f);
        auto bubble = [&](const QString &text, bool out, int y) {
            const int w = fm.horizontalAdvance(text) + 28, h = fm.height() + 18;
            const QRect r(out ? width() - w - 16 : 16, y, w, h);
            QColor fill, edge;
            if (style == 0) { fill = out ? QColor(ac.red(), ac.green(), ac.blue(), 46) : QColor(255, 255, 255, 22); edge = out ? QColor(ac.red(), ac.green(), ac.blue(), 140) : QColor(255, 255, 255, 40); }
            else if (style == 1) { fill = out ? ac.darker(300) : Theme::panel2(); edge = out ? ac.darker(160) : Theme::line(); }
            else { fill = out ? QColor(ac.red(), ac.green(), ac.blue(), 38) : QColor(255, 255, 255, 12); edge = Qt::transparent; }
            q.setPen(edge.alpha() ? QPen(edge, 1) : QPen(Qt::NoPen));
            q.setBrush(fill);
            q.drawRoundedRect(r, 14, 14);
            q.setPen(Theme::text());
            q.drawText(r, Qt::AlignCenter, text);
        };
        bubble("Привет! Как тебе новый вид?", false, 16);
        bubble("Выглядит как надо ✓✓", true, 16 + fm.height() + 30);
        q.setPen(QPen(QColor(255, 255, 255, 30), 1));
        q.setBrush(Qt::NoBrush);
        q.drawRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14);
    }
};

// Прокручиваемая часть: сама рисует тот же фон, что и окно (с учётом прокрутки), чтобы не оставалось следов.
class Body : public QWidget {
public:
    Body(QWidget *top, QWidget *parent = nullptr) : QWidget(parent), top_(top) {}
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.translate(-mapTo(top_, QPoint(0, 0)));
        Theme::paintGhostBg(p, top_->rect());
    }
private:
    QWidget *top_;
};

QFrame *card(const QString &title, QVBoxLayout **inner) {
    auto *f = new QFrame;
    f->setObjectName("card");
    auto *l = new QVBoxLayout(f);
    l->setContentsMargins(18, 14, 18, 16);
    l->setSpacing(12);
    auto *t = new QLabel("<span style='color:" + Theme::accent().name() + "'>/</span> " + title.toUpper());
    t->setObjectName("cardTitle");
    l->addWidget(t);
    *inner = l;
    return f;
}

// Строка «название, пояснение — справа элемент управления».
QWidget *settingRow(const QString &title, const QString &desc, QWidget *control) {
    auto *w = new QWidget;
    auto *h = new QHBoxLayout(w);
    h->setContentsMargins(0, 0, 0, 0);
    h->setSpacing(14);
    auto *v = new QVBoxLayout;
    v->setSpacing(1);
    auto *t = new QLabel(title);
    t->setStyleSheet("font-weight: 600;");
    v->addWidget(t);
    if (!desc.isEmpty()) {
        auto *d = new QLabel(desc);
        d->setObjectName("muted");
        d->setWordWrap(true);
        d->setStyleSheet("font-size: 12px;");
        v->addWidget(d);
    }
    h->addLayout(v, 1);
    h->addWidget(control, 0, Qt::AlignVCenter);
    return w;
}

// Ряд кнопок «один из нескольких».
QWidget *segmented(const QStringList &items, int cur, std::function<void(int)> on) {
    auto *w = new QWidget;
    auto *h = new QHBoxLayout(w);
    h->setContentsMargins(0, 0, 0, 0);
    h->setSpacing(6);
    auto *g = new QButtonGroup(w);
    g->setExclusive(true);
    for (int i = 0; i < items.size(); ++i) {
        auto *b = new QPushButton(items[i]);
        b->setObjectName("seg");
        b->setCheckable(true);
        b->setChecked(i == cur);
        b->setCursor(Qt::PointingHandCursor);
        g->addButton(b, i);
        h->addWidget(b);
    }
    QObject::connect(g, &QButtonGroup::idClicked, w, [on](int id) { on(id); });
    return w;
}
}

SettingsDialog::SettingsDialog(QWidget *parent) : QDialog(parent) {
    setWindowTitle("Настройки · Ghost Shell Gram");
    setMinimumSize(600, 520);
    resize(640, 720);
    setAttribute(Qt::WA_StyledBackground, false);
    Prefs &P = Prefs::i();
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->setSpacing(0);

    auto *head = new QHBoxLayout;
    head->setContentsMargins(22, 18, 22, 8);
    auto *mark = new QLabel;
    mark->setPixmap(QPixmap(":/logo.png").scaled(34, 34, Qt::KeepAspectRatio, Qt::SmoothTransformation));
    head->addWidget(mark);
    auto *ttl = new QLabel("<span style='color:" + Theme::accent().name() + "'>/</span> НАСТРОЙКИ");
    ttl->setStyleSheet("font-size: 18px; font-weight: 800; letter-spacing: 2px;");
    head->addWidget(ttl, 1);
    outer->addLayout(head);

    auto *scroll = new QScrollArea;
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    scroll->viewport()->setAutoFillBackground(false);
    scroll->setStyleSheet("QScrollArea { background: transparent; }");
    auto *body = new Body(this);
    auto *v = new QVBoxLayout(body);
    v->setContentsMargins(22, 8, 22, 18);
    v->setSpacing(14);
    scroll->setWidget(body);
    outer->addWidget(scroll, 1);

    QVBoxLayout *in = nullptr;
    // --- образец
    v->addWidget(new Preview);

    // --- оформление
    v->addWidget(card("Оформление", &in));
    {
        auto *sw = new QWidget;
        auto *h = new QHBoxLayout(sw);
        h->setContentsMargins(0, 0, 0, 0);
        h->setSpacing(6);
        auto *grp = new QButtonGroup(sw);
        grp->setExclusive(true);
        const QPair<QString, QColor> list[] = {{"gold", QColor("#F5C542")}, {"violet", QColor("#8B5CF6")}, {"green", QColor("#00BF63")}, {"red", QColor("#FF3131")}};
        for (const auto &pr : list) {
            auto *b = new Swatch(pr.first, pr.second);
            grp->addButton(b);
            h->addWidget(b);
            const QString key = pr.first;
            connect(b, &QAbstractButton::clicked, this, [key] { Prefs::i().setAccent(key); });
        }
        in->addWidget(settingRow("Цвет акцента", "Кнопки, подчёркивания, свои пузыри", sw));
    }
    in->addWidget(settingRow("Пузыри сообщений", QString(), segmented({"Стекло", "Сплошные", "Плоские"}, P.bubbles(), [](int i) { Prefs::i().setBubbles(i); })));
    in->addWidget(settingRow("Размер текста", QString(), segmented({"Мелкий", "Обычный", "Крупный"}, P.fontSize(), [](int i) { Prefs::i().setFontSize(i); })));
    in->addWidget(settingRow("Фон", QString(), segmented({"Призрак", "Ровный", "С призраком"}, P.bg(), [](int i) { Prefs::i().setBg(i); })));
    in->addWidget(settingRow("Список чатов", QString(), segmented({"Свободно", "Плотно"}, P.density(), [](int i) { Prefs::i().setDensity(i); })));

    // --- приватность
    v->addWidget(card("Приватность", &in));
    auto addSwitch = [&](QVBoxLayout *l, const QString &title, const QString &desc, bool on, std::function<void(bool)> set) {
        auto *s = new Switch(on);
        connect(s, &QAbstractButton::toggled, this, [set](bool b) { set(b); });
        l->addWidget(settingRow(title, desc, s));
    };
    addSwitch(in, "Режим «Призрак»", "Читайте, оставаясь невидимым: сообщения не отмечаются прочитанными, вас не видно «в сети». Кнопка «✓ Прочитано» в чате отметит нужное, когда захотите.",
              P.ghost(), [](bool b) { Prefs::i().setGhost(b); });
    addSwitch(in, "Прочитаю сам", "Чат можно открыть, а собеседник не увидит прочтение, пока вы не нажмёте «✓ Прочитано».",
              P.deferRead(), [](bool b) { Prefs::i().setDeferRead(b); });

    // --- лёгкий режим
    v->addWidget(card("Лёгкий режим и трафик", &in));
    addSwitch(in, "Лёгкий режим", "Для слабых компьютеров: ровный фон, сплошные пузыри, аватарки буквами. Заодно включает фото по нажатию.",
              P.light(), [](bool b) { Prefs::i().setLight(b); });
    addSwitch(in, "Фото по нажатию", "Картинки в переписке не скачиваются сами: нажмите на место фото, чтобы загрузить.",
              P.saveTrafficOnly(), [](bool b) { Prefs::i().setSaveTraffic(b); });

    // --- скрытые чаты
    v->addWidget(card("Скрытые чаты", &in));
    auto *note = new QLabel("Скрытый чат пропадает из списка, поиска и счётчика. Чтобы показать, введите код в поле поиска слева. "
                            "Это прячет чат от посторонних глаз в программе, но не шифрует переписку на диске.");
    note->setWordWrap(true);
    note->setObjectName("muted");
    in->addWidget(note);
    auto *btns = new QHBoxLayout;
    auto *codeBtn = new QPushButton(P.hasCode() ? "Сменить код…" : "Задать код…");
    auto *forget = new QPushButton("Забыть код");
    forget->setObjectName("flat");
    forget->setEnabled(P.hasCode());
    btns->addWidget(codeBtn);
    btns->addWidget(forget);
    btns->addStretch(1);
    in->addLayout(btns);
    connect(codeBtn, &QPushButton::clicked, this, [this, codeBtn, forget] {
        if (Prefs::i().hasCode()) {
            bool ok = false;
            const QString old = QInputDialog::getText(this, "Скрытые чаты", "Текущий код:", QLineEdit::Password, QString(), &ok);
            if (!ok) return;
            if (!Prefs::i().checkCode(old)) { QMessageBox::warning(this, "Скрытые чаты", "Код не подошёл."); return; }
        }
        bool ok = false;
        const QString c = QInputDialog::getText(this, "Скрытые чаты", "Новый код (минимум 3 знака):", QLineEdit::Password, QString(), &ok);
        if (!ok) return;
        if (c.size() < 3) { QMessageBox::warning(this, "Скрытые чаты", "Код слишком короткий."); return; }
        Prefs::i().setCode(c);
        codeBtn->setText("Сменить код…");
        forget->setEnabled(true);
    });
    connect(forget, &QPushButton::clicked, this, [this, codeBtn, forget] {
        if (QMessageBox::question(this, "Скрытые чаты", "Забыть код? Все скрытые чаты снова появятся в списке.") != QMessageBox::Yes) return;
        Prefs::i().clearCode();
        codeBtn->setText("Задать код…");
        forget->setEnabled(false);
    });
    v->addStretch(1);

    auto *foot = new QHBoxLayout;
    foot->setContentsMargins(22, 8, 22, 16);
    auto *hint = new QLabel("Всё применяется сразу");
    hint->setObjectName("muted");
    foot->addWidget(hint, 1);
    auto *close = new QPushButton("Готово");
    close->setObjectName("primary");
    connect(close, &QPushButton::clicked, this, &QDialog::accept);
    foot->addWidget(close);
    outer->addLayout(foot);
}

void SettingsDialog::paintEvent(QPaintEvent *) { Theme::paintGhostBg(this); }

// ---------------------------------------------------------------------------

QuickSwitcher::QuickSwitcher(const QVector<ChatInfo> &chats, QWidget *parent) : QDialog(parent), all_(chats) {
    setWindowTitle("Быстрый переход");
    setMinimumSize(460, 380);
    auto *v = new QVBoxLayout(this);
    edit_ = new QLineEdit;
    edit_->setPlaceholderText("Название чата или имя…");
    v->addWidget(edit_);
    list_ = new QListWidget;
    v->addWidget(list_, 1);
    edit_->installEventFilter(this);
    connect(edit_, &QLineEdit::textChanged, this, &QuickSwitcher::refill);
    connect(edit_, &QLineEdit::returnPressed, this, &QuickSwitcher::accept_);
    connect(list_, &QListWidget::itemActivated, this, [this] { accept_(); });
    refill();
}

void QuickSwitcher::refill() {
    list_->clear();
    const QString q = edit_->text().trimmed();
    int n = 0;
    for (const ChatInfo &c : all_) {
        if (!q.isEmpty() && !c.title.contains(q, Qt::CaseInsensitive)) continue;
        const QString icon = c.kind == "channel" ? "📢 " : c.kind == "group" ? "👥 " : "";
        auto *it = new QListWidgetItem(icon + c.title + (c.unread > 0 ? QString("   (%1)").arg(c.unread) : QString()));
        it->setData(Qt::UserRole, c.id);
        list_->addItem(it);
        if (++n >= 60) break;
    }
    if (list_->count()) list_->setCurrentRow(0);
}

bool QuickSwitcher::eventFilter(QObject *o, QEvent *e) {
    if (o == edit_ && e->type() == QEvent::KeyPress) {
        const int k = static_cast<QKeyEvent *>(e)->key();
        if (k == Qt::Key_Down || k == Qt::Key_Up) {
            const int r = list_->currentRow() + (k == Qt::Key_Down ? 1 : -1);
            if (r >= 0 && r < list_->count()) list_->setCurrentRow(r);
            return true;
        }
    }
    return QDialog::eventFilter(o, e);
}

void QuickSwitcher::accept_() {
    if (!list_->currentItem()) return;
    chosen_ = list_->currentItem()->data(Qt::UserRole).toLongLong();
    accept();
}

// ---------------------------------------------------------------------------

ScheduleDialog::ScheduleDialog(QWidget *parent) : QDialog(parent) {
    setWindowTitle("Отправить позже");
    auto *v = new QVBoxLayout(this);
    v->addWidget(new QLabel("Когда отправить сообщение?"));
    dt_ = new QDateTimeEdit(QDateTime::currentDateTime().addSecs(3600));
    dt_->setCalendarPopup(true);
    dt_->setDisplayFormat("d MMMM yyyy, HH:mm");
    dt_->setMinimumDateTime(QDateTime::currentDateTime().addSecs(120));
    v->addWidget(dt_);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText("Запланировать");
    bb->button(QDialogButtonBox::Cancel)->setText("Отмена");
    connect(bb, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, this, &QDialog::reject);
    v->addWidget(bb);
}

qint64 ScheduleDialog::when() const { return dt_->dateTime().toSecsSinceEpoch(); }

// ---------------------------------------------------------------------------

NoteDialog::NoteDialog(const QString &title, const QString &text, QWidget *parent) : QDialog(parent) {
    setWindowTitle("Заметка · " + title);
    setMinimumSize(420, 280);
    auto *v = new QVBoxLayout(this);
    auto *l = new QLabel("Личная заметка к этому чату. Видна только вам и хранится на этом компьютере.");
    l->setWordWrap(true);
    l->setObjectName("muted");
    v->addWidget(l);
    edit_ = new QPlainTextEdit;
    edit_->setPlainText(text);
    v->addWidget(edit_, 1);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Save | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Save)->setText("Сохранить");
    bb->button(QDialogButtonBox::Cancel)->setText("Отмена");
    connect(bb, &QDialogButtonBox::accepted, this, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, this, &QDialog::reject);
    v->addWidget(bb);
}

QString NoteDialog::text() const { return edit_->toPlainText(); }

// ---------------------------------------------------------------------------

PinnedDialog::PinnedDialog(const QVector<MsgInfo> &list, std::function<QString(qint64)> nameOf, QWidget *parent) : QDialog(parent) {
    setWindowTitle("Закреплённые сообщения");
    setMinimumSize(480, 360);
    auto *v = new QVBoxLayout(this);
    if (list.isEmpty()) {
        auto *l = new QLabel("В этом чате нет закреплённых сообщений.");
        l->setObjectName("muted");
        v->addWidget(l);
    } else {
        auto *lw = new QListWidget;
        lw->setWordWrap(true);
        for (const MsgInfo &m : list) {
            const QString who = m.out ? "Вы" : (nameOf ? nameOf(m.senderUser) : QString());
            lw->addItem((who.isEmpty() ? QString() : who + " · ") + Theme::timeText(m.date) + "\n" + m.text);
        }
        v->addWidget(lw, 1);
    }
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Close);
    bb->button(QDialogButtonBox::Close)->setText("Закрыть");
    connect(bb, &QDialogButtonBox::rejected, this, &QDialog::accept);
    v->addWidget(bb);
}
