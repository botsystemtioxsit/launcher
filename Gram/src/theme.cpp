#include "theme.h"
#include <QCache>
#include <QStringBuilder>
#include "mobile.h"
#include "prefs.h"
#include <cmath>
#include <QHash>
#include <QDateTime>
#include <QFont>
#include <QMenu>
#include <QApplication>
#include <QLocale>
#include <QLinearGradient>
#include <QPainter>
#include <QPainterPath>
#include <QPixmapCache>
#include <QRegularExpression>

QColor Theme::accent() {
    const QString a = Prefs::i().accent();
    if (Prefs::isHexColor(a)) return QColor(a);
    return QColor(a == "violet" ? "#8B5CF6" : a == "green" ? "#00BF63" : a == "red" ? "#FF3131" : "#F5C542");
}

double Theme::roundK() { return Prefs::i().round() / 100.0; }

int Theme::rad(int base) { return qRound(base * roundK()); }

QColor Theme::outTone() {
    const QString o = Prefs::i().outColor();
    if (Prefs::isHexColor(o)) return QColor(o);
    return o == "violet" ? QColor("#8B5CF6") : o == "green" ? QColor("#00BF63") : o == "blue" ? QColor("#4FA3F7") : o == "pink" ? QColor("#FF6B9D") : accent();
}

QColor Theme::replyTone() {
    const QString o = Prefs::i().color("reply");
    QColor c = Prefs::isHexColor(o) ? QColor(o) : accent();
    c.setAlpha(Prefs::isHexColor(o) ? 215 : 175);
    return c;
}

QColor Theme::outTone2() {
    const QString o = Prefs::i().outColor2();
    return Prefs::isHexColor(o) ? QColor(o) : QColor();
}

namespace {
QColor pick(const char *key, const char *def) {
    const QString o = Prefs::i().color(key);
    return Prefs::isHexColor(o) ? QColor(o) : QColor(def);
}
}
QColor Theme::bg() { return pick("bg", "#12071F"); }
QColor Theme::panel() { return pick("panel", "#1B0F2E"); }
QColor Theme::panel2() { return pick("panel2", "#261640"); }
QColor Theme::line() { return pick("line", "#3B2A5C"); }
QColor Theme::text() { return pick("text", "#F7F2FF"); }
QColor Theme::muted() { return pick("muted", "#B8A8D8"); }

QJsonArray Theme::builtinThemes() {
    auto t = [](const char *name, const char *wall, const char *accent, const char *out, const char *out2, const char *pat) {
        return QJsonObject{{"name", QString::fromUtf8(name)}, {"wall", wall}, {"accent", accent}, {"out", out}, {"out2", out2}, {"pattern", pat}};
    };
    return QJsonArray{
        t("Призрак", "ghost", "gold", "accent", "", "ghosts"),
        t("Ночь", "night", "#8B5CF6", "#8B5CF6", "#4B2FA0", "stars"),
        t("Закат", "dusk", "#FF6B9D", "#FF6B9D", "#F5A742", "hearts"),
        t("Лес", "forest", "#00BF63", "#00BF63", "#0B6B3A", "dots"),
        t("Океан", "ocean", "#4FA3F7", "#4FA3F7", "#1B5FA8", "waves"),
        t("Золото", "night", "gold", "accent", "#B8860B", "stars"),
        t("Конфета", "grad:#3A1A78,#FF6B9D", "#FF6B9D", "#FF6B9D", "#A259FF", "hearts"),
        t("Неон", "mono", "#A259FF", "#A259FF", "#FF6B9D", "grid"),
        t("Ровный", "mono", "gold", "accent", "", "none")};
}

