#include "dialogs.h"
#include "prefs.h"
#include "theme.h"
#include <QCheckBox>
#include <QComboBox>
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

SettingsDialog::SettingsDialog(QWidget *parent) : QDialog(parent) {
    setWindowTitle("Настройки");
    setMinimumWidth(460);
    Prefs &P = Prefs::i();
    auto *v = new QVBoxLayout(this);
    auto check = [&](QLayout *l, const QString &text, const QString &tip, bool on, auto setter) {
        auto *c = new QCheckBox(text);
        c->setToolTip(tip);
        c->setChecked(on);
        l->addWidget(c);
        connect(c, &QCheckBox::toggled, this, [setter](bool b) { setter(b); });
        return c;
    };
    auto *g1 = new QGroupBox("Приватность");
    auto *l1 = new QVBoxLayout(g1);
    check(l1, "Режим «Призрак»: читать, оставаясь невидимым",
          "Сообщения не отмечаются прочитанными, вас не видно «в сети». Кнопка «✓ Прочитано» в чате отметит нужное, когда захотите.",
          P.ghost(), [](bool b) { Prefs::i().setGhost(b); });
    check(l1, "Не отмечать прочитанным само (прочитаю сам)",
          "Открыли чат, но собеседник не видит, что вы прочитали, пока не нажмёте «✓ Прочитано».",
          P.deferRead(), [](bool b) { Prefs::i().setDeferRead(b); });
    v->addWidget(g1);

    auto *g2 = new QGroupBox("Лёгкий режим");
    auto *l2 = new QVBoxLayout(g2);
    check(l2, "Лёгкий режим: без стекла и градиента, без фото профилей",
          "Для слабых компьютеров: ровный фон, сплошные пузыри, аватарки буквами. Заодно включает фото по нажатию.",
          P.light(), [](bool b) { Prefs::i().setLight(b); });
    check(l2, "Фото в переписке — по нажатию (экономия трафика)",
          "Картинки не скачиваются сами: нажмите на место фото, чтобы загрузить.",
          P.saveTrafficOnly(), [](bool b) { Prefs::i().setSaveTraffic(b); });
    v->addWidget(g2);

    auto *g3 = new QGroupBox("Оформление");
    auto *l3 = new QVBoxLayout(g3);
    auto combo = [&](const QString &label, const QStringList &items, int cur, auto setter) {
        auto *row = new QHBoxLayout;
        row->addWidget(new QLabel(label), 1);
        auto *c = new QComboBox;
        c->addItems(items);
        c->setMinimumWidth(210);
        c->setCurrentIndex(cur);
        row->addWidget(c);
        l3->addLayout(row);
        connect(c, QOverload<int>::of(&QComboBox::currentIndexChanged), this, [setter](int i) { setter(i); });
    };
    const QStringList accents{"gold", "violet", "green", "red"};
    combo("Цвет акцента", {"Жёлтый", "Фиолетовый", "Зелёный", "Красный"}, qMax(0, accents.indexOf(P.accent())),
          [accents](int i) { Prefs::i().setAccent(accents.value(i, "gold")); });
    combo("Пузыри сообщений", {"Стекло", "Сплошные", "Плоские"}, P.bubbles(), [](int i) { Prefs::i().setBubbles(i); });
    combo("Размер текста", {"Мелкий", "Обычный", "Крупный"}, P.fontSize(), [](int i) { Prefs::i().setFontSize(i); });
    combo("Фон", {"«Призрак» (градиент)", "Ровный тёмный", "Градиент с призраком"}, P.bg(), [](int i) { Prefs::i().setBg(i); });
    combo("Список чатов", {"Свободно", "Плотно"}, P.density(), [](int i) { Prefs::i().setDensity(i); });
    v->addWidget(g3);

    auto *g4 = new QGroupBox("Скрытые чаты");
    auto *l4 = new QVBoxLayout(g4);
    auto *note = new QLabel("Скрытый чат пропадает из списка и поиска. Чтобы показать, введите код в поле поиска слева. "
                            "Это прячет чат от посторонних глаз в программе, но не шифрует переписку на диске.");
    note->setWordWrap(true);
    note->setObjectName("muted");
    l4->addWidget(note);
    auto *codeBtn = new QPushButton(P.hasCode() ? "Сменить код…" : "Задать код…");
    l4->addWidget(codeBtn);
    auto *forget = new QPushButton("Забыть код и вернуть все скрытые чаты");
    forget->setObjectName("flat");
    forget->setEnabled(P.hasCode());
    l4->addWidget(forget);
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
    v->addWidget(g4);

    auto *bb = new QDialogButtonBox(QDialogButtonBox::Close);
    bb->button(QDialogButtonBox::Close)->setText("Закрыть");
    connect(bb, &QDialogButtonBox::rejected, this, &QDialog::accept);
    v->addWidget(bb);
}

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
