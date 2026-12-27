#include "emoji.h"
#include <QHash>
#include <QIcon>
#include <QImageReader>
#include <QMutex>
#include <QPainter>
#include <QPainterPath>
#include <QTextDocument>
#include <cmath>

namespace {
QHash<qint64, QString> g_paths;
QHash<QString, QPixmap> g_pix;      // «номер:размер» → картинка
QMutex g_mx;
}

bool EmojiCache::has(qint64 id) { QMutexLocker l(&g_mx); return g_paths.contains(id); }

void EmojiCache::set(qint64 id, const QString &path) {
    QMutexLocker l(&g_mx);
    g_paths[id] = path;
}

QPixmap EmojiCache::pixmap(qint64 id, int px) {
    QMutexLocker l(&g_mx);
    const QString key = QString::number(id) + ":" + QString::number(px);
    auto it = g_pix.find(key);
    if (it != g_pix.end()) return *it;
    const QString path = g_paths.value(id);
    if (path.isEmpty()) return QPixmap();
    QImageReader rd(path);
    rd.setAutoTransform(true);
    QImage img = rd.read();
    if (img.isNull()) { g_pix.insert(key, QPixmap()); return QPixmap(); }
    QPixmap pm = QPixmap::fromImage(img.scaled(px * 2, px * 2, Qt::KeepAspectRatio, Qt::SmoothTransformation));
    pm.setDevicePixelRatio(2);
    g_pix.insert(key, pm);
    return pm;
}

std::unique_ptr<QTextDocument> EmojiCache::document(const QString &text, const QVector<CustomEm> &ems, const QFont &font, int width, const QColor &ink) {
    auto doc = std::make_unique<QTextDocument>();
    doc->setDefaultFont(font);
    doc->setDocumentMargin(0);
    doc->setDefaultStyleSheet(QString("body { color: %1; white-space: pre-wrap; }").arg(ink.name()));
    const int px = qRound(QFontMetrics(font).height() * 1.15);
    QVector<CustomEm> sorted = ems;
    std::sort(sorted.begin(), sorted.end(), [](const CustomEm &a, const CustomEm &b) { return a.off < b.off; });
    QString html;
    int pos = 0;
    auto plain = [&](int from, int to) {
        if (to > from) html += text.mid(from, to - from).toHtmlEscaped().replace("\n", "<br>");
    };
    for (const CustomEm &e : sorted) {
        if (e.off < pos || e.off + e.len > text.size() || e.len <= 0) continue;
        const QPixmap pm = pixmap(e.id, px);
        if (pm.isNull()) continue;                         // ещё не загружено — останется обычным знаком
        plain(pos, e.off);
        const QString url = "gsemoji:" + QString::number(e.id);
        doc->addResource(QTextDocument::ImageResource, QUrl(url), pm);
        html += QString("<img src=\"%1\" width=\"%2\" height=\"%2\" style=\"vertical-align: middle;\">").arg(url).arg(px);
        pos = e.off + e.len;
    }
    plain(pos, text.size());
    doc->setHtml("<body>" + html + "</body>");
    if (width > 0) doc->setTextWidth(width);
    return doc;
}

// ---------------------------------------------------------------- значки
namespace {
using P = QPainterPath;
void rr(P &p, double x, double y, double w, double h, double r) { p.addRoundedRect(QRectF(x, y, w, h), r, r); }
}

