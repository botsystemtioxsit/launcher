#include "dialogs.h"
#include "mobile.h"
#include <QMenu>
#include <QGridLayout>
#include <QColorDialog>
#include <QFileDialog>
#include <QDir>
#include <QFileInfo>
#include <QStandardPaths>
#include "profile.h"
#include "prefs.h"
#include "session.h"
#include "theme.h"
#include <QAbstractButton>
#include <memory>
#include <QDateTime>
#include <QJsonObject>
#include <QJsonArray>
#include <QStackedWidget>
#include <QUrl>
#include <QDesktopServices>
#include <QSlider>
#include <QPointer>
#include <QComboBox>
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

// Образец готовой или своей темы: фон, узор, два пузыря (свой — с градиентом), название внизу.
class ThemeTile : public QAbstractButton {
public:
    explicit ThemeTile(const QJsonObject &t, QWidget *parent = nullptr) : QAbstractButton(parent), t_(t) {
        setCursor(Qt::PointingHandCursor);
        setFixedSize(150, 100);
        setToolTip(t.value("name").toString());
    }
    static QColor accentOf(const QString &a) {
        if (Prefs::isHexColor(a)) return QColor(a);
        return QColor(a == "violet" ? "#8B5CF6" : a == "green" ? "#00BF63" : a == "red" ? "#FF3131" : "#F5C542");
    }
    static QColor outOf(const QString &o, const QColor &ac) {
        if (Prefs::isHexColor(o)) return QColor(o);
        return o == "violet" ? QColor("#8B5CF6") : o == "green" ? QColor("#00BF63") : o == "blue" ? QColor("#4FA3F7") : o == "pink" ? QColor("#FF6B9D") : ac;
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const QRect r = rect().adjusted(2, 2, -2, -2);
        QPainterPath clip;
        clip.addRoundedRect(r, Theme::rad(12), Theme::rad(12));
        p.setClipPath(clip);
        if (!Theme::paintWallKey(p, r, t_.value("wall").toString("ghost"), 0)) Theme::paintGhostBg(p, r);
        const QColor ac = accentOf(t_.value("accent").toString("gold"));
        QColor ink = ac;
        ink.setAlpha(70);
        Theme::paintPatternKey(p, r, t_.value("pattern").toString("none"), ink);
        const QColor c1 = outOf(t_.value("out").toString("accent"), ac);
        const QString o2 = t_.value("out2").toString();
        const QColor c2 = Prefs::isHexColor(o2) ? QColor(o2) : c1;
        p.setPen(Qt::NoPen);
        p.setBrush(QColor(255, 255, 255, 50));
        p.drawRoundedRect(QRectF(r.left() + 10, r.top() + 12, 66, 18), Theme::rad(9), Theme::rad(9));
        const QRectF out(r.right() - 82, r.top() + 38, 72, 18);
        QLinearGradient g(out.topLeft(), out.bottomLeft());
        g.setColorAt(0, c1);
        g.setColorAt(1, c2);
        p.setBrush(g);
        p.drawRoundedRect(out, Theme::rad(9), Theme::rad(9));
        p.setBrush(QColor(0, 0, 0, 120));
        p.drawRect(QRect(r.left(), r.bottom() - 22, r.width(), 23));
        p.setPen(Qt::white);
        QFont f = font();
        f.setPixelSize(12);
        f.setBold(true);
        p.setFont(f);
        p.drawText(QRect(r.left() + 8, r.bottom() - 22, r.width() - 16, 22), Qt::AlignVCenter | Qt::AlignLeft, t_.value("name").toString());
        p.setClipping(false);
        p.setPen(QPen(QColor(255, 255, 255, 50), 1));
        p.setBrush(Qt::NoBrush);
        p.drawRoundedRect(QRectF(rect()).adjusted(1.5, 1.5, -1.5, -1.5), Theme::rad(13), Theme::rad(13));
    }
private:
    QJsonObject t_;
};

// Свои темы: плитки, правый щелчок — удалить.
class MyThemes : public QWidget {
public:
    explicit MyThemes(QWidget *parent = nullptr) : QWidget(parent) {
        grid_ = new QGridLayout(this);
        grid_->setContentsMargins(0, 0, 0, 0);
        grid_->setSpacing(8);
        connect(&Prefs::i(), &Prefs::themesChanged, this, [this] { rebuild(); });
        rebuild();
    }
private:
    QGridLayout *grid_;
    void rebuild() {
        while (QLayoutItem *it = grid_->takeAt(0)) { delete it->widget(); delete it; }
        const QJsonArray a = Prefs::i().myThemes();
        if (a.isEmpty()) {
            auto *l = new QLabel("Пока нет своих тем. Настройте вид и нажмите «Сохранить текущий вид как тему…».");
            l->setObjectName("muted");
            l->setWordWrap(true);
            grid_->addWidget(l, 0, 0);
            return;
        }
        for (int i = 0; i < a.size(); ++i) {
            const QJsonObject o = a[i].toObject();
            auto *tile = new ThemeTile(o);
            tile->setContextMenuPolicy(Qt::CustomContextMenu);
            grid_->addWidget(tile, i / (uiMobile() ? 2 : 3), i % (uiMobile() ? 2 : 3));
            QObject::connect(tile, &QAbstractButton::clicked, tile, [o] { Prefs::i().applyTheme(o); });
            QObject::connect(tile, &QWidget::customContextMenuRequested, tile, [o, tile] {
                QMenu m;
                QAction *del = m.addAction("Удалить тему «" + o.value("name").toString() + "»");
                if (m.exec(QCursor::pos()) == del) Prefs::i().deleteTheme(o.value("name").toString());
            });
        }
    }
};

// Кнопка-образец цвета в «Редакторе цветов».
class ColorBtn : public QPushButton {
public:
    ColorBtn(const QString &key, QWidget *parent = nullptr) : QPushButton(parent), key_(key) {
        setCursor(Qt::PointingHandCursor);
        setFixedSize(72, 30);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { refresh(); });
        refresh();
    }
    QColor current() const {
        if (key_ == "bg") return Theme::bg();
        if (key_ == "panel") return Theme::panel();
        if (key_ == "panel2") return Theme::panel2();
        if (key_ == "line") return Theme::line();
        if (key_ == "text") return Theme::text();
        if (key_ == "muted") return Theme::muted();
        const QString o = Prefs::i().color("reply");
        return Prefs::isHexColor(o) ? QColor(o) : Theme::accent();
    }
    QString key() const { return key_; }
private:
    QString key_;
    void refresh() { setStyleSheet(QString("QPushButton { background: %1; border: 2px solid rgba(255,255,255,0.35); border-radius: 9px; padding: 0; } QPushButton:hover { border-color: %2; }").arg(current().name(), Theme::accent().name())); }
};

// Кружок цвета своих сообщений (без цвета — «как акцент»).
class OutDot : public QAbstractButton {
public:
    OutDot(const QString &key, const QColor &c, const QString &name, QWidget *parent = nullptr) : QAbstractButton(parent), key_(key), c_(c) {
        setCheckable(true);
        setCursor(Qt::PointingHandCursor);
        setFixedSize(38, 38);
        setToolTip(name);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { setChecked(Prefs::i().outColor() == key_); update(); });
        setChecked(Prefs::i().outColor() == key_);
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        const QColor c = c_.isValid() ? c_ : Theme::accent();
        if (isChecked()) { p.setPen(QPen(c, 2)); p.setBrush(Qt::NoBrush); p.drawEllipse(QRectF(rect()).adjusted(2, 2, -2, -2)); }
        p.setPen(Qt::NoPen);
        p.setBrush(c);
        p.drawEllipse(QRectF(rect()).adjusted(7, 7, -7, -7));
        if (!c_.isValid()) { p.setPen(QPen(Theme::onAccent(), 2)); p.drawText(rect(), Qt::AlignCenter, "A"); }
    }
private:
    QString key_;
    QColor c_;
};

