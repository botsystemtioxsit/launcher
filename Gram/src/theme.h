#pragma once
#include <QColor>
#include <QJsonArray>
#include <QPainter>
#include <QPixmap>
#include <QWidget>
#include <QString>

// Фирменные цвета Ghost Shell (владелец): жёлтый #F5C542, фиолетовый #8B5CF6, тёмный #12071F.
namespace Theme {
QColor bg();                                    // эти шесть цветов можно заменить в «Редакторе цветов» (Prefs::color)
QColor panel();
QColor panel2();
QColor line();
QColor text();
QColor muted();
QColor accent();                                // выбранный акцент: один из четырёх или свой цвет
QColor outTone();                               // цвет своих сообщений (по умолчанию — акцент)
QColor replyTone();                             // мягкий оттенок акцента: линии и планки «ответ на сообщение»
QColor outTone2();                              // второй цвет градиента своих сообщений (невалидный — без градиента)
QJsonArray builtinThemes();                     // готовые темы: name, wall, accent, out, out2, pattern
void paintPatternKey(QPainter &p, const QRect &r, const QString &key, const QColor &ink);   // узор поверх фона (как рисунки в темах Telegram)
void paintPattern(QPainter &p, const QRect &r); // узор из настроек
bool paintWallKey(QPainter &p, const QRect &r, const QString &key, int dim);   // фон переписки по названию; false — «Призрак» (рисует сама страница)
void paintWall(QPainter &p, const QRect &r);
// Готовая картинка «фон + узор» с уже скруглёнными углами: рисуется один раз на размер и настройки, потом только выводится (на телефоне узор каждый кадр стоил половину времени)
void paintWallPanel(QPainter &p, const QRect &r, int radius, qreal dpr);    // фон переписки из настроек
QColor accentHover();
void installMenuStyle(class QApplication *app);       // скруглённые меню без системной рамки
QColor onAccent();                              // цвет текста на акценте
int fontPx();
inline QColor purple() { return QColor("#8B5CF6"); }
inline QColor outBubble() { return QColor("#3A2470"); }
inline QColor red() { return QColor("#FF3131"); }
inline QColor green() { return QColor("#00BF63"); }

double roundK();                                // 0.0 (квадратный) … 1.0 (круглый)
int rad(int base);                              // скругление base пикселей с учётом ползунка «Скругление интерфейса»

QString styleSheet();
QColor colorFor(qint64 id);                     // цвет аватарки/имени по номеру
QPixmap avatar(const QString &title, qint64 id, int size, const QPixmap &photo = QPixmap(), bool online = false);
QPixmap drawAvatar(const QString &title, qint64 id, int size, const QPixmap &photo, bool online);          // сама отрисовка (avatar() берёт готовую из кэша)   // круглый, с зелёной точкой «в сети»
void paintGhostBg(QWidget *w);
void paintGhostBg(QPainter &p, const QRect &r);  // то же в нужный прямоугольник                  // фон «Призрак»: фиолетовый градиент в тёмный
QString timeText(qint64 unixTime);              // «14:05», «вчера», «пн», «12.03.26» — для списка чатов
QString dayText(qint64 unixTime);               // «24 декабря» — разделитель дней в переписке
}
