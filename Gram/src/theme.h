#pragma once
#include <QColor>
#include <QPainter>
#include <QPixmap>
#include <QWidget>
#include <QString>

// Фирменные цвета Ghost Shell (владелец): жёлтый #F5C542, фиолетовый #8B5CF6, тёмный #12071F.
namespace Theme {
inline QColor bg() { return QColor("#12071F"); }
inline QColor panel() { return QColor("#1B0F2E"); }
inline QColor panel2() { return QColor("#261640"); }
inline QColor line() { return QColor("#3B2A5C"); }
inline QColor text() { return QColor("#F7F2FF"); }
inline QColor muted() { return QColor("#B8A8D8"); }
QColor accent();                                // выбранный акцент: один из четырёх или свой цвет
QColor outTone();                               // цвет своих сообщений (по умолчанию — акцент)
QColor replyTone();                             // мягкий оттенок акцента: линии и планки «ответ на сообщение»
bool paintWallKey(QPainter &p, const QRect &r, const QString &key, int dim);   // фон переписки по названию; false — «Призрак» (рисует сама страница)
void paintWall(QPainter &p, const QRect &r);    // фон переписки из настроек
QColor accentHover();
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
QPixmap avatar(const QString &title, qint64 id, int size, const QPixmap &photo = QPixmap(), bool online = false);   // круглый, с зелёной точкой «в сети»
void paintGhostBg(QWidget *w);
void paintGhostBg(QPainter &p, const QRect &r);  // то же в нужный прямоугольник                  // фон «Призрак»: фиолетовый градиент в тёмный
QString timeText(qint64 unixTime);              // «14:05», «вчера», «пн», «12.03.26» — для списка чатов
QString dayText(qint64 unixTime);               // «24 декабря» — разделитель дней в переписке
}