// Плитка с образцом фона переписки.
class WallTile : public QAbstractButton {
public:
    WallTile(const QString &key, const QString &name, QWidget *parent = nullptr) : QAbstractButton(parent), key_(key) {
        setCheckable(true);
        setCursor(Qt::PointingHandCursor);
        setFixedSize(64, 44);
        setToolTip(name);
        connect(&Prefs::i(), &Prefs::changed, this, [this] { setChecked(Prefs::i().wall() == key_); update(); });
        setChecked(Prefs::i().wall() == key_);
    }
protected:
    void paintEvent(QPaintEvent *) override {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        path.addRoundedRect(QRectF(rect()).adjusted(2, 2, -2, -2), 10, 10);
        p.setClipPath(path);
        if (!Theme::paintWallKey(p, rect(), key_, 0)) Theme::paintGhostBg(p, rect());
        p.setClipping(false);
        p.setPen(QPen(isChecked() ? Theme::accent() : QColor(255, 255, 255, 46), isChecked() ? 2.5 : 1));
        p.setBrush(Qt::NoBrush);
        p.drawRoundedRect(QRectF(rect()).adjusted(1.5, 1.5, -1.5, -1.5), 11, 11);
    }
private:
    QString key_;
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
        clip.addRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), Theme::rad(14), Theme::rad(14));
        p.setClipPath(clip);
        const Prefs &P = Prefs::i();
        QPainter &q = p;
        if (P.light() || P.bg() == 1) q.fillRect(rect(), Theme::bg());
        else if (P.wall() != "ghost") Theme::paintWall(q, rect());
        else {
            QLinearGradient g(0, 0, width() * 0.5, height());
            g.setColorAt(0.0, QColor("#3a1a78"));
            g.setColorAt(0.6, QColor("#12071F"));
            g.setColorAt(1.0, QColor("#0a0412"));
            q.fillRect(rect(), g);
        }
        const QColor ac = Theme::outTone();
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
            q.drawRoundedRect(r, Theme::rad(Prefs::i().radius()), Theme::rad(Prefs::i().radius()));
            q.setPen(Theme::text());
            q.drawText(r, Qt::AlignCenter, text);
        };
        bubble("Привет! Как тебе новый вид?", false, 16);
        bubble("Выглядит как надо ✓✓", true, 16 + fm.height() + 30);
        q.setPen(QPen(QColor(255, 255, 255, 30), 1));
        q.setBrush(Qt::NoBrush);
        q.drawRoundedRect(QRectF(rect()).adjusted(0.5, 0.5, -0.5, -0.5), Theme::rad(14), Theme::rad(14));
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
    auto *t = new QLabel("<span style='color:" + Theme::accent().name() + "'>/</span> " + title);
    t->setObjectName("cardTitle");
    l->addWidget(t);
    *inner = l;
    return f;
}