void Theme::paintPatternKey(QPainter &p, const QRect &r, const QString &key, const QColor &ink) {
    if (key.isEmpty() || key == "none") return;
    p.save();
    p.setRenderHint(QPainter::Antialiasing);
    p.setClipRect(r);
    if (key == "grid") {
        p.setPen(QPen(ink, 1));
        for (int x = r.left(); x < r.right(); x += 34) p.drawLine(x, r.top(), x, r.bottom());
        for (int y = r.top(); y < r.bottom(); y += 34) p.drawLine(r.left(), y, r.right(), y);
        p.restore();
        return;
    }
    const int step = 46;
    int row = 0;
    for (int y = r.top() + 18; y < r.bottom() + step; y += step, ++row) {
        for (int x = r.left() + (row % 2 ? 41 : 18); x < r.right() + step; x += step) {
            const int seed = qAbs(x * 7 + y * 13);
            p.save();
            p.translate(x, y);
            p.rotate(((seed % 7) - 3) * 9);
            p.setPen(QPen(ink, 1.5, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
            p.setBrush(Qt::NoBrush);
            if (key == "dots") {
                p.setPen(Qt::NoPen);
                p.setBrush(ink);
                p.drawEllipse(QPointF(0, 0), 2.6, 2.6);
            } else if (key == "stars") {
                QPainterPath s;
                for (int i = 0; i < 10; ++i) {
                    const qreal a = -M_PI / 2 + i * M_PI / 5, rr = (i % 2) ? 3.4 : 7.5;
                    const QPointF pt(rr * std::cos(a), rr * std::sin(a));
                    if (i == 0) s.moveTo(pt); else s.lineTo(pt);
                }
                s.closeSubpath();
                p.drawPath(s);
            } else if (key == "hearts") {
                QPainterPath h;
                h.moveTo(0, 6);
                h.cubicTo(-11, -1, -6, -9, 0, -4);
                h.cubicTo(6, -9, 11, -1, 0, 6);
                p.drawPath(h);
            } else if (key == "ghosts") {
                QPainterPath g;
                g.moveTo(-6, 7);
                g.lineTo(-6, -1);
                g.arcTo(QRectF(-6, -8, 12, 14), 180, -180);
                g.lineTo(6, 7);
                g.lineTo(3, 4);
                g.lineTo(0, 7);
                g.lineTo(-3, 4);
                g.closeSubpath();
                p.drawPath(g);
                p.drawPoint(QPointF(-2.2, -1.5));
                p.drawPoint(QPointF(2.2, -1.5));
            } else if (key == "waves") {
                QPainterPath w;
                w.moveTo(-10, 0);
                w.cubicTo(-6, -7, -2, 7, 2, 0);
                w.cubicTo(5, -5, 8, 5, 10, 0);
                p.drawPath(w);
            }
            p.restore();
        }
    }
    p.restore();
}

void Theme::paintPattern(QPainter &p, const QRect &r) {
    if (Prefs::i().light()) return;
    QColor ink = accent();
    ink.setAlpha(46);
    paintPatternKey(p, r, Prefs::i().pattern(), ink);
}

bool Theme::paintWallKey(QPainter &p, const QRect &r, const QString &w, int dim) {
    if (w == "ghost") return false;
    p.save();
    auto grad = [&](const QColor &a, const QColor &b) {
        QLinearGradient g(r.topLeft(), r.bottomRight());
        g.setColorAt(0, a);
        g.setColorAt(1, b);
        p.fillRect(r, g);
    };
    if (w.startsWith("img:")) {
        QPixmap pm;
        const int blur = Prefs::i().wallBlur();
        const QString key = "gwall:" + w + ":" + QString::number(r.width()) + "x" + QString::number(r.height()) + ":" + QString::number(blur);
        if (!QPixmapCache::find(key, &pm)) {
            const QPixmap src(w.mid(4));
            if (!src.isNull()) pm = src.scaled(r.size(), Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation);
            if (!pm.isNull() && blur > 0) {      // размытие: уменьшили и растянули обратно (дёшево и достаточно похоже)
                const double f = qMax(0.03, 1.0 - blur / 100.0 * 0.97);
                pm = pm.scaled(pm.size() * f, Qt::IgnoreAspectRatio, Qt::SmoothTransformation).scaled(pm.size(), Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
            }
            if (!pm.isNull()) QPixmapCache::insert(key, pm);
        }
        if (pm.isNull()) p.fillRect(r, QColor("#15111D"));
        else p.drawPixmap(r, pm, QRect((pm.width() - r.width()) / 2, (pm.height() - r.height()) / 2, r.width(), r.height()));
    } else if (Prefs::isGradKey(w)) {
        const QStringList c = w.mid(5).split(',');
        grad(QColor(c[0]), QColor(c[1]));
    } else if (w == "night") grad(QColor("#0B0716"), QColor("#1E1238"));
    else if (w == "dusk") grad(QColor("#1C0F36"), QColor("#58285E"));
    else if (w == "forest") grad(QColor("#06130D"), QColor("#14402B"));
    else if (w == "ocean") grad(QColor("#061425"), QColor("#0E4466"));
    else if (Prefs::isHexColor(w)) grad(QColor(w), QColor(w).darker(170));
    else p.fillRect(r, QColor("#15111D"));
    if (dim > 0) p.fillRect(r, QColor(0, 0, 0, dim * 255 / 100));
    p.restore();
    return true;
}

void Theme::paintWall(QPainter &p, const QRect &r) {
    if (Prefs::i().light()) return;
    paintWallKey(p, r, Prefs::i().wall(), Prefs::i().wallDim());
}

QColor Theme::accentHover() { return accent().lighter(118); }

QColor Theme::onAccent() {
    const QString a = Prefs::i().accent();
    if (Prefs::isHexColor(a)) {
        const QColor c(a);
        return (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 150 ? QColor("#12071F") : QColor("#FFFFFF");
    }
    return (a == "violet" || a == "red") ? QColor("#FFFFFF") : QColor("#12071F");
}

int Theme::fontPx() {
    if (Prefs::i().textPx() > 0) return Prefs::i().textPx();
    const int f = Prefs::i().fontSize();
    return f == 0 ? 12 : f == 2 ? 16 : 14;
}

QString Theme::styleSheet() {
    QString css = QString(R"(
* { font-family: "Segoe UI Variable", "Segoe UI", "Noto Sans", "Cantarell", "DejaVu Sans", "Segoe UI Symbol", "Cambria Math", "Segoe UI Emoji", "Noto Sans Math", "Noto Sans Symbols", "Noto Sans Symbols 2", "Noto Color Emoji", sans-serif; font-size: %FS%px; color: #F7F2FF; }
QMainWindow, QDialog { background: #12071F; }
QWidget#side { background: rgba(255,255,255,0.04); border-right: 1px solid rgba(255,255,255,0.08); }
QWidget#chatHeader { background: transparent; border: none; }
QWidget#inputBar { background: transparent; border: none; }
QWidget#replyBar { background: rgba(255,255,255,0.05); border-top: 1px solid rgba(255,255,255,0.08); }
/* экран чата по макету владельца: круглая лента аватарок, крупные «пилюли», большая панель переписки */
QFrame#rail { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.10); border-radius: 44px; }
QFrame#mainPanel { background: rgba(255,255,255,0.045); border: 1px solid rgba(255,255,255,0.09); border-radius: 32px; }
QFrame#hdrPill { background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.10); border-radius: 24px; }   /* больше половины высоты (54) Qt молча считает «без скругления» — получался прямоугольник */
QFrame#hdrPill QLabel { background: transparent; }
QPushButton#callPill { background: %ACC%; border: none; border-radius: 28px; color: %ON%; font-weight: 700; padding: 0 24px; min-height: 56px; max-height: 56px; }
QPushButton#callPill:hover { background: %ACCH%; }
QSlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.16); border-radius: 2px; }
QSlider::sub-page:horizontal { background: %ACC%; border-radius: 2px; }
QSlider::handle:horizontal { background: %ACC%; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }
QFrame#pillBox { background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.12); border-radius: 20px; }
QFrame#pillBox[focus="true"] { border-color: %ACC%; }
QLineEdit#bareEdit, QPlainTextEdit#bareEdit { background: transparent; border: none; padding: 0; }
QLineEdit#bareEdit:focus, QPlainTextEdit#bareEdit:focus { border: none; }
QPushButton#roundBtn { background: rgba(255,255,255,0.07); border: 1px solid rgba(255,255,255,0.12); border-radius: 20px; min-width: 40px; max-width: 40px; min-height: 40px; max-height: 40px; padding: 0; font-size: 16px; }
QPushButton#roundBtn:hover { border-color: %ACC%; }
QPushButton#railPlus { background: rgba(255,255,255,0.05); border: 2px dashed rgba(255,255,255,0.28); border-radius: 27px; padding: 0; }
QPushButton#railPlus:hover { border-color: %ACC%; background: rgba(255,255,255,0.10); }
QPushButton#roundBtn[on="true"] { border-color: %ACC%; background: rgba(255,255,255,0.14); }
QListView#searchPop { background: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 20px; padding: 6px; }
QLabel#muted, QLabel[muted="true"] { color: #B8A8D8; }
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#err { color: #FF3131; }
QLabel#ok { color: #00BF63; }
QLabel#warn { color: %ACC%; }
QLineEdit, QPlainTextEdit { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 8px 10px; selection-background-color: #8B5CF6; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: %ACC%; }
QPushButton { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 8px 16px; }
QPushButton:hover { border-color: #8B5CF6; }
QPushButton:disabled { color: #7A6A9A; }
QPushButton#sendSq { background: %ACC%; border: none; border-radius: 22px; color: %ON%; font-size: 20px; font-weight: 800; min-width: 44px; max-width: 44px; min-height: 44px; max-height: 44px; padding: 0; }
QPushButton#sendSq:hover { background: %ACCH%; }
QPushButton#primary { background: %ACC%; border-color: %ACC%; color: %ON%; font-weight: 600; }
QPushButton#primary:hover { background: %ACCH%; }
QPushButton#primary:disabled { background: %ACCD%; border-color: %ACCD%; color: %ON%; }
QPushButton#flat { background: transparent; border: none; padding: 6px 10px; color: #B8A8D8; }
QPushButton#flat:hover { color: %ACC%; }
QPushButton#icon { background: transparent; border: none; font-size: 18px; padding: 6px 10px; }
QPushButton::menu-indicator { image: none; }
QPushButton#icon:hover { color: %ACC%; }
QPushButton#icon[on="true"] { color: %ACC%; }
QPushButton#chip { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.12); border-radius: 12px; padding: 3px 10px; font-size: 12px; }
QPushButton#chip:hover { border-color: %ACC%; }
QLabel#call { color: %ACC%; font-size: 12px; }
QPushButton#pinbar { background: rgba(255,255,255,0.05); border: none; border-bottom: 1px solid rgba(255,255,255,0.08); border-radius: 0; padding: 6px 16px; color: #B8A8D8; text-align: left; }
QPushButton#pinbar:hover { color: %ACC%; }
QStatusBar { background: rgba(255,255,255,0.04); color: #B8A8D8; }
QStatusBar::item { border: none; }
QCheckBox { spacing: 8px; }
QListWidget { background: #1B0F2E; border: 1px solid #3B2A5C; border-radius: 8px; outline: none; }
QListWidget::item { padding: 8px 10px; }
QListWidget::item:selected { background: #3B2A5C; }
QFrame#card { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.10); border-radius: 14px; }
QFrame#card QLabel { background: transparent; }
QLabel#cardTitle { font-weight: 800; font-size: 15px; }
QPushButton#seg { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12); border-radius: 10px; padding: 6px 12px; }
QPushButton#seg:hover { border-color: %ACC%; }
QPushButton#seg:checked { background: %ACC%; border-color: %ACC%; color: %ON%; }
QGroupBox { border: 1px solid #3B2A5C; border-radius: 8px; margin-top: 12px; padding: 12px 10px 8px 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; color: %ACC%; font-weight: 600; }
/* телефон, макет владельца: три «полки» сверху и чёрное поле с чатами */
QFrame#storyShelf, QFrame#topShelf { background: rgba(0,0,0,0.34); border: 1px solid rgba(255,255,255,0.10); border-radius: 26px; }
QPushButton#pillIcon { background: transparent; border: none; padding: 0; margin: 0; }
QPushButton#pillIcon:hover { background: rgba(255,255,255,0.10); border-radius: 16px; }
QFrame#folderShelf { background: rgba(255,255,255,0.13); border: 1px solid rgba(255,255,255,0.16); border-radius: 17px; }   /* меньше половины высоты — иначе Qt рисует прямоугольник */
QFrame#folderShelf QTabBar { background: transparent; }
QFrame#folderShelf QTabBar::tab { background: rgba(0,0,0,0.58); color: #D8CCF0; padding: 6px 15px; margin: 2px 3px; border-radius: 12px; }
QFrame#folderShelf QTabBar::tab:hover { color: #F7F2FF; }
QFrame#folderShelf QTabBar::tab:selected { background: %ACC%; color: %ON%; font-weight: 600; }
QFrame#chatShelf { background: rgba(0,0,0,0.42); border: 1px solid rgba(255,255,255,0.08); border-radius: 28px; }
QListView { background: transparent; border: none; outline: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 1px 2px 1px; border: none; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.16); border-radius: 4px; min-height: 36px; margin: 0 1px; }
QScrollBar::handle:vertical:hover { background: %ACC%; }
QScrollBar::handle:vertical:pressed { background: %ACCH%; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; border: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; border: none; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 1px 2px; border: none; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,0.16); border-radius: 4px; min-width: 36px; margin: 1px 0; }
QScrollBar::handle:horizontal:hover { background: %ACC%; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; background: none; border: none; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; border: none; }
QMenu { background: rgba(27,15,46,245); border: 1px solid rgba(255,255,255,0.12); border-radius: 16px; padding: 8px; }
QMenu::item { padding: 8px 20px 8px 14px; margin: 1px 2px; border-radius: 10px; }
QMenu::item:selected { background: rgba(255,255,255,0.12); }
QMenu::item:disabled { color: #7C6BA0; }
QMenu::icon { padding-left: 8px; }
QMenu::separator { height: 1px; background: rgba(255,255,255,0.10); margin: 6px 10px; }
QMessageBox, QInputDialog { background: #1B0F2E; }
QMessageBox QLabel, QInputDialog QLabel { background: transparent; }
QToolTip { background: #261640; color: #F7F2FF; border: 1px solid rgba(255,255,255,0.14); border-radius: 8px; padding: 5px 8px; }
QComboBox { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 6px 10px; }
QComboBox QAbstractItemView { background: #1B0F2E; border: 1px solid #3B2A5C; selection-background-color: #3B2A5C; }
QTabBar::tab { background: rgba(255,255,255,0.06); color: #B8A8D8; padding: 5px 13px; margin: 3px 2px; border-radius: 11px; }
QTabBar::tab:hover { color: #F7F2FF; }
QTabBar::tab:selected { background: %ACC%; color: %ON%; font-weight: 600; }
QTabBar QToolButton { background: transparent; border: none; width: 0; height: 0; padding: 0; margin: 0; }
QTabBar#gsTabs { background: transparent; }
QToolButton#winBtn, QToolButton#winClose { background: transparent; border: none; border-radius: 0; }
QToolButton#winBtn:hover { background: rgba(255,255,255,0.10); }
QToolButton#winBtn:pressed { background: rgba(255,255,255,0.16); }
QToolButton#winClose:hover { background: #C42B1C; }
QToolButton#winClose:pressed { background: #A32317; }
QToolButton#tabClose { background: transparent; border: none; border-radius: 10px; }
QToolButton#tabClose:hover { background: rgba(255,255,255,0.18); }
QTabBar#gsTabs QToolButton { width: 20px; height: 20px; }
QToolTip { background: #1B0F2E; color: #F7F2FF; border: 1px solid #3B2A5C; }
/* Окна выбора файла Qt (отправить файл и т. п.): без этого списки белые, а текст светлый — не видно ничего */
QFileDialog, QFileDialog QWidget { background: #12071F; color: #F7F2FF; }
QFileDialog QTreeView, QFileDialog QListView, QFileDialog QTableView { background: #1B0F2E; color: #F7F2FF; border: 1px solid #3B2A5C; border-radius: 8px; alternate-background-color: #1B0F2E; selection-background-color: #3B2A5C; selection-color: #F7F2FF; outline: none; }
QFileDialog QTreeView::item:hover, QFileDialog QListView::item:hover { background: #261640; }
QFileDialog QHeaderView::section { background: #261640; color: #B8A8D8; border: none; border-right: 1px solid #3B2A5C; padding: 5px 8px; }
QFileDialog QToolButton { background: #261640; color: #F7F2FF; border: 1px solid #3B2A5C; border-radius: 6px; padding: 4px; }
QFileDialog QToolButton:hover { border-color: #8B5CF6; }
QFileDialog QComboBox QAbstractItemView, QCompleter QAbstractItemView, QAbstractItemView { background: #1B0F2E; color: #F7F2FF; selection-background-color: #3B2A5C; selection-color: #F7F2FF; }
QFileDialog QSplitter::handle { background: #3B2A5C; }
QFileDialog QLabel { background: transparent; }
QDialog QTreeView, QDialog QTableView { background: #1B0F2E; color: #F7F2FF; alternate-background-color: #1B0F2E; border: 1px solid #3B2A5C; }
)");
    css.replace("%ACC%", accent().name());
    css.replace("%ACCH%", accentHover().name());
    css.replace("%ON%", onAccent().name());
    css.replace("%ACCD%", accent().darker(220).name());
    css.replace("%FS%", QString::number(fontPx()));
    {   // «Редактор цветов»: свои цвета вместо стандартных (одним проходом, чтобы замены не цеплялись друг за друга)
        QHash<QString, QString> map;
        auto add = [&](const char *def, const char *key) {
            const QString o = Prefs::i().color(key);
            if (Prefs::isHexColor(o)) map.insert(QString::fromLatin1(def).toUpper(), o);
        };
        add("#12071F", "bg"); add("#1B0F2E", "panel"); add("#261640", "panel2"); add("#3B2A5C", "line"); add("#F7F2FF", "text"); add("#B8A8D8", "muted");
        if (!map.isEmpty()) {
            static const QRegularExpression hex(QStringLiteral("#[0-9A-Fa-f]{6}\\b"));
            QString out;
            int last = 0;
            auto it = hex.globalMatch(css);
            while (it.hasNext()) {
                const QRegularExpressionMatch m = it.next();
                out += css.mid(last, m.capturedStart() - last) + map.value(m.captured().toUpper(), m.captured());
                last = m.capturedEnd();
            }
            css = out + css.mid(last);
        }
    }
    if (Prefs::i().round() < 100) {      // ползунок «Скругление интерфейса»: все радиусы в стилях умножаем на коэффициент
        static const QRegularExpression re(QStringLiteral("border-radius:\\s*(\\d+)px"));
        QString out;
        int last = 0;
        auto it = re.globalMatch(css);
        while (it.hasNext()) {
            const QRegularExpressionMatch m = it.next();
            out += css.mid(last, m.capturedStart() - last) + QStringLiteral("border-radius: %1px").arg(rad(m.captured(1).toInt()));
            last = m.capturedEnd();
        }
        css = out + css.mid(last);
    }
    if (uiMobile()) {
        // На телефоне первым ставим системный шрифт: иначе Qt берёт первый найденный из списка (на Android это «Noto Sans Symbols»):
        // цифры и пробелы становятся огромными, а буквы из красивых шрифтов — квадратиками.
        css.replace("font-family: \"Segoe UI Variable\"", "font-family: \"Roboto\", \"Noto Sans\", \"Segoe UI Variable\"");
        css += R"(
QPushButton { min-height: 40px; }
QPushButton#icon, QPushButton#roundBtn { min-width: 44px; min-height: 44px; }
QComboBox { min-height: 40px; }
QLineEdit { min-height: 36px; }
QListWidget::item, QListView::item { min-height: 44px; }
)";
    }
    return css;
}

QColor Theme::colorFor(qint64 id) {
    static const char *pal[] = {"#8B5CF6", "#F5C542", "#00BF63", "#FF6B9D", "#4FC3F7", "#FF9F43", "#A29BFE", "#55E6C1"};
    return QColor(pal[qAbs(id) % 8]);
}

QPixmap Theme::avatar(const QString &title, qint64 id, int size, const QPixmap &photo, bool online) {
    // Список чатов перерисовывается на каждый сдвиг пальца, а аватар у строки не меняется: рисуем его один раз.
    // (Без кэша у строк с фото на каждый кадр шло сглаженное масштабирование — на телефоне верх списка «зависал».)
    static QCache<QString, QPixmap> cache(24 * 1024);                     // ≈24 МБ картинок
    const QString key = QString::number(id) % QLatin1Char('|') % title.trimmed().left(1) % QLatin1Char('|') % QString::number(size)
                        % QLatin1Char('|') % QString::number(photo.isNull() ? 0 : photo.cacheKey()) % QLatin1Char('|')
                        % QLatin1Char(online ? '1' : '0') % QLatin1Char('|') % QString::number(int(roundK() * 100));
    if (const QPixmap *hit = cache.object(key)) return *hit;
    const QPixmap made = drawAvatar(title, id, size, photo, online);
    cache.insert(key, new QPixmap(made), qMax(1, made.width() * made.height() * 4 / 1024));
    return made;
}

QPixmap Theme::drawAvatar(const QString &title, qint64 id, int size, const QPixmap &photo, bool online) {
    const qreal dpr = 2.0;
    QPixmap pm(int(size * dpr), int(size * dpr));
    pm.fill(Qt::transparent);
    pm.setDevicePixelRatio(dpr);
    QPainter p(&pm);
    p.setRenderHint(QPainter::Antialiasing);
    p.setRenderHint(QPainter::SmoothPixmapTransform);
    QPainterPath clip;
    clip.addRoundedRect(QRectF(0, 0, size, size), size / 2.0 * roundK(), size / 2.0 * roundK());
    p.setClipPath(clip);
    if (!photo.isNull()) {
        p.drawPixmap(QRect(0, 0, size, size), photo.scaled(int(size * dpr), int(size * dpr), Qt::KeepAspectRatioByExpanding, Qt::SmoothTransformation));
    } else {
        p.fillRect(QRect(0, 0, size, size), colorFor(id));
        QString ch = title.trimmed().left(1).toUpper();
        if (ch.isEmpty()) ch = "?";
        QFont f;
        f.setPixelSize(int(size * 0.42));
        f.setWeight(QFont::DemiBold);
        p.setFont(f);
        p.setPen(QColor("#12071F"));
        p.drawText(QRect(0, 0, size, size), Qt::AlignCenter, ch);
    }
    if (online) {
        p.setClipping(false);
        const qreal d = size * 0.30;
        p.setBrush(QColor("#00BF63"));
        p.setPen(QPen(QColor("#1a0c30"), qMax(1.5, size * 0.05)));
        p.drawEllipse(QRectF(size - d - 0.5, size - d - 0.5, d, d));
    }
    return pm;
}

QString Theme::timeText(qint64 t) {
    if (t <= 0) return {};
    const QDateTime d = QDateTime::fromSecsSinceEpoch(t);
    const QDate today = QDate::currentDate();
    if (d.date() == today) return d.toString("HH:mm");
    if (d.date() == today.addDays(-1)) return QStringLiteral("вчера");
    if (d.date().daysTo(today) < 7) return QLocale(QLocale::Russian).dayName(d.date().dayOfWeek(), QLocale::ShortFormat);
    return d.toString("dd.MM.yy");
}

QString Theme::dayText(qint64 t) {
    const QDate d = QDateTime::fromSecsSinceEpoch(t).date();
    const QDate today = QDate::currentDate();
    if (d == today) return QStringLiteral("Сегодня");
    if (d == today.addDays(-1)) return QStringLiteral("Вчера");
    QString s = QLocale(QLocale::Russian).toString(d, d.year() == today.year() ? "d MMMM" : "d MMMM yyyy");
    return s;
}

// Подпись настроек, от которых зависит вид фона: меняется настройка — картинка строится заново
static QString bgSig() {
    const Prefs &pr = Prefs::i();
    return QString("%1|%2|%3|%4|%5|%6|%7|%8|%9").arg(pr.light()).arg(pr.bg()).arg(pr.color("bg"), pr.wall()).arg(pr.wallDim()).arg(pr.wallBlur()).arg(pr.pattern(), Theme::accent().name()).arg(Theme::bg().name());
}

void Theme::paintGhostBg(QWidget *w) {
    // Весь фон окна — одной готовой картинкой: градиент и (у «градиента с призраком») масштабирование логотипа раньше считались заново на каждый кадр
    const QSize sz = w->size();
    const qreal dpr = w->devicePixelRatioF();
    const QString key = QString("gbg:%1x%2:%3:%4").arg(sz.width()).arg(sz.height()).arg(dpr).arg(bgSig());
    QPixmap pm;
    if (!QPixmapCache::find(key, &pm)) {
        pm = QPixmap((QSizeF(sz) * dpr).toSize());
        pm.setDevicePixelRatio(dpr);
        pm.fill(Qt::transparent);
        QPainter q(&pm);
        paintGhostBg(q, QRect(QPoint(0, 0), sz));
        q.end();
        QPixmapCache::insert(key, pm);
    }
    QPainter p(w);
    p.drawPixmap(0, 0, pm);
}

void Theme::paintWallPanel(QPainter &p, const QRect &r, int radius, qreal dpr) {
    const QString key = QString("gwp:%1x%2:%3:%4:%5").arg(r.width()).arg(r.height()).arg(radius).arg(dpr).arg(bgSig());
    QPixmap pm;
    if (!QPixmapCache::find(key, &pm)) {
        pm = QPixmap((QSizeF(r.size()) * dpr).toSize());
        pm.setDevicePixelRatio(dpr);
        pm.fill(Qt::transparent);
        QPainter q(&pm);
        q.setRenderHint(QPainter::Antialiasing);
        QPainterPath path;
        path.addRoundedRect(QRectF(QPoint(0, 0), QSizeF(r.size())).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius);
        q.setClipPath(path);
        paintWall(q, QRect(QPoint(0, 0), r.size()));
        paintPattern(q, QRect(QPoint(0, 0), r.size()));
        q.end();
        QPixmapCache::insert(key, pm);
    }
    p.drawPixmap(r.topLeft(), pm);
}

void Theme::paintGhostBg(QPainter &p, const QRect &r) {
    const Prefs &pr = Prefs::i();
    if (pr.light() || pr.bg() == 1) { p.fillRect(r, bg()); return; }
    QLinearGradient g(r.left(), r.top(), r.left() + r.width() * 0.35, r.top() + r.height());
    if (Prefs::isHexColor(pr.color("bg"))) {      // свой цвет фона: светлее сверху слева, темнее снизу справа
        const QColor b = bg();
        const QColor v("#8B5CF6");
        g.setColorAt(0.0, QColor::fromRgbF(b.redF() * 0.72 + v.redF() * 0.28, b.greenF() * 0.72 + v.greenF() * 0.28, b.blueF() * 0.72 + v.blueF() * 0.28));
        g.setColorAt(0.55, b);
        g.setColorAt(1.0, b.darker(160));
    } else {
        g.setColorAt(0.0, QColor("#3a1a78"));
        g.setColorAt(0.55, QColor("#12071F"));
        g.setColorAt(1.0, QColor("#0a0412"));
    }
    p.fillRect(r, g);
    if (pr.bg() == 2) {          // еле заметный призрак в углу
        static const QPixmap logo(":/logo.png");
        const int sz = qMin(r.width(), r.height()) * 3 / 4;
        p.setOpacity(0.07);
        p.setRenderHint(QPainter::SmoothPixmapTransform);
        p.drawPixmap(QRect(r.right() - sz - 20, r.bottom() - sz - 10, sz, sz), logo);
        p.setOpacity(1.0);
    }
}

// Меню (правый щелчок, «⋯», «Новый чат») — скруглённые, полупрозрачные, как остальной интерфейс: нужно убрать системную рамку и тень.
namespace {
class MenuStyler : public QObject {
public:
    using QObject::QObject;
    bool eventFilter(QObject *o, QEvent *e) override {
        if (e->type() == QEvent::Polish) {
            if (auto *m = qobject_cast<QMenu *>(o)) {
                if (!m->testAttribute(Qt::WA_TranslucentBackground)) {
                    m->setWindowFlag(Qt::FramelessWindowHint, true);
                    m->setWindowFlag(Qt::NoDropShadowWindowHint, true);
                    m->setAttribute(Qt::WA_TranslucentBackground, true);
                }
            }
        }
        return false;
    }
};
}
void Theme::installMenuStyle(QApplication *app) { app->installEventFilter(new MenuStyler(app)); }
