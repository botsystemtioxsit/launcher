#pragma once
#include <QColor>
#include <QFont>
#include <QIcon>
#include <QPixmap>
#include <QString>
#include <QVector>
#include <memory>

class QTextDocument;

// Кастомные эмодзи Telegram (Premium): место в тексте и номер.
struct CustomEm {
    int off = 0;        // с какого знака (в единицах UTF-16, как в Telegram)
    int len = 0;
    qint64 id = 0;
};

namespace EmojiCache {
bool has(qint64 id);
void set(qint64 id, const QString &path);          // картинка скачана
QPixmap pixmap(qint64 id, int px);                 // уже уменьшенная; пустая, если не загружена
// Текст с вставленными картинками там, где они уже есть (остальные остаются обычным знаком эмодзи).
std::unique_ptr<QTextDocument> document(const QString &text, const QVector<CustomEm> &ems, const QFont &font, int width, const QColor &ink);
}

// Свои значки (рисуются кодом, без картинок и без эмодзи-шрифта).
namespace Icons {
QPixmap pixmap(const QString &name, int px, const QColor &color);
QIcon icon(const QString &name, int px, const QColor &color);
}