// Строка «название, пояснение — справа элемент управления».
QWidget *settingRow(const QString &title, const QString &desc, QWidget *control) {
    auto *w = new QWidget;
    if (uiMobile() && control->sizeHint().width() > 300) {
        // Телефон: длинный ряд кнопок или цветов не помещается в экран — листается пальцем вбок, а не раздвигает страницу
        auto *sa = new QScrollArea;
        sa->setFrameShape(QFrame::NoFrame);
        sa->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        sa->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        sa->setWidgetResizable(false);
        sa->setWidget(control);
        control->resize(control->sizeHint());
        sa->setFixedHeight(control->sizeHint().height() + 4);
        sa->setStyleSheet("QScrollArea { background: transparent; }");
        sa->viewport()->setAutoFillBackground(false);
        sa->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        control = sa;
    }
    const bool wide = uiMobile() || control->sizeHint().width() > 300;       // длинный ряд кнопок или плиток — под названием, а не сбоку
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
    if (wide) {
        auto *col = new QVBoxLayout(w);
        col->setContentsMargins(0, 0, 0, 0);
        col->setSpacing(6);
        col->addLayout(v);
        col->addWidget(control, 0, Qt::AlignLeft);
    } else {
        auto *row = new QHBoxLayout(w);
        row->setContentsMargins(0, 0, 0, 0);
        row->setSpacing(14);
        row->addLayout(v, 1);
        row->addWidget(control, 0, Qt::AlignVCenter);
    }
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

namespace {
QString humanSize(double b) {
    const char *u[] = {"Б", "КБ", "МБ", "ГБ"};
    int k = 0;
    while (b >= 1024 && k < 3) { b /= 1024; ++k; }
    return QString::number(b, 'f', k ? 1 : 0) + " " + u[k];
}
qint64 num(const QJsonValue &v) { return v.isString() ? v.toString().toLongLong() : qint64(v.toDouble()); }
QString errText(const QJsonObject &o) {
    const QString m = o.value("message").toString();
    if (m == "USERNAME_OCCUPIED" || m == "USERNAME_NOT_MODIFIED") return "Такой @username уже занят";
    if (m == "USERNAME_INVALID" || m.contains("USERNAME")) return "Недопустимый @username (5–32 знака: латиница, цифры, подчёркивание)";
    if (m.contains("FIRSTNAME")) return "Имя не подошло";
    if (m.contains("FLOOD")) return "Слишком часто — подождите немного";
    return m.isEmpty() ? QString("не получилось") : m;
}
// Правила приватности Telegram ↔ «Все / Мои контакты / Никто». Сложные правила (исключения по людям и чатам) показываем как «Свои правила».
int privacyIndex(const QJsonArray &rules) {
    QStringList t;
    for (const QJsonValue &v : rules) t << v.toObject().value("@type").toString();
    const QString A = "userPrivacySettingRuleAllowAll", C = "userPrivacySettingRuleAllowContacts", R = "userPrivacySettingRuleRestrictAll";
    if (t == QStringList{A}) return 0;
    if (t == QStringList{C} || t == QStringList{C, R}) return 1;
    if (t == QStringList{R} || t.isEmpty()) return 2;
    return 3;
}
QJsonArray privacyRules(int idx) {
    auto r = [](const char *n) { return QJsonObject{{"@type", n}}; };
    if (idx == 0) return {r("userPrivacySettingRuleAllowAll")};
    if (idx == 1) return {r("userPrivacySettingRuleAllowContacts"), r("userPrivacySettingRuleRestrictAll")};
    return {r("userPrivacySettingRuleRestrictAll")};
}
QScrollArea *newPage(QWidget *top, QVBoxLayout **col) {
    auto *scroll = new QScrollArea;
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    scroll->viewport()->setAutoFillBackground(false);
    scroll->setStyleSheet("QScrollArea { background: transparent; }");
    auto *body = new Body(top);
    auto *v = new QVBoxLayout(body);
    v->setContentsMargins(22, 8, 22, 18);
    v->setSpacing(14);
    scroll->setWidget(body);
    *col = v;
    return scroll;
}
QLabel *note(const QString &t) {
    auto *l = new QLabel(t);
    l->setWordWrap(true);
    l->setObjectName("muted");
    return l;
}

// Срок «не заходите — аккаунт удалится»: 30 дней → «1 месяц», 730 → «2 года» (а не «730 дн.»).
QString plural(int n, const char *one, const char *few, const char *many) {
    const int a = n % 100, b = n % 10;
    if (a >= 11 && a <= 14) return many;
    if (b == 1) return one;
    if (b >= 2 && b <= 4) return few;
    return many;
}
QString ttlName(int days) {
    if (days >= 360 && days % 365 == 0) { const int y = days / 365; return QString("%1 %2").arg(y).arg(plural(y, "год", "года", "лет")); }
    if (days == 548) return "1,5 года";
    if (days >= 28 && days % 30 == 0) { const int m = days / 30; return QString("%1 %2").arg(m).arg(plural(m, "месяц", "месяца", "месяцев")); }
    return QString("%1 %2").arg(days).arg(plural(days, "день", "дня", "дней"));
}
QString ruDate(qint64 secs) { return QLocale(QLocale::Russian).toString(QDateTime::fromSecsSinceEpoch(secs), "d MMMM, HH:mm"); }

// Смена номера: предупреждение → новый номер → код из Telegram/SMS → готово.
void changePhoneFlow(Session *s, QWidget *parent) {
    if (QMessageBox::warning(parent, "Сменить номер",
            "Номер сменится у всех ваших устройств. Чаты, контакты и подписки останутся, а код придёт на новый номер (в Telegram или SMS). Продолжить?",
            QMessageBox::Yes | QMessageBox::Cancel) != QMessageBox::Yes) return;
    bool ok = false;
    const QString phone = QInputDialog::getText(parent, "Новый номер", "Новый номер телефона (с кодом страны, например +49…):", QLineEdit::Normal, QString(), &ok).trimmed();
    if (!ok || phone.isEmpty()) return;
    QPointer<QWidget> g(parent);
    s->ask({{"@type", "setPhoneNumber"}, {"phone_number", phone}, {"settings", QJsonObject{{"@type", "phoneNumberAuthenticationSettings"}, {"allow_flash_call", false},
            {"allow_missed_call", false}, {"is_current_phone_number", false}, {"has_unknown_phone_number", false}, {"allow_sms_retriever_api", false}}}},
           [s, g, parent](const QJsonObject &r) {
        if (!g) return;
        if (r.value("@type").toString() == "error") { QMessageBox::warning(parent, "Сменить номер", "Не получилось: " + errText(r)); return; }
        bool ok2 = false;
        const QString code = QInputDialog::getText(parent, "Код подтверждения", "Введите код, который пришёл на новый номер:", QLineEdit::Normal, QString(), &ok2).trimmed();
        if (!ok2 || code.isEmpty()) return;
        s->ask({{"@type", "checkPhoneNumberCode"}, {"code", code}}, [g, parent](const QJsonObject &r2) {
            if (!g) return;
            if (r2.value("@type").toString() == "error") QMessageBox::warning(parent, "Сменить номер", "Код не подошёл: " + errText(r2));
            else QMessageBox::information(parent, "Сменить номер", "Готово — номер изменён.");
        });
    });
}

// Строка «устройство»: круглый значок, название, где и когда, кнопка справа.
QWidget *deviceRow(const QString &title, const QString &sub, const QString &letter, QWidget *button) {
    auto *w = new QFrame;
    w->setStyleSheet("QFrame { background: rgba(255,255,255,0.04); border-radius: 16px; }");
    auto *h = new QHBoxLayout(w);
    h->setContentsMargins(12, 10, 12, 10);
    h->setSpacing(12);
    auto *ic = new QLabel(letter);
    ic->setFixedSize(42, 42);
    ic->setAlignment(Qt::AlignCenter);
    ic->setStyleSheet(QString("background: %1; color: %2; border-radius: 21px; font-weight: 800; font-size: 17px;").arg(Theme::accent().name(), Theme::onAccent().name()));
    h->addWidget(ic);
    auto *col = new QVBoxLayout;
    col->setSpacing(1);
    auto *t = new QLabel(title);
    t->setStyleSheet("background: transparent; font-weight: 700;");
    t->setWordWrap(true);
    auto *d = new QLabel(sub);
    d->setObjectName("muted");
    d->setStyleSheet("background: transparent;");
    d->setWordWrap(true);
    col->addWidget(t);
    col->addWidget(d);
    h->addLayout(col, 1);
    if (button) h->addWidget(button);
    return w;
}
}

SettingsDialog::SettingsDialog(Session *s, QWidget *parent) : QDialog(parent) {
    setWindowTitle("Настройки · Ghost Shell Gram");
    if (!uiMobile()) { setMinimumSize(880, 560); resize(960, 740); }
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
    auto *ttl = new QLabel;
    ttl->setStyleSheet("font-size: 22px; font-weight: 800;");
    head->addWidget(ttl, 1);
    outer->addLayout(head);

    auto *mid = new QHBoxLayout;
    mid->setContentsMargins(14, 0, 0, 0);
    mid->setSpacing(0);
    auto *nav = new QListWidget;
    nav_ = nav;
    nav->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    nav->setTextElideMode(Qt::ElideRight);
    nav->setIconSize(QSize(20, 20));
    nav->setSpacing(2);
    nav->setFocusPolicy(Qt::NoFocus);
    nav->setStyleSheet(QString("QListWidget { background: transparent; border: none; outline: none; } "
                               "QListWidget::item { padding: 11px 12px; border-radius: 14px; font-size: 14px; } "
                               "QListWidget::item:hover { background: rgba(255,255,255,0.06); } "
                               "QListWidget::item:selected { background: %1; color: %2; }").arg(Theme::accent().name(), Theme::onAccent().name()));
    auto *stack = new QStackedWidget;
    auto *navCol = new QWidget;
    if (!uiMobile()) navCol->setFixedWidth(272);
    auto *nl = new QVBoxLayout(navCol);
    nl->setContentsMargins(0, 0, 10, 0);
    nl->setSpacing(8);
    {   // мини-профиль над меню: аватар, имя — как в настройках Telegram
        auto *pc = new QFrame;
        pc->setObjectName("card");
        auto *ph = new QHBoxLayout(pc);
        ph->setContentsMargins(12, 10, 12, 10);
        ph->setSpacing(10);
        auto *av = new QLabel;
        av->setFixedSize(48, 48);
        QPixmap photo;
        const QString pp = s->userPhoto(s->myId());
        if (!pp.isEmpty()) photo.load(pp);
        av->setPixmap(Theme::avatar(s->userName(s->myId()), s->myId(), 48, photo, false));
        ph->addWidget(av);
        auto *pt = new QVBoxLayout;
        pt->setSpacing(0);
        auto *pn = new QLabel(s->userName(s->myId()).isEmpty() ? QString("Мой аккаунт") : s->userName(s->myId()));
        pn->setStyleSheet("font-weight: 800; font-size: 15px; background: transparent;");
        auto *ps = new QLabel("Ghost Shell Gram");
        ps->setObjectName("muted");
        ps->setStyleSheet("background: transparent;");
        pt->addWidget(pn);
        pt->addWidget(ps);
        ph->addLayout(pt, 1);
        nl->addWidget(pc);
    }
    nl->addWidget(nav, 1);
    if (uiMobile()) {
        // Телефон: сначала список разделов на весь экран, по нажатию — сам раздел со стрелкой «назад» (рядом двум колонкам места нет)
        mid->setContentsMargins(0, 0, 0, 0);
        mobile_ = new QStackedWidget;
        navCol->layout()->setContentsMargins(12, 0, 12, 0);
        mobile_->addWidget(navCol);
        auto *pageWrap = new QWidget;
        auto *pwl = new QVBoxLayout(pageWrap);
        pwl->setContentsMargins(0, 0, 0, 0);
        pwl->setSpacing(4);
        auto *back = new QPushButton("‹  Разделы");
        back->setObjectName("flat");
        back->setStyleSheet("text-align: left; font-size: 15px; padding: 8px 16px;");
        connect(back, &QPushButton::clicked, this, [this] { if (mobile_) mobile_->setCurrentIndex(0); });
        pwl->addWidget(back, 0, Qt::AlignLeft);
        pwl->addWidget(stack, 1);
        mobile_->addWidget(pageWrap);
        mid->addWidget(mobile_, 1);
        connect(nav, &QListWidget::itemClicked, this, [this](QListWidgetItem *) { if (mobile_) mobile_->setCurrentIndex(1); });
    } else {
        mid->addWidget(navCol);
        mid->addWidget(stack, 1);
    }
    outer->addLayout(mid, 1);

    auto addSwitch = [&](QVBoxLayout *l, const QString &title, const QString &desc, bool on, std::function<void(bool)> set) {
        auto *sw = new Switch(on);
        connect(sw, &QAbstractButton::toggled, this, [set](bool b) { set(b); });
        l->addWidget(settingRow(title, desc, sw));
        return sw;
    };
    auto addPage = [&](const QString &name, QVBoxLayout **col) {
        {
            static const QHash<QString, QString> ic = {{"Профиль", "user"}, {"Уведомления", "bell"}, {"Конфиденциальность", "lock"}, {"Устройства", "device"},
                {"Данные и память", "data"}, {"Чаты и вид", "chat"}, {"Ghost Shell · свои функции", "ghost"}, {"О программе", "info"}};
            auto *it = new QListWidgetItem(name);
            QIcon icn;
            icn.addPixmap(Icons::pixmap(ic.value(name, "gear"), 20, Theme::text()), QIcon::Normal, QIcon::Off);
            icn.addPixmap(Icons::pixmap(ic.value(name, "gear"), 20, Theme::onAccent()), QIcon::Selected, QIcon::Off);
            icn.addPixmap(Icons::pixmap(ic.value(name, "gear"), 20, Theme::onAccent()), QIcon::Selected, QIcon::On);
            it->setIcon(icn);
            it->setSizeHint(QSize(0, 46));
            nav->addItem(it);
        }
        auto *pg = newPage(this, col);
        stack->addWidget(pg);
        return pg;
    };
    QVBoxLayout *v = nullptr, *in = nullptr;

    // ============ Профиль ============
    addPage("Профиль", &v);
    {
        v->addWidget(card("Ваши данные", &in));
        auto *first = new QLineEdit, *last = new QLineEdit, *user = new QLineEdit, *bio = new QLineEdit;
        first->setPlaceholderText("Имя");
        last->setPlaceholderText("Фамилия");
        user->setPlaceholderText("username (без @)");
        bio->setPlaceholderText("Коротко о себе");
        bio->setMaxLength(70);
        auto *phone = new QLabel("—");
        phone->setObjectName("muted");
        in->addWidget(settingRow("Имя", QString(), first));
        in->addWidget(settingRow("Фамилия", QString(), last));
        in->addWidget(settingRow("Имя пользователя", "Люди найдут вас по @имени", user));
        in->addWidget(settingRow("О себе", "До 70 знаков", bio));
        auto *phoneBox = new QWidget;
        auto *pbl = new QHBoxLayout(phoneBox);
        pbl->setContentsMargins(0, 0, 0, 0);
        pbl->addWidget(phone);
        auto *phoneBtn = new QPushButton("Сменить номер…");
        connect(phoneBtn, &QPushButton::clicked, this, [this, s] { changePhoneFlow(s, this); });
        pbl->addWidget(phoneBtn);
        in->addWidget(settingRow("Номер телефона", "Код придёт на новый номер, чаты и контакты сохранятся", phoneBox));
        for (auto *e : {first, last, user, bio}) e->setMinimumWidth(240);
        auto *status = new QLabel;
        status->setWordWrap(true);
        auto *save = new QPushButton("Сохранить");
        save->setObjectName("primary");
        save->setEnabled(false);
        auto *row = new QHBoxLayout;
        row->addWidget(save);
        row->addWidget(status, 1);
        in->addLayout(row);
        QPointer<QWidget> g(first);
        auto orig = std::make_shared<QStringList>(QStringList{"", "", "", ""});
        s->ask({{"@type", "getMe"}}, [=](const QJsonObject &o) {
            if (!g || o.value("@type").toString() == "error") return;
            first->setText(o.value("first_name").toString());
            last->setText(o.value("last_name").toString());
            QString un = o.value("usernames").toObject().value("editable_username").toString();
            if (un.isEmpty()) un = o.value("username").toString();
            user->setText(un);
            const QString ph = o.value("phone_number").toString();
            phone->setText(ph.isEmpty() ? QString("—") : "+" + ph);
            (*orig)[0] = first->text(); (*orig)[1] = last->text(); (*orig)[2] = un;
            save->setEnabled(true);
            s->ask({{"@type", "getUserFullInfo"}, {"user_id", o.value("id")}}, [=](const QJsonObject &f) {
                if (!g) return;
                const QJsonValue b = f.value("bio");
                const QString t = b.isObject() ? b.toObject().value("text").toString() : b.toString();
                bio->setText(t);
                (*orig)[3] = t;
            });
        });
        connect(save, &QPushButton::clicked, this, [=] {
            save->setEnabled(false);
            status->setStyleSheet(QString());
            status->setText("Сохраняю…");
            auto fail = [=](const QJsonObject &o) {
                if (!g) return;
                status->setStyleSheet("color: #FF6B6B;");
                status->setText("Не сохранилось: " + errText(o));
                save->setEnabled(true);
            };
            auto done = [=] {
                if (!g) return;
                status->setStyleSheet("color: #00BF63;");
                status->setText("Сохранено");
                save->setEnabled(true);
            };
            auto stepUser = [=] {
                if (user->text().trimmed() == (*orig)[2]) { done(); return; }
                s->ask({{"@type", "setUsername"}, {"username", user->text().trimmed()}}, [=](const QJsonObject &o) {
                    if (o.value("@type").toString() == "error") { fail(o); return; }
                    (*orig)[2] = user->text().trimmed();
                    done();
                });
            };
            auto stepBio = [=] {
                if (bio->text() == (*orig)[3]) { stepUser(); return; }
                s->ask({{"@type", "setBio"}, {"bio", bio->text()}}, [=](const QJsonObject &o) {
                    if (o.value("@type").toString() == "error") { fail(o); return; }
                    (*orig)[3] = bio->text();
                    stepUser();
                });
            };
            if (first->text() == (*orig)[0] && last->text() == (*orig)[1]) { stepBio(); return; }
            if (first->text().trimmed().isEmpty()) { fail({{"message", "FIRSTNAME_INVALID"}}); return; }
            s->ask({{"@type", "setName"}, {"first_name", first->text().trimmed()}, {"last_name", last->text().trimmed()}}, [=](const QJsonObject &o) {
                if (o.value("@type").toString() == "error") { fail(o); return; }
                (*orig)[0] = first->text(); (*orig)[1] = last->text();
                stepBio();
            });
        });
        v->addStretch(1);
    }

    // ============ Уведомления ============
    addPage("Уведомления", &v);
    {
        v->addWidget(card("На этом компьютере", &in));
        addSwitch(in, "Всплывающие уведомления", "О новых сообщениях, когда окно не в фокусе или открыт другой чат. Отключённые (без звука) чаты и режим «Призрак» молчат.", P.notify(), [](bool b) { Prefs::i().setNotify(b); });
        addSwitch(in, "Звук", "Короткий сигнал при новом сообщении", P.notifySound(), [](bool b) { Prefs::i().setNotifySound(b); });
        addSwitch(in, "Показывать текст сообщения", "Выключите — в уведомлении будет только «Новое сообщение»", P.notifyText(), [](bool b) { Prefs::i().setNotifyText(b); });
        const struct { const char *scope, *title; } scopes[] = {{"notificationSettingsScopePrivateChats", "Личные чаты"}, {"notificationSettingsScopeGroupChats", "Группы"}, {"notificationSettingsScopeChannelChats", "Каналы"}};
        v->addWidget(card("В вашем аккаунте Telegram", &in));
        in->addWidget(note("Эти настройки хранятся у Telegram и действуют на всех ваших устройствах."));
        for (const auto &sc : scopes) {
            auto *box = new QWidget;
            auto *bl = new QVBoxLayout(box);
            bl->setContentsMargins(0, 4, 0, 0);
            bl->setSpacing(8);
            auto *t = new QLabel(sc.title);
            t->setStyleSheet("font-weight: 700;");
            bl->addWidget(t);
            auto *on = new Switch(true), *prev = new Switch(true);
            on->setEnabled(false);
            prev->setEnabled(false);
            bl->addWidget(settingRow("Уведомления", QString(), on));
            bl->addWidget(settingRow("Показывать текст", QString(), prev));
            in->addWidget(box);
            auto cur = std::make_shared<QJsonObject>();
            const QJsonObject scopeObj{{"@type", sc.scope}};
            QPointer<QWidget> g(box);
            auto push = [=] {
                QJsonObject n = *cur;
                n["mute_for"] = on->isChecked() ? 0 : 366 * 86400;
                n["show_preview"] = prev->isChecked();
                *cur = n;
                s->ask({{"@type", "setScopeNotificationSettings"}, {"scope", scopeObj}, {"notification_settings", n}}, nullptr);
            };
            s->ask({{"@type", "getScopeNotificationSettings"}, {"scope", scopeObj}}, [=](const QJsonObject &o) {
                if (!g || o.value("@type").toString() == "error") return;
                *cur = o;
                QSignalBlocker b1(on), b2(prev);
                on->setChecked(o.value("mute_for").toInt() == 0);
                prev->setChecked(o.value("show_preview").toBool(true));
                on->setEnabled(true);
                prev->setEnabled(true);
                connect(on, &QAbstractButton::toggled, box, [=](bool) { push(); });
                connect(prev, &QAbstractButton::toggled, box, [=](bool) { push(); });
            });
        }
        v->addStretch(1);
    }

    // ============ Конфиденциальность ============
    addPage("Конфиденциальность", &v);
    {
        v->addWidget(card("Кто что видит и может", &in));
        in->addWidget(note("Хранится у Telegram. «Свои правила» значит, что вы настроили исключения для людей или чатов в самом Telegram — их можно сохранить как есть или заменить выбором здесь."));
        const struct { const char *type, *title, *desc; } items[] = {
            {"userPrivacySettingShowStatus", "Когда вы были в сети", "Время последнего захода"},
            {"userPrivacySettingShowProfilePhoto", "Фото профиля", ""},
            {"userPrivacySettingShowPhoneNumber", "Номер телефона", ""},
            {"userPrivacySettingShowBio", "О себе", ""},
            {"userPrivacySettingShowLinkInForwardedMessages", "Ссылка на ваш аккаунт при пересылке", "Кто видит, что сообщение переслано от вас"},
            {"userPrivacySettingAllowChatInvites", "Кто может добавлять вас в группы", ""},
            {"userPrivacySettingAllowCalls", "Кто может вам звонить", ""},
            {"userPrivacySettingShowBirthdate", "День рождения", "Кто видит вашу дату рождения"},
            {"userPrivacySettingAllowPrivateVoiceAndVideoNoteMessages", "Голосовые и видеосообщения", "Кто может присылать их вам (в Premium-аккаунте)"},
            {"userPrivacySettingAllowPeerToPeerCalls", "Звонки напрямую", "Скрывает ваш адрес от собеседника, если «Никто»"},
        };
        for (const auto &it : items) {
            auto *combo = new QComboBox;
            combo->addItems({"Все", "Мои контакты", "Никто"});
            combo->setEnabled(false);
            combo->setMinimumWidth(190);
            in->addWidget(settingRow(it.title, it.desc, combo));
            const QJsonObject setting{{"@type", it.type}};
            QPointer<QWidget> g(combo);
            auto prev = std::make_shared<int>(0);
            s->ask({{"@type", "getUserPrivacySettingRules"}, {"setting", setting}}, [=](const QJsonObject &o) {
                if (!g || o.value("@type").toString() == "error") return;
                const int idx = privacyIndex(o.value("rules").toArray());
                if (idx == 3) combo->addItem("Свои правила (из Telegram)");
                QSignalBlocker b(combo);
                combo->setCurrentIndex(idx);
                *prev = idx;
                combo->setEnabled(true);
                connect(combo, &QComboBox::activated, combo, [=](int k) {
                    if (k == 3) { combo->setCurrentIndex(*prev); return; }
                    combo->setEnabled(false);
                    s->ask({{"@type", "setUserPrivacySettingRules"}, {"setting", setting}, {"rules", QJsonObject{{"@type", "userPrivacySettingRules"}, {"rules", privacyRules(k)}}}},
                           [=](const QJsonObject &r) {
                               if (!g) return;
                               QSignalBlocker b2(combo);
                               if (r.value("@type").toString() == "error") combo->setCurrentIndex(*prev);
                               else *prev = k;
                               combo->setEnabled(true);
                           });
                });
            });
        }
        v->addWidget(card("Аккаунт", &in));
        auto *ttlBox = new QComboBox;
        ttlBox->setMinimumWidth(190);
        for (int d : {30, 90, 180, 365, 548, 730}) ttlBox->addItem(ttlName(d), d);
        ttlBox->setEnabled(false);
        in->addWidget(settingRow("Удалять аккаунт, если вы не заходите", "Если не открывать Telegram дольше этого срока, аккаунт удалится сам", ttlBox));
        QPointer<QWidget> gt(ttlBox);
        s->ask({{"@type", "getAccountTtl"}}, [=](const QJsonObject &o) {
            if (!gt || o.value("@type").toString() == "error") return;
            const int d = o.value("days").toInt();
            int k = ttlBox->findData(d);
            if (k < 0) { ttlBox->addItem(ttlName(d), d); k = ttlBox->count() - 1; }
            QSignalBlocker b(ttlBox);
            ttlBox->setCurrentIndex(k);
            ttlBox->setEnabled(true);
            connect(ttlBox, &QComboBox::activated, ttlBox, [=](int) {
                s->ask({{"@type", "setAccountTtl"}, {"ttl", QJsonObject{{"@type", "accountTtl"}, {"days", ttlBox->currentData().toInt()}}}}, nullptr);
            });
        });
        auto *pwd = new QLabel("…");
        pwd->setObjectName("muted");
        in->addWidget(settingRow("Облачный пароль", "Двухэтапная проверка при входе. Менять его нужно в приложении Telegram", pwd));
        QPointer<QWidget> gp(pwd);
        s->ask({{"@type", "getPasswordState"}}, [=](const QJsonObject &o) {
            if (!gp || o.value("@type").toString() == "error") return;
            pwd->setText(o.value("has_password").toBool() ? "включён" : "не задан");
        });
        auto *blocked = new QLabel("…");
        blocked->setObjectName("muted");
        auto *blockBtn = new QPushButton("Открыть список…");
        connect(blockBtn, &QPushButton::clicked, this, [this, s] { showBlockedList(s, this); });
        auto *blockBox = new QWidget;
        auto *bbl = new QHBoxLayout(blockBox);
        bbl->setContentsMargins(0, 0, 0, 0);
        bbl->addWidget(blocked);
        bbl->addWidget(blockBtn);
        in->addWidget(settingRow("Заблокированные", "Можно разблокировать прямо здесь", blockBox));
        auto *clrBtn = new QPushButton("Удалить");
        connect(clrBtn, &QPushButton::clicked, this, [this, s] {
            if (QMessageBox::question(this, "Контакты", "Удалить импортированные контакты из Telegram?") == QMessageBox::Yes)
                s->ask({{"@type", "clearImportedContacts"}}, nullptr);
        });
        in->addWidget(settingRow("Импортированные контакты", "Телефонная книга, которую когда-то загрузили в Telegram", clrBtn));
        QPointer<QWidget> gb(blocked);
        s->ask({{"@type", "getBlockedMessageSenders"}, {"block_list", QJsonObject{{"@type", "blockListMain"}}}, {"offset", 0}, {"limit", 1}}, [=](const QJsonObject &o) {
            if (!gb || o.value("@type").toString() == "error") return;
            blocked->setText(QString::number(o.value("total_count").toInt()));
        });
        v->addStretch(1);
    }

    // ============ Устройства ============
    addPage("Устройства", &v);
    {
        auto *killAll = new QPushButton("Завершить все другие сеансы");
        killAll->setStyleSheet("QPushButton { color: #FF6B6B; border: 1px solid rgba(255,107,107,0.5); } QPushButton:hover { background: rgba(255,107,107,0.14); }");
        killAll->setEnabled(false);
        v->addWidget(killAll, 0, Qt::AlignLeft);
        v->addWidget(card("Это устройство", &in));
        auto *curBox = new QVBoxLayout;
        curBox->setSpacing(8);
        in->addLayout(curBox);
        v->addWidget(card("Активные сеансы", &in));
        in->addWidget(note("Если видите незнакомое устройство — завершите его сеанс: там придётся входить заново."));
        auto *listBox = new QWidget;
        auto *ll = new QVBoxLayout(listBox);
        ll->setContentsMargins(0, 4, 0, 0);
        ll->setSpacing(8);
        in->addWidget(listBox);
        auto *loading = new QLabel("Загружаю…");
        loading->setObjectName("muted");
        ll->addWidget(loading);
        QPointer<QWidget> g(listBox);
        auto reload = std::make_shared<std::function<void()>>();
        *reload = [=] {
            s->ask({{"@type", "getActiveSessions"}}, [=](const QJsonObject &o) {
                if (!g) return;
                while (QLayoutItem *it = ll->takeAt(0)) { delete it->widget(); delete it; }
                while (QLayoutItem *it = curBox->takeAt(0)) { delete it->widget(); delete it; }
                if (o.value("@type").toString() == "error") { ll->addWidget(note("Не получилось загрузить список: " + errText(o))); return; }
                int others = 0;
                const qint64 nowSec = QDateTime::currentSecsSinceEpoch();
                for (const QJsonValue &sv : o.value("sessions").toArray()) {
                    const QJsonObject se = sv.toObject();
                    const bool cur = se.value("is_current").toBool();
                    const QString app = se.value("application_name").toString();
                    const QString dev = se.value("device_model").toString(), plat = se.value("platform").toString(), sys = se.value("system_version").toString();
                    QString title = dev.isEmpty() ? app : dev;
                    if (title.isEmpty()) title = "Устройство";
                    QString line1 = app;
                    const QString v2 = se.value("application_version").toString();
                    if (!v2.isEmpty()) line1 += (line1.isEmpty() ? "" : " ") + v2;
                    const QString plat2 = (plat + (sys.isEmpty() ? "" : " " + sys)).trimmed();
                    if (!plat2.isEmpty()) line1 += (line1.isEmpty() ? "" : " · ") + plat2;
                    const qint64 last = num(se.value("last_active_date"));
                    const bool online = cur || (last && nowSec - last < 300);
                    QString where = se.value("location").toString();
                    if (where.isEmpty()) where = se.value("country").toString();
                    if (where.isEmpty()) where = se.value("ip").toString();
                    const QString when = online ? QString("в сети") : ruDate(last);
                    const QString sub = (line1.isEmpty() ? QString() : line1 + "\n") + (where.isEmpty() ? when : where + " · " + when);
                    QPushButton *btn = nullptr;
                    if (!cur) {
                        ++others;
                        btn = new QPushButton("Завершить");
                        const QJsonValue sid = se.value("id");
                        connect(btn, &QPushButton::clicked, btn, [=] {
                            if (QMessageBox::question(this, "Завершить сеанс", "Завершить сеанс на устройстве «" + title + "»? Там придётся входить заново.") != QMessageBox::Yes) return;
                            btn->setEnabled(false);
                            s->ask({{"@type", "terminateSession"}, {"session_id", sid}}, [=](const QJsonObject &) { if (g) (*reload)(); });
                        });
                    }
                    QWidget *row = deviceRow(title, sub, title.left(1).toUpper(), btn);
                    if (cur) curBox->addWidget(row); else ll->addWidget(row);
                }
                if (!others) ll->addWidget(note("Других сеансов нет."));
                killAll->setEnabled(others > 0);
            });
        };
        connect(killAll, &QPushButton::clicked, this, [=] {
            if (QMessageBox::question(this, "Сеансы", "Завершить все сеансы, кроме этого? На других устройствах придётся входить заново.") != QMessageBox::Yes) return;
            killAll->setEnabled(false);
            s->ask({{"@type", "terminateAllOtherSessions"}}, [=](const QJsonObject &) { if (g) (*reload)(); });
        });
        (*reload)();
        v->addStretch(1);
    }

    // ============ Данные и память ============
    addPage("Данные и память", &v);
    {
        v->addWidget(card("Память", &in));
        auto *size = new QLabel("Считаю…");
        size->setWordWrap(true);
        in->addWidget(size);
        auto *clear = new QPushButton("Очистить кэш");
        clear->setEnabled(false);
        in->addWidget(clear, 0, Qt::AlignLeft);
        in->addWidget(note("Кэш — скачанные фото, видео и файлы. Они снова скачаются, когда понадобятся; сообщения при этом не удаляются."));
        QPointer<QWidget> g(size);
        auto refresh = std::make_shared<std::function<void()>>();
        *refresh = [=] {
            s->ask({{"@type", "getStorageStatisticsFast"}}, [=](const QJsonObject &o) {
                if (!g) return;
                if (o.value("@type").toString() == "error") { size->setText("Не получилось узнать"); return; }
                size->setText(QString("Файлов: %1 (%2)\nБаза переписки: %3")
                                  .arg(num(o.value("file_count"))).arg(humanSize(double(num(o.value("files_size"))))).arg(humanSize(double(num(o.value("database_size"))))));
                clear->setEnabled(num(o.value("file_count")) > 0);
            });
        };
        (*refresh)();
        connect(clear, &QPushButton::clicked, this, [=] {
            clear->setEnabled(false);
            size->setText("Очищаю…");
            s->ask({{"@type", "optimizeStorage"}, {"size", 0}, {"ttl", 0}, {"count", 0}, {"immunity_delay", 0}, {"file_types", QJsonArray()}, {"chat_ids", QJsonArray()},
                    {"exclude_chat_ids", QJsonArray()}, {"return_deleted_file_statistics", false}, {"chat_limit", 0}},
                   [=](const QJsonObject &) { if (g) (*refresh)(); });
        });
        // --- что занимает место, по видам; каждый вид можно очистить отдельно
        v->addWidget(card("Что занимает место", &in));
        auto *typesBox = new QVBoxLayout;
        typesBox->setSpacing(6);
        in->addLayout(typesBox);
        {
            auto *loadingT = new QLabel("Считаю…");
            loadingT->setObjectName("muted");
            typesBox->addWidget(loadingT);
        }
        QPointer<QWidget> gTypes(size);
        auto fillTypes = std::make_shared<std::function<void()>>();
        *fillTypes = [=] {
            s->ask({{"@type", "getStorageStatistics"}, {"chat_limit", 0}}, [=](const QJsonObject &o) {
                if (!gTypes) return;
                while (QLayoutItem *it = typesBox->takeAt(0)) { delete it->widget(); delete it; }
                QMap<QString, qint64> sz;
                for (const QJsonValue &cv : o.value("by_chat").toArray())
                    for (const QJsonValue &fv : cv.toObject().value("by_file_type").toArray()) {
                        const QJsonObject fo = fv.toObject();
                        sz[fo.value("file_type").toObject().value("@type").toString()] += num(fo.value("size"));
                    }
                struct T { const char *key, *name; QStringList types; };
                const T kinds[] = {{"photo", "Фото", {"fileTypePhoto", "fileTypeProfilePhoto", "fileTypeThumbnail"}}, {"video", "Видео", {"fileTypeVideo", "fileTypeVideoNote", "fileTypeAnimation"}},
                                   {"file", "Файлы", {"fileTypeDocument"}}, {"audio", "Музыка и голосовые", {"fileTypeAudio", "fileTypeVoiceNote"}}, {"sticker", "Стикеры", {"fileTypeSticker"}}};
                bool any = false;
                for (const T &t : kinds) {
                    qint64 total = 0;
                    for (const QString &k : t.types) total += sz.value(k);
                    if (total <= 0) continue;
                    any = true;
                    auto *b = new QPushButton("Очистить");
                    const QStringList types = t.types;
                    connect(b, &QPushButton::clicked, b, [=] {
                        b->setEnabled(false);
                        QJsonArray ft;
                        for (const QString &k : types) ft.append(QJsonObject{{"@type", k}});
                        s->ask({{"@type", "optimizeStorage"}, {"size", 0}, {"ttl", 0}, {"count", 0}, {"immunity_delay", 0}, {"file_types", ft}, {"chat_ids", QJsonArray()},
                                {"exclude_chat_ids", QJsonArray()}, {"return_deleted_file_statistics", false}, {"chat_limit", 0}}, [=](const QJsonObject &) { if (gTypes) { (*fillTypes)(); (*refresh)(); } });
                    });
                    typesBox->addWidget(deviceRow(t.name, humanSize(double(total)), QString::fromUtf8(t.name).left(1), b));
                }
                if (!any) typesBox->addWidget(note("Скачанных файлов пока нет."));
            });
        };
        (*fillTypes)();

        // --- трафик по сетям
        v->addWidget(card("Трафик", &in));
        auto *traffic = new QLabel("Считаю…");
        traffic->setWordWrap(true);
        in->addWidget(traffic);
        auto *trafficReset = new QPushButton("Сбросить счётчик");
        in->addWidget(trafficReset, 0, Qt::AlignLeft);
        QPointer<QWidget> gTr(traffic);
        auto loadTraffic = std::make_shared<std::function<void()>>();
        *loadTraffic = [=] {
            s->ask({{"@type", "getNetworkStatistics"}, {"only_current", false}}, [=](const QJsonObject &o) {
                if (!gTr) return;
                if (o.value("@type").toString() == "error") { traffic->setText("Не получилось узнать"); return; }
                QMap<QString, QPair<qint64, qint64>> by;
                for (const QJsonValue &ev : o.value("entries").toArray()) {
                    const QJsonObject e = ev.toObject();
                    const QString nt = e.value("network_type").toObject().value("@type").toString();
                    by[nt].first += num(e.value("received_bytes"));
                    by[nt].second += num(e.value("sent_bytes"));
                }
                const struct { const char *key, *name; } nets[] = {{"networkTypeWiFi", "Wi-Fi"}, {"networkTypeMobile", "Мобильная сеть"}, {"networkTypeMobileRoaming", "Роуминг"}, {"networkTypeOther", "Другая сеть"}};
                QStringList lines;
                for (const auto &n : nets) {
                    const auto v2 = by.value(n.key);
                    if (v2.first + v2.second > 0) lines << QString("%1: принято %2, отправлено %3").arg(n.name, humanSize(double(v2.first)), humanSize(double(v2.second)));
                }
                const qint64 since = num(o.value("since_date"));
                traffic->setText(lines.isEmpty() ? QString("Пока ничего не передано.") : lines.join("\n") + (since ? "\nС " + ruDate(since) : QString()));
            });
        };
        (*loadTraffic)();
        connect(trafficReset, &QPushButton::clicked, this, [=] { s->ask({{"@type", "resetNetworkStatistics"}}, [=](const QJsonObject &) { (*loadTraffic)(); }); });

        // --- автозагрузка (Telegram хранит отдельно для Wi-Fi, мобильной сети и роуминга)
        v->addWidget(card("Автозагрузка медиа", &in));
        in->addWidget(note("Сколько файлов Telegram скачивает сам. В Gram сейчас автоматически скачиваются только фото; настройка общая для аккаунта и действует и в других приложениях."));
        {
            auto presets = std::make_shared<QJsonObject>();
            struct N { const char *type, *name; };
            const N nets[] = {{"networkTypeWiFi", "По Wi-Fi"}, {"networkTypeMobile", "В мобильной сети"}, {"networkTypeMobileRoaming", "В роуминге"}};
            for (const N &n : nets) {
                auto *box = new QComboBox;
                box->addItems({"Не скачивать", "Мало", "Средне", "Много"});
                box->setCurrentIndex(2);
                box->setEnabled(false);
                in->addWidget(settingRow(n.name, QString(), box));
                const QString type = n.type;
                s->ask({{"@type", "getAutoDownloadSettingsPresets"}}, [=](const QJsonObject &o) {
                    if (!box || o.value("@type").toString() == "error" || o.isEmpty()) return;
                    *presets = o;
                    box->setEnabled(true);
                    connect(box, &QComboBox::activated, box, [=](int i) {
                        QJsonObject st = presets->value(i == 1 ? "low" : i == 3 ? "high" : "medium").toObject();
                        st["is_auto_download_enabled"] = i != 0;
                        s->ask({{"@type", "setAutoDownloadSettings"}, {"settings", st}, {"type", QJsonObject{{"@type", type}}}}, nullptr);
                    });
                });
            }
        }

        // --- куда складывать фото из переписки
        v->addWidget(card("Сохранение", &in));
        {
            auto *dirLbl = new QLabel(P.photoDir().isEmpty() ? QString("не копировать") : P.photoDir());
            dirLbl->setObjectName("muted");
            dirLbl->setWordWrap(true);
            auto *pick = new QPushButton("Выбрать папку…");
            auto *off = new QPushButton("Не копировать");
            auto *box = new QWidget;
            auto *bl2 = new QVBoxLayout(box);
            bl2->setContentsMargins(0, 0, 0, 0);
            bl2->addWidget(dirLbl);
            auto *br = new QHBoxLayout;
            br->addWidget(pick);
            br->addWidget(off);
            br->addStretch(1);
            bl2->addLayout(br);
            in->addWidget(settingRow("Фото из переписки", "Когда Gram скачивает фото из чата, он кладёт копию в эту папку. Остальные файлы Gram пока сам не скачивает.", box));
            connect(pick, &QPushButton::clicked, this, [this, dirLbl] {
                const QString d = QFileDialog::getExistingDirectory(this, "Куда копировать фото", Prefs::i().photoDir().isEmpty() ? QStandardPaths::writableLocation(QStandardPaths::PicturesLocation) : Prefs::i().photoDir());
                if (d.isEmpty()) return;
                Prefs::i().setPhotoDir(d);
                dirLbl->setText(d);
            });
            connect(off, &QPushButton::clicked, this, [dirLbl] { Prefs::i().setPhotoDir(QString()); dirLbl->setText("не копировать"); });
        }
        auto *drafts = new QPushButton("Удалить все черновики");
        connect(drafts, &QPushButton::clicked, this, [this, s] {
            if (QMessageBox::question(this, "Черновики", "Удалить неотправленные черновики во всех чатах?") == QMessageBox::Yes) s->ask({{"@type", "clearAllDraftMessages"}, {"exclude_secret_chats", false}}, nullptr);
        });
        in->addWidget(settingRow("Черновики", "Недописанные сообщения во всех чатах", drafts));
        v->addWidget(card("Лёгкий режим и трафик", &in));
        addSwitch(in, "Лёгкий режим", "Для слабых компьютеров: ровный фон, сплошные пузыри, аватарки буквами, без размытия. Заметно экономит память и процессор.",
                  P.light(), [](bool b) { Prefs::i().setLight(b); });
        addSwitch(in, "Фото по нажатию", "Картинки в переписке не скачиваются сами: нажмите на место фото, чтобы загрузить. Экономит трафик.",
                  P.saveTrafficOnly(), [](bool b) { Prefs::i().setSaveTraffic(b); });
        v->addStretch(1);
    }

    // ============ Чаты и вид ============
    addPage("Чаты и вид", &v);
    {
        v->addWidget(new Preview);
        v->addWidget(card("Темы", &in));
        {
            auto *grid = new QWidget;
            auto *gl = new QGridLayout(grid);
            gl->setContentsMargins(0, 0, 0, 0);
            gl->setSpacing(8);
            const QJsonArray bt = Theme::builtinThemes();
            for (int i = 0; i < bt.size(); ++i) {
                const QJsonObject o = bt[i].toObject();
                auto *tile = new ThemeTile(o);
                gl->addWidget(tile, i / (uiMobile() ? 2 : 3), i % (uiMobile() ? 2 : 3));
                connect(tile, &QAbstractButton::clicked, this, [o] { Prefs::i().applyTheme(o); });
            }
            in->addWidget(settingRow("Готовые темы", "Фон, цвета, узор и пузыри одним нажатием — как «Выбрать тему» в Telegram", grid));
            in->addWidget(settingRow("Мои темы", "Правый щелчок по плитке — удалить", new MyThemes));
            auto *save = new QPushButton("Сохранить текущий вид как тему…");
            save->setObjectName("seg");
            connect(save, &QPushButton::clicked, this, [this] {
                bool ok = false;
                const QString n = QInputDialog::getText(this, "Новая тема", "Название темы:", QLineEdit::Normal, QString(), &ok).simplified();
                if (ok && !n.isEmpty()) Prefs::i().saveTheme(n);
            });
            in->addWidget(save);
            auto *pat = new QComboBox;
            const QList<QPair<QString, QString>> pats = {{"none", "Без узора"}, {"dots", "Точки"}, {"stars", "Звёзды"}, {"hearts", "Сердечки"}, {"ghosts", "Призраки"}, {"grid", "Клетка"}, {"waves", "Волны"}};
            for (const auto &pr : pats) pat->addItem(pr.second, pr.first);
            pat->setCurrentIndex(qMax(0, pat->findData(P.pattern())));
            connect(pat, qOverload<int>(&QComboBox::currentIndexChanged), this, [pat](int i) { Prefs::i().setPattern(pat->itemData(i).toString()); });
            connect(&Prefs::i(), &Prefs::changed, pat, [pat] {
                QSignalBlocker b(pat);
                pat->setCurrentIndex(qMax(0, pat->findData(Prefs::i().pattern())));
            });
            in->addWidget(settingRow("Узор на фоне", "Рисунок поверх фона переписки, цвет — по акценту", pat));
            auto *gr = new QWidget;
            auto *grl = new QHBoxLayout(gr);
            grl->setContentsMargins(0, 0, 0, 0);
            grl->setSpacing(6);
            auto *g2 = new QPushButton("Второй цвет…");
            g2->setObjectName("seg");
            connect(g2, &QPushButton::clicked, this, [this] {
                const QColor c = QColorDialog::getColor(Theme::outTone2().isValid() ? Theme::outTone2() : Theme::outTone().darker(150), this, "Второй цвет градиента моих сообщений");
                if (c.isValid()) Prefs::i().setOutColor2(c.name());
            });
            auto *g0 = new QPushButton("Без градиента");
            g0->setObjectName("seg");
            connect(g0, &QPushButton::clicked, this, [] { Prefs::i().setOutColor2(QString()); });
            grl->addWidget(g2);
            grl->addWidget(g0);
            in->addWidget(settingRow("Градиент моих сообщений", "Пузыри плавно переходят из основного цвета во второй, как в темах Telegram", gr));
        }
        v->addWidget(card("Отправка", &in));
        in->addWidget(settingRow("Отправлять сообщение", "Какой клавишей уходит набранный текст", segmented({"Enter", "Ctrl+Enter"}, P.sendByEnter() ? 0 : 1, [](int i) { Prefs::i().setSendByEnter(i == 0); })));
    v->addWidget(card("Оформление", &in));
    {
        auto *rd = new QSlider(Qt::Horizontal);
        rd->setRange(0, 100);
        rd->setValue(P.round());
        rd->setMinimumWidth(190);
        connect(rd, &QSlider::valueChanged, this, [](int v) { Prefs::i().setRound(v); });
        in->addWidget(settingRow("Скругление интерфейса", "От квадратного (слева) до круглого (справа): аватарки, плашки, кнопки, панели", rd));
    }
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
        auto *own = new QPushButton("Свой…");
        own->setObjectName("seg");
        connect(own, &QPushButton::clicked, this, [this] {
            const QColor c = QColorDialog::getColor(Theme::accent(), this, "Цвет акцента");
            if (c.isValid()) Prefs::i().setAccent(c.name());
        });
        h->addWidget(own);
        in->addWidget(settingRow("Цвет акцента", "Кнопки, подчёркивания, свои пузыри — любой цвет, как в Telegram", sw));
    }
    {   // цвет своих сообщений
        auto *w = new QWidget;
        auto *h = new QHBoxLayout(w);
        h->setContentsMargins(0, 0, 0, 0);
        h->setSpacing(6);
        auto *grp = new QButtonGroup(w);
        grp->setExclusive(true);
        const struct { const char *key; QColor c; const char *name; } outs[] = {
            {"accent", QColor(), "Как акцент"}, {"violet", QColor("#8B5CF6"), "Фиолетовый"}, {"green", QColor("#00BF63"), "Зелёный"},
            {"blue", QColor("#4FA3F7"), "Синий"}, {"pink", QColor("#FF6B9D"), "Розовый"}};
        for (const auto &o : outs) {
            auto *d = new OutDot(o.key, o.c, o.name);
            grp->addButton(d);
            h->addWidget(d);
            const QString key = o.key;
            connect(d, &QAbstractButton::clicked, this, [key] { Prefs::i().setOutColor(key); });
        }
        auto *own = new QPushButton("Свой…");
        own->setObjectName("seg");
        connect(own, &QPushButton::clicked, this, [this] {
            const QColor c = QColorDialog::getColor(Theme::outTone(), this, "Цвет моих сообщений");
            if (c.isValid()) Prefs::i().setOutColor(c.name());
        });
        h->addWidget(own);
        in->addWidget(settingRow("Цвет моих сообщений", "Пузыри, которые отправляете вы", w));
    }
    {   // фон переписки: готовые, свой цвет, своя картинка
        auto *tiles = new QWidget;
        auto *th = new QHBoxLayout(tiles);
        th->setContentsMargins(0, 0, 0, 0);
        th->setSpacing(6);
        auto *grp = new QButtonGroup(tiles);
        grp->setExclusive(true);
        const QPair<QString, QString> walls[] = {{"ghost", "Призрак"}, {"night", "Ночь"}, {"dusk", "Закат"}, {"forest", "Лес"}, {"ocean", "Океан"}, {"mono", "Ровный"}};
        for (const auto &wl : walls) {
            auto *b = new WallTile(wl.first, wl.second);
            grp->addButton(b);
            th->addWidget(b);
            const QString key = wl.first;
            connect(b, &QAbstractButton::clicked, this, [key] { Prefs::i().setWall(key); });
        }
        in->addWidget(settingRow("Фон переписки", "Готовые фоны; можно свой цвет или картинку", tiles));
        auto *btns = new QWidget;
        auto *bh = new QHBoxLayout(btns);
        bh->setContentsMargins(0, 0, 0, 0);
        bh->setSpacing(6);
        auto *col = new QPushButton("Свой цвет…");
        col->setObjectName("seg");
        connect(col, &QPushButton::clicked, this, [this] {
            const QColor c = QColorDialog::getColor(QColor("#2A1450"), this, "Цвет фона переписки");
            if (c.isValid()) Prefs::i().setWall(c.name());
        });
        auto *img = new QPushButton("Картинка…");
        img->setObjectName("seg");
        connect(img, &QPushButton::clicked, this, [this] {
            const QString f = QFileDialog::getOpenFileName(this, "Фон переписки", QString(), "Картинки (*.png *.jpg *.jpeg *.webp *.bmp)");
            if (f.isEmpty()) return;
            const QString dir = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation) + "/wallpapers";
            QDir().mkpath(dir);
            for (const QFileInfo &old : QDir(dir).entryInfoList({"chat-*"}, QDir::Files)) QFile::remove(old.absoluteFilePath());
            const QString dst = dir + "/chat-" + QString::number(QDateTime::currentMSecsSinceEpoch()) + "." + QFileInfo(f).suffix().toLower();
            if (QFile::copy(f, dst)) Prefs::i().setWall("img:" + dst);
        });
        auto *gr = new QPushButton("Градиент…");
        gr->setObjectName("seg");
        connect(gr, &QPushButton::clicked, this, [this] {
            const QColor a = QColorDialog::getColor(QColor("#3A1A78"), this, "Градиент: первый цвет (сверху слева)");
            if (!a.isValid()) return;
            const QColor b = QColorDialog::getColor(QColor("#12071F"), this, "Градиент: второй цвет (снизу справа)");
            if (b.isValid()) Prefs::i().setWall("grad:" + a.name() + "," + b.name());
        });
        bh->addWidget(col);
        bh->addWidget(gr);
        bh->addWidget(img);
        in->addWidget(settingRow("Свой фон", "Свой цвет, градиент из двух цветов или картинка из файла (копируется в папку программы)", btns));
        auto *dim = new QSlider(Qt::Horizontal);
        dim->setRange(0, 80);
        dim->setValue(P.wallDim());
        dim->setMinimumWidth(190);
        connect(dim, &QSlider::valueChanged, this, [](int v) { Prefs::i().setWallDim(v); });
        in->addWidget(settingRow("Затемнение фона", "Чтобы текст читался на ярких картинках", dim));
        auto *blur = new QSlider(Qt::Horizontal);
        blur->setRange(0, 100);
        blur->setValue(P.wallBlur());
        blur->setMinimumWidth(190);
        connect(blur, &QSlider::valueChanged, this, [](int v) { Prefs::i().setWallBlur(v); });
        in->addWidget(settingRow("Размытие картинки", "Как «Размыть фон» в Telegram: картинка остаётся, но не мешает читать", blur));
    }
    in->addWidget(settingRow("Пузыри сообщений", QString(), segmented({"Стекло", "Сплошные", "Плоские"}, P.bubbles(), [](int i) { Prefs::i().setBubbles(i); })));
    in->addWidget(settingRow("Размер текста", QString(), segmented({"Мелкий", "Обычный", "Крупный"}, P.fontSize(), [](int i) { Prefs::i().setFontSize(i); })));
    {
        auto *sl = new QSlider(Qt::Horizontal);
        sl->setRange(10, 22);
        sl->setValue(P.textPx() ? P.textPx() : Theme::fontPx());
        sl->setMinimumWidth(190);
        connect(sl, &QSlider::valueChanged, this, [](int v) { Prefs::i().setTextPx(v); });
        in->addWidget(settingRow("Размер текста сообщений", "Точнее, чем «Мелкий / Обычный / Крупный»", sl));
        auto *rs = new QSlider(Qt::Horizontal);
        rs->setRange(0, 20);
        rs->setValue(P.radius());
        rs->setMinimumWidth(190);
        connect(rs, &QSlider::valueChanged, this, [](int v) { Prefs::i().setRadius(v); });
        in->addWidget(settingRow("Углы блоков с сообщениями", "От острых до круглых", rs));
        auto *sens = new Switch(false);
        sens->setEnabled(false);
        in->addWidget(settingRow("Показывать материалы 18+", "Не скрывать медиа, предназначенные только для взрослых (настройка аккаунта Telegram)", sens));
        QPointer<QWidget> gs(sens);
        s->ask({{"@type", "getOption"}, {"name", "ignore_sensitive_content_restrictions"}}, [=](const QJsonObject &o) {
            if (!gs || o.value("@type").toString() == "error") return;
            QSignalBlocker b(sens);
            sens->setChecked(o.value("value").toBool());
            sens->setEnabled(true);
            connect(sens, &QAbstractButton::toggled, sens, [=](bool on) {
                s->ask({{"@type", "setOption"}, {"name", "ignore_sensitive_content_restrictions"}, {"value", QJsonObject{{"@type", "optionValueBoolean"}, {"value", on}}}}, nullptr);
            });
        });
    }
    in->addWidget(settingRow("Фон", QString(), segmented({"Призрак", "Ровный", "С призраком"}, P.bg(), [](int i) { Prefs::i().setBg(i); })));
    in->addWidget(settingRow("Список чатов", QString(), segmented({"Свободно", "Плотно"}, P.density(), [](int i) { Prefs::i().setDensity(i); })));
    v->addWidget(card("Редактор цветов", &in));
    {
        in->addWidget(note("Создайте свою тему: поменяйте любой цвет интерфейса, потом нажмите «Сохранить текущий вид как тему…» выше. Нажатие на цвет открывает выбор."));
        const struct { const char *key, *title, *desc; } rows[] = {
            {"bg", "Фон окна", "Самый тёмный слой под всем"},
            {"panel", "Панели и меню", "Выпадающие меню, списки, карточки настроек"},
            {"panel2", "Поля и кнопки", "Поля ввода, обычные кнопки, образцы"},
            {"line", "Линии и рамки", "Тонкие границы и разделители"},
            {"text", "Текст", "Основной цвет надписей"},
            {"muted", "Приглушённый текст", "Подписи, время, подсказки"},
            {"reply", "Ответы и ваше имя", "Планки и линии ответов; по умолчанию — акцент"}};
        for (const auto &r : rows) {
            auto *b = new ColorBtn(r.key);
            const QString key = r.key;
            connect(b, &QPushButton::clicked, this, [this, b, key] {
                const QColor c = QColorDialog::getColor(b->current(), this, "Цвет");
                if (c.isValid()) Prefs::i().setColor(key, c.name());
            });
            in->addWidget(settingRow(r.title, r.desc, b));
        }
        auto *reset = new QPushButton("Вернуть цвета по умолчанию");
        reset->setObjectName("seg");
        connect(reset, &QPushButton::clicked, this, [] { Prefs::i().resetColors(); });
        in->addWidget(reset);
    }

        v->addStretch(1);
    }

    // ============ Призрак и скрытые чаты ============
    addPage("Ghost Shell · свои функции", &v);
    {
        v->addWidget(card("Что есть только в Ghost Shell Gram", &in));
        in->addWidget(note("«Призрак» — читайте и не отправляйте «в сети» и «печатает…». «Прочитаю сам» — открыть чат, а прочтение отметить, когда решите. "
                           "«Скрытые чаты» — прячутся из списка, открываются кодом в поиске. «Отправить позже» (⏰), личные заметки к чату, черновики по чатам, "
                           "быстрый переход Ctrl+K, лёгкий режим и экономия трафика, админ-инструменты бота «Терминал» в меню сообщений группы, "
                           "несколько аккаунтов в отдельных окнах. Всё это работает у вас на компьютере и в Telegram не хранится (кроме того, что делает сам Telegram)."));
        v->addWidget(card("Приватность в программе", &in));
    addSwitch(in, "Режим «Призрак»", "Читайте, оставаясь невидимым: сообщения не отмечаются прочитанными, вас не видно «в сети». Кнопка «✓ Прочитано» в чате отметит нужное, когда захотите.",
              P.ghost(), [](bool b) { Prefs::i().setGhost(b); });
    addSwitch(in, "Прочитаю сам", "Чат можно открыть, а собеседник не увидит прочтение, пока вы не нажмёте «✓ Прочитано».",
              P.deferRead(), [](bool b) { Prefs::i().setDeferRead(b); });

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
    }

    // ============ О программе ============
    addPage("О программе", &v);
    {
        v->addWidget(card("Ghost Shell Gram", &in));
        in->addWidget(note(QString("Версия %1. Лёгкий неофициальный клиент Telegram в цветах Ghost Shell. Не связан с Telegram и не поддерживается им.").arg(GSG_VERSION)));
        in->addWidget(note("Чего здесь нет по сравнению с обычным Telegram: звонков, секретных чатов, историй, Premium, стикерных паков, папок чатов и смены номера. Всё остальное, что есть в настройках Telegram, вынесено в соседние разделы."));
        v->addWidget(card("Помощь", &in));
        const struct { const char *t, *u; } links[] = {{"Вопросы о Telegram", "https://telegram.org/faq"}, {"Возможности Telegram", "https://telegram.org/tour"},
                                                       {"Политика конфиденциальности", "https://telegram.org/privacy"}, {"Задать вопрос", "https://telegram.org/support"}};
        for (const auto &l : links) {
            auto *b = new QPushButton(QString::fromUtf8(l.t));
            const QString url = QString::fromUtf8(l.u);
            connect(b, &QPushButton::clicked, this, [url] { QDesktopServices::openUrl(QUrl(url)); });
            in->addWidget(b, 0, Qt::AlignLeft);
        }
        v->addWidget(card("Аккаунт", &in));
        auto *out = new QPushButton("Выйти из аккаунта на этом компьютере");
        connect(out, &QPushButton::clicked, this, [this, s] {
            if (QMessageBox::question(this, "Выход", "Выйти из аккаунта на этом компьютере?") != QMessageBox::Yes) return;
            s->logOut();
            accept();
        });
        in->addWidget(out, 0, Qt::AlignLeft);
        v->addStretch(1);
    }

    connect(nav, &QListWidget::currentRowChanged, stack, &QStackedWidget::setCurrentIndex);
    connect(nav, &QListWidget::currentRowChanged, this, [ttl, nav](int r) {
        ttl->setText(r >= 0 && nav->item(r) ? "<span style='color:" + Theme::accent().name() + "'>/</span> " + nav->item(r)->text() : QString());
    });
    nav->setCurrentRow(0);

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
    if (uiMobile()) {                  // длинные подписи переносятся по словам, а не раздвигают страницу шире экрана
        ttl->setWordWrap(true);
        ttl->setStyleSheet("font-size: 19px; font-weight: 800;");
        for (auto *l : findChildren<QLabel *>())
            if (l->pixmap(Qt::ReturnByValue).isNull() && l->text().size() > 12) l->setWordWrap(true);
    }
}

int SettingsDialog::pages() const { return nav_ ? nav_->count() : 0; }
void SettingsDialog::openPage(int i) { if (nav_) nav_->setCurrentRow(i); if (mobile_) mobile_->setCurrentIndex(1); }

// Кнопка «Назад» на телефоне: из раздела — к списку разделов, из списка — закрыть настройки.
void SettingsDialog::keyPressEvent(QKeyEvent *e) {
    if (mobile_ && (e->key() == Qt::Key_Back || e->key() == Qt::Key_Escape)) {
        if (mobile_->currentIndex() == 1) mobile_->setCurrentIndex(0); else reject();
        return;
    }
    QDialog::keyPressEvent(e);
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
