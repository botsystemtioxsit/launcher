#include "theme.h"
#include <QDateTime>
#include <QFont>
#include <QLocale>
#include <QPainter>
#include <QPainterPath>

QString Theme::styleSheet() {
    return QString(R"(
* { font-family: "Segoe UI Variable", "Segoe UI", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif; font-size: 14px; color: #F7F2FF; }
QMainWindow, QDialog, QWidget#root { background: #12071F; }
QWidget#side { background: #0D0516; }
QWidget#chatHeader { background: #12071F; border-bottom: 1px solid #3B2A5C; }
QWidget#inputBar { background: #12071F; border-top: 1px solid #3B2A5C; }
QLabel#muted, QLabel[muted="true"] { color: #B8A8D8; }
QLabel#title { font-size: 22px; font-weight: 600; }
QLabel#err { color: #FF3131; }
QLabel#ok { color: #00BF63; }
QLabel#warn { color: #F5C542; }
QLineEdit, QPlainTextEdit { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 8px 10px; selection-background-color: #8B5CF6; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: #F5C542; }
QPushButton { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 8px 16px; }
QPushButton:hover { border-color: #8B5CF6; }
QPushButton:disabled { color: #7A6A9A; }
QPushButton#sendSq { background: #F5C542; border: none; border-radius: 10px; color: #12071F; font-size: 20px; font-weight: 800; min-width: 44px; max-width: 44px; min-height: 40px; max-height: 40px; padding: 0; }
QPushButton#sendSq:hover { background: #FFD65E; }
QPushButton#primary { background: #F5C542; border-color: #F5C542; color: #12071F; font-weight: 600; }
QPushButton#primary:hover { background: #FFD65E; }
QPushButton#primary:disabled { background: #6B5A2A; border-color: #6B5A2A; color: #12071F; }
QPushButton#flat { background: transparent; border: none; padding: 6px 10px; color: #B8A8D8; }
QPushButton#flat:hover { color: #F5C542; }
QPushButton#icon { background: transparent; border: none; font-size: 18px; padding: 6px 10px; }
QPushButton::menu-indicator { image: none; }
QPushButton#icon:hover { color: #F5C542; }
QListView { background: transparent; border: none; outline: none; }
QListView#chats::item:hover { background: #1B0F2E; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #3B2A5C; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #8B5CF6; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { height: 0; }
QMenu { background: #1B0F2E; border: 1px solid #3B2A5C; padding: 4px; }
QMenu::item { padding: 7px 22px; border-radius: 4px; }
QMenu::item:selected { background: #3B2A5C; }
QComboBox { background: #261640; border: 1px solid #3B2A5C; border-radius: 8px; padding: 6px 10px; }
QComboBox QAbstractItemView { background: #1B0F2E; border: 1px solid #3B2A5C; selection-background-color: #3B2A5C; }
QToolTip { background: #1B0F2E; color: #F7F2FF; border: 1px solid #3B2A5C; }
)");
}

QColor Theme::colorFor(qint64 id) {
    static const char *pal[] = {"#8B5CF6", "#F5C542", "#00BF63", "#FF6B9D", "#4FC3F7", "#FF9F43", "#A29BFE", "#55E6C1"};
    return QColor(pal[qAbs(id) % 8]);
}

QPixmap Theme::avatar(const QString &title, qint64 id, int size, const QPixmap &photo) {
    const qreal dpr = 2.0;
    QPixmap pm(int(size * dpr), int(size * dpr));
    pm.fill(Qt::transparent);
    pm.setDevicePixelRatio(dpr);
    QPainter p(&pm);
    p.setRenderHint(QPainter::Antialiasing);
    p.setRenderHint(QPainter::SmoothPixmapTransform);
    QPainterPath clip;
    clip.addRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28);   // скруглённый квадрат — как «точка» в логотипе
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