QPixmap Icons::pixmap(const QString &name, int px, const QColor &color) {
    const double dpr = 2.0;
    QPixmap pm(int(px * dpr), int(px * dpr));
    pm.fill(Qt::transparent);
    pm.setDevicePixelRatio(dpr);
    QPainter g(&pm);
    g.setRenderHint(QPainter::Antialiasing);
    g.scale(px / 24.0, px / 24.0);
    QPen pen(color, 1.9, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin);
    g.setPen(pen);
    g.setBrush(Qt::NoBrush);
    auto fill = [&](const P &p) { g.setPen(Qt::NoPen); g.setBrush(color); g.drawPath(p); g.setPen(pen); g.setBrush(Qt::NoBrush); };
    P p;
    if (name == "photo") {
        rr(p, 3.5, 4.5, 17, 15, 3); g.drawPath(p);
        g.drawEllipse(QPointF(9, 10), 1.8, 1.8);
        P m; m.moveTo(4.5, 17.5); m.lineTo(10, 12.5); m.lineTo(14, 16); m.lineTo(16.5, 13.8); m.lineTo(19.5, 17); g.drawPath(m);
    } else if (name == "video") {
        rr(p, 3, 5.5, 18, 13, 3); g.drawPath(p);
        P t; t.moveTo(10.5, 9.5); t.lineTo(15, 12); t.lineTo(10.5, 14.5); t.closeSubpath(); fill(t);
    } else if (name == "file") {
        p.moveTo(7, 3.5); p.lineTo(14, 3.5); p.lineTo(19, 8.5); p.lineTo(19, 18.5); p.quadTo(19, 20.5, 17, 20.5); p.lineTo(7, 20.5); p.quadTo(5, 20.5, 5, 18.5); p.lineTo(5, 5.5); p.quadTo(5, 3.5, 7, 3.5); g.drawPath(p);
        P f; f.moveTo(14, 3.5); f.lineTo(14, 8.5); f.lineTo(19, 8.5); g.drawPath(f);
        g.drawLine(QPointF(8.5, 13), QPointF(15.5, 13)); g.drawLine(QPointF(8.5, 16.5), QPointF(13.5, 16.5));
    } else if (name == "link") {
        g.save(); g.translate(12, 12); g.rotate(-45);
        P a; rr(a, -9.5, -3.4, 10, 6.8, 3.4); g.drawPath(a);
        P b; rr(b, -0.5, -3.4, 10, 6.8, 3.4); g.drawPath(b);
        g.drawLine(QPointF(-3, 0), QPointF(3, 0));
        g.restore();
    } else if (name == "voice") {
        rr(p, 9, 3.5, 6, 11, 3); g.drawPath(p);
        P a; a.moveTo(5.8, 11.5); a.arcTo(QRectF(5.8, 7.5, 12.4, 10), 180, 180); g.drawPath(a);
        g.drawLine(QPointF(12, 17.5), QPointF(12, 20.5)); g.drawLine(QPointF(8.5, 20.5), QPointF(15.5, 20.5));
    } else if (name == "music") {
        g.drawEllipse(QPointF(7.5, 17.5), 2.6, 2.6); g.drawEllipse(QPointF(16.5, 15.5), 2.6, 2.6);
        P m; m.moveTo(10.1, 17.5); m.lineTo(10.1, 6.5); m.lineTo(19.1, 4.5); m.lineTo(19.1, 15.5); g.drawPath(m);
        g.drawLine(QPointF(10.1, 9.5), QPointF(19.1, 7.5));
    } else if (name == "chat") {
        p.moveTo(6.5, 4.5); p.lineTo(17.5, 4.5); p.quadTo(20.5, 4.5, 20.5, 7.5); p.lineTo(20.5, 13.5); p.quadTo(20.5, 16.5, 17.5, 16.5); p.lineTo(11, 16.5); p.lineTo(6.5, 20); p.lineTo(6.5, 16.5);
        p.quadTo(3.5, 16.5, 3.5, 13.5); p.lineTo(3.5, 7.5); p.quadTo(3.5, 4.5, 6.5, 4.5); g.drawPath(p);
    } else if (name == "bell" || name == "bellOff") {
        p.moveTo(6, 16.5); p.lineTo(6, 11); p.arcTo(QRectF(6, 4.5, 12, 12), 180, -180); p.lineTo(18, 16.5); p.lineTo(19.5, 18); p.lineTo(4.5, 18); p.closeSubpath(); g.drawPath(p);
        g.drawLine(QPointF(10, 20.8), QPointF(14, 20.8));
        if (name == "bellOff") { QPen w(color, 1.9, Qt::SolidLine, Qt::RoundCap); g.setPen(w); g.drawLine(QPointF(4, 4), QPointF(20, 20)); }
    } else if (name == "userAdd" || name == "userRemove") {
        g.drawEllipse(QPointF(9.5, 8.5), 3.6, 3.6);
        P b; b.moveTo(3, 20); b.quadTo(3, 14, 9.5, 14); b.quadTo(14.5, 14, 15.5, 17.5); g.drawPath(b);
        g.drawLine(QPointF(16.5, 14), QPointF(22, 14));
        if (name == "userAdd") g.drawLine(QPointF(19.25, 11.25), QPointF(19.25, 16.75));
    } else if (name == "attach") {                    // скрепка
        auto arc = [&](P &q, double cx, double cy, double r, double start, double sweep) { q.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), start, sweep); };
        P c;
        c.moveTo(21.44, 11.05); c.lineTo(12.25, 20.24); arc(c, 8.005, 15.995, 6, -45, -180);
        c.lineTo(12.95, 2.56); arc(c, 15.78, 5.39, 4, 135, -180);
        c.lineTo(9.41, 17.41); arc(c, 7.995, 15.995, 2, -45, -180);
        c.lineTo(15.07, 6.1);
        g.drawPath(c);
    } else if (name == "clock") {                     // отправить позже
        g.drawEllipse(QPointF(12, 12), 8.5, 8.5);
        P h; h.moveTo(12, 7); h.lineTo(12, 12); h.lineTo(15.5, 14.2); g.drawPath(h);
    } else if (name == "pin") {                       // закреплённые
        g.save(); g.translate(12, 12); g.rotate(40);
        P b; rr(b, -3.2, -9.5, 6.4, 8.2, 1.6); g.drawPath(b);
        g.drawLine(QPointF(-5.6, -1.3), QPointF(5.6, -1.3));
        g.drawLine(QPointF(0, -1.3), QPointF(0, 9));
        g.restore();
    } else if (name == "note") {                      // личная заметка
        rr(p, 4.5, 3.5, 15, 17, 3); g.drawPath(p);
        g.drawLine(QPointF(8.5, 9), QPointF(15.5, 9)); g.drawLine(QPointF(8.5, 12.5), QPointF(15.5, 12.5)); g.drawLine(QPointF(8.5, 16), QPointF(12.5, 16));
    } else if (name == "ghost") {                     // режим «Призрак»
        P gh;
        gh.moveTo(5.5, 20.5); gh.lineTo(5.5, 10.5); gh.arcTo(QRectF(5.5, 3.5, 13, 14), 180, -180);
        gh.lineTo(18.5, 20.5); gh.lineTo(16.2, 18.2); gh.lineTo(14.1, 20.5); gh.lineTo(12, 18.2); gh.lineTo(9.9, 20.5); gh.lineTo(7.8, 18.2); gh.closeSubpath();
        g.drawPath(gh);
        P e; e.addEllipse(QPointF(9.6, 10.8), 1.2, 1.2); e.addEllipse(QPointF(14.4, 10.8), 1.2, 1.2); fill(e);
    } else if (name == "send") {                      // бумажный самолётик
        P s; s.moveTo(3.5, 11.2); s.lineTo(20.5, 3.6); s.lineTo(14.8, 20.4); s.lineTo(11.4, 13.6); s.closeSubpath(); g.drawPath(s);
        g.drawLine(QPointF(11.4, 13.6), QPointF(20.5, 3.6));
    } else if (name == "lock") {
        rr(p, 5.5, 10.5, 13, 9.5, 2.5); g.drawPath(p);
        P sh; sh.moveTo(8.5, 10.5); sh.lineTo(8.5, 8.2); sh.arcTo(QRectF(8.5, 4.2, 7, 7.2), 180, -180); sh.lineTo(15.5, 10.5); g.drawPath(sh);
    } else if (name == "close") {
        g.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5));
        g.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5));
    } else if (name == "back") {
        g.drawLine(QPointF(15, 5.5), QPointF(8.5, 12));
        g.drawLine(QPointF(8.5, 12), QPointF(15, 18.5));
    } else if (name == "winmin") {
        g.drawLine(QPointF(6, 12.5), QPointF(18, 12.5));
    } else if (name == "winmax") {
        rr(p, 6.5, 6.5, 11, 11, 1.5); g.drawPath(p);
    } else if (name == "winrestore") {
        rr(p, 6.5, 8.5, 9, 9, 1.5); g.drawPath(p);
        P q; q.moveTo(9, 8.5); q.lineTo(9, 7); q.quadTo(9, 6, 10, 6); q.lineTo(16.5, 6); q.quadTo(17.5, 6, 17.5, 7); q.lineTo(17.5, 13.5); q.quadTo(17.5, 14.5, 16.5, 14.5); q.lineTo(15.5, 14.5); g.drawPath(q);
    } else if (name == "more") {
        P d; d.addEllipse(QPointF(5.5, 12), 1.9, 1.9); d.addEllipse(QPointF(12, 12), 1.9, 1.9); d.addEllipse(QPointF(18.5, 12), 1.9, 1.9); fill(d);
    } else if (name == "plus") {
        g.drawLine(QPointF(12, 5), QPointF(12, 19));
        g.drawLine(QPointF(5, 12), QPointF(19, 12));
    } else if (name == "user") {
        g.drawEllipse(QPointF(12, 8.5), 3.6, 3.6);
        P b; b.moveTo(4.5, 20); b.cubicTo(4.5, 14.5, 8, 13, 12, 13); b.cubicTo(16, 13, 19.5, 14.5, 19.5, 20); g.drawPath(b);
    } else if (name == "device") {
        g.drawRoundedRect(QRectF(3.5, 5, 13, 9.5), 1.6, 1.6);
        g.drawLine(QPointF(7, 18.5), QPointF(13, 18.5)); g.drawLine(QPointF(10, 14.5), QPointF(10, 18.5));
        g.drawRoundedRect(QRectF(16.5, 9, 4.5, 9), 1.2, 1.2);
    } else if (name == "data") {
        g.drawEllipse(QPointF(12, 6.5), 7, 2.8);
        P b; b.moveTo(5, 6.5); b.lineTo(5, 17.5); b.cubicTo(5, 19.2, 8.2, 20.3, 12, 20.3); b.cubicTo(15.8, 20.3, 19, 19.2, 19, 17.5); b.lineTo(19, 6.5); g.drawPath(b);
        P c; c.moveTo(5, 12); c.cubicTo(5, 13.7, 8.2, 14.8, 12, 14.8); c.cubicTo(15.8, 14.8, 19, 13.7, 19, 12); g.drawPath(c);
    } else if (name == "info") {
        g.drawEllipse(QPointF(12, 12), 8, 8);
        g.drawLine(QPointF(12, 11), QPointF(12, 16.5)); g.drawPoint(QPointF(12, 7.8));
    } else if (name == "camera") {
        P b; b.moveTo(4, 8); b.lineTo(8, 8); b.lineTo(9.5, 5.5); b.lineTo(14.5, 5.5); b.lineTo(16, 8); b.lineTo(20, 8); b.lineTo(20, 19); b.lineTo(4, 19); b.closeSubpath(); g.drawPath(b);
        g.drawEllipse(QPointF(12, 13), 3.4, 3.4);
    } else if (name == "edit") {
        P b; b.moveTo(4, 20); b.lineTo(4.8, 15.8); b.lineTo(16, 4.6); b.lineTo(19.4, 8); b.lineTo(8.2, 19.2); b.closeSubpath(); g.drawPath(b);
        g.drawLine(QPointF(14, 6.6), QPointF(17.4, 10));
    } else if (name == "gear") {
        g.drawEllipse(QPointF(12, 12), 3.2, 3.2);
        P s;
        for (int i = 0; i < 8; ++i) {
            const double a = i * M_PI / 4;
            s.moveTo(12 + std::cos(a) * 6.6, 12 + std::sin(a) * 6.6);
            s.lineTo(12 + std::cos(a) * 9, 12 + std::sin(a) * 9);
        }
        g.drawPath(s); g.drawEllipse(QPointF(12, 12), 6.6, 6.6);
    } else if (name == "exit") {
        P d; d.moveTo(10, 4); d.lineTo(5, 4); d.lineTo(5, 20); d.lineTo(10, 20); g.drawPath(d);
        g.drawLine(QPointF(9, 12), QPointF(20, 12));
        P a; a.moveTo(16, 8); a.lineTo(20, 12); a.lineTo(16, 16); g.drawPath(a);
    } else if (name == "star") {
        P s; for (int i = 0; i < 10; ++i) { const double a = -M_PI / 2 + i * M_PI / 5, r = i % 2 ? 4.6 : 10; const QPointF q(12 + std::cos(a) * r, 12.5 + std::sin(a) * r); if (!i) s.moveTo(q); else s.lineTo(q); }
        s.closeSubpath(); fill(s);
    } else if (name == "check") {
        g.drawEllipse(QPointF(12, 12), 8.5, 8.5);
        P c; c.moveTo(8, 12.3); c.lineTo(11, 15.2); c.lineTo(16.2, 9.2); g.drawPath(c);
    } else if (name == "warn") {
        P t; t.moveTo(12, 3.8); t.lineTo(21, 19.5); t.lineTo(3, 19.5); t.closeSubpath(); g.drawPath(t);
        g.drawLine(QPointF(12, 9.5), QPointF(12, 14)); P d; d.addEllipse(QPointF(12, 16.7), 1.0, 1.0); fill(d);
    } else if (name == "channel") {
        P m; m.moveTo(4, 10); m.lineTo(4, 14); m.lineTo(8, 14); m.lineTo(17, 19); m.lineTo(17, 5); m.lineTo(8, 10); m.closeSubpath(); g.drawPath(m);
        g.drawLine(QPointF(20, 9.5), QPointF(20, 14.5)); g.drawLine(QPointF(7, 14.5), QPointF(8.5, 19.5));
    } else if (name == "cake") {
        rr(p, 4.5, 11, 15, 8.5, 2); g.drawPath(p);
        P w; w.moveTo(4.5, 14.5); w.quadTo(7.5, 17, 10, 14.5); w.quadTo(12, 12.5, 14, 14.5); w.quadTo(16.5, 17, 19.5, 14.5); g.drawPath(w);
        g.drawLine(QPointF(12, 6.5), QPointF(12, 11)); P f; f.addEllipse(QPointF(12, 5), 1.3, 1.9); fill(f);
    } else {
        g.drawEllipse(QPointF(12, 12), 6, 6);
    }
    return pm;
}

QIcon Icons::icon(const QString &name, int px, const QColor &color) { return QIcon(pixmap(name, px, color)); }
